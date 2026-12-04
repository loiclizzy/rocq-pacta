"""Writing a proof by hand, step by step.

The person works on the project itself; this module gives them a toplevel to
step through one proof, and writes the finished script back into the file.

The toplevel runs in a shadow copy of the sources (.trust/prove/) so that no
build products land in the project. As everywhere else, what it says is for
the person's convenience only: after a save the project is analysed from
scratch like any other change.
"""

from __future__ import annotations

import re
import threading
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .events import EventLog
from .objects import Store
from .places import trust_dir
from .lint import lint_sources
from .policy import POLICY_FILE, Policy
from .repl import _QUERY, EngineError, ProofEngine
from .sentences import (Proof, Sentence, closing_parts, continue_script, dangling, doc_comment,
                        load, open_braces, outline, scopes, split_sentences, split_steps)
from .toolchain import (CommandLog, Project, ToolError, build_incremental, ensure_gitignore,
                        file_stamp, parse_coqproject, parse_error)

SHADOW = ".trust/prove"     # once the project is set up; see places.trust_dir
_CLOSER = re.compile(r"^(Qed|Defined|Admitted|Abort)\b")
_COUNT = re.compile(r"^(\d+) goals?\b")


def goal_count(goals: Optional[str]) -> Optional[int]:
    """Open goals in a `Show.` answer; None when no proof is open."""
    if goals is None:
        return None
    m = _COUNT.match(goals)
    if m:
        return int(m.group(1))
    return 0  # "No more goals." or "This subproof is complete, ..."


def finished(goals: Optional[str]) -> bool:
    # "No more goals, but there are some goals you gave up" is not finished.
    return goals is not None and goals.strip() == "No more goals."


def closing_word(text: str) -> str:
    """`Qed.`, `Defined.`, ... of the sentence that closes a proof."""
    return text[closing_parts(text)[2]:].strip()


def script_units(sentences: List[Sentence], proof: Proof) -> List[Sentence]:
    """The steps of a proof as they are in the file: its sentences and, when
    closing braces are glued in front of its Qed, those braces as a last step."""
    units = list(sentences[proof.body:proof.end])
    if proof.terminator is not None:
        term = sentences[proof.terminator]
        before, length, _ = closing_parts(term.text)
        if before:
            units.append(Sentence(start=term.start, end=term.start + length,
                                  line_start=term.line_start, line_end=term.line_end,
                                  text=before))
    return units


# After a tactic that changes the proof state, the toplevel prints the goals
# again. The desk shows the goals in a pane of their own, so that print is
# not a message of the step: left in, every step a person types brings up a
# second copy of the goal and the real messages (a warning, what idtac
# printed) are lost in it.
_ECHO = re.compile(r"^(\d+ (?:focused )?goals?\b.*|No more goals\..*|This subproof is complete.*|"
                   r"All the remaining goals are on the shelf\..*)$", re.M)


def own_messages(output: str) -> str:
    """What a step said, without the toplevel's reprint of the goals."""
    for m in _ECHO.finditer(output or ""):
        rest = output[m.start():]
        first = m.group(1)
        # A goal print has the line that separates hypotheses from the
        # conclusion; the one-line forms have nothing after them but hints.
        if "====" in rest or not first[0].isdigit():
            return output[:m.start()].rstrip()
    return (output or "").rstrip()


_REQUIRE = re.compile(r"^(?:From\s+[\w.']+\s+)?Require\b")


