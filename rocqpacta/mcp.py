"""MCP server (stdio): proof and trust tools for an agent.

One JSON-RPC message per line on stdin and stdout, as the Model Context
Protocol's stdio transport specifies; nothing else is ever written to stdout.
The server is bound to one workspace. Its tools read and build there; the only
tool that can change the project is `trust_submit`, which runs the write gate.
Every call is recorded in the project's event log.
"""

from __future__ import annotations

import json
import sys
import time
import uuid
from typing import Callable, Dict, List, Optional, Tuple

from . import __version__, store
from . import workspace as wsp
from .events import EventLog
from .lint import lint_sources
from .policy import Policy, PolicyError
from .render import render_impact, render_submit, sheet
from .repl import EngineError, ProofEngine
from .objects import Store
from .toolchain import CommandLog, ToolError, build_incremental, parse_coqproject

_PROTOCOLS = ["2025-06-18", "2025-03-26", "2024-11-05"]


def _schema(properties: dict, required: Optional[List[str]] = None) -> dict:
    return {"type": "object", "properties": properties, "required": required or [],
            "additionalProperties": False}


_STATE = {"type": "string", "description": "A state handle such as 's3', from rocq_open or rocq_step."}

TOOLS = [
    {
        "name": "rocq_check",
        "description": (
            "Compile the workspace (or one file and what it depends on) and report the first "
            "error with its file and line. Only files that changed are recompiled. Run this "
            "after editing."),
        "inputSchema": _schema({"file": {
            "type": "string", "description": "Project-relative .v file. Omit to check everything."}}),
    },
    {
        "name": "rocq_open",
        "description": (
            "Open a proof state in a file without editing it. Give `lemma` to stand at the "
            "start of that statement's proof (existing proof script is not run), or `line` to "
            "stand after the last sentence ending on or before that line. Returns a state "
            "handle and the goals."),
        "inputSchema": _schema({
            "file": {"type": "string", "description": "Project-relative .v file."},
            "lemma": {"type": "string", "description": "Name of a Lemma/Theorem/Definition in the file."},
            "line": {"type": "integer", "minimum": 0, "description": "1-based line number."},
        }, ["file"]),
    },
    {
        "name": "rocq_step",
        "description": (
            "Run one or more tactics (or Qed.) in a state. On success returns a NEW state "
            "handle and its goals; the old handle stays valid, so you can try alternatives "
            "from the same state. On failure nothing changes and the error is returned. "
            "Nothing is written to any file: copy the script that worked into the file "
            "yourself."),
        "inputSchema": _schema({
            "state": _STATE,
            "tactic": {"type": "string", "description": "Tactic sentences, e.g. 'intros n. induction n.'"},
            "timeout": {"type": "integer", "minimum": 1, "maximum": 600,
                        "description": "Seconds before the step is abandoned (default 30)."},
        }, ["state", "tactic"]),
    },
    {
        "name": "rocq_goals",
        "description": "Show the goals of a state.",
        "inputSchema": _schema({"state": _STATE}, ["state"]),
    },
    {
        "name": "rocq_query",
        "description": (
            "Run a read-only query in the context of a state: Search, SearchPattern, "
            "SearchRewrite, Check, Print, About, Locate, Compute, Eval or Show. Use it to "
            "find lemmas and inspect definitions."),
        "inputSchema": _schema({
            "state": _STATE,
            "command": {"type": "string", "description": "e.g. 'Search (_ + 0 = _).'"},
        }, ["state", "command"]),
    },
    {
        "name": "trust_status",
        "description": (
            "What the write gate would do with the workspace right now: which files changed, "
            "which of them need a person's approval, whether every audited theorem is proved, "
            "and whether any signed statement would change. Builds a clean copy when the "
            "sources changed, so it can take a while."),
        "inputSchema": _schema({}),
    },
    {
        "name": "trust_sheet",
        "description": (
            "The review sheet for an audited theorem as a human reviewer sees it: the "
            "statement, the definitions it rests on and the assumptions of the proof, as the "
            "kernel sees them in this workspace."),
        "inputSchema": _schema({"theorem": {
            "type": "string", "description": "Theorem name. Omit for all audited theorems."}}),
    },
    {
        "name": "trust_submit",
        "description": (
            "Hand the workspace's changes to the write gate. Changes to files you own that "
            "leave every signed statement and its assumptions intact are applied to the "
            "project immediately. Anything else (a spec file, the policy, the file list, a "
            "new axiom) is NOT applied: it becomes a proposal that a person must approve, so "
            "say clearly in `message` what you changed and why."),
        "inputSchema": _schema({"message": {
            "type": "string", "description": "What changed and why, for the human reviewer."}},
            ["message"]),
    },
]


