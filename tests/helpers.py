"""Shared by the test modules: a throw-away copy of the example project."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "example"

sys.path.insert(0, str(ROOT))
# Projects that are not set up keep their builds in the person's cache folder:
# the tests use one of their own, never the real one.
if "ROCQ_PACTA_CACHE" not in os.environ:
    _CACHE = tempfile.mkdtemp(prefix="rocq-pacta-test-cache-")
    os.environ["ROCQ_PACTA_CACHE"] = _CACHE
    import atexit
    atexit.register(shutil.rmtree, _CACHE, True)
HAVE_ROCQ = shutil.which("rocq") is not None and shutil.which("dune") is not None

MAIN_THEOREM = """Theorem sort_is_sorting : is_sorting_algorithm sort.
Proof.
  intro l. induction l as [|x l [IHs IHp]]; simpl.
  - split; constructor.
  - split.
    + apply insert_sorted. exact IHs.
    + transitivity (x :: sort l).
      * apply perm_skip. exact IHp.
      * apply insert_perm.
Qed.
"""

SPEC_BODY = "forall l : list nat, Sorted le (f l) /\\ Permutation l (f l)."


class Sandbox:
    def __init__(self, test: unittest.TestCase, examples: bool = False):
        """`examples`: keep theories/Examples.v. Most tests change the spec to
        see what the tool says; the examples would (rightly) stop compiling,
        which is what test_m3 is about and nothing else."""
        self.dir = Path(tempfile.mkdtemp(prefix="rocq-pacta-test-"))
        test.addCleanup(shutil.rmtree, str(self.dir), True)
        self.project = self.dir / "example"
        shutil.copytree(str(EXAMPLE), str(self.project),
                        ignore=shutil.ignore_patterns(".trust", "*.vo", "*.glob", "*.aux"))
        if not examples:
            (self.project / "theories" / "Examples.v").unlink()
            listing = self.project / "_CoqProject"
            listing.write_text(listing.read_text().replace("theories/Examples.v\n", ""))
            policy = self.project / "trust.json"
            data = json.loads(policy.read_text())
            data["agent_paths"].remove("theories/Examples.v")
            policy.write_text(json.dumps(data, indent=2) + "\n")

    def run(self, *args):
        env = dict(os.environ, PYTHONPATH=str(ROOT), NO_COLOR="1")
        proc = subprocess.run([sys.executable, "-m", "rocqpacta"] + list(args)
                              + ["-C", str(self.project)],
                              capture_output=True, text=True, env=env)
        return proc.returncode, proc.stdout + proc.stderr

    def verify(self, *args):
        return self.run("verify", "--skip-rocqchk", *args)

    def sign(self):
        code, out = self.run("sign", "--yes", "--reviewer", "Test Reviewer <reviewer@example.org>")
        assert code == 0, out
        return out

    def trust_hash(self):
        report = self.dir / "report.json"
        self.verify("--allow-unsigned", "--report", str(report))
        return json.loads(report.read_text())["theorems"][0]["trust_hash"]

    def edit(self, name: str, old: str, new: str):
        path = self.project / "theories" / name
        text = path.read_text()
        assert old in text, "%r not found in %s" % (old, name)
        path.write_text(text.replace(old, new))

    def append(self, name: str, text: str):
        path = self.project / "theories" / name
        path.write_text(path.read_text() + text)


WEAK_SPEC = "forall l : list nat, Sorted le (f l)."
WEAK_PROOF = """Theorem sort_is_sorting : is_sorting_algorithm sort.
Proof.
  intro l. induction l as [|x l IHs]; simpl.
  - constructor.
  - apply insert_sorted. exact IHs.
Qed.
"""
CHEAT = """Axiom cheat : forall P : Prop, P.

Theorem sort_is_sorting : is_sorting_algorithm sort.
Proof. apply cheat. Qed.
"""
REVIEWER = ["--reviewer", "Test Reviewer <reviewer@example.org>", "--yes"]


class Agent:
    """An agent's view: a workspace of a signed project."""

    def __init__(self, test: unittest.TestCase, sign: bool = True):
        self.sb = Sandbox(test)
        if sign:
            self.sb.sign()
        code, out = self.sb.run("workspace", "new", "agent1")
        assert code == 0, out
        self.dir = self.sb.project / ".trust" / "workspaces" / "agent1"

    def edit(self, name: str, old: str, new: str):
        path = self.dir / "theories" / name
        text = path.read_text()
        assert old in text, "%r not found in %s" % (old, name)
        path.write_text(text.replace(old, new))

    def submit(self, message: str = "test change"):
        return self.sb.run("submit", "--workspace", "agent1", "-m", message)

    def project_text(self, name: str) -> str:
        return (self.sb.project / "theories" / name).read_text()

    def proposals(self):
        folder = self.sb.project / ".trust" / "proposals"
        return [json.loads(p.read_text()) for p in sorted(folder.glob("p-*.json"))] if folder.is_dir() else []
