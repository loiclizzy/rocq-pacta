"""Local web UI: the review desk and the ledger.

A small HTTP server bound to 127.0.0.1 that shows what the command line
shows, from the same code. It can also do the two things only a person may
do, sign a statement and decide a proposal, so it is locked down:

  * every API call needs the token printed when the server starts. The token
    travels in the URL fragment, which browsers never send to servers or
    write to logs, and then in a request header;
  * the Host header must name this server (no DNS rebinding), and writes must
    be JSON posted from this origin (no cross-site requests);
  * nothing from the project is ever interpreted as markup: the page builds
    its DOM from text, and a Content-Security-Policy forbids inline script.
    A proposal's message is written by an agent; it must not be able to act
    in the reviewer's browser.

A signature covers what the reviewer saw: the page sends the trust hash it
displayed, the server rebuilds from the sources, and signs only if the two
agree.
"""

from __future__ import annotations

import datetime
import difflib
import hmac
import json
import os
import secrets
import shlex
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import parse_qs, quote, urlparse

import re

from . import __version__, agents, cases, deps, evidence, insight, locate, mutate, reading, remedy, start, store, verify, words
from . import workspace as wsp
from .closure import TrustBase, build_trust_base, diff_against
from .events import EventLog
from .objects import Store
from .policy import POLICY_FILE, Policy, PolicyError
from .prove import Prover
from .repl import EngineError
from .desk import Desk, choose_folder, tilde
from .toolchain import (TOOL_ROOT, CommandLog, ToolError, analyze, git_identity, git_state,
                        parse_coqproject, read_sources, rocq_info, scan_dependencies, sha256_json,
                        jobs as toolchain_jobs)

STATIC = Path(__file__).resolve().parent / "web"


def _assets() -> str:
    """A fingerprint of the page's own files, as this server will send them.
    The page compares it with the one it was loaded with: after the server
    is restarted with other code, a tab that was already open reloads itself
    instead of running the old script against the new server."""
    import hashlib
    h = hashlib.sha256()
    for name in sorted(p.name for p in STATIC.iterdir() if p.is_file()):
        h.update(name.encode())
        h.update((STATIC / name).read_bytes())
    return h.hexdigest()[:16]


ASSETS = _assets()
_FILES = {"/": ("index.html", "text/html; charset=utf-8"),
          "/app.js": ("app.js", "text/javascript; charset=utf-8"),
          "/app.css": ("app.css", "text/css; charset=utf-8"),
          "/i18n.js": ("i18n.js", "text/javascript; charset=utf-8"),
          "/lang-zh.js": ("lang-zh.js", "text/javascript; charset=utf-8"),
          "/lang-fr.js": ("lang-fr.js", "text/javascript; charset=utf-8")}
_CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
        "img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
_ROLE_ORDER = {"subject": 0, "spec": 1, "outside_spec": 2, "axiom": 3, "trusted": 4}

# The link the page makes to open a source position in an editor. {path} is
# the absolute path, {line} the line. It is a URL the reviewer's own machine
# handles, so only a plain scheme is accepted: the page must never be handed
# something a browser would run.
DEFAULT_EDITOR_URL = "vscode://file/{path}:{line}"
_EDITOR_URL = re.compile(r"^(?!javascript:|data:|vbscript:|file:)[a-z][a-z0-9+.-]*:(//)?[^\s<>\"']*$", re.I)


def editor_url(template: Optional[str]) -> str:
    """The template to use: the one given, else $ROCQ_PACTA_EDITOR_URL, else VS
    Code's. An empty string turns the links off."""
    if template is None:
        template = os.environ.get("ROCQ_PACTA_EDITOR_URL", DEFAULT_EDITOR_URL)
    template = template.strip()
    if template and ("{path}" not in template or not _EDITOR_URL.match(template)):
        raise PolicyError("the editor URL must look like scheme://...{path}...{line}: %s" % template)
    return template


