# rocq-pacta: Agents

**English** · [中文](agents.zh.md) · [Français](agents.fr.md)

[README](../README.md) · [User guide](guide.md) · [Spec evidence](evidence.md) · **Agents** · [Reference](reference.md) · [Design choices](design.md) · [Internals and limits](internals.md)

Connecting Claude Code to a workspace, the agents a person assembles, other proof tools, the MCP tools and the event log.

---

## Agents

An agent is an AI coding assistant running on this machine. It works in a **workspace**: a private copy of the declared sources, in `.trust/workspaces/<name>/`. There is only one way for its changes to reach the project: the **gate**.

### On the page

**Agents** in the sidebar, from top to bottom:

- **The Claude Code card.** It first checks whether this machine has `claude` (on PATH and in the few places installers usually put it). If not, it gives the official install command. If so, there is only one primary button, **Set up Claude Code and open it**: it creates a workspace called claude, writes into it the files Claude Code reads at startup, and on macOS opens it in Terminal and runs `claude`; on other systems it gives a one-line command. On first start, Claude Code asks whether to trust this folder and whether to use rocq-pacta's tools; answer yes to both. The bottom of the card shows the connection state from the event log: whether it is connected, which client, how many tool calls, which was the last one, and how long ago.
- **Agents you can run.** Three come built in: complete Admitted proofs, fix proofs that do not compile, shorten proofs; plus the ones you assemble yourself. Each can be started with one click, **Run in Claude Code**: it opens Terminal and has Claude Code start work with this subagent; if setup has not been done yet, it is done automatically first. The built-in ones can be copied with **Customize** into your own.
- **+ Build your own** opens the builder page. On the left are blocks in three groups: what to do (all Admitted, the Admitted in one file, one particular lemma, proofs that do not compile), steps (try automation first, try hammer, search for lemmas, write step by step, check the file, retry with a different approach N times, submit through the gate, report what is left), and rules (do not touch the spec, do not add axioms, keep it short, do not change names or statements, write a one-line note for each proof). Drag a block to the right to add it, drag on the right to reorder, or click to add; × deletes; files are chosen from the project's source files. Below, the full text of the instructions the agent will receive is shown live. It is saved in the project's `.trust/agents/<id>.json` and also written into every workspace where Claude Code has been set up. Agents are run by Claude Code; rocq-pacta never handles any API key.
- **More proof tools**: other open-source Rocq tools; see below.
- **How it stays safe**: a three-step explanation, and the rules according to this project's `trust.json`: which changes take effect directly (when `agent_paths` is empty, it says plainly "Nothing goes straight in" and tells you where to add entries), and which always wait for your approval.
- **Workspaces**: which files each workspace has changed, whether each change takes effect directly or waits for your approval, **Preview** (what the gate would do; nothing is applied), **Submit for the agent** (goes through the gate on the agent's behalf; the event log records `human`), and connection instructions. Other MCP-capable applications (Codex, Gemini CLI, Cursor) are folded away at the end: create a workspace and connect them by hand following the configuration on its card.

Files that one-click setup writes into the workspace:

| File | Contents |
|---|---|
| `.mcp.json` | rocq-pacta's MCP server (proof tools and the gate), plus any extra tools turned on |
| `CLAUDE.md` | What this folder is, the rules in this project's `trust.json`, what each tool does, how to submit |
| `.claude/settings.json` | Approves these MCP tools for this folder only, so that it does not ask at every step; editing files still asks |
| `.claude/agents/*.md` | The runnable agents, one Claude Code subagent each |

The gate looks only at the declared sources, `trust.json` and `_CoqProject`; however an agent changes these files, nothing gets into the project that way.

### More proof tools

Other open-source Rocq tools that can be given to an agent alongside rocq-pacta's own tools. Each card says what the tool does, who makes it, its license, and which Rocq it supports. The facts are taken from each project's own page (2026-11-22).

| Tool | How it is installed | Notes |
|---|---|---|
| rocq-live | One click: into `~/.cache/rocq-pacta/agent-tools/venvs/rocq-live`, a private Python environment | Live proof sessions, 14 tools, no coq-lsp needed; needs `coqtop` or `rocq` in the switch |
| rocq-mcp (LLM4Rocq) | One click: private Python environment, installed from git (not on PyPI); needs Python 3.11 or later | 13 tools; the interactive ones need `pet` in the switch (opam package `coq-lsp`; available for 9.1, not yet released for 9.2) |
| CoqHammer tactics | One click: through the same guarded opam install used for libraries | `sauto` and others, used by the "Try hammer" block; `hammer` itself also needs external provers |
| rocq-mcp-evolve | Command given | Needs `opam pin`; does not build on OCaml 5.0 to 5.2 |
| RocqSolid | Command given | Needs its own patched coq-lsp to replace the coq-lsp in the switch; Python 3.11 or later |
| Tactician | Command given | Needs `opam pin`; `tactician inject` changes how the switch builds and offers to recompile all Rocq packages; `tactician enable` changes your coqrc; 9.1 only |
| rocq-skills | Command given, installed inside Claude Code | Claude Code plugin: commands such as `/rocq:prove` and four subagents |

One-click installs always show the commands they will run before installing. Python tools go into their own private environments, never touching the system Python; a failed install is deleted, and they can be removed with **Remove**. opam installs happen only when they just add packages; when they would change installed packages, the page lists the packages that would change (for example, installing CoqHammer tactics in a Rocq 9.1 switch would downgrade `rocq-stdlib` from 9.2.0 to 9.0.0) and only gives the command. An installed MCP server has a toggle, **Give it to Claude Code**; when on, it is written into the workspace's `.mcp.json` and runs in the project's switch. Extra servers work only inside the workspace, and their calls do not go into the Activity log; the only thing that can carry changes into the project is rocq-pacta's `trust_submit`.

A folded section lists the tools that cannot be used, and why: AutoRocq (Rocq 9.0, needs an OpenAI-style API key, no MCP), CoqPilot (a VS Code extension, needs the coq-lsp of Coq 8.19), Rango (a research artifact: evaluation scripts plus a trained model), Cobblestone (only a reproduction package).

### On the command line

```bash
opam exec --switch=<switch> -- rocq-pacta workspace new agent1 -C example
```

```bash
opam exec --switch=<switch> -- rocq-pacta submit -C example --workspace agent1 -m "what changed"
```

`submit` first rebuilds the workspace in an empty directory, then applies these rules:

| Change | Result |
|---|---|
| Touches only files in `agent_paths`, the trust base of every signed theorem is unchanged, and theorems that were clean are still clean | Written into the project directly |
| Touches a spec module, `trust.json`, `_CoqProject`, or a file not in `agent_paths` | A proposal is created; the project is unchanged |
| Touches only its own files, but introduces an axiom or changes the trust base of a signed theorem | A proposal is created; the project is unchanged |
| The workspace does not compile | Rejected; no proposal is created |
| The same file in the project was also changed in the meantime | Rejected; you must catch up first |

A proposal is a complete change set: a spec change and the proofs adjusted for it are approved together and land together. On the human side:

```bash
opam exec --switch=<switch> -- rocq-pacta proposals -C example
```

```bash
opam exec --switch=<switch> -- rocq-pacta proposal show <id> -C example
```

```bash
opam exec --switch=<switch> -- rocq-pacta proposal approve <id> -C example
```

`proposal show` gives the text diff of protected files and the kernel-level change to each theorem's trust base. The description attached by the agent is labeled "unverified". Approving a proposal is not the same as signing off the new statement: after approval the original sign-off is stale, and Final check fails until a person has looked at it with `diff` and run `sign` again.

### MCP tools

Besides one-click setup, any MCP-capable application can be connected like this, with the agent's working directory set to the workspace directory:

```json
{
  "mcpServers": {
    "rocq-pacta": {
      "command": "opam",
      "args": ["exec", "--switch=<switch>", "--", "/abs/path/bin/rocq-pacta",
               "mcp", "--workspace", "agent1", "-C", "/abs/path/project"]
    }
  }
}
```

| Tool | Action |
|---|---|
| `rocq_check` | Compiles the workspace incrementally; returns the file and line of the first error |
| `rocq_open` | Opens a proof state at the start of a lemma's proof or after a given line; returns a state handle and the goals |
| `rocq_step` | Runs a tactic on a state. On success it returns a new handle; the old handle stays valid, so several paths can be tried from the same state; on failure nothing changes |
| `rocq_goals` | Shows the goals of a state |
| `rocq_query` | Read-only queries: `Search`, `Check`, `Print`, `About`, `Locate`, `Compute` and so on |
| `trust_status` | What the gate would do with the workspace now: which changes need a person's approval, whether all theorems are proved |
| `trust_sheet` | The review sheet the reviewer sees |
| `trust_submit` | Goes through the gate. The only tool that can change the project |

The proof tools write no files: the agent uses them to explore, then writes the script that worked into the workspace files itself.

### Event log

Every tool call, submission, proposal, approval, sign-off, one-click setup and agent run is appended to `.trust/log/events.jsonl`, and each record carries the hash of the previous one:

```bash
opam exec --switch=<switch> -- rocq-pacta log -C example
```

```bash
opam exec --switch=<switch> -- rocq-pacta log --verify -C example
```
