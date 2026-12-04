# rocq-pacta: Reference

**English** · [中文](reference.zh.md) · [Français](reference.fr.md)

[README](../README.md) · [User guide](guide.md) · [Spec evidence](evidence.md) · [Agents](agents.md) · **Reference** · [Design choices](design.md) · [Internals and limits](internals.md)

Every command, the policy file `trust.json`, what the trust base contains, the recommended project layout, and what the tool stops.

---

## Commands

| Command | Action | Exit code |
|---|---|---|
| (no command) | Says what the current directory is and what to type next. Starts nothing | 0 |
| `open [path] [--port N] [--no-browser]` | Opens a project or a `.v` file in the browser; the path can be any subdirectory of a project. With no path and outside any project, the page asks which one to open | |
| `init [theorem…] [--find word] [--coqproject file]` | Writes the first `trust.json` for a Rocq project. Without theorem names, only lists the theorems in the project | 0 |
| `audit [add\|remove theorem…]` | Configured projects: lists the audited theorems, adds or removes some. Other settings are untouched | 0 |
| `status` | One line per theorem: whether proved, sign-off status, how many lines to read | 0 |
| `show [theorem]` | The review sheet. `--explicit` expands notations, implicit arguments and coercions; `--trusted` also prints the trusted library definitions | 0 |
| `diff [theorem]` | What changed in the trust base since the sign-off | 1 if changed |
| `sign theorem` | Records a human sign-off, written to `.trust/signoffs.json` | 0 |
| `verify` | Final check, for CI. `--allow-unsigned`, `--strict`, `--skip-rocqchk`, `--report FILE` | 1 on failure |
| `workspace new\|list\|status [name]` | Creates a workspace, lists them, shows the changes in one and who owns them | 0 |
| `submit --workspace name -m description` | The write gate | 1 if rejected |
| `proposals` | Lists proposals waiting for approval; `--all` includes those already handled | 0 |
| `proposal show\|approve\|reject <id>` | View, approve, reject | 0 |
| `gate [--base REF]` | The git check without workspaces: relative to some ref, whether files only people may change were touched | 1 if touched |
| `deps [--plan]` | Libraries the sources load but that are not installed, and the opam packages that provide them; `--plan` asks opam what installing would do, without installing | 1 if libraries are missing or the Rocq version is wrong |
| `mutate` | Mutation testing. `--only text`, `--max N`, `--all`, `--jobs N`, `--timeout seconds`, `--list` | 0 |
| `log` | The event log; `--verify` checks the hash chain | 1 if the chain is broken |
| `mcp --workspace name` | Starts the MCP server (stdio) | |
| `serve [--port N] [--open] [--editor-url URL]` | Starts the web review desk, listening only on this machine. `--editor-url` is the link template for "open in editor" | |

`status`, `show` and `diff` reuse the cache when the sources have not changed; `sign` and `submit` rebuild incrementally from the current sources every time; `verify` does a full rebuild every time.
`sign`, `proposal approve` and `proposal reject` require typing `yes` in the terminal (or passing `--yes`).
Every command that compiles accepts `--jobs N`, the number of files to compile at once.

## The policy file `trust.json`

```json
{
  "coqproject": "_CoqProject",
  "theorems": ["Example.Check.sort_correct"],
  "spec_modules": ["Example.Spec", "Example.Check"],
  "subjects": ["Example.Sort.sort"],
  "trusted_libraries": ["Corelib", "Stdlib"],
  "allowed_axioms": [],
  "agent_paths": ["theories/Sort.v", "theories/SortProofs.v", "theories/Examples.v"]
}
```

- `theorems`: the theorems to audit, fully qualified names.
- `coqproject`: the project file, which may be in a subdirectory; paths in it are relative to its own directory and may contain `..`, but cannot point outside the project.
- `spec_modules`: modules owned by people. Their definitions appear on the review sheet and must be read.
- `subjects`: the objects the theorems verify, fully qualified names. Only their types enter the trust base; their bodies can change freely. Empty by default: anything not declared is read in full.
- `trusted_libraries`: external libraries trusted directly. Their definitions count in the hash but are not listed one by one.
- `allowed_axioms`: axioms proofs are allowed to depend on, fully qualified names.
- `agent_paths`: files an agent may change directly, as glob patterns; `*` can cross directories. Anything not listed always needs a person's approval; spec module files are protected even if they match.
- There are also `allowed_rocq_args` (the `-arg`s allowed in `_CoqProject`) and `allowed_plugins` (plugins allowed in `Declare ML Module`).

