"""Agents, set up in one click.

An agent here is an AI assistant that runs on this machine (Claude Code) and
works in a workspace: a private copy of the project whose changes reach the
project only through the gate. This module does what a person would
otherwise do by hand to connect one:

- writes, into the workspace, the files Claude Code reads when it starts
  there: `.mcp.json` (the proof tools and the gate), `CLAUDE.md` (what the
  workspace is and the rules of this project, from its own trust.json),
  `.claude/settings.json` (the rocq-pacta tools approved for this folder
  only) and `.claude/agents/*.md` (the person's own agents);
- opens a terminal there running `claude`, with a first request when one is
  given.

None of these files is a source the gate tracks (only the declared sources,
trust.json and _CoqProject are), so whatever the agent writes into them
reaches nothing.

A person's own agents are kept per project, in .trust/agents/<id>.json, as a
list of blocks (a target, steps, rules) put together on the page. The blocks
are turned into instructions for a Claude Code subagent; Claude Code runs it.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional

from . import deps
from .policy import POLICY_FILE, Policy
from .toolchain import TOOL_ROOT

AGENTS_DIR = ".trust/agents"
SERVER = "rocq-pacta"            # the MCP server name the agent sees
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,47}$")


# ------------------------------------------------------------ Claude Code


def find_claude() -> Optional[str]:
    """Where the `claude` command is, if it is installed: on PATH, or where
    its installers put it."""
    hit = shutil.which("claude")
    if hit:
        return hit
    home = Path.home()
    for place in (home / ".claude" / "local" / "claude", home / ".local" / "bin" / "claude",
                  Path("/opt/homebrew/bin/claude"), Path("/usr/local/bin/claude"),
                  home / ".npm-global" / "bin" / "claude"):
        if place.is_file() and os.access(str(place), os.X_OK):
            return str(place)
    return None


INSTALL_CLAUDE = "curl -fsSL https://claude.ai/install.sh | bash"


def mcp_command(root: Path, workspace: str) -> List[str]:
    """The command that serves the proof tools and the gate for one workspace."""
    tool = TOOL_ROOT / "bin" / "rocq-pacta"
    command = [str(tool) if tool.is_file() else "rocq-pacta", "mcp", "--workspace", workspace, "-C", str(root)]
    switch = deps.current_switch()
    if switch:
        command = ["opam", "exec", "--switch=" + switch, "--"] + command
    return command


def _rules_text(policy: Policy) -> str:
    direct = list(policy.agent_paths)
    lines = []
    if direct:
        lines.append("- Changes to these files go straight into the project when you submit, as long as "
                     "every proof still checks and nothing a signed theorem rests on changes: "
                     + ", ".join("`%s`" % g for g in direct) + ".")
    else:
        lines.append("- No file goes straight in: everything you submit becomes a proposal that a person "
                     "approves or rejects.")
    if policy.spec_modules:
        lines.append("- These modules are the specification. Do not change them; a change to them always "
                     "waits for a person: " + ", ".join("`%s`" % m for m in policy.spec_modules) + ".")
    lines.append("- `%s` and `_CoqProject` are the person's. Do not change them." % POLICY_FILE)
    lines.append("- Never add `Axiom`, `Admitted`, `admit` or `Parameter` to finish a proof: the final check "
                 "rejects them, and so will the reviewer.")
    return "\n".join(lines)


def claude_md(project_name: str, policy: Policy) -> str:
    return """# Proving in {name}

This folder is a workspace: a private copy of the Rocq project **{name}**.
Your changes reach the project only when you submit them through the gate,
with the `trust_submit` tool. Edit the `.v` files here directly.

## Rules of this project

{rules}

## Tools (MCP server `{server}`)

- `rocq_check`: compile the workspace; returns the first error, file and line.
- `rocq_open`: open a proof (at its start, or after a given line) and see the goals.
- `rocq_step`: run a tactic on a proof state; you get a new state, the old one stays, so you can try several ideas from the same point.
- `rocq_goals`: show the goals of a state.
- `rocq_query`: `Search`, `Check`, `Print`, `About`, `Locate`, `Compute`.
- `trust_status`: what the gate would do with your changes now.
- `trust_submit`: send your changes through the gate, with a message for the reviewer.

