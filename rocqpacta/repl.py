"""Proof states an agent can step, fork and return to.

A state is identified by how it is reached: a prefix of a file followed by a
list of steps. One `rocq top` process does the work; to visit a state the
engine backtracks to the longest prefix the process and the state have in
common (`BackTo`) and replays the rest. To the caller every state handle stays
valid for the whole session, so trying three tactics from the same state is
three calls with the same handle.

Nothing here decides trust. The process runs in the agent's workspace and
its verdicts are advisory: what counts is the clean rebuild at submit time.
"""

from __future__ import annotations

import os
import re
import select
import subprocess
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .lint import strip_comments
from .sentences import (dangling, load, prefix_into_proof, prefix_until_line, skim_prefix,
                        split_sentences)
from .toolchain import Project

_PROMPT = re.compile(r"<prompt>[^<]*? < (\d+) \|[^<]*?\| \d+ < </prompt>")
_TAGS = re.compile(r"</?(infomsg|warning)>")
_FAILED = re.compile(r"(?m)^(Error:|Anomaly)")
_GOAL_ID = re.compile(r" \(ID \d+\)")

# Commands that move the toplevel's own cursor, leave it, or touch files.
# The engine owns navigation; an agent has no use for the rest in a proof.
_DENIED = re.compile(
    r"^(BackTo|Back|Backtrack|Reset|Undo|Restart|Abort|Quit|Drop|Redirect|Load|Cd|"
    r"Extraction|Recursive\s+Extraction|Separate\s+Extraction|Declare\s+ML|"
    r"Add\s+(Rec\s+)?(LoadPath|ML\s+Path)|Set\s+Default\s+Timeout|Unset\s+Default\s+Timeout)\b")
_QUERY = re.compile(r"^(Search|SearchPattern|SearchRewrite|Check|Print|About|Locate|Compute|Eval|Show)\b")

MAX_OUTPUT = 20000


class EngineError(Exception):
    """Something the agent should read and react to."""


class _Dead(Exception):
    pass


def _clip(text: str) -> str:
    if len(text) <= MAX_OUTPUT:
        return text
    return text[:MAX_OUTPUT] + "\n... [output truncated, %d more characters]" % (len(text) - MAX_OUTPUT)


def check_commands(text: str, query: bool = False) -> None:
    """Refuse text that would desynchronise the engine or reach outside."""
    problem = dangling(text)
    if problem:
        raise EngineError("not sent: %s" % problem)
    sentences = split_sentences(text)
    if not sentences:
        # A closing brace (or a bullet) on its own is a step: it takes no period.
        if strip_comments(text).strip() and not strip_comments(text).strip(" \t\n{}-+*"):
            return
        raise EngineError("not sent: nothing to run")
    for s in sentences:
        head = strip_comments(s.text).lstrip(" \t\n-+*{}")
        if _DENIED.match(head):
            raise EngineError("not allowed here: %s" % head.split(".")[0][:60])
        if query and not _QUERY.match(head):
            raise EngineError("queries are limited to Search, SearchPattern, SearchRewrite, "
                              "Check, Print, About, Locate, Compute, Eval and Show")