class Server:
    def __init__(self, ws: wsp.Workspace):
        self.ws = ws
        self.session = uuid.uuid4().hex[:8]
        self.events = EventLog(ws.root)
        self.engine = ProofEngine(ws.path)
        self.client: Optional[str] = None
        self.handlers: Dict[str, Callable[[dict], str]] = {
            "rocq_check": self.rocq_check, "rocq_open": self.rocq_open,
            "rocq_step": self.rocq_step, "rocq_goals": self.rocq_goals,
            "rocq_query": self.rocq_query, "trust_status": self.trust_status,
            "trust_sheet": self.trust_sheet, "trust_submit": self.trust_submit,
        }

    # ----------------------------------------------------------------- tools

    def _project(self):
        policy = Policy.load(self.ws.path)
        project = parse_coqproject(self.ws.path, policy)
        texts = {f: (self.ws.path / f).read_text(encoding="utf-8", errors="replace")
                 for f in project.files}
        lint = lint_sources(texts, policy.allowed_plugins)
        if lint["errors"]:
            raise ToolError("not compiled; these commands are not allowed in sources:\n" + "\n".join(
                "  %s:%d: %s (%s)" % (e["file"], e["line"], e["what"], e["why"]) for e in lint["errors"]))
        return project, lint

    @staticmethod
    def _build_error(error: dict) -> str:
        where = "%s, line %s" % (error["file"], error["line"]) if error["file"] else "the build"
        return "Error in %s:\n%s" % (where, error["message"])

    def rocq_check(self, args: dict) -> str:
        project, lint = self._project()
        target = args.get("file")
        if target is not None and target not in project.modules:
            raise ToolError("%s is not a source file of this project (have: %s)"
                            % (target, ", ".join(project.files)))
        result = build_incremental(project, self.ws.path, CommandLog(),
                                   targets=[target] if target else None,
                                   store=Store.for_project(self.ws.root, writable=False))
        if not result.ok:
            raise ToolError(self._build_error(result.error))
        lines = ["OK. Compiled: %s." % (", ".join(result.compiled) or "nothing (all up to date)")]
        loose = [n for n in lint["notes"] if n["what"] in ("Admitted", "admit")
                 and (target is None or n["file"] == target)]
        if loose:
            lines.append("Still open: " + ", ".join("%s:%d (%s)" % (n["file"], n["line"], n["what"])
                                                    for n in loose))
        return "\n".join(lines)

    @staticmethod
    def _state_text(state, goals: Optional[str], messages: str = "") -> str:
        parts = ["state: %s" % state.id]
        if messages:
            parts.append(messages)
        parts.append(goals if goals is not None else "No proof is open in this state.")
        return "\n".join(parts)

    def rocq_open(self, args: dict) -> str:
        project, _ = self._project()
        file = args["file"]
        if file not in project.modules:
            raise ToolError("%s is not a source file of this project (have: %s)"
                            % (file, ", ".join(project.files)))
        # The file itself may be half-written; what it imports must compile.
        deps = build_incremental(project, self.ws.path, CommandLog(), targets=[file], skip={file},
                                 store=Store.for_project(self.ws.root, writable=False))
        if not deps.ok:
            raise ToolError("a file that %s depends on does not compile.\n%s"
                            % (file, self._build_error(deps.error)))
        state, goals = self.engine.open(project, file, lemma=args.get("lemma"), line=args.get("line"))
        return self._state_text(state, goals, "%s, after line %d" % (file, state.line))

    def rocq_step(self, args: dict) -> str:
        state, goals, messages = self.engine.step(args["state"], args["tactic"],
                                                  timeout=args.get("timeout", 30))
        return self._state_text(state, goals, messages)

    def rocq_goals(self, args: dict) -> str:
        goals = self.engine.goals(args["state"])
        return goals if goals is not None else "No proof is open in this state."

    def rocq_query(self, args: dict) -> str:
        return self.engine.query(args["state"], args["command"])

    def trust_status(self, args: dict) -> str:
        assessed = wsp.assess(self.ws, do_sync=False, fresh=False)
        lines: List[str] = []
        if assessed["changes"]:
            lines.append("Changed in the workspace:")
            for c in assessed["changes"]:
                lines.append("  %-8s %s  [%s]" % (
                    c["kind"], c["path"],
                    "yours" if c["owner"] == "agent" else "needs approval: " + c["why"]))
        else:
            lines.append("The workspace matches the project.")
        if assessed["error"]:
            lines.append(assessed["error"])
            return "\n".join(lines)
        lines.append("")
        lines.append("Audited theorems, as this workspace stands:")
        for name, tb in assessed["after"].items():
            state = "proved" if tb.proved and not tb.errors else "NOT clean"
            lines.append("  %s: %s" % (name, state))
            lines.extend("    error: " + e for e in tb.errors)
            lines.extend("    warning: " + w for w in tb.warnings)
        lines.append("")
        if not assessed["changes"]:
            pass
        elif assessed["reasons"]:
            lines.append("trust_submit would create a proposal for a person to approve, because:")
            lines.extend("  - " + r for r in assessed["reasons"])
            lines.append(render_impact(assessed["impact"]))
        else:
            lines.append("trust_submit would apply these changes to the project directly.")
        return "\n".join(lines)

    def trust_sheet(self, args: dict) -> str:
        _, bases = wsp.evaluate(self.ws.path, Policy.load(self.ws.path), fresh=False,
                                store=Store.for_project(self.ws.root, writable=False))
        wanted = args.get("theorem")
        names = [n for n in bases if wanted is None or n == wanted or n.endswith("." + wanted)]
        if not names:
            raise ToolError("no audited theorem named %s (have: %s)" % (wanted, ", ".join(bases)))
        signoffs = store.load(self.ws.root)["signoffs"]
        return ("\n\n" + "=" * 72 + "\n\n").join(
            sheet(bases[n], signoffs.get(n), False, False) for n in names)

    def trust_submit(self, args: dict) -> str:
        result = wsp.submit(self.ws, args["message"], session=self.session, author=self.client)
        text = render_submit(result)
        if result["outcome"] == "rejected":
            raise ToolError(text)
        return text

    # -------------------------------------------------------------- protocol

    def call(self, name: str, arguments: dict) -> Tuple[str, bool]:
        handler = self.handlers[name]
        started = time.time()
        try:
            text, is_error = handler(arguments), False
        except (EngineError, ToolError, PolicyError) as exc:
            text, is_error = str(exc).strip(), True
        except KeyError as exc:
            text, is_error = "missing argument: %s" % exc, True
        except Exception as exc:  # the server must outlive a bug in one tool
            text, is_error = "internal error: %s: %s" % (type(exc).__name__, exc), True
        self.events.append("agent", "tool_call", {
            "tool": name, "arguments": arguments, "is_error": is_error,
            "seconds": round(time.time() - started, 2), "result": text}, session=self.session)
        return text, is_error

    def handle(self, message: dict) -> Optional[dict]:
        method = message.get("method")
        msg_id = message.get("id")
        params = message.get("params") or {}

        def reply(result: dict) -> dict:
            return {"jsonrpc": "2.0", "id": msg_id, "result": result}

        def fail(code: int, text: str) -> dict:
            return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": text}}

        if method is None or msg_id is None:
            return None  # a response or a notification: nothing to answer
        if method == "initialize":
            info = params.get("clientInfo") or {}
            self.client = " ".join(str(info[k]) for k in ("name", "version") if info.get(k)) or None
            asked = params.get("protocolVersion")
            self.events.append("system", "session_start", {
                "workspace": self.ws.name, "client": self.client}, session=self.session)
            return reply({
                "protocolVersion": asked if asked in _PROTOCOLS else _PROTOCOLS[0],
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "rocq-pacta", "version": __version__},
                "instructions": self.instructions(),
            })
        if method == "ping":
            return reply({})
        if method == "tools/list":
            return reply({"tools": TOOLS})
        if method == "tools/call":
            name = params.get("name")
            if name not in self.handlers:
                return fail(-32602, "unknown tool: %s" % name)
            arguments = params.get("arguments") or {}
            if not isinstance(arguments, dict):
                return fail(-32602, "arguments must be an object")
            text, is_error = self.call(name, arguments)
            return reply({"content": [{"type": "text", "text": text}], "isError": is_error})
        return fail(-32601, "method not found: %s" % method)

    def instructions(self) -> str:
        policy = Policy.load(self.ws.root)
        return (
            "You are working on a Rocq project through a write gate.\n"
            "Edit files only inside your workspace: %s\n"
            "Files you own: %s. Everything else (spec modules %s, trust.json, %s) belongs to "
            "a human reviewer: you may edit your copy to explore, but such changes are never "
            "applied without approval.\n"
            "Loop: edit, rocq_check, and for hard goals rocq_open / rocq_step / rocq_query to "
            "explore without editing. When the workspace builds, trust_status tells you what "
            "trust_submit will do. Do not weaken a statement, add an axiom or use Admitted to "
            "get a proof through: if the statement really is wrong, say so in the trust_submit "
            "message and let the reviewer decide."
            % (self.ws.path, ", ".join(policy.agent_paths) or "(none)",
               ", ".join(policy.spec_modules) or "(none)", policy.coqproject))


def serve(ws: wsp.Workspace) -> int:
    server = Server(ws)
    stdin, stdout = sys.stdin.buffer, sys.stdout.buffer
    try:
        for raw in stdin:
            line = raw.decode("utf-8", errors="replace").strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except ValueError:
                response: Optional[dict] = {"jsonrpc": "2.0", "id": None,
                                            "error": {"code": -32700, "message": "parse error"}}
            else:
                if isinstance(message, list):
                    answers = [a for a in (server.handle(m) for m in message) if a is not None]
                    response = answers or None
                elif isinstance(message, dict):
                    response = server.handle(message)
                else:
                    response = {"jsonrpc": "2.0", "id": None,
                                "error": {"code": -32600, "message": "invalid request"}}
            if response is not None:
                stdout.write(json.dumps(response, ensure_ascii=False).encode("utf-8") + b"\n")
                stdout.flush()
    finally:
        server.engine.close()
        server.events.append("system", "session_end", {"workspace": ws.name}, session=server.session)
    return 0