class Refused(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _now() -> str:
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    return now.isoformat().replace("+00:00", "Z")


def _mtime(path: Path) -> int:
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return 0


class App:
    def __init__(self, root: Path, editor: Optional[str] = None, coqproject: Optional[str] = None):
        """`coqproject`: the project file to use while the project has no
        trust.json. Once it has one, that file says."""
        self.root = root
        self.coqproject = coqproject
        self.editor = editor_url(editor)
        self.events = EventLog(root)
        self._lock = threading.Lock()       # guards the fields below
        self._toolchain = threading.Lock()  # one build at a time
        self._snapshot: Optional[dict] = None
        self._building = False
        self._stage: Optional[dict] = None  # what the build is doing right now
        self._verify: dict = {"running": False, "report": None}
        # Installing one of the agents' extra tools: one at a time, as for libraries.
        self._tool_job: dict = {"status": "idle", "tool": None, "lines": [], "code": None, "error": None}
        self.prover = Prover(root, self.policy)
        self._unproved: Tuple[str, List[dict]] = ("", [])
        self._progress: Tuple[tuple, Dict[str, dict]] = ((), {})
        self._views: Dict[str, tuple] = {}  # name -> (what it was computed from, the view)
        self._cases: dict = {"key": None}   # the questions for people who do not read Rocq
        # Mutation testing started from the page: one run at a time.
        self._mutate: dict = {"status": "idle", "done": 0, "of": 0, "theorem": None,
                              "error": None, "summary": None, "last": None}
        self._mutate_stop: Optional[threading.Event] = None
        # Missing libraries: what was found, and an install started from the page.
        self._deps_gen = 0
        self._install: dict = {"status": "idle", "packages": [], "lines": [], "code": None, "error": None}
        self._plans: Dict[tuple, Tuple[float, dict]] = {}  # what opam said it would do, while still true
        self._planning = threading.Lock()   # one dry run at a time: a second asker waits for its answer
        # Analyse again even if no source changed, and why: "libraries"
        # (installed from the page) or "recheck" (asked for on the page).
        self._stale: Optional[str] = None
        # Why the build running now, or the last one, was started: "first",
        # "sources", "libraries" or "recheck". The page says it, so that a
        # person waiting knows what is being waited for.
        self._why: Optional[str] = None

    def policy(self) -> Policy:
        """The project's trust.json; before it has one, a working policy that
        audits nothing and lets the project be built and its proofs worked on."""
        return start.policy_for(self.root, self.coqproject)

    # ------------------------------------------------------------- analysis

    def _fingerprint(self) -> str:
        """Cheap to compute; changes whenever a declared source or the policy does."""
        try:
            policy = self.policy()
            project = parse_coqproject(self.root, policy)
            parts: list = [policy.digest]
            for rel in [policy.coqproject] + project.files:
                st = (self.root / rel).stat()
                parts.append([rel, st.st_mtime_ns, st.st_size])
            return sha256_json(parts)
        except (PolicyError, ToolError, OSError) as exc:
            return "invalid: %s" % exc

    def refresh(self) -> None:
        fingerprint = self._fingerprint()
        with self._lock:
            current = self._snapshot["fingerprint"] if self._snapshot else None
            if self._building or (current == fingerprint and not self._stale):
                return
            self._building = True
            self._why = self._stale or ("first" if self._snapshot is None else "sources")
            self._stale = None
        threading.Thread(target=self._build, args=(fingerprint,), daemon=True).start()

    def _build(self, fingerprint: str) -> None:
        snap: dict = {"fingerprint": fingerprint, "built_at": _now(), "error": None,
                      "policy": None, "analysis": None, "bases": {}, "evidence": None,
                      "evidence_error": None, "contents": {}, "project": None, "info": None}
        def stage(phase: str, done: int = 0, of: int = 0, file: Optional[str] = None,
                  running: Optional[List[str]] = None, eta: Optional[int] = None) -> None:
            with self._lock:
                self._stage = {"phase": phase, "done": done, "of": of, "file": file,
                               "running": running or ([file] if file else []), "eta": eta,
                               "jobs": toolchain_jobs()}

        try:
            policy = self.policy()
            snap["policy"] = policy
            if policy.draft:
                # Not set up: no theorem is audited, so there is nothing to
                # analyse. The project file is read all the same, so that the
                # project can be shown and its proofs opened.
                snap["project"] = parse_coqproject(self.root, policy)
                snap["info"] = rocq_info(CommandLog())
                with self._lock:
                    self._snapshot = snap
                    self._building = False
                    self._stage = None
                return
            with self._toolchain:
                analysis = analyze(self.root, policy, fresh=False, with_rocqchk=False,
                                   progress=stage)
            snap["analysis"] = analysis
            snap["project"] = analysis.project
            snap["info"] = analysis.info
            snap["bases"] = {r["request"]: build_trust_base(analysis.dump, r, policy)
                             for r in analysis.dump["roots"]}
            # What a reading mark is tied to, for every definition to read.
            snap["contents"] = reading.contents(analysis.dump["nodes"], snap["bases"])
            # Evidence is an aid: the page is served without it if it fails.
            stage("evidence")
            try:
                with self._toolchain:
                    snap["evidence"] = evidence.collect(self.root, policy)
            except ToolError as exc:
                snap["evidence_error"] = str(exc).strip().splitlines()[0]
        except (ToolError, PolicyError) as exc:
            snap["error"] = str(exc).strip()
        except Exception as exc:  # keep serving; show the failure
            snap["error"] = "internal error: %s: %s" % (type(exc).__name__, exc)
        if snap["error"]:
            snap["problem"] = self._problem(snap["error"])
        with self._lock:
            self._snapshot = snap
            self._building = False
            self._stage = None

    def _problem(self, error: str) -> dict:
        """What kind of failure this is, and what a person can do about it."""
        try:
            policy = self.policy()
            project = parse_coqproject(self.root, policy)
        except (ToolError, PolicyError, OSError):   # OSError: the project folder went away
            project = None
        try:
            lacking = deps.missing(self.root, project, CommandLog()) if project else []
            return remedy.build_problem(error, self.root, project, lacking)
        except Exception as exc:  # the steps are an aid: never lose the error over them
            return {"message": error, "kind": "other", "environments": [],
                    "steps": [{"do": "rebuild", "text": "Build again."}],
                    "note": "the steps could not be worked out: %s" % exc}

    def environments_view(self) -> dict:
        """The opam switches on this machine, and how well each fits the project."""
        try:
            project = parse_coqproject(self.root, self.policy())
        except (ToolError, PolicyError):
            project = None
        return {"environments": remedy.environments(self.root, project), "supported": remedy.SUPPORTED}

    def _snap(self) -> Tuple[Optional[dict], bool]:
        with self._lock:
            return self._snapshot, self._building

    def _ready(self) -> dict:
        snap, _ = self._snap()
        if snap is None:
            raise Refused(503, "the project is still being analysed")
        if snap["error"]:
            raise Refused(409, "the project does not build:\n%s" % snap["error"])
        return snap

    # ---------------------------------------------------------------- reads

    def state(self) -> dict:
        self.refresh()
        snap, building = self._snap()
        fingerprint = self._fingerprint()
        if snap is None:
            status = "building"
        elif building or snap["fingerprint"] != fingerprint:
            status = "building"
        else:
            status = "error" if snap["error"] else "ready"

        signoffs = self._signoffs()
        theorems = []
        bases: Dict[str, TrustBase] = snap["bases"] if snap else {}
        read = self._reading_progress(snap)
        for name, tb in bases.items():
            record = signoffs.get(name)
            theorems.append({
                "name": name, "proved": tb.proved, "reading": read.get(name),
                "state": store.state(record, tb),
                "errors": len(tb.errors), "warnings": len(tb.warnings),
                "review_lines": tb.review_lines,
                "axioms": sum(1 for a in tb.assumptions if a["kind"] == "axiom"),
                "trust_hash": tb.trust_hash,
                "reviewer": record.get("reviewer") if record else None,
                "signed_at": record.get("signed_at") if record else None,
            })
        proposals = [self._proposal_summary(p) for p in wsp.list_proposals(self.root)]
        open_proposals = [p for p in proposals if p["status"] == "open"]
        with self._lock:
            verification = dict(self._verify)
        # A final check speaks for the sources, trust.json and sign-offs it
        # was run on: once any of them changes, its result is history.
        done = verification["report"]
        verification["outdated"] = bool(done) and done.get("basis") != _basis(
            snap["analysis"].tree_hash if snap and snap["analysis"] else None,
            policy_digest(snap), _mtime(self.root / store.SIGNOFF_FILE))
        with self._lock:
            stage = dict(self._stage) if self._stage and status == "building" else None
            why = self._why if status == "building" else None
        info = snap["info"] if snap else None
        policy = snap["policy"] if snap else None
        result = {
            "version": __version__, "assets": ASSETS, "open": True,
            "project": {"name": self.root.name, "path": str(self.root), "show": tilde(self.root),
                        "rocq": info["rocq"] if info else None,
                        # False: the project has no trust.json yet.
                        "configured": not policy.draft if policy else (self.root / POLICY_FILE).is_file()},
            # `first`: nothing has been analysed yet, so there is nothing to show
            # but the wait; `progress` says how far that wait has got.
            "build": {"status": status, "error": snap["error"] if snap else None,
                      "problem": snap.get("problem") if snap else None,
                      "built_at": snap["built_at"] if snap else None,
                      "first": snap is None, "progress": stage, "reason": why},
            "theorems": theorems,
            "proposals": open_proposals,
            "counts": {
                "theorems": len(theorems),
                "signed": sum(1 for t in theorems if t["state"] == "signed"),
                "proved": sum(1 for t in theorems if t["proved"] and not t["errors"]),
                "axioms": len({a["name"] for tb in bases.values() for a in tb.assumptions}),
                "open_proposals": len(open_proposals),
            },
            "verify": verification,
            "mutate": self.mutate_status(),
            "install": self.install_status(),
            "tool_job": dict(self._tool_job, lines=self._tool_job["lines"][-60:]),
            "reviewer": git_identity(self.root) or "",
            "editor": self.editor,
            "unproved": self._unproved_proofs(fingerprint)[:50],
            "unproved_total": len(self._unproved_proofs(fingerprint)),
        }
        result["stamp"] = sha256_json([
            status, snap["fingerprint"] if snap else None, snap["built_at"] if snap else None,
            _mtime(self.root / store.SIGNOFF_FILE),
            [[p["id"], p["status"]] for p in proposals],
            verification["running"], (verification["report"] or {}).get("generated_at"),
            [result["mutate"][k] for k in ("status", "done", "of")],
            [result["install"]["status"], len(result["install"]["lines"]), self._deps_gen],
            [self._tool_job["status"], len(self._tool_job["lines"])],
            _mtime(self.root / mutate.RESULTS)])
        log = self.events.path
        result["log_stamp"] = "%d-%d" % (_mtime(log), log.stat().st_size if log.is_file() else 0)
        # Reading marks have a stamp of their own: a mark must not make every
        # open page fetch a whole review sheet again.
        result["read_stamp"] = reading.stamp(self.root)
        return result

    def _view(self, name: str, key, make):
        """A view derived from a snapshot, computed once for what it rests on."""
        hit = self._views.get(name)
        if hit is None or hit[0] != key:
            hit = self._views[name] = (key, make())
        return hit[1]

    def project_view(self) -> dict:
        """What the project is made of, for the project page."""
        snap = self._ready()
        key = (snap["built_at"], snap["fingerprint"], reading.stamp(self.root),
               _mtime(self.root / store.SIGNOFF_FILE))

        def make() -> dict:
            analysis = snap["analysis"]
            return insight.project_view(
                self.root, snap["policy"], snap["project"], snap["bases"],
                analysis.dump if analysis else None, snap["contents"],
                self.prover.outline()["files"], self._reading_progress(snap),
                self._imports(snap))
        return self._view("project", key, make)

    def _imports(self, snap: dict) -> Optional[Dict[str, List[str]]]:
        """{file: the project files it requires}, for the whole-project map.
        `rocq dep` reads the sources only; asked again when they change."""
        project = snap.get("project")
        if project is None:
            return None

        def make() -> Optional[Dict[str, List[str]]]:
            try:    # read-only: no need to wait for a build that may be running
                return scan_dependencies(project, self.root, CommandLog())
            except (ToolError, OSError):
                return None     # the picture is missing; nothing else is
        return self._view("imports", (snap["fingerprint"],), make)

    def _rows(self, snap: dict) -> Dict[str, int]:
        """{module: its row in the architecture, 0 at the top}."""
        def make() -> Dict[str, int]:
            return insight.structure(insight.spec_items(snap["bases"]),
                                     snap["analysis"].dump.get("nodes") or {})[0]
        return self._view("rows", (snap["built_at"], snap["fingerprint"]), make)

    def environment(self) -> dict:
        """What the project is being checked with."""
        snap = self._ready()
        return self._view("env", (snap["built_at"], snap["fingerprint"]), lambda: dict(
            insight.environment(self.root, snap["policy"], snap["project"], snap["info"],
                                snap["bases"]), editor=self.editor,
            builds=dict(Store.for_project(self.root).report(), jobs=toolchain_jobs())))

    # ------------------------------------------------------- cases to check

    def cases_view(self) -> dict:
        """The questions a person can answer without reading Rocq. Working
        them out asks the kernel a few hundred things, so it is done once per
        state of the sources, in the background, and the page is told how far
        it is."""
        snap = self._ready()
        if snap["policy"].draft or not snap["bases"]:
            return {"status": "none", "why": "Nothing is audited in this project yet, so there is nothing to ask about."}
        key = (snap["built_at"], snap["fingerprint"])
        with self._lock:
            job = self._cases
            if job["key"] != key:
                job = self._cases = {"key": key, "status": "working", "done": 0, "of": 0,
                                     "raw": None, "error": None}
                threading.Thread(target=self._collect_cases, args=(job, snap), daemon=True).start()
            status = job["status"]
        if status == "working":
            return {"status": "working", "done": job["done"], "of": job["of"]}
        if status == "error":
            return {"status": "error", "error": job["error"]}
        seen = cases.view(job["raw"], cases.load_answers(self.root), self._rows(snap))
        seen["status"] = "ready"
        return seen

    def _collect_cases(self, job: dict, snap: dict) -> None:
        def report(done: int, of: int) -> None:
            job["done"], job["of"] = done, of
        try:
            analysis = snap["analysis"]
            with self._toolchain:
                raw = cases.collect(self.root, snap["policy"], analysis.project, snap["bases"],
                                    analysis.dump, (snap["evidence"] or {}).get("examples"),
                                    report=report)
            job["raw"], job["status"] = raw, "ready"
        except (ToolError, PolicyError, OSError) as exc:
            job["error"], job["status"] = str(exc).strip(), "error"
        except Exception as exc:  # the page shows it rather than waiting for ever
            job["error"], job["status"] = "internal error: %s: %s" % (type(exc).__name__, exc), "error"

    def answer_case(self, body: dict) -> dict:
        """What a person says should come out in one case; with "choice"
        null, taking that back."""
        job = self._cases
        if job.get("status") != "ready":
            raise Refused(409, "the questions are still being worked out")
        case_id = self._text(body, "id", required=True, limit=64)
        choice = body.get("choice")
        if choice is None:
            cases.forget(self.root, case_id)
            self.events.append("human", "case_answer_withdrawn", {"case": case_id})
        else:
            if not isinstance(choice, str) or len(choice) > 20000:
                raise Refused(400, "choose one of the answers offered")
            who = self._text(body, "reviewer", limit=200) or git_identity(self.root) or ""
            entry = cases.answer(self.root, job["raw"], case_id, choice, who)
            self.events.append("human", "case_answered", {
                "case": case_id, "example": entry["example"], "verdict": entry["verdict"],
                "reviewer": who})
        return self.cases_view()

    def setup_view(self, find: str) -> dict:
        """What can be audited: the project's theorems as the sources state
        them, and for a set-up project the ones its trust.json audits now."""
        policy = self.policy()
        seen = self._view("survey", self._fingerprint(),
                          lambda: start.survey(self.root, policy.coqproject))
        found = seen["statements"]
        word = (find or "").strip().lower()
        if word:
            shown = [s for s in found if word in s["name"].lower()]
        else:
            # The final results: theorems that no other statement uses.
            shown = start.likely_results(seen)
        cap = 60
        others = [f for f in start.project_files(self.root) + start.nested_project_files(self.root)
                  if f != policy.coqproject]
        return {
            "coqproject": policy.coqproject, "other_project_files": others,
            "files": len(seen["project"].files), "total": len(found), "matching": len(shown),
            "find": find or "", "statements": shown[-cap:],
            "libraries": seen["libraries"], "args": policy.allowed_rocq_args,
            "refused_args": [a for a in seen["args"] if a in start.LOGIC_FLAGS],
            "plugins": seen["plugins"],
            "configured": not policy.draft,
            "current": [] if policy.draft else list(policy.theorems),
        }

    def setup_draft(self, body: dict) -> dict:
        """The trust.json that choosing these theorems would write. With
        "write": true it is written, and from then on it is the policy."""
        policy = self.policy()
        names = body.get("theorems")
        if not isinstance(names, list) or not names or not all(isinstance(n, str) for n in names):
            raise Refused(400, "choose at least one theorem")
        seen = start.survey(self.root, policy.coqproject)
        chosen, problems = start.resolve(names, seen["statements"], seen["project"])
        if problems:
            raise Refused(400, "\n".join(problems))
        if not policy.draft:
            return self._audit_change(chosen, seen, body)
        data = start.draft(policy.coqproject, chosen, seen)
        written = False
        if body.get("write") is True:
            # The proof desk's copy moves into the project with everything
            # else: no toplevel may be running inside it while it does.
            self.prover.close()
            start.write(self.root, data)
            self.prover = Prover(self.root, self.policy)
            self.events.append("human", "policy_created", {"theorems": chosen})
            written = True
            self.refresh()
        return {"policy": data, "text": json.dumps(data, indent=2) + "\n", "written": written,
                "file": str(self.root / POLICY_FILE)}

    def _audit_change(self, chosen: List[str], seen: dict, body: dict) -> dict:
        """A set-up project: the trust.json with these theorems audited
        instead, and what that changes. Written with "write": true, over the
        text it was made from (`base`) and nothing else."""
        try:
            data, base = start.current(self.root)
            changed, what = start.change(data, chosen, seen)
        except ToolError as exc:
            raise Refused(400, str(exc))
        text = json.dumps(changed, indent=2) + "\n"
        out = {"policy": changed, "text": text, "change": what, "base": base, "written": False,
               "file": str(self.root / POLICY_FILE)}
        if body.get("write") is not True:
            return out
        if not (what["added"] or what["removed"]):
            raise Refused(400, "nothing would change")
        if body.get("base") != base:
            raise Refused(409, "%s changed since this was shown; look at it again" % POLICY_FILE)
        try:
            start.rewrite(self.root, changed, base)
        except (ToolError, PolicyError) as exc:
            raise Refused(409, str(exc))
        self.events.append("human", "policy_changed",
                           {"added": what["added"], "removed": what["removed"],
                            "spec_added": what["spec_added"]})
        out["written"] = True
        self.refresh()
        return out

    def _reading_progress(self, snap: Optional[dict]) -> Dict[str, dict]:
        """{theorem: how many of its definitions are marked read}. Asked for on
        every poll, so it is computed once per analysis and per change of the marks."""
        if snap is None or not snap["bases"]:
            return {}
        key = (snap["built_at"], snap["fingerprint"], reading.stamp(self.root))
        if self._progress[0] != key:
            marks = reading.load(self.root)
            self._progress = (key, {name: reading.progress(marks, tb, snap["contents"])
                                    for name, tb in snap["bases"].items()})
        return self._progress[1]

    def _unproved_proofs(self, fingerprint: str) -> List[dict]:
        """Proofs in the sources that end in Admitted or do not end at all."""
        if self._unproved[0] != fingerprint:
            found: List[dict] = []
            try:
                for entry in self.prover.outline()["files"]:
                    for proof in entry["proofs"]:
                        if proof["status"] != "proved":
                            found.append(dict(proof, file=entry["file"], module=entry["module"]))
            except (ToolError, PolicyError, OSError):
                found = []
            self._unproved = (fingerprint, found)
        return self._unproved[1]

    def _signoffs(self) -> Dict[str, dict]:
        try:
            return store.load(self.root)["signoffs"]
        except (ValueError, OSError):
            return {}

    @staticmethod
    def _proposal_summary(p: dict) -> dict:
        return {key: p.get(key) for key in (
            "id", "status", "created_at", "workspace", "author", "message", "reasons",
            "decided_by", "decided_at", "decision_note")}

    def theorem(self, name: str) -> dict:
        snap = self._ready()
        tb: Optional[TrustBase] = snap["bases"].get(name)
        if tb is None:
            raise Refused(404, "no audited theorem named %s" % name)
        nodes = snap["analysis"].dump["nodes"]
        record = self._signoffs().get(name)
        state = store.state(record, tb)

        def item(i) -> dict:
            # `printed`: the names the printer writes for this definition (and, for
            # an inductive type, for its constructors). The page turns exactly
            # these into links; it never guesses from the kernel name, which a
            # module alias makes different from what is printed.
            out = {"key": i.key, "name": i.name, "kind": i.kind, "role": i.role, "mode": i.mode,
                   "library": i.library, "digest": i.digest, "flags": i.flags,
                   "printed": nodes[i.key].get("printed", []) if i.key in nodes else []}
            if i.role != "trusted":
                out.update(self._texts(nodes[i.key], i.mode))
            if i.name in where:
                out["where"] = where[i.name]
            if i.library in rows:
                out["row"] = rows[i.library]
            if i.name in said:
                out["said"] = said[i.name]
            if i.role in reading.ROLES:
                out["content"] = snap["contents"].get(i.key, {}).get(i.mode)
                out["read"] = reading.status(marks, i.key, out["content"])
            return out

        # Where each of them is written, so the page can show the source and
        # hand the position to an editor.
        where = locate.positions(self.root, snap["analysis"].project,
                                 [i.name for i in tb.items.values()] + [name])
        # The order to read in: the module rows of the project's architecture,
        # top first, and inside a module the order the file is written in.
        # A reader who starts at the top meets every definition before the
        # ones it is made of, and never has to guess where to begin.
        rows = self._rows(snap)
        # What the source says above each declaration, for a reader who does
        # not read Rocq: shown as the author's words, which nothing verifies.
        said = locate.comments(self.root, snap["analysis"].project, where)
        dumped = next((r for r in snap["analysis"].dump["roots"] if r["request"] == name), {})

        def place(i):
            return (_ROLE_ORDER.get(i.role, 9), rows.get(i.library, 1 << 20), i.library,
                    where.get(i.name, {}).get("line", 1 << 30), i.name)
        items = sorted(tb.items.values(), key=place)
        marks = reading.load(self.root)
        seen = evidence.view(snap["evidence"], tb, snap["policy"], mutate.load(self.root))
        seen["lost"] = evidence.lost(record, seen)
        seen["error"] = snap["evidence_error"]
        seen["coverage"]["without"] = seen["coverage"]["without"][:50]
        related = [self._proposal_summary(p) for p in wsp.list_proposals(self.root)
                   if p["status"] == "open" and any(
                       e["theorem"] == name and e["after"] and e["before"]
                       and e["after"]["trust_hash"] != e["before"]["trust_hash"]
                       for e in p.get("impact", []))]
        return {
            "name": name, "proved": tb.proved, "body_kind": tb.body_kind, "where": where.get(name),
            "trust_hash": tb.trust_hash, "review_lines": tb.review_lines,
            "statement": {"pretty": tb.statement, "explicit": tb.statement_explicit,
                          "kernel": tb.statement_canon},
            # The statement taken apart by Rocq (what it is about, what it
            # assumes, what it claims), the definitions it names directly,
            # and what the source says above the theorem itself.
            "parts": dumped.get("parts"), "parts_explicit": dumped.get("parts_explicit"),
            "named": [k for k in dumped.get("statement_deps") or []
                      if k in tb.items and tb.items[k].role != "trusted"],
            "said": said.get(name),
            "signoff": {"state": state,
                        "reviewer": record.get("reviewer") if record else None,
                        "signed_at": record.get("signed_at") if record else None,
                        "note": record.get("note") if record else None,
                        "trust_hash": record.get("trust_hash") if record else None},
            "items": [item(i) for i in items],
            "assumptions": [self._with_proof_link(a) for a in tb.assumptions],
            "errors": tb.errors, "warnings": tb.warnings, "candidates": tb.candidates,
            "evidence": seen, "reading": reading.progress(marks, tb, snap["contents"]),
            "diff": diff_against(record, tb) if state == "stale" else None,
            "proposals": related,
        }

    def _with_proof_link(self, assumption: dict) -> dict:
        """An axiom that is really an Admitted lemma of this project can be
        proved: say where."""
        out = dict(assumption)
        for entry in self._unproved[1]:
            if assumption["name"] == entry["module"] + "." + entry["name"]:
                out["prove"] = {"file": entry["file"], "lemma": entry["name"]}
        return out

    @staticmethod
    def _texts(node: dict, mode: str) -> dict:
        full = mode == "full" and node.get("pretty_full")
        kernel = "type  " + node["type_canon"]
        if mode == "full" and node.get("body_canon"):
            kernel += "\nbody  " + node["body_canon"]
        return {"pretty": node["pretty_full"] if full else node["pretty_type"],
                "explicit": (node.get("pretty_full_explicit") if full
                             else node.get("pretty_type_explicit")),
                "kernel": kernel,
                # The term as a tree, drawn as a formula when that view is chosen.
                "math": {"type": node.get("math_type"),
                         "body": node.get("math_body") if mode == "full" else None,
                         "implicit": node.get("implicit") or []}
                        if node.get("math_type") is not None else None}

    def item(self, key: str) -> dict:
        snap = self._ready()
        node = snap["analysis"].dump["nodes"].get(key)
        if node is None:
            raise Refused(404, "no such definition in the current closure")
        mode = "full" if node["kind"] in ("definition", "inductive", "opaque_data") else "type"
        out = {"key": key, "name": node["name"], "kind": node["kind"], "library": node["library"]}
        out.update(self._texts(node, mode))
        return out

    def reading_marks(self, name: str) -> dict:
        """The marks on one theorem's definitions: what another window of the
        desk needs after a mark was made elsewhere."""
        snap = self._ready()
        tb: Optional[TrustBase] = snap["bases"].get(name)
        if tb is None:
            raise Refused(404, "no audited theorem named %s" % name)
        marks = reading.load(self.root)
        return {"marks": {i.key: reading.status(marks, i.key, snap["contents"].get(i.key, {}).get(i.mode))
                          for i in tb.items.values() if i.role in reading.ROLES},
                "reading": reading.progress(marks, tb, snap["contents"])}

    def mark_read(self, body: dict) -> dict:
        """Mark definitions read, or clear the marks. A mark is accepted only
        for a text the desk is showing now: one made on a page that has gone
        stale would vouch for something else."""
        snap = self._ready()
        items = body.get("items")
        if not isinstance(items, list) or not items or len(items) > 5000:
            raise Refused(400, "'items' must be a list of definitions")
        want = bool(body.get("read", True))
        accepted, refused = [], []
        for entry in items:
            key = entry.get("key") if isinstance(entry, dict) else None
            what = entry.get("content") if isinstance(entry, dict) else None
            if not isinstance(key, str) or key not in snap["contents"]:
                raise Refused(400, "not a definition of this project's trust bases: %r" % (key,))
            if want and what not in snap["contents"][key].values():
                refused.append(key)
            else:
                accepted.append((key, what))
        marks = reading.mark(self.root, accepted, want) if accepted else reading.load(self.root)
        known = snap["contents"]
        return {"marks": {key: reading.status(marks, key, what if want else next(iter(known[key].values())))
                          for key, what in accepted},
                "refused": refused,
                "theorems": {name: reading.progress(marks, tb, known) for name, tb in snap["bases"].items()},
                "read_stamp": reading.stamp(self.root)}

    def source(self, file: str, line: str) -> dict:
        """A declaration as it is written in the project, comments included."""
        try:
            project = parse_coqproject(self.root, self.policy())
            return locate.excerpt(self.root, project, file, int(line))
        except (ValueError, OSError) as exc:
            raise Refused(404, str(exc))

    def proposal(self, ref: str) -> dict:
        try:
            p = wsp.load_proposal(self.root, ref)
        except ToolError as exc:
            raise Refused(404, str(exc))
        files = []
        base_ok = True
        for change in p["changes"]:
            path = change["path"]
            target = self.root / path
            current = target.read_text(encoding="utf-8") if target.is_file() else None
            if p["status"] == "open" and wsp._hash_of(target) != p["base"].get(path):
                base_ok = False
            proposed = p["files"].get(path)
            if p["status"] == "open":
                old, new = (current or "").splitlines(), (proposed or "").splitlines()
                diff = list(difflib.unified_diff(old, new, "project", "proposed", lineterm="", n=3))[2:]
            else:
                diff = []  # decided: the project has moved on, a diff would mislead
            files.append(dict(change, diff=diff,
                              changed_lines=sum(1 for line in diff if line[:1] in "+-")))
        out = self._proposal_summary(p)
        out.update({"files": files, "impact": p.get("impact", []), "base_ok": base_ok})
        return out

    def ledger(self) -> dict:
        snap, _ = self._snap()
        bases: Dict[str, TrustBase] = snap["bases"] if snap else {}
        policy: Optional[Policy] = snap["policy"] if snap else None
        signoffs = self._signoffs()

        assumptions: Dict[str, dict] = {}
        for name, tb in bases.items():
            for a in tb.assumptions:
                entry = assumptions.setdefault(a["kind"] + " " + a["name"], {
                    "name": a["name"], "kind": a["kind"], "theorems": [], "text": None,
                    "allowed": bool(policy and a["kind"] == "axiom"
                                    and a["name"] in policy.allowed_axioms)})
                entry["theorems"].append(name)
                held = tb.items.get(a.get("key") or "")
                if held is not None:
                    entry["text"] = held.text

        records = []
        for name, tb in bases.items():
            record = signoffs.get(name)
            records.append({
                "theorem": name, "state": store.state(record, tb),
                "reviewer": record.get("reviewer") if record else None,
                "signed_at": record.get("signed_at") if record else None,
                "note": record.get("note") if record else None,
                "signed_hash": record.get("trust_hash") if record else None,
                "current_hash": tb.trust_hash})

        files = []
        if policy is not None:
            try:
                project = parse_coqproject(self.root, policy)
                for path in sorted(set(read_sources(project)) | {POLICY_FILE}):
                    owner, why = wsp.owner_of(path, policy, project, None)
                    files.append({"path": path, "module": project.modules.get(path),
                                  "owner": owner, "why": why})
            except ToolError:
                pass

        problem = self.events.verify()
        entries = self.events.entries()
        return {
            "assumptions": sorted(assumptions.values(), key=lambda a: (a["kind"], a["name"])),
            "signoffs": records,
            "signoff_history": [
                {"ts": e.get("ts"), "theorem": e["data"].get("theorem"),
                 "reviewer": e["data"].get("reviewer"), "trust_hash": e["data"].get("trust_hash")}
                for e in entries if e.get("event") == "signoff"],
            "proposals": [self._proposal_summary(p) for p in wsp.list_proposals(self.root)],
            "files": files,
            "policy": None if policy is None else {
                "spec_modules": policy.spec_modules,
                "trusted_libraries": policy.trusted_libraries,
                "allowed_axioms": policy.allowed_axioms,
                "agent_paths": policy.agent_paths,
                "sha256": policy.digest},
            "log": {"ok": problem is None, "problem": problem, "head": self.events.head(),
                    "entries": len(entries)},
            "git": git_state(self.root)["commit"] is not None,
        }

    def activity(self, limit: int) -> dict:
        entries = self.events.entries()
        sessions: Dict[str, dict] = {}
        for e in entries:
            sid = e.get("session")
            if not sid:
                continue
            s = sessions.setdefault(sid, {"session": sid, "client": None, "workspace": None,
                                          "first": e.get("ts"), "last": e.get("ts"),
                                          "calls": 0, "errors": 0, "submits": [], "ended": False})
            s["last"] = e.get("ts")
            data = e.get("data") or {}
            if e["event"] == "session_start":
                s["client"], s["workspace"] = data.get("client"), data.get("workspace")
            elif e["event"] == "session_end":
                s["ended"] = True
            elif e["event"] == "tool_call":
                s["calls"] += 1
                s["errors"] += 1 if data.get("is_error") else 0
            elif e["event"] == "submit":
                s["submits"].append(data.get("outcome"))
        return {"entries": list(reversed(entries[-limit:])), "total": len(entries),
                "sessions": sorted(sessions.values(), key=lambda s: s["last"] or "", reverse=True)}

    # --------------------------------------------------------------- writes

    @staticmethod
    def _text(body: dict, key: str, required: bool = False, limit: int = 2000) -> str:
        value = body.get(key, "")
        if not isinstance(value, str) or len(value) > limit:
            raise Refused(400, "'%s' must be a string of at most %d characters" % (key, limit))
        value = value.strip()
        if required and not value:
            raise Refused(400, "'%s' is required" % key)
        return value

    def sign(self, body: dict) -> dict:
        name = self._text(body, "theorem", required=True)
        seen = self._text(body, "trust_hash", required=True)
        reviewer = self._text(body, "reviewer", required=True, limit=200)
        note = self._text(body, "note")
        try:
            # Always from the sources as they are now, never from a cache.
            with self._toolchain:
                policy = Policy.load(self.root)
                analysis = analyze(self.root, policy, fresh=True, with_rocqchk=False)
        except (ToolError, PolicyError) as exc:
            raise Refused(409, "the project does not build:\n%s" % str(exc).strip())
        root = next((r for r in analysis.dump["roots"] if r["request"] == name), None)
        if root is None:
            raise Refused(404, "no audited theorem named %s" % name)
        tb = build_trust_base(analysis.dump, root, policy)
        if not hmac.compare_digest(tb.trust_hash, seen):
            raise Refused(409, "the sources changed after this page was loaded: what you read "
                               "is no longer what would be signed. Reload and review again.")
        if tb.errors:
            raise Refused(409, "not signed: %s" % tb.errors[0])
        try:
            with self._toolchain:
                shown = evidence.view(evidence.collect(self.root, policy), tb, policy)
            remembered = evidence.digest(shown)
        except ToolError:
            remembered = None
        data = store.load(self.root)
        data["signoffs"][name] = store.make_record(tb, reviewer, note, analysis.info["rocq"],
                                                   remembered)
        store.save(self.root, data)
        self.events.append("human", "signoff", {"theorem": name, "reviewer": reviewer,
                                                "trust_hash": tb.trust_hash, "via": "web"})
        return {"ok": True, "theorem": name, "trust_hash": tb.trust_hash}

    def decide(self, body: dict) -> dict:
        ref = self._text(body, "id", required=True)
        reviewer = self._text(body, "reviewer", required=True, limit=200)
        note = self._text(body, "note")
        approve = body.get("approve")
        if not isinstance(approve, bool):
            raise Refused(400, "'approve' must be true or false")
        try:
            proposal = wsp.decide(self.root, ref, approve, reviewer, note)
        except ToolError as exc:
            raise Refused(409, str(exc).strip())
        self.refresh()
        return {"ok": True, "id": proposal["id"], "status": proposal["status"]}

    def proof_context(self, file: str, lemma: str) -> dict:
        snap, _ = self._snap()
        graph, audited, current = None, [], False
        if snap is not None and snap["analysis"] is not None:
            graph = snap["analysis"].dump.get("graph")
            audited = list(snap["bases"])
            current = snap["fingerprint"] == self._fingerprint()
        out = self.prover.context(file, lemma, graph, audited)
        # The graph is from the last analysis that succeeded; say so when the
        # sources have moved on since.
        out["graph_current"] = current
        return out

    def proof_open(self, body: dict) -> dict:
        return self.prover.open(self._text(body, "file", required=True),
                                self._text(body, "lemma", required=True))

    def proof_step(self, body: dict) -> dict:
        state = self._text(body, "state", required=True)
        text = self._text(body, "text", required=True, limit=20000)
        timeout = body.get("timeout", 30)
        if not isinstance(timeout, int) or isinstance(timeout, bool):
            raise Refused(400, "'timeout' must be a whole number of seconds")
        if self.prover.is_query(text):
            result = self.prover.query(state, text)
            return {"steps": [], "error": None, "rest": "", "output": result["output"]}
        return self.prover.step(state, text, timeout=timeout)

    # ------------------------------------------------------ words into Rocq

    def words_view(self) -> dict:
        """What the Write page needs before anything is said: whether there
        is a writer, and the files a statement can go into."""
        policy = self.policy()
        project = parse_coqproject(self.root, policy)
        spec = [f for f in project.files if policy.classify(project.modules.get(f, "")) == "spec"]
        return {"writer": words.available(), "files": sorted(f for f in project.files if f.endswith(".v")),
                "spec_files": sorted(spec)}

    def _words_target(self, body: dict):
        file = self._text(body, "file", required=True, limit=600)
        project = parse_coqproject(self.root, self.policy())
        if file not in project.files or not file.endswith(".v"):
            raise Refused(400, "choose one of the project's source files")
        return file, (self.root / file).read_text(encoding="utf-8")

    def words_spec(self, body: dict) -> dict:
        """A statement said in words, as a draft Rocq has compiled where it
        would go; or the questions that have to be settled first."""
        said = self._text(body, "words", required=True, limit=6000)
        file, text = self._words_target(body)
        answers = []
        for a in body.get("answers") or []:
            if isinstance(a, dict) and isinstance(a.get("question"), str) and isinstance(a.get("answer"), str):
                answers.append({"question": a["question"][:600], "answer": a["answer"][:600]})
        result = words.draft_spec(file, text, said, answers[:12], lambda new: self.prover.check_text(file, new))
        if "draft" in result:
            self.events.append("agent", "words_drafted", {
                "file": file, "name": result["draft"].get("name"), "kind": result["draft"].get("kind"),
                "compiles": result["error"] is None, "rounds": result["rounds"], "writer": "claude-code"})
        return dict(result, file=file)

    def words_add(self, body: dict) -> dict:
        """Put a draft into its file. It is compiled again first, as it is
        about to be written: what was shown may be older than the file."""
        file, text = self._words_target(body)
        draft = {"kind": self._text(body, "kind", required=True, limit=20),
                 "name": self._text(body, "name", required=True, limit=200),
                 "rocq": self._text(body, "rocq", required=True, limit=20000)}
        if draft["kind"] not in ("theorem", "definition"):
            raise Refused(400, "'kind' is theorem or definition")
        problem = words.tidy(draft)
        if problem:
            raise Refused(409, "not added: " + problem)
        new = words.place(text, words.addition(draft))
        refused = self.prover.check_text(file, new)
        if refused:
            raise Refused(409, "not added: Rocq does not accept it where it would go.\n" + refused)
        (self.root / file).write_text(new, encoding="utf-8")
        line = new[:new.rfind(draft["rocq"].strip())].count("\n") + 1
        self.events.append("human", "words_added", {"file": file, "name": draft["name"], "kind": draft["kind"],
                                                    "line": line, "written_by": "claude-code"})
        self.refresh()
        return {"file": file, "name": draft["name"], "kind": draft["kind"], "line": line}

    def _words_check(self, file: str, text: str):
        """Compiles what would be added at the end of `file`: the file's own
        proofs are left out, the ones in what is added are run."""
        from .cases import _skim
        skimmed = _skim(text)
        return lambda added: self.prover.check_text(file, words.place(skimmed, added), timeout=180, skim=False)

    def words_plan(self, body: dict) -> dict:
        """A larger result said in words, as an outline Rocq has compiled:
        what it stands on, what is new, the lemmas left to prove, and the
        result with its proof from them."""
        said = self._text(body, "words", required=True, limit=12000)
        file, text = self._words_target(body)
        answers = []
        for a in body.get("answers") or []:
            if isinstance(a, dict) and isinstance(a.get("question"), str) and isinstance(a.get("answer"), str):
                answers.append({"question": a["question"][:600], "answer": a["answer"][:600]})
        project = parse_coqproject(self.root, self.policy())
        reach = words.within_reach(project, file, lambda f: (self.root / f).read_text(encoding="utf-8", errors="replace"))
        known = words.index(self.root, reach)
        result = words.draft_plan(file, text, said, answers[:12], known, self._words_check(file, text))
        if "plan" in result:
            have = {}
            for e in known:
                have.setdefault(e["name"], e)
            plan = result["plan"]
            plan["existing"] = [dict(have[n.split(".")[-1]], name=n.split(".")[-1]) for n in plan.get("existing") or []
                                if n.split(".")[-1] in have]
            self.events.append("agent", "words_planned", {
                "file": file, "name": plan.get("name"), "linked": result["linked"], "rounds": result["rounds"],
                "lemmas": sum(1 for i in plan.get("items") or [] if i["kind"] == "lemma"),
                "definitions": sum(1 for i in plan.get("items") or [] if i["kind"] == "definition"), "writer": "claude-code"})
        return dict(result, file=file, searched=len(reach), known=len(known))

    def words_plan_add(self, body: dict) -> dict:
        """Put an outline into its file, compiled once more as it is about
        to be written."""
        file, text = self._words_target(body)
        items = []
        for i in body.get("items") or []:
            if isinstance(i, dict):
                items.append({"kind": str(i.get("kind") or ""), "name": str(i.get("name") or "")[:200],
                              "rocq": str(i.get("rocq") or "")[:20000], "says": ""})
        if any(i["kind"] not in ("definition", "lemma") for i in items) or len(items) > 40:
            raise Refused(400, "an outline has definitions and lemmas, forty at most")
        plan = {"items": items, "name": self._text(body, "name", required=True, limit=200),
                "rocq": self._text(body, "rocq", required=True, limit=20000),
                "proof": [s for s in body.get("proof") or [] if isinstance(s, str)][:400]}
        linked = bool(body.get("linked"))
        problem = words.tidy_plan(plan)
        if problem:
            raise Refused(409, "not added: " + problem)
        added = words.skeleton(plan, linked=linked)
        refused = self._words_check(file, text)(added)
        if refused:
            raise Refused(409, "not added: Rocq does not accept it where it would go.\n" + refused)
        new = words.place(text, added)
        (self.root / file).write_text(new, encoding="utf-8")
        lemmas = [i["name"] for i in items if i["kind"] == "lemma"] + ([] if linked else [plan["name"]])
        self.events.append("human", "words_plan_added", {
            "file": file, "name": plan["name"], "linked": linked, "lemmas": lemmas,
            "definitions": [i["name"] for i in items if i["kind"] == "definition"], "written_by": "claude-code"})
        self.refresh()
        return {"file": file, "name": plan["name"], "linked": linked, "unproved": lemmas}

    def words_proof(self, body: dict) -> dict:
        """What a person says about a proof, as steps for the proof desk to
        run. Nothing is run here."""
        context = ""
        file = self._text(body, "file", limit=600)
        if file:
            project = parse_coqproject(self.root, self.policy())
            if file in project.files:
                context = (self.root / file).read_text(encoding="utf-8", errors="replace")
        result = words.proof_steps(self._text(body, "statement", required=True, limit=20000),
                                   [s for s in (body.get("done") or []) if isinstance(s, str)][-200:],
                                   self._text(body, "goals", required=True, limit=40000),
                                   self._text(body, "words", required=True, limit=6000),
                                   self._text(body, "error", limit=4000), context)
        self.events.append("agent", "words_proof", {"steps": len(result["steps"]), "writer": "claude-code"})
        return result

    def proof_save(self, body: dict) -> dict:
        result = self.prover.save(self._text(body, "state", required=True))
        self.refresh()
        return result

    # ---------------------------------------------------- missing libraries

    def deps_view(self) -> dict:
        """Libraries the sources load that nothing provides, and the opam
        packages that would. Read from the sources, so it works before the
        project has ever compiled."""
        def make() -> dict:
            policy = self.policy()
            project = parse_coqproject(self.root, policy)
            return deps.check(self.root, project)
        return self._view("deps", (self._fingerprint(), self._deps_gen), make)

    def deps_plan(self, body: dict) -> dict:
        return self._plan(list(body.get("packages") or []), deps.current_switch())

    _PLAN_FOR = 15 * 60  # seconds a plan is reused: the repositories may change under it

    def _plan(self, packages: List[str], switch: Optional[str]) -> dict:
        """What opam would do, asked once while the switch stays as it is: a
        dry run takes about ten seconds, and the page asks for one as soon as
        it shows what is missing."""
        names = deps.checked(packages)
        with self._planning:
            key = (switch, tuple(sorted(names)), deps.switch_stamp(switch))
            with self._lock:
                hit = self._plans.get(key)
            if hit and time.time() - hit[0] < self._PLAN_FOR:
                return hit[1]
            planned = deps.plan(names, switch)
            with self._lock:
                self._plans = {k: v for k, v in self._plans.items() if k[2] == key[2]}
                self._plans[key] = (time.time(), planned)
            return planned

    def install_status(self) -> dict:
        with self._lock:
            out = dict(self._install)
            out["lines"] = out["lines"][-14:]
            return out

    def deps_install(self, body: dict) -> dict:
        """Install on the page only what changes nothing already installed.
        The plan is the server's own, worked out again unless the switch is
        just as it was when it was worked out; what the page shows is not
        trusted. One install at a time: the slot is taken before opam is
        asked, so that a second click cannot start a second install."""
        switch = deps.current_switch()
        names = deps.checked(list(body.get("packages") or []))
        with self._lock:
            if self._install["status"] in ("checking", "running"):
                raise Refused(409, "an install is already running")
            before = self._install
            self._install = {"status": "checking", "packages": names, "lines": [], "code": None,
                             "error": None, "switch": switch, "started_at": _now()}
        try:
            planned = self._plan(names, switch)
            if planned["error"]:
                raise Refused(409, "opam cannot install these:\n" + planned["error"])
            if not planned["pure"]:
                raise Refused(409, "this would change packages that are already installed, which other "
                                   "projects may use. Run it yourself if you mean to:\n  " + planned["command"])
        except Exception:
            with self._lock:
                self._install = before
            raise
        with self._lock:
            self._install.update({"status": "running", "packages": planned["packages"],
                                  "actions": planned["actions"]})
        threading.Thread(target=self._run_install, args=(planned["packages"], switch), daemon=True).start()
        return self.install_status()

    def _run_install(self, packages: List[str], switch: str) -> None:
        def line(text: str) -> None:
            with self._lock:
                self._install["lines"].append(text)
                del self._install["lines"][:-400]
        try:
            code = deps.install(packages, switch, line)
            final = {"status": "done" if code == 0 else "failed", "code": code}
        except Exception as exc:
            final = {"status": "failed", "error": str(exc)}
        final["finished_at"] = _now()
        self.events.append("human", "packages_installed" if final["status"] == "done" else "packages_failed",
                           {"packages": packages, "switch": switch, "via": "web"})
        with self._lock:
            self._install.update(final)
            self._deps_gen += 1
            self._stale = "libraries"
        self.refresh()

    def deps_recheck(self, _body: dict) -> dict:
        """After installing by hand: look again, and analyse again."""
        with self._lock:
            self._deps_gen += 1
            self._stale = "recheck"
        self.refresh()
        return {"ok": True}

    # ------------------------------------------------------ mutation testing

    def mutate_status(self) -> dict:
        with self._lock:
            return dict(self._mutate)

    def start_mutate(self, body: dict) -> dict:
        """Run the next batch of mutants in the background: for one theorem,
        or for every audited one. A person starts it; it can take long and
        it keeps cores busy, so it never starts by itself."""
        snap = self._ready()
        theorem = body.get("theorem") or None
        if theorem is not None and theorem not in snap["bases"]:
            raise Refused(404, "no audited theorem named %s" % theorem)
        try:
            budget = max(1, min(int(body.get("max") or 40), 1000))
        except (TypeError, ValueError):
            raise Refused(400, "max must be a number")
        with self._lock:
            if self._mutate["status"] in ("running", "stopping"):
                return dict(self._mutate)
            stop = self._mutate_stop = threading.Event()
            self._mutate = {"status": "running", "done": 0, "of": 0, "theorem": theorem,
                            "error": None, "summary": None, "last": None, "started_at": _now()}
        threading.Thread(target=self._run_mutate, args=(snap, theorem, budget, stop),
                         daemon=True).start()
        return self.mutate_status()

    def stop_mutate(self, _body: dict) -> dict:
        with self._lock:
            if self._mutate["status"] == "running" and self._mutate_stop is not None:
                self._mutate_stop.set()
                self._mutate["status"] = "stopping"
            return dict(self._mutate)

    def _run_mutate(self, snap: dict, theorem: Optional[str], budget: int, stop) -> None:
        roots = [r for r in snap["analysis"].dump["roots"]
                 if theorem is None or r["request"] == theorem]
        bases = {n: tb for n, tb in snap["bases"].items() if theorem is None or n == theorem}

        def report(done: int, of: int, result: dict) -> None:
            with self._lock:
                self._mutate.update({"done": done, "of": of,
                                     "last": {k: result.get(k) for k in ("name", "operator", "outcome")}})
        try:
            result = mutate.run(self.root, snap["policy"], bases, roots, budget=budget,
                                report=report, stop=stop)
            s = mutate.summary(result["current"])
            summary = {"ran": len(result["ran"]), "pending": result["pending"],
                       "noticed": s["noticed"], "unnoticed": len(s["survived"])}
            if result["ran"]:
                self.events.append("human", "mutation_run", {
                    "ran": len(result["ran"]), "unnoticed": len(s["survived"]),
                    "noticed": s["noticed"], "via": "web", "theorem": theorem})
            final = {"status": "stopped" if stop.is_set() else "done", "summary": summary}
        except Exception as exc:
            final = {"status": "error", "error": str(exc).strip() or type(exc).__name__}
        with self._lock:
            self._mutate.update(final)
            self._mutate["finished_at"] = _now()

    # ------------------------------------------------------------- agents

    def _mcp(self, name: str) -> dict:
        """How to connect an agent to a workspace, ready to copy."""
        command = agents.mcp_command(self.root, name)
        label = "rocq-pacta-" + name
        return {"command": " ".join(shlex.quote(c) for c in command),
                "claude": "claude mcp add %s -- %s" % (label, " ".join(shlex.quote(c) for c in command)),
                "json": json.dumps({"mcpServers": {label: {"command": command[0], "args": command[1:]}}},
                                   indent=2)}

    def _sessions(self) -> Dict[str, dict]:
        """{workspace: its last agent session}: when it started, which client,
        how many tool calls, the last one, and whether it has ended."""
        by_session: Dict[str, dict] = {}
        last: Dict[str, dict] = {}
        for e in self.events.entries():
            sid, kind, data = e.get("session"), e.get("event"), e.get("data") or {}
            if kind == "session_start" and sid:
                by_session[sid] = last[data.get("workspace")] = {
                    "started_at": e.get("ts"), "client": data.get("client"), "calls": 0,
                    "last_call_at": None, "last_tool": None, "ended": False}
            elif sid in by_session:
                if kind == "tool_call":
                    by_session[sid]["calls"] += 1
                    by_session[sid]["last_call_at"] = e.get("ts")
                    by_session[sid]["last_tool"] = data.get("tool")
                elif kind == "session_end":
                    by_session[sid]["ended"] = True
        return last

    def workspaces_view(self) -> dict:
        sessions = self._sessions()
        out = []
        for name in wsp.list_workspaces(self.root):
            ws = wsp.open_workspace(self.root, name)
            try:
                found, error = [c.__dict__ for c in wsp.changes(ws)], None
            except (ToolError, PolicyError) as exc:
                found, error = [], str(exc).strip()
            out.append({"name": name, "path": str(ws.path), "show": tilde(ws.path),
                        "created_at": ws.meta().get("created_at"), "changes": found,
                        "error": error, "mcp": self._mcp(name),
                        "claude": (ws.path / ".mcp.json").is_file(),
                        "sessions": sessions.get(name)})
        # What an agent's submissions may change without a person, as the
        # project's own trust.json says: the page says it before anything is set up.
        try:
            policy = self.policy()
            rules = {"agent_paths": list(policy.agent_paths), "spec_modules": list(policy.spec_modules),
                     "configured": not policy.draft}
        except (ToolError, PolicyError, OSError):
            rules = None
        claude = agents.find_claude()
        return {"workspaces": out, "rules": rules,
                "claude": {"path": claude, "show": tilde(Path(claude)) if claude else None,
                           "install": agents.INSTALL_CLAUDE},
                "agents": agents.load(self.root), "blocks": agents.blocks_view(),
                "catalog": agents.catalog_view(self.root),
                "files": list(snap_files(self))}

    # ---------------------------------------------------- one-click agents

    def _claude_files(self, ws) -> List[str]:
        return agents.write_claude_files(self.root, self.policy(), ws.path, ws.name, agents.load(self.root),
                                         agents.extra_servers(self.root))

    def agents_claude(self, body: dict) -> dict:
        """Set Claude Code up in a workspace (made first when there is none
        by that name), and open it there."""
        claude = agents.find_claude()
        name = str(body.get("workspace") or "claude").strip()
        if name in wsp.list_workspaces(self.root):
            ws = wsp.open_workspace(self.root, name)
        else:
            try:
                ws = wsp.create(self.root, self.policy(), name)
            except ToolError as exc:
                raise Refused(409, str(exc))
        written = self._claude_files(ws)
        self.events.append("human", "agent_setup", {"workspace": ws.name, "agent": "claude-code", "files": written})
        if not claude:
            return {"workspace": ws.name, "written": written, "launched": False,
                    "why": "Claude Code is not installed", "install": agents.INSTALL_CLAUDE,
                    "command": "cd %s && claude" % shlex.quote(str(ws.path))}
        opened = agents.launch(ws.path, claude) if body.get("open", True) else {"launched": False, "command": None}
        return dict(opened, workspace=ws.name, written=written)

    def agents_run(self, body: dict) -> dict:
        """Open Claude Code in a workspace with one of the person's agents at work."""
        claude = agents.find_claude()
        if not claude:
            raise Refused(409, "Claude Code is not installed: " + agents.INSTALL_CLAUDE)
        ws = self._workspace({"name": body.get("workspace")})
        agent = next((a for a in agents.load(self.root) if a.get("id") == body.get("agent")), None)
        if agent is None:
            raise Refused(404, "no agent %s" % body.get("agent"))
        self._claude_files(ws)
        self.events.append("human", "agent_run", {"workspace": ws.name, "agent": agent["id"]})
        return dict(agents.launch(ws.path, claude, agents.first_request(agent)), workspace=ws.name)

    def agents_save(self, body: dict) -> dict:
        try:
            saved = agents.save(self.root, body.get("agent") or {})
        except ValueError as exc:
            raise Refused(400, str(exc))
        self._refresh_claude()
        return {"agent": saved, "instructions": agents.instructions(saved)}

    def agents_delete(self, body: dict) -> dict:
        gone = agents.delete(self.root, str(body.get("id") or ""))
        self._refresh_claude()
        return {"deleted": gone}

    def agents_preview(self, body: dict) -> dict:
        try:
            return {"instructions": agents.instructions(agents._clean(body.get("agent") or {}))}
        except ValueError as exc:
            return {"instructions": None, "problem": str(exc)}

    def _tool(self, body: dict) -> dict:
        tool = next((t for t in agents.CATALOG if t["id"] == body.get("id")), None)
        if tool is None:
            raise Refused(404, "no tool %s" % body.get("id"))
        return tool

    def agents_tool_plan(self, body: dict) -> dict:
        """What installing a tool would run, before anything runs."""
        tool = self._tool(body)
        if tool["kind"] == "opam":
            return {"kind": "opam", "opam": self._plan(tool["opam"], deps.current_switch())}
        try:
            plan = agents.install_plan(tool)
        except ValueError as exc:
            raise Refused(409, str(exc))
        return {"kind": "python", "venv": tilde(Path(plan["venv"])),
                "commands": [" ".join(shlex.quote(a) for a in argv) for argv in plan["commands"]]}

    def agents_tool_install(self, body: dict) -> dict:
        tool = self._tool(body)
        if tool["kind"] == "opam":
            return self.deps_install({"packages": tool["opam"]})
        try:
            agents.install_plan(tool)
        except ValueError as exc:
            raise Refused(409, str(exc))
        with self._lock:
            if self._tool_job["status"] == "running":
                raise Refused(409, "an install is already running")
            self._tool_job = {"status": "running", "tool": tool["id"], "lines": [], "code": None,
                              "error": None, "started_at": _now()}
        threading.Thread(target=self._run_tool_install, args=(tool,), daemon=True).start()
        self.events.append("human", "agent_tool_install", {"tool": tool["id"], "source": tool.get("pip")})
        return {"ok": True}

    def _run_tool_install(self, tool: dict) -> None:
        def line(text: str) -> None:
            with self._lock:
                self._tool_job["lines"].append(text)
                del self._tool_job["lines"][:-400]
        try:
            code = agents.install_python(tool, line)
            error = None if code == 0 else "the install stopped with exit code %d" % code
        except (OSError, ValueError) as exc:
            code, error = -1, str(exc)
        with self._lock:
            self._tool_job.update(status="done" if code == 0 else "failed", code=code, error=error,
                                  finished_at=_now())
        if code != 0:
            agents.uninstall(tool)          # never leave half an environment behind
        self._refresh_claude()

    def agents_tool_enable(self, body: dict) -> dict:
        tool = self._tool(body)
        try:
            now = agents.set_enabled(self.root, tool["id"], bool(body.get("on")))
        except ValueError as exc:
            raise Refused(409, str(exc))
        self._refresh_claude()
        return {"enabled": now}

    def agents_tool_remove(self, body: dict) -> dict:
        tool = self._tool(body)
        if tool["kind"] != "python":
            raise Refused(409, "%s is not removed from here" % tool["name"])
        if tool["id"] in agents.enabled_tools(self.root):
            agents.set_enabled(self.root, tool["id"], False)
        agents.uninstall(tool)
        self._refresh_claude()
        return {"removed": tool["id"]}

    def _refresh_claude(self) -> None:
        """Every workspace set up for Claude Code gets the agents as they are now."""
        for name in wsp.list_workspaces(self.root):
            ws = wsp.open_workspace(self.root, name)
            if (ws.path / ".mcp.json").is_file():
                try:
                    self._claude_files(ws)
                except (OSError, PolicyError, ToolError):
                    pass

    def workspace_new(self, body: dict) -> dict:
        name = str(body.get("name") or "").strip()
        if not name:
            raise Refused(400, "give the workspace a name")
        ws = wsp.create(self.root, self.policy(), name)
        return {"name": ws.name, "path": str(ws.path)}

    def _workspace(self, body: dict):
        name = str(body.get("name") or "")
        if name not in wsp.list_workspaces(self.root):
            raise Refused(404, "no workspace named %s" % name)
        return wsp.open_workspace(self.root, name)

    @staticmethod
    def _impact_summary(impact: List[dict]) -> List[dict]:
        out = []
        for e in impact:
            before, after = e.get("before"), e.get("after")
            out.append({"theorem": e["theorem"], "signed_before": e.get("signed_before"),
                        "changed": bool(before and after and before["trust_hash"] != after["trust_hash"]),
                        "gone": after is None,
                        "errors": (after or {}).get("errors") or []})
        return out

    def workspace_check(self, body: dict) -> dict:
        """What submitting would do, without doing it: the gate's own
        assessment, with the workspace built where the agent cannot write."""
        ws = self._workspace(body)
        a = wsp.assess(ws, do_sync=False, fresh=False)
        outcome = ("rejected" if a["error"] else "nothing" if not a.get("found")
                   else "proposal" if a["reasons"] else "applied")
        return {"name": ws.name, "would": outcome, "changes": a["changes"], "reasons": a["reasons"],
                "error": a["error"], "impact": self._impact_summary(a["impact"])}

    def workspace_submit(self, body: dict) -> dict:
        """Submit on the agent's behalf. The gate is the same as for the
        agent; the log says a person pressed the button."""
        ws = self._workspace(body)
        message = str(body.get("message") or "").strip()
        result = wsp.submit(ws, message, author=str(body.get("author") or "") or None, actor="human")
        return {"name": ws.name, "outcome": result["outcome"], "proposal": result["proposal"],
                "changes": result["changes"], "reasons": result["reasons"], "error": result["error"],
                "refreshed": result["refreshed"], "impact": self._impact_summary(result["impact"])}

    def git_check(self, body: dict) -> dict:
        return wsp.git_changes(self.root, self.policy(), str(body.get("base") or "HEAD"))

    def start_verify(self) -> dict:
        with self._lock:
            if self._verify["running"]:
                return {"ok": True, "running": True}
            self._verify = {"running": True, "report": self._verify["report"]}
        threading.Thread(target=self._run_verify, daemon=True).start()
        return {"ok": True, "running": True}

    def _run_verify(self) -> None:
        signed_at = _mtime(self.root / store.SIGNOFF_FILE)
        try:
            with self._toolchain:
                report, _ = verify.run(self.root)
            summary = {key: report.get(key) for key in ("ok", "problems", "generated_at")}
            summary["rocqchk"] = (report.get("rocqchk") or {}).get("ok")
            summary["tree_hash"] = (report.get("source") or {}).get("tree_hash")
            summary["checks"] = final_checks(report)
            summary["basis"] = _basis(summary["tree_hash"], (report.get("policy") or {}).get("sha256"), signed_at)
        except Exception as exc:
            summary = {"ok": False, "generated_at": _now(), "rocqchk": None, "tree_hash": None, "basis": None,
                       "problems": ["internal error: %s: %s" % (type(exc).__name__, exc)],
                       "checks": final_checks({"problems": ["internal error: %s: %s" % (type(exc).__name__, exc)]})}
        with self._lock:
            self._verify = {"running": False, "report": summary}
        self.events.append("system", "verify", {"ok": summary["ok"], "via": "web",
                                                "problems": len(summary["problems"])})


def snap_files(app) -> List[str]:
    """The declared source files, when the project has been read."""
    snap = app._snapshot
    project = snap.get("project") if snap else None
    return list(project.files) if project else []


def _basis(tree: Optional[str], policy: Optional[str], signed_at) -> Optional[str]:
    """What a final check was run on: the sources, trust.json, the sign-offs."""
    return sha256_json([tree, policy, signed_at]) if tree else None


def policy_digest(snap: Optional[dict]) -> Optional[str]:
    policy = snap["policy"] if snap else None
    return getattr(policy, "digest", None)


def final_checks(report: dict) -> List[dict]:
    """The final check, step by step, in the order it runs. ok is None for
    a step that was not reached, or (rocqchk) not installed."""
    problems = report.get("problems") or []
    built = "theorems" in report
    rocqchk = report.get("rocqchk")
    theorems = report.get("theorems") or []
    proof = ["%s: %s" % (t["name"], m) for t in theorems for m in t["errors"]]
    signed = [p for p in problems if any(p.startswith(t["name"] + ": ") for t in theorems)
              and ("signed" in p)]
    rest = [p for p in problems if built and p not in proof and p not in signed
            and not p.startswith("rocqchk")]

    def step(key, ok, found):
        return {"key": key, "ok": ok, "problems": found}
    return [
        step("build", built, [] if built else problems),
        step("rocqchk", None if not built or rocqchk is None else bool(rocqchk.get("ok")),
             [p for p in problems if p.startswith("rocqchk")]),
        step("proofs", None if not built else not (proof or rest), proof + rest),
        step("signoffs", None if not built else not signed, signed),
    ]


# --------------------------------------------------------------------- http


def _handler(desk: Desk, token: str, hosts: List[str]):
    class Handler(BaseHTTPRequestHandler):
        server_version = "rocq-pacta/" + __version__
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # quiet: the event log is the record
            pass

        def _send(self, status: int, body: bytes, ctype: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Content-Security-Policy", _CSP)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, payload: dict) -> None:
            self._send(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                       "application/json; charset=utf-8")

        def _guard(self, write: bool) -> None:
            if self.headers.get("Host", "") not in hosts:
                raise Refused(403, "unexpected Host header")
            origin = self.headers.get("Origin")
            if origin is not None and origin not in ["http://" + h for h in hosts]:
                raise Refused(403, "cross-origin request refused")
            if not hmac.compare_digest(self.headers.get("X-Trust-Token", ""), token):
                raise Refused(401, "missing or wrong token: open the URL printed by "
                                   "'rocq-pacta serve'")
            if write and self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
                raise Refused(415, "send JSON")

        def _reopen(self, body: dict) -> dict:
            """The page again, run from another opam switch: same port, same
            key, same project. The answer goes out first; then this process
            becomes the new one."""
            app = desk.app
            name = str(body.get("switch") or "")
            envs = remedy.environments(app.root, None) if app else []
            found = next((e for e in envs if e["switch"] == name), None)
            if found is None:
                raise Refused(409, "no opam switch with a Rocq is called %s" % name)
            if not found["runs"]:
                raise Refused(409, "rocq-pacta cannot run in %s: %s" % (name, found["why_not"]))
            import shutil
            if shutil.which("opam") is None:
                raise Refused(409, "opam is not on this server's PATH, so it cannot restart itself")
            argv = remedy.reopen_command(name, self.server.server_address[1], app.root if app else None,
                                         desk.editor)
            if app is not None:
                app.events.append("human", "reopened", {"switch": name, "from": deps.current_switch(),
                                                        "via": "web"})
            server = self.server

            def later() -> None:
                time.sleep(0.4)          # let the answer reach the page
                try:
                    desk.close()         # the proof desk's Rocq processes end with it
                    server.socket.close()
                finally:
                    remedy.reexec(argv, token)
            threading.Thread(target=later, daemon=True).start()
            return {"ok": True, "switch": name, "command": remedy.show(argv)}

        def _dispatch(self, write: bool) -> None:
            url = urlparse(self.path)
            query = {k: v[0] for k, v in parse_qs(url.query).items()}
            try:
                if not write and url.path in _FILES:
                    if self.headers.get("Host", "") not in hosts:
                        raise Refused(403, "unexpected Host header")
                    name, ctype = _FILES[url.path]
                    body = (STATIC / name).read_bytes()
                    if name == "app.js":
                        # The script carries the fingerprint it belongs to.
                        body = body.replace(b'"@ASSETS@"', ('"%s"' % ASSETS).encode(), 1)
                    return self._send(200, body, ctype)
                if not url.path.startswith("/api/"):
                    raise Refused(404, "not found")
                self._guard(write)
                body: dict = {}
                if write:
                    length = int(self.headers.get("Content-Length") or 0)
                    if length > 1 << 20:
                        raise Refused(413, "request too large")
                    try:
                        body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
                    except ValueError:
                        raise Refused(400, "the request body is not JSON")
                    if not isinstance(body, dict):
                        raise Refused(400, "the request body must be a JSON object")

                # ---- before any project is open: the start page
                if write and url.path == "/api/open":
                    return self._json(200, desk.open(str(body.get("path") or "")))
                if write and url.path == "/api/close":
                    return self._json(200, desk.close())
                if not write and url.path == "/api/home":
                    return self._json(200, desk.home())
                if not write and url.path == "/api/browse":
                    return self._json(200, desk.browse(query.get("path", "")))
                if write and url.path == "/api/choose":
                    return self._json(200, choose_folder(str(body.get("from") or "")))
                app = desk.app
                if app is None:
                    if not write and url.path == "/api/state":
                        return self._json(200, {"open": False, "version": __version__, "assets": ASSETS})
                    raise Refused(409, "no project is open")

                if write:
                    route = {"/api/sign": app.sign, "/api/decide": app.decide,
                             "/api/read": app.mark_read,
                             "/api/setup": app.setup_draft,
                             "/api/cases/answer": app.answer_case,
                             "/api/verify": lambda _b: app.start_verify(),
                             "/api/mutate": app.start_mutate,
                             "/api/mutate/stop": app.stop_mutate,
                             "/api/workspaces/new": app.workspace_new,
                             "/api/agents/claude": app.agents_claude,
                             "/api/agents/run": app.agents_run,
                             "/api/agents/save": app.agents_save,
                             "/api/agents/delete": app.agents_delete,
                             "/api/agents/preview": app.agents_preview,
                             "/api/agents/tool/plan": app.agents_tool_plan,
                             "/api/agents/tool/install": app.agents_tool_install,
                             "/api/agents/tool/enable": app.agents_tool_enable,
                             "/api/agents/tool/remove": app.agents_tool_remove,
                             "/api/workspaces/check": app.workspace_check,
                             "/api/workspaces/submit": app.workspace_submit,
                             "/api/git/check": app.git_check,
                             "/api/deps/plan": app.deps_plan,
                             "/api/deps/install": app.deps_install,
                             "/api/deps/recheck": app.deps_recheck,
                             "/api/reopen": self._reopen,
                             "/api/proof/open": app.proof_open,
                             "/api/proof/step": app.proof_step,
                             "/api/words/spec": app.words_spec,
                             "/api/words/add": app.words_add,
                             "/api/words/plan": app.words_plan,
                             "/api/words/plan/add": app.words_plan_add,
                             "/api/words/proof": app.words_proof,
                             "/api/proof/save": app.proof_save}.get(url.path)
                    if route is None:
                        raise Refused(404, "not found")
                    return self._json(200, route(body))
                if url.path == "/api/state":
                    st = app.state()
                    # How to start this page again by hand, should it stop answering.
                    st["restart"] = remedy.show(remedy.reopen_command(
                        deps.current_switch() or "<switch>", self.server.server_address[1], app.root, desk.editor))
                    return self._json(200, st)
                if url.path == "/api/environments":
                    return self._json(200, app.environments_view())
                if url.path == "/api/project":
                    return self._json(200, app.project_view())
                if url.path == "/api/env":
                    return self._json(200, app.environment())
                if url.path == "/api/cases":
                    return self._json(200, app.cases_view())
                if url.path == "/api/words":
                    return self._json(200, app.words_view())
                if url.path == "/api/setup":
                    return self._json(200, app.setup_view(query.get("find", "")))
                if url.path == "/api/theorem":
                    return self._json(200, app.theorem(query.get("name", "")))
                if url.path == "/api/item":
                    return self._json(200, app.item(query.get("key", "")))
                if url.path == "/api/reading":
                    return self._json(200, app.reading_marks(query.get("name", "")))
                if url.path == "/api/source":
                    return self._json(200, app.source(query.get("file", ""), query.get("line", "")))
                if url.path == "/api/proposal":
                    return self._json(200, app.proposal(query.get("id", "")))
                if url.path == "/api/deps":
                    return self._json(200, app.deps_view())
                if url.path == "/api/workspaces":
                    return self._json(200, app.workspaces_view())
                if url.path == "/api/ledger":
                    return self._json(200, app.ledger())
                if url.path == "/api/proof/outline":
                    return self._json(200, app.prover.outline())
                if url.path == "/api/proof/context":
                    return self._json(200, app.proof_context(query.get("file", ""),
                                                             query.get("lemma", "")))
                if url.path == "/api/activity":
                    limit = max(1, min(int(query.get("limit", "200") or 200), 2000))
                    return self._json(200, app.activity(limit))
                raise Refused(404, "not found")
            except Refused as exc:
                self._json(exc.status, {"error": str(exc)})
            except (EngineError, ToolError, PolicyError) as exc:
                self._json(409, {"error": str(exc).strip()})
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception as exc:
                self._json(500, {"error": "internal error: %s: %s" % (type(exc).__name__, exc)})

        def do_GET(self):
            self._dispatch(False)

        def do_POST(self):
            self._dispatch(True)

    return Handler


def make_server(root: Optional[Path], port: int, token: Optional[str] = None,
                editor: Optional[str] = None):
    """Returns (server, url). The caller runs server.serve_forever(). `root`
    is the project to start with, or None to start on the page that opens one."""
    token = token or os.environ.get("ROCQ_PACTA_TOKEN") or secrets.token_urlsafe(24)
    desk = Desk(App, editor)
    if root is not None:
        desk.open(str(root), remember=False)
    hosts: List[str] = []
    server = ThreadingHTTPServer(("127.0.0.1", port), _handler(desk, token, hosts))
    server.daemon_threads = True
    actual = server.server_address[1]
    hosts.extend(["127.0.0.1:%d" % actual, "localhost:%d" % actual])
    server.rocq_pacta_desk = desk
    server.rocq_pacta_app = desk.app
    return server, "http://127.0.0.1:%d/#token=%s" % (actual, token)


DEFAULT_PORT = 8765


def listen(root: Optional[Path], port: Optional[int], editor: Optional[str] = None,
           any_port: bool = False):
    """make_server on the wanted port, or on a free one when that is allowed
    and the wanted one is taken."""
    wanted = DEFAULT_PORT if port is None else port
    try:
        return make_server(root, wanted, editor=editor)
    except OSError as exc:
        if not any_port:
            raise ToolError("cannot listen on port %d (%s). Another review desk may be running: "
                            "use that one, or pass --port 0 for a free port."
                            % (wanted, exc.strerror or exc))
        return make_server(root, 0, editor=editor)


def serve(root: Optional[Path], port: Optional[int], open_browser: bool,
          editor: Optional[str] = None, any_port: bool = False, file: Optional[str] = None) -> int:
    """`root`: the project to open, or None to start on the page that opens
    one. `file`: a source file of the project to go to.

    `any_port`: when the port is taken, take a free one instead of failing.
    That is what someone opening a second project, or the same one twice,
    wants; someone who asked for a port by number wants that port."""
    first = root is not None and not (root / ".trust" / "build").is_dir() \
        and (root / POLICY_FILE).is_file()
    server, url = listen(root, port, editor, any_port)
    desk = server.rocq_pacta_desk
    if root is not None:
        desk.recent.add(root, desk.app.coqproject)
    if file:
        url += "&go=" + quote("#/prove?file=" + file, safe="")
    print("rocq-pacta review desk%s" % (" for %s" % root if root is not None else ""))
    print("  %s" % url)
    print("The address carries the key that lets the page sign and approve: keep it to yourself.")
    if root is None:
        print("No project yet: the page asks which one to open.")
    elif first:
        print("First time on this project: it is being compiled, which takes as long as building it.")
        print("The page shows the progress.")
    print("Leave this running while you work. Ctrl-C stops it.", flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        desk.close()
    return 0