class RocqTop:
    """One `rocq top -emacs` process, driven sentence by sentence."""

    def __init__(self, cwd: Path, args: List[str], topfile: str):
        self.proc = subprocess.Popen(
            ["rocq", "top", "-emacs", "-q"] + args + ["-topfile", topfile],
            cwd=str(cwd), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, bufsize=0)
        self._buf = b""
        self._count = 0
        self._nonce = uuid.uuid4().hex[:8]
        banner = self._read_until(b"</prompt>", 60)
        self.state = self._last_state(banner)

    @property
    def alive(self) -> bool:
        return self.proc.poll() is None

    def close(self) -> None:
        if self.alive:
            self.proc.kill()
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass
        for stream in (self.proc.stdin, self.proc.stdout):
            try:
                stream.close()
            except OSError:
                pass

    def _read_until(self, marker: bytes, timeout: float, then: Optional[bytes] = None) -> str:
        """Read up to and including `marker` (and then the next `then`)."""
        deadline = time.time() + timeout
        fd = self.proc.stdout.fileno()
        while True:
            i = self._buf.find(marker)
            if i >= 0:
                end = i + len(marker)
                if then is not None:
                    j = self._buf.find(then, end)
                    end = j + len(then) if j >= 0 else -1
                if end >= 0:
                    out, self._buf = self._buf[:end], self._buf[end:]
                    return out.decode("utf-8", errors="replace")
            remaining = deadline - time.time()
            if remaining <= 0:
                self.close()
                raise _Dead("timed out")
            ready, _, _ = select.select([fd], [], [], remaining)
            if not ready:
                continue
            chunk = os.read(fd, 65536)
            if not chunk:
                self.close()
                raise _Dead("the toplevel exited")
            self._buf += chunk

    @staticmethod
    def _last_state(text: str) -> int:
        found = _PROMPT.findall(text)
        if not found:
            raise _Dead("no prompt in the toplevel's output")
        return int(found[-1])

    def run(self, text: str, timeout: float) -> Tuple[bool, str]:
        """Run whole sentences. Returns (succeeded, output). A sentence that
        fails does not stop the ones after it; the caller rolls back."""
        self._count += 1
        marker = "rocq_pacta_sync_%s_%d" % (self._nonce, self._count)
        try:
            self.proc.stdin.write((text.rstrip() + "\nLocate %s.\n" % marker).encode("utf-8"))
            self.proc.stdin.flush()
        except (BrokenPipeError, OSError):
            self.close()
            raise _Dead("the toplevel exited")
        echo = "No object of basename " + marker
        raw = self._read_until(echo.encode(), timeout, then=b"</prompt>")
        head, _, tail = raw.partition(echo)
        self.state = self._last_state(tail)
        output = _TAGS.sub("", _PROMPT.sub("", head))
        output = re.sub(r"\n{3,}", "\n\n", output).strip()
        return (_FAILED.search(output) is None, output)


@dataclass
class State:
    id: str
    file: str
    texts: Tuple[str, ...]   # file sentences, then steps
    prefix: int              # how many of them come from the file
    line: int                # line of the file the prefix ends on
    lines: Tuple[int, ...] = ()  # where each prefix text starts in the file