class Prover:
    def __init__(self, root: Path, policy=None):
        """`policy`: how to get the project's policy; by default its
        trust.json. A project opened before it is set up passes its own."""
        self.root = root
        self._policy = policy or (lambda: Policy.load(root))
        self.shadow = trust_dir(root) / "prove"     # outside the project until it is set up
        self.store = Store.for_project(root)
        self.engine = ProofEngine(self.shadow)
        self.lock = threading.Lock()
        # state id -> (file, lemma, file prefix as opened, steps typed so far)
        self.trails: Dict[str, Tuple[str, str, Tuple[str, ...], Tuple[str, ...]]] = {}
        self._outlines: Dict[str, Tuple[tuple, dict]] = {}   # file -> (stat, entry)
        # Opening a proof must cost what the proof costs, not what the project
        # costs: whatever was read, checked or hashed is kept until the file
        # it came from changes on disk.
        self._parsed: Optional[tuple] = None                  # stamps, policy, project
        self._synced: Dict[str, Tuple[tuple, Optional[str]]] = {}   # file -> (stamp, lint error)
        self._hashes: Dict[str, tuple] = {}

    def close(self) -> None:
        with self.lock:
            self.engine.close()

    # ---------------------------------------------------------------- setup

    def _project(self) -> Tuple[Policy, Project]:
        stamp = file_stamp(self.root / POLICY_FILE) if (self.root / POLICY_FILE).is_file() else "none"
        cached = self._parsed
        if cached is not None and stamp is not None and cached[0] == stamp:
            project = cached[3]
            listing = self.root / project.coqproject
            # A directory entry can gain files without the project file changing.
            if not project.globbed and listing.is_file() and file_stamp(listing) == cached[1]:
                return cached[2], project
        policy = self._policy()
        project = parse_coqproject(self.root, policy)
        self._parsed = (stamp, file_stamp(self.root / project.coqproject), policy, project)
        self._synced.clear()   # the policy decides what the lint allows
        return policy, project

    def _sync(self) -> Project:
        """Mirror the declared sources into the shadow directory. Files that
        have not changed since the last call are not read again."""
        policy, project = self._project()
        for name in [project.coqproject] + project.files:
            source = self.root / name
            try:
                stamp = file_stamp(source)
            except OSError:
                raise ToolError("%s lists a missing file: %s" % (project.coqproject, name))
            known = self._synced.get(name)
            if known is None or known[0] != stamp:
                data = source.read_bytes()
                problem = None
                if name.endswith(".v"):
                    lint = lint_sources({name: data.decode("utf-8", errors="replace")},
                                        policy.allowed_plugins)
                    if lint["errors"]:
                        first = lint["errors"][0]
                        problem = ("%s:%d: %s is not allowed in sources (%s)"
                                   % (first["file"], first["line"], first["what"], first["why"]))
                target = self.shadow / name
                if not target.is_file() or target.read_bytes() != data:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(data)
                known = self._synced[name] = (stamp, problem)
            if known[1]:
                raise ToolError(known[1])
        for _, directory, _name in project.mappings:
            (self.shadow / directory).mkdir(parents=True, exist_ok=True)
        ensure_gitignore(self.root)
        return project

    def outline(self) -> dict:
        _, project = self._project()
        files = []
        for name in project.files:
            # Splitting a file is the cost here; a file that has not changed
            # on disk is not split again. On a large project this is the
            # difference between a list that appears and one that does not.
            st = (self.root / name).stat()
            stamp = (st.st_mtime_ns, st.st_size)
            cached = self._outlines.get(name)
            if cached is None or cached[0] != stamp:
                sentences = split_sentences((self.root / name).read_text(encoding="utf-8"))
                proofs = [{"name": p.name, "kind": p.kind, "status": p.status,
                           "line": sentences[p.statement].line_start,
                           "steps": p.end - p.body}
                          for p in outline(sentences)]
                cached = (stamp, {"file": name, "module": project.modules[name], "proofs": proofs})
                self._outlines[name] = cached
            files.append(cached[1])
        return {"files": files}

    def context(self, file: str, lemma: str, graph: Optional[dict], audited: List[str]) -> dict:
        """Where a statement sits and what it is for.

        `graph` is the kernel's dependency graph from the last analysis that
        succeeded (None if there is none). With it, "what is this for" has a
        precise answer: the chain of lemmas from an audited theorem down to
        this one."""
        _, project = self._project()
        if file not in project.modules:
            raise ToolError("%s is not a source file of this project" % file)
        text, sentences = load(self.root / file)
        proofs = outline(sentences)
        at = next((i for i, p in enumerate(proofs) if p.name == lemma), None)
        if at is None:
            raise ToolError("no statement with a proof named %s in %s" % (lemma, file))
        proof = proofs[at]
        scope = scopes(sentences)[proof.statement]
        inner = [name for kind, name in scope if kind == "Module"]
        kernel = ".".join([project.modules[file]] + inner + [lemma])
        by_module = {module: path for path, module in project.modules.items()}

        def locate(name: str) -> dict:
            """A kernel name as something to click on, when it is a proof in this project."""
            parts = name.split(".")
            for cut in range(len(parts) - 1, 0, -1):
                path = by_module.get(".".join(parts[:cut]))
                if path is not None:
                    return {"name": name, "file": path, "lemma": parts[-1]}
            return {"name": name, "file": None, "lemma": None}

        out = {
            "file": file, "lemma": lemma, "kind": proof.kind, "status": proof.status,
            "line": sentences[proof.statement].line_start,
            "module": project.modules[file],
            "scope": [{"kind": kind, "name": name} for kind, name in scope],
            "doc": doc_comment(text, sentences, proof.statement),
            "position": at + 1, "of": len(proofs),
            "previous": proofs[at - 1].name if at > 0 else None,
            "next": proofs[at + 1].name if at + 1 < len(proofs) else None,
            "kernel_name": kernel,
            # What the file brings in before this proof: part of the
            # environment the proof is written in.
            "imports": [" ".join(s.text.split()) for s in sentences[:proof.statement]
                        if _REQUIRE.match(s.text.lstrip())][:60],
            "graph": None,
        }
        if graph is None:
            return out
        nodes = graph["nodes"]
        key = "C:" + kernel
        if key not in nodes:
            out["graph"] = {"known": False, "needed_by": [], "used_by": [], "uses": []}
            return out
        # Walk upwards from this lemma; the first time an audited theorem is
        # reached, the path taken is a shortest chain down to the lemma.
        users: Dict[str, List[str]] = {}
        for k, node in nodes.items():
            for used in node["uses"]:
                users.setdefault(used, []).append(k)
        parent: Dict[str, Optional[str]] = {key: None}
        queue = [key]
        while queue:
            k = queue.pop(0)
            for user in sorted(users.get(k, [])):
                if user not in parent:
                    parent[user] = k
                    queue.append(user)
        needed_by = []
        for theorem in audited:
            root_key = "C:" + theorem
            if root_key not in parent or root_key == key:
                continue
            chain, k = [], root_key
            while k is not None:
                chain.append(locate(nodes[k]["name"]))
                k = parent[k]
            needed_by.append({"theorem": theorem, "chain": chain})
        out["graph"] = {
            "known": True,
            "audited": kernel in audited,
            "needed_by": needed_by,
            "used_by": [locate(nodes[k]["name"]) for k in sorted(users.get(key, []))],
            "uses": [locate(nodes[k]["name"]) for k in nodes[key]["uses"] if k in nodes],
        }
        return out

    # ----------------------------------------------------------------- open

    def _find(self, file: str, lemma: str) -> Tuple[List, Proof]:
        _, sentences = load(self.root / file)
        for proof in outline(sentences):
            if proof.name == lemma:
                return sentences, proof
        raise ToolError("no statement with a proof named %s in %s" % (lemma, file))

    def open(self, file: str, lemma: str) -> dict:
        """Stand at the start of the proof of `lemma`, then replay the script
        that is already in the file as far as it goes."""
        with self.lock:
            project = self._sync()
            if file not in project.modules:
                raise ToolError("%s is not a source file of this project" % file)
            built = build_incremental(project, self.shadow, CommandLog(), targets=[file],
                                      skip={file}, stamps=self._hashes, store=self.store)
            if not built.ok:
                where = built.error["file"] or "a dependency"
                raise ToolError("%s does not compile, so %s cannot be opened (line %s):\n%s"
                                % (where, file, built.error["line"], built.error["message"]))
            sentences, proof = self._find(file, lemma)
            try:
                # Fast: admit the Qed-proofs above instead of replaying them.
                state, goals = self.engine.open(project, file, lemma=lemma, skim=True)
            except EngineError:
                # If that did not work, find out with everything replayed whether
                # the file is really broken above this proof.
                state, goals = self.engine.open(project, file, lemma=lemma, skim=False)
            prefix = tuple(s.text for s in sentences[:proof.body])
            self.trails[state.id] = (file, lemma, prefix, ())

            existing = [s.text for s in script_units(sentences, proof)]
            steps: List[dict] = []
            pending: List[str] = []
            error = None
            current = state.id
            for index, text in enumerate(existing):
                try:
                    done = self._advance(current, text, 60)
                except EngineError as exc:
                    error = {"text": text, "message": str(exc).strip()}
                    pending = existing[index:]
                    break
                steps.append(done)
                current = done["state"]
            closer = "Qed."
            if proof.terminator is not None:
                if closing_word(sentences[proof.terminator].text).startswith("Defined"):
                    closer = "Defined."
            return {
                "file": file, "lemma": lemma, "kind": proof.kind, "status": proof.status,
                "line": sentences[proof.statement].line_start,
                "statement": "\n".join(s.text for s in sentences[proof.statement:proof.body]),
                "state": state.id, "goals": goals, "count": goal_count(goals), "braces": 0,
                "steps": steps, "pending": pending, "error": error, "closer": closer,
            }

    # ------------------------------------------------------------- stepping

    def _advance(self, state_id: str, text: str, timeout: int) -> dict:
        file, lemma, prefix, typed = self.trails[state_id]
        new, goals, messages = self.engine.step(state_id, text, timeout=timeout)
        self.trails[new.id] = (file, lemma, prefix, typed + (text,))
        return {"text": text, "state": new.id, "goals": goals, "count": goal_count(goals),
                "braces": open_braces(typed + (text,)), "messages": own_messages(messages)}

    def _known(self, state_id: str) -> None:
        if state_id not in self.trails:
            raise EngineError("this proof session is gone (the server was restarted); open the proof again")

    def step(self, state_id: str, text: str, timeout: int = 30) -> dict:
        """Run what was typed, one sentence at a time. Returns the steps that
        went through and, if one failed, its error and what was left."""
        text = text.strip()
        if text and dangling(text) == "the last sentence does not end with a period":
            text += "."
        problem = dangling(text)
        if problem:
            raise EngineError("not run: %s" % problem)
        parts = split_steps(text)
        if not parts:
            raise EngineError("nothing to run")
        with self.lock:
            self._known(state_id)
            done: List[dict] = []
            current = state_id
            for index, part in enumerate(parts):
                bare = part.lstrip(" \t\n-+*{}")
                if _CLOSER.match(bare):
                    return {"steps": done, "error": {
                        "text": part, "message": "Use Save to close the proof: it checks the "
                                                 "script and writes it to the file."},
                        "rest": " ".join(parts[index:])}
                try:
                    step = self._advance(current, part, timeout)
                except EngineError as exc:
                    return {"steps": done, "error": {"text": part, "message": str(exc).strip()},
                            "rest": " ".join(parts[index:])}
                done.append(step)
                current = step["state"]
            return {"steps": done, "error": None, "rest": ""}

    def query(self, state_id: str, command: str) -> dict:
        with self.lock:
            self._known(state_id)
            return {"output": self.engine.query(state_id, command)}

    @staticmethod
    def is_query(text: str) -> bool:
        return bool(_QUERY.match(text.strip()))

    # ----------------------------------------------------------------- save

    def save(self, state_id: str) -> dict:
        """Close the proof and write the script into the project file.

        Only what changed is written. The steps that were in the file and
        still stand stay as they are, with their layout and the comments
        between them; new steps are laid out to continue them. A proof desk
        that rewrote every proof it touched would bury the real change in
        the diff, and nobody would let it near a shared repository."""
        with self.lock:
            self._known(state_id)
            file, lemma, prefix, typed = self.trails[state_id]
            goals = self.engine.goals(state_id)
            if not finished(goals):
                raise EngineError("there are still open goals; the proof is not finished")
            if open_braces(typed) > 0:
                raise EngineError("the goals are done, but a brace is still open: close it with } first")

            path = self.root / file
            text = path.read_text(encoding="utf-8")
            sentences = split_sentences(text)
            proof = next((p for p in outline(sentences) if p.name == lemma), None)
            if proof is None or tuple(s.text for s in sentences[:proof.body]) != prefix:
                raise EngineError("%s changed on disk above this proof since it was opened; "
                                  "open the proof again" % file)
            closer = "Qed."
            if proof.terminator is not None and \
                    closing_word(sentences[proof.terminator].text).startswith("Defined"):
                closer = "Defined."
            # The kernel has the last word: Qed re-checks the whole term.
            self.engine.step(state_id, closer, timeout=300)

            units = script_units(sentences, proof)
            keep = 0
            while keep < len(units) and keep < len(typed) and units[keep].text == typed[keep]:
                keep += 1
            fresh = list(typed[keep:])

            statement = sentences[proof.statement]
            line_start = text.rfind("\n", 0, statement.start) + 1
            lead = text[line_start:statement.start]
            indent = 0 if lead.strip() else len(lead.expandtabs())
            pad = " " * indent

            kept_end = units[keep - 1].end if keep else sentences[proof.body - 1].end
            term = sentences[proof.terminator] if proof.terminator is not None else None
            if term is not None:
                old_end = term.end
            elif units:
                old_end = units[-1].end
            else:
                old_end = kept_end
            if keep == len(units) and not fresh and term is not None:
                # The script stands as it is: only the closing word may differ.
                word = term.start + closing_parts(term.text)[2]
                tail = text[kept_end:word] + closer
            else:
                laid = continue_script(text, indent, units[:keep], fresh)
                tail = ("\n" + laid if laid else "") + "\n" + pad + closer
            head_end = statement.end
            head = "" if proof.body - 1 > proof.statement else "\n" + pad + "Proof."
            new_text = (text[:head_end] + head + text[head_end:kept_end] + tail + text[old_end:])
            if new_text != text:
                path.write_text(new_text, encoding="utf-8")
            line = text.count("\n", 0, statement.start) + 1
            EventLog(self.root).append("human", "proof_saved", {
                "file": file, "lemma": lemma, "steps": len(typed), "closer": closer, "via": "web"})
            return {"ok": True, "file": file, "lemma": lemma, "line": line, "steps": len(typed),
                    "kept": keep, "written": len(fresh), "changed": new_text != text,
                    "script": new_text[head_end:len(new_text) - (len(text) - old_end)].strip("\n"),
                    "closer": closer}

    def check_text(self, file: str, text: str, timeout: int = 120, skim: bool = True) -> Optional[str]:
        """What Rocq says to `file` if it read `text`; None when it compiles.
        Asked in the shadow copy, so nothing in the project is touched: the
        file's own dependencies are built first, then `text` is compiled
        from outside the tree with the proofs it does not need left out."""
        import subprocess
        import tempfile
        from .cases import _skim
        with self.lock:
            project = self._sync()
            if file not in project.files:
                raise ToolError("%s is not one of the project's sources" % file)
            built = build_incremental(project, self.shadow, CommandLog(), targets=[file],
                                      stamps=self._hashes, store=self.store)
            if not built.ok:
                error = built.error or {}
                raise ToolError("%s does not compile as it is, so nothing can be added to it yet: %s"
                                % (file, (error.get("message") or error.get("text") or "").strip()[:400]))
            with tempfile.TemporaryDirectory(prefix="rocq-pacta-draft-") as tmp:
                sheet = Path(tmp) / "RocqPactaDraft.v"
                sheet.write_text(_skim(text) if skim else text, encoding="utf-8")
                try:
                    proc = subprocess.run(["rocq", "compile", "-q"] + project.load_args + project.extra_args + [str(sheet)],
                                          cwd=str(self.shadow), capture_output=True, text=True, timeout=timeout)
                except subprocess.TimeoutExpired:
                    return "Rocq did not finish within %d seconds" % timeout
                except OSError as exc:
                    raise ToolError("rocq could not be run: %s" % exc)
            if proc.returncode == 0:
                return None
            said = (proc.stderr or proc.stdout or "").strip()
            return said.replace(str(sheet), file)[-1500:] or "Rocq refused it and said nothing"

    def check_file(self, file: str) -> Optional[dict]:
        """Compile `file` in the shadow copy; None when it goes through."""
        with self.lock:
            project = self._sync()
            built = build_incremental(project, self.shadow, CommandLog(), targets=[file],
                                      stamps=self._hashes, store=self.store)
            return None if built.ok else built.error


__all__ = ["Prover", "goal_count", "finished", "parse_error"]
