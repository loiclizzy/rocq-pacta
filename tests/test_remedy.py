"""Every failure comes with something to do: which opam switch fits a
project, and the steps a failed build is reported with. Runs on a folder
made for the test: two pretend opam switches and a project."""

import os
import tempfile
import time
import unittest
from pathlib import Path

from helpers import Sandbox
from test_deps import setenv
from test_web import Web
from rocqpacta import remedy
from rocqpacta.toolchain import Project

V91 = b"Coq!\x00\x01\x5f\xf4"
V92 = b"Coq!\x00\x01\x60\xbb"


def make_switch(opam: Path, name: str, rocq: str, magic: bytes, libraries=(), dune=True) -> Path:
    prefix = opam / name
    (prefix / "bin").mkdir(parents=True)
    (prefix / "bin" / "rocq").write_text("#!/bin/sh\n")
    init = prefix / "lib" / "coq" / "theories" / "Init"
    init.mkdir(parents=True)
    (init / "Prelude.vo").write_bytes(magic + b"\x00" * 8)
    for lib in libraries:
        folder = prefix / "lib" / "coq" / "user-contrib" / lib
        folder.mkdir(parents=True)
        (folder / "Thing.vo").write_bytes(magic)
    installed = ['"rocq-core.%s"' % rocq] + (['"dune.3.20.0"'] if dune else [])
    state = prefix / ".opam-switch" / "switch-state"
    state.parent.mkdir(parents=True)
    state.write_text('opam-version: "2.0"\ninstalled: [\n  %s\n]\n' % "\n  ".join(installed))
    return prefix


class Switches(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, str(self.dir), True)
        self.opam = self.dir / "opam"
        self.old = make_switch(self.opam, "old91", "9.1.0", V91, ["Lib"])
        self.new = make_switch(self.opam, "new92", "9.2.0", V92, ["Lib"])
        make_switch(self.opam, "bare92", "9.2.0", V92, [])
        make_switch(self.opam, "ancient", "8.20.0", b"Coq!\x00\x01\x3a\x98", ["Lib"])
        setenv(self, OPAMROOT=str(self.opam), OPAM_SWITCH_PREFIX=str(self.new))
        self.root = self.dir / "proj"
        self.root.mkdir()
        (self.root / "A.v").write_text("From Lib Require Import Thing.\n")
        self.project = Project(root=self.root, coqproject="_CoqProject", mappings=[("-Q", ".", "P")], extra_args=[], files=["A.v"], modules={"A.v": "P.A"})

    def test_the_switch_the_project_was_built_with_comes_first(self):
        (self.root / "CoqMakefile.conf").write_text("COQMF_COQLIB=%s/lib/coq/\n" % self.old)
        (self.root / "A.vo").write_bytes(V91 + b"\x00")
        envs = remedy.environments(self.root, self.project)
        first = envs[0]
        self.assertEqual(first["switch"], "old91")
        self.assertEqual(len(first["evidence"]), 2, first)
        by = {e["switch"]: e for e in envs}
        self.assertTrue(by["new92"]["current"])
        self.assertEqual(by["bare92"]["missing"], ["Lib.Thing"])
        self.assertFalse(by["ancient"]["runs"])
        self.assertIn("supports Rocq", by["ancient"]["why_not"])

    def test_a_compile_error_offers_the_right_switch_and_the_source(self):
        (self.root / "A.vo").write_bytes(V91 + b"\x00")
        error = "A.v does not compile (line 3):\nError: Cannot apply lemma x"
        pr = remedy.build_problem(error, self.root, self.project, [])
        self.assertEqual((pr["kind"], pr["file"], pr["line"]), ("compile", "A.v", "3"))
        steps = [s["do"] for s in pr["steps"]]
        self.assertEqual(steps[0], "reopen")
        self.assertEqual(pr["steps"][0]["switch"], "old91")
        self.assertIn("source", steps)
        self.assertEqual(steps[-1], "rebuild")

    def test_no_switch_is_put_forward_without_a_sign_for_it(self):
        error = "A.v does not compile (line 3):\nError: oops"
        pr = remedy.build_problem(error, self.root, self.project, [])
        steps = [s["do"] for s in pr["steps"]]
        self.assertNotIn("reopen", steps)
        self.assertEqual(steps, ["source", "switches", "rebuild"])

    def test_every_kind_of_failure_has_a_step(self):
        for error in ["internal error: KeyError: x", "trust.json is not valid JSON", "no _CoqProject in /x",
                      "'rocq' not found on PATH", "something nobody foresaw"]:
            pr = remedy.build_problem(error, self.root, self.project, [])
            self.assertTrue(pr["steps"], error)
            self.assertEqual(pr["steps"][-1]["do"], "rebuild", error)

    def test_the_command_that_reopens_the_page(self):
        argv = remedy.reopen_command("old91", 8765, self.root, None)
        self.assertEqual(argv[:4], ["opam", "exec", "--switch=old91", "--"])
        self.assertEqual(argv[-3:], ["--port", "8765", str(self.root)])


class Page(unittest.TestCase):
    def setUp(self):
        self.sb = Sandbox(self)
        setenv(self, OPAMROOT=str(self.sb.dir / "opam"), ROCQ_PACTA_CACHE=str(self.sb.dir / "cache"))
        (self.sb.dir / "opam").mkdir()
        self.web = Web(self, self.sb.project)

    def test_a_failed_build_says_what_to_do(self):
        spec = self.sb.project / "theories" / "Sort.v"
        spec.write_text(spec.read_text() + "\nLemma broken : False.\nProof. exact I. Qed.\n")
        for _ in range(600):
            st = self.web.request("/api/state")[1]
            if st["build"]["status"] == "error":
                break
            time.sleep(0.1)
        problem = st["build"]["problem"]
        self.assertEqual(problem["kind"], "compile")
        self.assertTrue(problem["file"].endswith("Sort.v"))
        self.assertIn("source", [s["do"] for s in problem["steps"]])
        self.assertIn("--port", st["restart"])

    def test_reopening_in_a_switch_that_is_not_there_is_refused(self):
        status, body = self.web.request("/api/reopen", {"switch": "nowhere"})
        self.assertEqual(status, 409)
        self.assertIn("nowhere", body["error"])


if __name__ == "__main__":
    unittest.main()