## How to work

1. Find what to prove (`Admitted` proofs, or what you were asked for).
2. Explore with `rocq_open` and `rocq_step`; look things up with `rocq_query`.
3. Write the proof that works into the file, then run `rocq_check`.
4. When everything checks, call `trust_status`, then `trust_submit` with a short message saying what you proved and how.
""".format(name=project_name, rules=_rules_text(policy), server=SERVER)


def write_claude_files(root: Path, policy: Policy, ws_path: Path, workspace: str,
                       agents: List[dict], extra_servers: Optional[Dict[str, dict]] = None) -> List[str]:
    """Write what Claude Code reads when it starts in the workspace. Returns
    the paths written, relative to the workspace."""
    command = mcp_command(root, workspace)
    servers = {SERVER: {"command": command[0], "args": command[1:]}}
    servers.update(extra_servers or {})
    written = []

    def put(rel: str, text: str) -> None:
        path = ws_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        written.append(rel)

    put(".mcp.json", json.dumps({"mcpServers": servers}, indent=2) + "\n")
    put("CLAUDE.md", claude_md(root.name, policy))
    # The rocq-pacta tools approved for this folder only, so that the agent
    # does not stop to ask before each proof step. Editing files still asks.
    settings = {"enableAllProjectMcpServers": True,
                "permissions": {"allow": ["mcp__" + name for name in servers]}}
    put(".claude/settings.json", json.dumps(settings, indent=2) + "\n")
    folder = ws_path / ".claude" / "agents"
    if folder.is_dir():
        for old in folder.glob("*.md"):
            if old.read_text(encoding="utf-8", errors="replace").startswith("---\n# rocq-pacta"):
                old.unlink()
    for agent in agents:
        put(".claude/agents/%s.md" % agent["id"], subagent_md(agent))
    return written


def launch(ws_path: Path, claude: str, prompt: Optional[str] = None) -> dict:
    """Open a terminal in the workspace running Claude Code. Returns whether
    it opened, and the command, for a person to run when it cannot."""
    line = "cd %s && %s" % (shlex.quote(str(ws_path)), shlex.quote(claude))
    if prompt:
        line += " " + shlex.quote(prompt)
    if sys.platform == "darwin" and shutil.which("osascript"):
        script = ('tell application "Terminal"\n  activate\n  do script "%s"\nend tell'
                  % line.replace("\\", "\\\\").replace('"', '\\"'))
        try:
            done = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=20)
            if done.returncode == 0:
                return {"launched": True, "command": line}
            return {"launched": False, "command": line, "why": (done.stderr or "").strip()[-300:]}
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {"launched": False, "command": line, "why": str(exc)}
    return {"launched": False, "command": line, "why": "opening a terminal is done only on macOS"}


# ------------------------------------------------------ the person's agents

# Every block a person can put into an agent. `text` is what the agent is
# told; {x} is filled from the block's settings.
BLOCKS = {
    # what to work on
    "target_admitted": {"group": "target", "title": "Every Admitted proof",
                        "text": "Work on every proof in the workspace that ends in `Admitted` or is unfinished."},
    "target_file": {"group": "target", "title": "Admitted proofs in one file", "param": "file",
                    "text": "Work on the proofs that end in `Admitted` in `{file}`.",
                    "unset": "Work on the proofs that end in `Admitted` in the file you are pointed at."},
    "target_lemma": {"group": "target", "title": "One lemma", "param": "lemma",
                     "text": "Work on the proof of `{lemma}` only.",
                     "unset": "Work on the proof of the lemma you are asked about, and only that one."},
    "target_broken": {"group": "target", "title": "Proofs that no longer check",
                      "text": "Run `rocq_check`; work on the proofs that fail, one at a time, until it passes."},
    # how
    "step_auto": {"group": "step", "title": "Try automation first",
                  "text": "Try `easy`, `lia`, `auto`, `eauto` and `intuition` with `rocq_step` first; they often close a goal at once."},
    "step_hammer": {"group": "step", "title": "Try hammer", "needs": "coqhammer",
                    "text": "Try `From Hammer Require Import Hammer.` and `sauto` / `hammer` with `rocq_step`; "
                            "keep the found proof, not the call, when `hammer` prints a reconstruction."},
    "step_search": {"group": "step", "title": "Look for lemmas",
                    "text": "Use `rocq_query` with `Search` on the goal's shape to find lemmas that already say it."},
    "step_write": {"group": "step", "title": "Write the proof step by step",
                   "text": "Open the proof with `rocq_open` and build it with `rocq_step`, looking at the goals after each step."},
    "step_check": {"group": "step", "title": "Check the file",
                   "text": "Write the proof into the file and run `rocq_check`; fix what it reports."},
    "step_retry": {"group": "step", "title": "Retry another way", "param": "times",
                   "text": "If a proof does not go through, try a different approach, up to {times} times, before moving on."},
    "step_submit": {"group": "step", "title": "Submit through the gate",
                    "text": "When everything checks, call `trust_status`, then `trust_submit` with a message saying "
                            "what you proved and how."},
    "step_report": {"group": "step", "title": "Report what is left",
                    "text": "At the end, list what you could not prove and why, in a few lines."},
    # rules
    "rule_spec": {"group": "rule", "title": "Never touch the spec",
                  "text": "Do not change the spec modules, trust.json or _CoqProject."},
    "rule_axiom": {"group": "rule", "title": "No axioms, no Admitted",
                   "text": "Never use `Axiom`, `Parameter`, `admit` or `Admitted` to finish a proof."},
    "rule_short": {"group": "rule", "title": "Prefer short proofs",
                   "text": "Prefer the shortest proof that checks; remove steps that do nothing."},
    "rule_names": {"group": "rule", "title": "Keep names and statements",
                   "text": "Do not rename lemmas or change any statement; only the proofs."},
    "rule_comment": {"group": "rule", "title": "Explain each proof",
                     "text": "Put a one-line comment above each proof you write, saying its idea."},
}

TEMPLATES = [
    {"id": "fill-admitted", "name": "Fill Admitted proofs", "template": True,
     "description": "Proves every Admitted lemma it can, then submits.",
     "blocks": [{"kind": "target_admitted"}, {"kind": "step_auto"}, {"kind": "step_search"},
                {"kind": "step_write"}, {"kind": "step_check"}, {"kind": "step_retry", "times": 3},
                {"kind": "step_submit"}, {"kind": "step_report"},
                {"kind": "rule_spec"}, {"kind": "rule_axiom"}, {"kind": "rule_names"}]},
    {"id": "repair-broken", "name": "Repair broken proofs", "template": True,
     "description": "Makes the workspace compile again after the definitions changed.",
     "blocks": [{"kind": "target_broken"}, {"kind": "step_write"}, {"kind": "step_check"},
                {"kind": "step_retry", "times": 3}, {"kind": "step_submit"}, {"kind": "step_report"},
                {"kind": "rule_spec"}, {"kind": "rule_axiom"}, {"kind": "rule_names"}]},
    {"id": "shorten", "name": "Shorten proofs", "template": True,
     "description": "Makes long proofs shorter without changing what they prove.",
     "blocks": [{"kind": "target_file", "file": ""}, {"kind": "step_auto"}, {"kind": "step_check"},
                {"kind": "step_submit"}, {"kind": "rule_short"}, {"kind": "rule_names"},
                {"kind": "rule_spec"}, {"kind": "rule_axiom"}]},
]


def _clean(agent: dict) -> dict:
    """An agent as the page sent it, checked: known blocks, sane settings."""
    name = str(agent.get("name") or "").strip()[:80]
    if not name:
        raise ValueError("give the agent a name")
    ident = str(agent.get("id") or "").strip() or re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    ident = ident[:48] or "agent"
    if not _ID.match(ident):
        raise ValueError("an agent's id uses lower-case letters, digits and '-': %r" % ident)
    blocks = []
    for b in agent.get("blocks") or []:
        kind = b.get("kind") if isinstance(b, dict) else None
        if kind not in BLOCKS:
            raise ValueError("unknown block %r" % kind)
        spec = BLOCKS[kind]
        out = {"kind": kind}
        if spec.get("param") == "times":
            try:
                out["times"] = max(1, min(20, int(b.get("times") or 3)))
            except (TypeError, ValueError):
                out["times"] = 3
        elif spec.get("param"):
            out[spec["param"]] = str(b.get(spec["param"]) or "").strip()[:300]
        blocks.append(out)
    if not any(BLOCKS[b["kind"]]["group"] == "target" for b in blocks):
        raise ValueError("an agent needs something to work on: add a block from 'What to work on'")
    return {"id": ident, "name": name, "description": str(agent.get("description") or "").strip()[:300],
            "blocks": blocks}


def instructions(agent: dict) -> str:
    """What the agent is told, from its blocks."""
    def said(b: dict) -> str:
        spec = BLOCKS[b["kind"]]
        param = spec.get("param")
        if param in ("file", "lemma") and not b.get(param):
            return spec["unset"]
        return spec["text"].format(**b)
    target = [said(b) for b in agent["blocks"] if BLOCKS[b["kind"]]["group"] == "target"]
    steps = [said(b) for b in agent["blocks"] if BLOCKS[b["kind"]]["group"] == "step"]
    rules = [said(b) for b in agent["blocks"] if BLOCKS[b["kind"]]["group"] == "rule"]
    out = ["You are %s, a Rocq proof agent working in a rocq-pacta workspace (see CLAUDE.md)." % agent["name"],
           "", "## What to work on", ""] + ["- " + t for t in target]
    if steps:
        out += ["", "## How", ""] + ["%d. %s" % (i + 1, s) for i, s in enumerate(steps)]
    if rules:
        out += ["", "## Rules", ""] + ["- " + r for r in rules]
    return "\n".join(out) + "\n"


def subagent_md(agent: dict) -> str:
    """A Claude Code subagent file. The comment line marks it as written by
    rocq-pacta, so that it is replaced, and nothing else is."""
    description = agent.get("description") or agent["name"]
    return ("---\n# rocq-pacta: written from the agent '%s'; edit it on the Agents page\n"
            "name: %s\ndescription: %s\n---\n\n%s") % (
        agent["name"], agent["id"], json.dumps(description), instructions(agent))


def first_request(agent: dict) -> str:
    return "Use the %s subagent to do its job in this workspace." % agent["id"]


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def load(root: Path) -> List[dict]:
    """The person's agents, then the ready-made ones not yet copied."""
    folder = Path(root) / AGENTS_DIR
    mine = []
    if folder.is_dir():
        for path in sorted(folder.glob("*.json")):
            try:
                mine.append(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
    taken = {a.get("id") for a in mine}
    return mine + [dict(t) for t in TEMPLATES if t["id"] not in taken]


def save(root: Path, agent: dict) -> dict:
    clean = _clean(agent)
    clean["saved_at"] = _now()
    folder = Path(root) / AGENTS_DIR
    folder.mkdir(parents=True, exist_ok=True)
    (folder / (clean["id"] + ".json")).write_text(json.dumps(clean, indent=2) + "\n", encoding="utf-8")
    return clean


def delete(root: Path, ident: str) -> bool:
    if not _ID.match(ident or ""):
        return False
    path = Path(root) / AGENTS_DIR / (ident + ".json")
    if path.is_file():
        path.unlink()
        return True
    return False


def blocks_view() -> List[dict]:
    return [{"kind": kind, "group": spec["group"], "title": spec["title"], "text": spec["text"],
             "param": spec.get("param"), "needs": spec.get("needs")} for kind, spec in BLOCKS.items()]


__all__ = ["find_claude", "INSTALL_CLAUDE", "mcp_command", "write_claude_files", "launch", "BLOCKS",
           "TEMPLATES", "load", "save", "delete", "instructions", "subagent_md", "first_request", "blocks_view"]


# ------------------------------------------------- more proof tools for agents
#
# Open-source Rocq tools an agent can be given beside rocq-pacta's own. Facts
# here were taken from each project's own pages on 2026-11-22. Three install
# with one click, after the page has shown exactly what will run: two into a
# private Python environment of their own (nothing is installed into the
# system's Python), one through the guarded opam install that adds packages
# to the switch and changes none. The rest change the switch in ways a person
# should decide on (a pin, replacing coq-lsp, build hooks), or are installed
# from inside Claude Code; for those the page gives the commands and says why.
# Only rocq-pacta's own tools are in the Activity log and can submit: another
# server works in the workspace, and nothing it does reaches the project
# except through trust_submit.

CATALOG = [
    {"id": "rocq-live", "name": "rocq-live", "by": "kylezh", "url": "https://github.com/kylezh/rocq-live",
     "license": "MIT", "kind": "python", "python": (3, 9), "pip": "rocq-live==0.4.1",
     "run": ["rocq-live", "mcp"], "needs_bin": ["coqtop", "rocq"],
     "what": "Live proof sessions: go to a line, run and try tactics, step back, see the goals. 14 tools; no coq-lsp needed.",
     "rocq": "Rocq 9.x (tested by its author on 9.0 and 9.3)",
     "note": "Keeps its sessions under /tmp and a usage log under ~/.cache/rocq-live."},
    {"id": "rocq-mcp", "name": "rocq-mcp", "by": "LLM4Rocq", "url": "https://github.com/LLM4Rocq/rocq-mcp",
     "license": "Apache-2.0", "kind": "python", "python": (3, 11),
     "pip": "git+https://github.com/LLM4Rocq/rocq-mcp", "run": ["rocq-mcp"], "needs_bin": ["pet"],
     "needs_opam": ["coq-lsp"],
     "what": "Compile, verify, query, and step through proofs with several tactics at once. 13 tools.",
     "rocq": "Rocq 9.1 with coq-lsp 0.2.5+9.1; coq-lsp has no 9.2 release yet",
     "note": "Without pet (from the opam package coq-lsp) only its compile and verify tools work."},
    {"id": "coqhammer", "name": "CoqHammer tactics", "by": "Łukasz Czajka", "url": "https://github.com/lukaszcz/coqhammer",
     "license": "LGPL-2.1", "kind": "opam", "opam": ["coq-hammer-tactics"],
     "what": "sauto and its relatives: strong automation the \"Try hammer\" block uses. Not an MCP server: the agent calls them as tactics.",
     "rocq": "Rocq 9.1 and 9.2",
     "note": "The hammer tactic itself also needs an external prover (Vampire, CVC4, E or Z3); sauto does not."},
    {"id": "rocq-mcp-evolve", "name": "rocq-mcp-evolve", "by": "LLM4Rocq", "url": "https://github.com/LLM4Rocq/rocq-mcp-evolve",
     "license": "Apache-2.0", "kind": "manual", "run": ["rocq-mcp-evolve"],
     "commands": ["opam pin add rocq-mcp-evolve https://github.com/LLM4Rocq/rocq-mcp-evolve.git"],
     "what": "A live proof session with rollback, try and auto-close, written in OCaml on Rocq itself. Its authors report it ahead of rocq-mcp on miniF2F.",
     "rocq": "Rocq 9.1 and 9.2",
     "why": "It is installed with opam pin, which adds a package from git to the switch; it does not build on OCaml 5.0 to 5.2."},
    {"id": "rocq-solid-mcp", "name": "RocqSolid", "by": "bn-peters", "url": "https://github.com/bn-peters/rocq-solid-mcp",
     "license": "MIT", "kind": "manual", "run": ["rocq-solid-mcp"],
     "commands": ["opam repo add rocq-solid https://github.com/bn-peters/rocq-solid-mcp-opam.git",
                  "opam install rocq-solid-mcp-lsp", "uv tool install --python 3.12 rocq-solid-mcp"],
     "what": "Two tools: check a file, and run tactics at a position. Small on purpose.",
     "rocq": "Rocq 9.0, 9.1 and 9.2",
     "why": "It needs its own patched coq-lsp, which replaces coq-lsp in the switch, and Python 3.11 or newer."},
    {"id": "tactician", "name": "Tactician", "by": "coq-tactician", "url": "https://github.com/coq-tactician/coq-tactician",
     "license": "MIT", "kind": "manual", "opam_check": "coq-tactician",
     "commands": ["opam pin add coq-tactician git+https://github.com/coq-tactician/coq-tactician.git#coq9.1",
                  "tactician inject"],
     "what": "Learns tactics from the proofs it sees and suggests or synthesises new ones (Suggest, synth).",
     "rocq": "Rocq 9.1 only (a branch, no release); no 9.2",
     "why": "tactician inject changes how the switch builds every Rocq package and offers to rebuild them; tactician enable edits your coqrc."},
    {"id": "rocq-skills", "name": "rocq-skills", "by": "LLM4Rocq", "url": "https://github.com/LLM4Rocq/rocq-skills",
     "license": "Apache-2.0 (its README says MIT)", "kind": "claude",
     "commands": ["/plugin marketplace add LLM4Rocq/rocq-skills", "/plugin install rocq@rocq-skills"],
     "what": "A Claude Code plugin: commands such as /rocq:prove, /rocq:golf and /rocq:review, and four subagents (fill Admitted, remove axioms, golf, repair).",
     "rocq": "Works with plain rocq c; it suggests rocq-mcp, but its own install line for it does not work (rocq-mcp is not on PyPI)",
     "why": "It is installed from inside Claude Code: type these two lines there."},
]

NOT_HERE = [
    {"name": "AutoRocq", "url": "https://github.com/NUS-Program-Verification/AutoRocq",
     "why": "A command-line agent for Rocq 9.0 (its coq-lsp is pinned to 9.0) that needs an OpenAI-style API key; no MCP."},
    {"name": "CoqPilot", "url": "https://github.com/JetBrains-Research/coqpilot",
     "why": "A VS Code extension; it requires coq-lsp for Coq 8.19, so it does not run on Rocq 9.1."},
    {"name": "Rango", "url": "https://github.com/rkthomps/coq-modeling",
     "why": "A research artifact: evaluation scripts over a prepared dataset, with its trained model on GPUs; no way to point it at a project."},
    {"name": "Cobblestone", "url": "https://doi.org/10.5281/zenodo.17603489",
     "why": "Only a replication package; no tool to run, no MCP."},
]


def tools_home() -> Path:
    from .places import cache_dir
    return cache_dir() / "agent-tools"


def _venv(tool: dict) -> Path:
    return tools_home() / "venvs" / tool["id"]


def find_python(at_least) -> Optional[str]:
    """A Python of at least this version on this machine, for a private environment."""
    names = ["python3"] + ["python3.%d" % m for m in range(at_least[1], 15)]
    home = Path.home()
    places = []
    for n in names:
        hit = shutil.which(n)
        if hit:
            places.append(hit)
        for d in (home / ".local" / "bin", Path("/opt/homebrew/bin"), Path("/usr/local/bin")):
            if (d / n).is_file():
                places.append(str(d / n))
    for exe in places:
        try:
            out = subprocess.run([exe, "-c", "import sys; print('%d %d' % sys.version_info[:2])"],
                                 capture_output=True, text=True, timeout=10).stdout.split()
            if len(out) == 2 and (int(out[0]), int(out[1])) >= tuple(at_least):
                return exe
        except (OSError, ValueError, subprocess.TimeoutExpired):
            continue
    return None


def _switch_prefix() -> Optional[Path]:
    switch = deps.current_switch()
    if not switch:
        return None
    path = Path(switch) if "/" in switch else deps.opam_root() / switch
    return path if path.is_dir() else None


def _switch_has(names: List[str]) -> bool:
    prefix = _switch_prefix()
    return any((prefix / "bin" / n).is_file() for n in names) if prefix else any(shutil.which(n) for n in names)


def _switch_packages() -> Dict[str, str]:
    from .remedy import _installed
    prefix = _switch_prefix()
    return _installed(prefix) if prefix else {}


def tool_status(tool: dict, packages: Optional[Dict[str, str]] = None) -> dict:
    """Whether a tool is there, and what it lacks to work."""
    packages = _switch_packages() if packages is None else packages
    kind = tool["kind"]
    out = {"installed": False, "lacks": []}
    if kind == "python":
        out["installed"] = (_venv(tool) / "bin" / tool["run"][0]).is_file()
        if not out["installed"] and not find_python(tool["python"]):
            out["lacks"].append("Python %d.%d or newer" % tool["python"])
        if tool.get("needs_bin") and not _switch_has(tool["needs_bin"]):
            out["lacks"].append(" or ".join(tool["needs_bin"]) + " in this switch"
                                + (" (opam package %s)" % ", ".join(tool["needs_opam"]) if tool.get("needs_opam") else ""))
    elif kind == "opam":
        out["installed"] = all(p in packages for p in tool["opam"])
    elif kind == "manual":
        if tool.get("opam_check"):
            out["installed"] = tool["opam_check"] in packages
        elif tool.get("run"):
            out["installed"] = _switch_has([tool["run"][0]]) or bool(shutil.which(tool["run"][0]))
    else:
        out["installed"] = None             # installed inside Claude Code: not visible from here
    return out


def install_plan(tool: dict) -> dict:
    """What installing a tool will run, shown before it runs."""
    if tool["kind"] != "python":
        raise ValueError("%s is not installed from here" % tool["name"])
    python = find_python(tool["python"])
    if not python:
        raise ValueError("%s needs Python %d.%d or newer, and none was found on this machine"
                         % ((tool["name"],) + tuple(tool["python"])))
    venv = _venv(tool)
    return {"python": python, "venv": str(venv),
            "commands": [[python, "-m", "venv", str(venv)],
                         [str(venv / "bin" / "python"), "-m", "pip", "install", "--upgrade", "pip"],
                         [str(venv / "bin" / "python"), "-m", "pip", "install", tool["pip"]]]}


def install_python(tool: dict, line) -> int:
    """Install a tool into its own environment, line by line to `line`."""
    plan = install_plan(tool)
    shutil.rmtree(plan["venv"], ignore_errors=True)
    for argv in plan["commands"]:
        line("$ " + " ".join(shlex.quote(a) for a in argv))
        with subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as proc:
            for text in proc.stdout:
                line(text.rstrip("\n"))
            code = proc.wait()
        if code != 0:
            return code
    return 0


def uninstall(tool: dict) -> None:
    if tool["kind"] == "python":
        shutil.rmtree(str(_venv(tool)), ignore_errors=True)


def server_entry(tool: dict) -> Optional[dict]:
    """How Claude Code starts a tool as an MCP server: inside the project's
    switch, so that it finds the same Rocq."""
    if not tool.get("run"):
        return None
    if tool["kind"] == "python":
        argv = [str(_venv(tool) / "bin" / tool["run"][0])] + tool["run"][1:]
    else:
        argv = list(tool["run"])
    switch = deps.current_switch()
    if switch:
        argv = ["opam", "exec", "--switch=" + switch, "--"] + argv
    return {"command": argv[0], "args": argv[1:]}


def enabled_tools(root: Path) -> List[str]:
    try:
        return list(json.loads((Path(root) / AGENTS_DIR / "tools.json").read_text(encoding="utf-8")).get("enabled") or [])
    except (OSError, ValueError):
        return []


def set_enabled(root: Path, ident: str, on: bool) -> List[str]:
    tool = next((t for t in CATALOG if t["id"] == ident), None)
    if tool is None or not tool.get("run"):
        raise ValueError("%s is not a server an agent can be given" % ident)
    if on and not tool_status(tool)["installed"]:
        raise ValueError("install %s first" % tool["name"])
    now = [t for t in enabled_tools(root) if t != ident] + ([ident] if on else [])
    folder = Path(root) / AGENTS_DIR
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "tools.json").write_text(json.dumps({"enabled": now}, indent=2) + "\n", encoding="utf-8")
    return now


def extra_servers(root: Path) -> Dict[str, dict]:
    """The servers a person has given their agents, as they are installed now."""
    out = {}
    for ident in enabled_tools(root):
        tool = next((t for t in CATALOG if t["id"] == ident), None)
        if tool and tool_status(tool)["installed"]:
            entry = server_entry(tool)
            if entry:
                out[ident] = entry
    return out


def catalog_view(root: Path) -> dict:
    packages = _switch_packages()
    on = set(enabled_tools(root))
    tools = []
    for t in CATALOG:
        view = {k: v for k, v in t.items() if k not in ("python",)}
        if t.get("python"):
            view["python"] = "%d.%d" % tuple(t["python"])
        view.update(tool_status(t, packages))
        view["enabled"] = t["id"] in on
        view["server"] = bool(t.get("run"))
        tools.append(view)
    return {"tools": tools, "not_here": NOT_HERE, "switch": deps.current_switch()}