Which files belong to agents is always decided by the project's `trust.json`, never by the copy in the workspace.

## What is in the trust base

The theorem's statement (not its proof) is traversed transitively, and each node is put into one category:

| Role | Meaning | On the review sheet |
|---|---|---|
| `spec` | Defined in a spec module | Printed in full; must be read |
| `subject` | A subject declared in the policy, such as `sort` | Only the type is printed; the body is not in the trust base |
| `axiom` | An axiom the proof depends on | Its statement is printed |
| `outside_spec` | Affects the meaning of the statement but is defined outside the spec modules | Printed in full, with a warning |
| `trusted` | From a trusted library | Only the name is listed |

`subject` applies only to term-level definitions declared in the `subjects` of `trust.json` and mentioned directly by the statement itself. Types, predicates and inductive types cannot be a `subject`; nor can anything referenced from the body of another definition; in both cases a warning is given and it is read in full. Functions mentioned directly by the statement but not declared get a hint on the review sheet that they can be declared.

## Recommended project layout

```text
theories/Spec.v        written by a person: the spec
theories/Check.v       written by a person: the final theorem, using the agent's proof with exact
theories/Sort.v        written by the agent: the implementation
theories/SortProofs.v  written by the agent: the proofs
theories/Examples.v    written by the agent, read by a person: examples (spec evidence)
trust.json             the person's
.trust/signoffs.json   the person's
.trust/answers.json    answers to Check by cases
.trust/proposals/      written by the gate, decided by a person
.trust/log/            append only
.trust/agents/         agents a person built, and the tools turned on
```

`Check.v` contains `Theorem t : Spec.P Impl.f. Proof. exact Proofs.t. Qed.`, and the kernel's conversion check guarantees that what the agent proved is exactly the sentence the person wrote.

## What it stops

Each row below has a corresponding test in `tests/`.

| Case | Result |
|---|---|
| Changing proof scripts, adding lemmas, changing the body of `sort` | Passes, hash unchanged; takes effect directly through the gate |
| Weakening the spec (dropping a conjunct) | Sign-off invalidated; becomes a proposal through the gate |
| Source text unchanged, but a `Notation` turns `/\` into `\/` | Sign-off invalidated; `diff` shows the difference the kernel sees |
| Introducing an axiom in a proof | Final check fails; becomes a proposal through the gate, even if only the agent's own files changed |
| `Admitted`, or writing the theorem as an `Axiom` | Fails: not proved |
| A non-terminating function after `Unset Guard Checking` | Fails: kernel checking was turned off |
| `Declare ML Module` in the sources | Rejected before compiling |
| `-arg -type-in-type` added to `_CoqProject` | Rejected |
| Old or forged `.vo` files left in the directory | No effect; only the declared sources are rebuilt |
| Definitions sealed behind a module signature, such as the standard library's reals | Not misreported as axioms; results match `Print Assumptions` |
| Changing `trust.json` in a workspace to grant itself permissions | Becomes a proposal |
| Tampering with the workspace's own record files | The gate does not rely on them; nothing gets through |
| Writing into the workspace's `CLAUDE.md`, `.mcp.json`, `.claude/` | The gate does not look at these files; nothing reaches the project |
| Sending `BackTo`, `Quit`, `Redirect`, `Declare ML Module` through the proof tools | Rejected |
| Changing a record in the middle of the event log | `log --verify` reports where |
| Web requests without the token, with the wrong `Host`, or from another site | Rejected |
| Sources change after you open the review page, then you click sign off | Rejected; you are asked to reload the review |
| Trying to save a proof with open goals, or one that uses `admit` | Rejected |
| After opening a proof, the file is changed above it, then you save | Rejected; you are asked to reopen |
| A source file is deleted but its old `.vo` is still in the incremental build directory | The old output is removed and will not satisfy a `Require` |