class ProofEngine:
    def __init__(self, workdir: Path):
        self.workdir = workdir
        self.states: Dict[str, State] = {}
        self._top: Optional[RocqTop] = None
        self._file: Optional[str] = None
        self._args: List[str] = []
        self._initial = 0
        self._trail: List[Tuple[str, int]] = []   # (text, toplevel state after it)

    def close(self) -> None:
        if self._top is not None:
            self._top.close()
        self._top = None
        self._trail = []

    # ------------------------------------------------------------ navigation

    def _start(self, file: str) -> None:
        self.close()
        self._top = RocqTop(self.workdir, self._args, file)
        self._file = file
        self._initial = self._top.state
        self._trail = []

    def _rewind(self, keep: int) -> None:
        """Drop everything after the first `keep` trail entries."""
        if keep >= len(self._trail):
            return
        target = self._trail[keep - 1][1] if keep > 0 else self._initial
        ok, _ = self._top.run("BackTo %d." % target, 60)
        if not ok:
            raise _Dead("could not backtrack")
        del self._trail[keep:]

    def _goto(self, state: State) -> None:
        texts = state.texts
        for attempt in (1, 2):
            try:
                if self._top is None or not self._top.alive or self._file != state.file:
                    self._start(state.file)
                common = 0
                while (common < len(self._trail) and common < len(texts)
                       and self._trail[common][0] == texts[common]):
                    common += 1
                self._rewind(common)
                for index in range(common, len(texts)):
                    ok, output = self._top.run(texts[index], 900)
                    if not ok:
                        self._rewind(len(self._trail))
                        self._top.run("BackTo %d." % (self._trail[-1][1] if self._trail
                                                       else self._initial), 60)
                        raise EngineError(self._replay_failure(state, index, output))
                    self._trail.append((texts[index], self._top.state))
                return
            except _Dead as exc:
                self.close()
                if attempt == 2:
                    raise EngineError("the proof engine stopped (%s) and could not be restarted" % exc)

    def _replay_failure(self, state: State, index: int, output: str) -> str:
        if index < state.prefix:
            line = state.lines[index] if index < len(state.lines) else "?"
            return ("%s does not check up to the requested position; first problem at line %s:\n%s"
                    % (state.file, line, _clip(output)))
        return "replaying an earlier step failed (did the file change?):\n%s" % _clip(output)

    def _new_state(self, file: str, texts: Tuple[str, ...], prefix: int, line: int,
                   lines: Tuple[int, ...] = ()) -> State:
        state = State("s%d" % (len(self.states) + 1), file, texts, prefix, line, lines)
        self.states[state.id] = state
        return state

    def _get(self, state_id: str) -> State:
        try:
            return self.states[state_id]
        except KeyError:
            raise EngineError("unknown state %r (states do not survive a server restart; "
                              "open the proof again)" % state_id)

    def _show(self) -> Optional[str]:
        ok, output = self._top.run("Show.", 60)
        if not ok:
            return None
        return _GOAL_ID.sub("", output).strip() or "No more goals."

    # --------------------------------------------------------------- actions

    def open(self, project: Project, file: str, lemma: Optional[str] = None,
             line: Optional[int] = None, skim: bool = False) -> Tuple[State, Optional[str]]:
        """State after the statement of `lemma` (inside its proof), or after
        the last sentence that ends on or before `line`. With `skim`, earlier
        proofs are admitted instead of replayed (see skim_prefix)."""
        path = self.workdir / file
        if file not in project.modules or not path.is_file():
            raise EngineError("%s is not a source file of this project" % file)
        args = project.load_args + project.extra_args
        if args != self._args:
            self.close()
            self._args = args
        _, sentences = load(path)
        if lemma is not None:
            count = prefix_into_proof(sentences, lemma)
            if count is None:
                raise EngineError("no statement named %s in %s" % (lemma, file))
        elif line is not None:
            count = prefix_until_line(sentences, line)
        else:
            raise EngineError("give either 'lemma' or 'line'")
        if skim:
            skimmed, where = skim_prefix(sentences, count)
            texts, lines = tuple(skimmed), tuple(where)
        else:
            texts = tuple(s.text for s in sentences[:count])
            lines = tuple(s.line_start for s in sentences[:count])
        state = self._new_state(file, texts, len(texts),
                                sentences[count - 1].line_end if count else 0, lines)
        try:
            self._goto(state)
        except EngineError:
            del self.states[state.id]
            raise
        return state, self._show()

    def goals(self, state_id: str) -> Optional[str]:
        state = self._get(state_id)
        self._goto(state)
        return self._show()

    def step(self, state_id: str, tactic: str, timeout: int = 30) -> Tuple[State, Optional[str], str]:
        """Run `tactic` (one or more sentences) in the given state. On success
        returns the new state, its goals and any messages; on failure raises
        and leaves every state as it was."""
        state = self._get(state_id)
        text = tactic.strip()
        if text and dangling(text) == "the last sentence does not end with a period":
            text += "."
        check_commands(text)
        timeout = max(1, min(int(timeout), 600))
        wrapped = "Set Default Timeout %d.\n%s\nUnset Default Timeout." % (timeout, text)
        self._goto(state)
        keep = len(self._trail)
        try:
            ok, output = self._top.run(wrapped, timeout + 20)
        except _Dead as exc:
            self.close()
            raise EngineError("the step did not return (%s); the engine was restarted and "
                              "the state is unchanged" % exc)
        if not ok:
            # Earlier sentences of the chunk may have gone through: undo them.
            try:
                self._top.run("BackTo %d." % (self._trail[-1][1] if self._trail else self._initial), 60)
            except _Dead:
                self.close()
            del self._trail[keep:]
            raise EngineError(_clip(output))
        self._trail.append((wrapped, self._top.state))
        new = self._new_state(state.file, state.texts + (wrapped,), state.prefix, state.line,
                              state.lines)
        return new, self._show(), _clip(output)

    def query(self, state_id: str, command: str, timeout: int = 30) -> str:
        state = self._get(state_id)
        text = command.strip()
        if text and dangling(text) == "the last sentence does not end with a period":
            text += "."
        check_commands(text, query=True)
        timeout = max(1, min(int(timeout), 600))
        self._goto(state)
        keep_state = self._trail[-1][1] if self._trail else self._initial
        try:
            ok, output = self._top.run(
                "Set Default Timeout %d.\n%s\nUnset Default Timeout." % (timeout, text), timeout + 20)
            # Queries leave no trace: return to where the state really is.
            self._top.run("BackTo %d." % keep_state, 60)
        except _Dead as exc:
            self.close()
            raise EngineError("the query did not return (%s)" % exc)
        if not ok:
            raise EngineError(_clip(output))
        output = _GOAL_ID.sub("", output)
        if len(output) > 8000:
            output = output[:8000] + ("\n... [%d more characters; narrow the query]"
                                      % (len(output) - 8000))
        return output or "(no output)"
