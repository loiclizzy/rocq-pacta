"""Getting a project open: what someone meets before they know the tool.

Most of this needs no Rocq: the first commands a newcomer types must answer
at once, and say what to type next, before anything is compiled.
"""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from helpers import EXAMPLE, HAVE_ROCQ, ROOT

from rocqpacta import start
from rocqpacta.toolchain import ToolError


def run(*args, cwd):
    env = dict(os.environ, PYTHONPATH=str(ROOT), NO_COLOR="1")
    proc = subprocess.run([sys.executable, "-m", "rocqpacta"] + list(args), cwd=str(cwd),
                          capture_output=True, text=True, env=env)
    return proc.returncode, proc.stdout + proc.stderr


class Folder:
    """A scratch folder, with or without a Rocq project in it."""

    def __init__(self, test: unittest.TestCase, example: bool = False, policy: bool = False):
        self.dir = Path(tempfile.mkdtemp(prefix="rocq-pacta-start-")).resolve()
        test.addCleanup(shutil.rmtree, str(self.dir), True)
        if example:
            keep = shutil.ignore_patterns(".trust", "*.vo", "*.glob", "*.aux",
                                          *([] if policy else ["trust.json"]))
            shutil.copytree(str(EXAMPLE), str(self.dir / "p"), ignore=keep)
            self.dir = self.dir / "p"

    def write(self, name: str, text: str) -> None:
        path = self.dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


class Start(unittest.TestCase):
    def test_typing_only_the_name_says_what_to_type_next(self):
        # Nowhere: how to open a project, and never an error.
        code, out = run(cwd=Folder(self).dir)
        self.assertEqual(code, 0, out)
        self.assertIn("rocq-pacta open PATH", out)
        self.assertIn("choose a project or a .v file in your browser", out)
        self.assertIn("rocq-pacta init", out)

        # In a Rocq project that is not set up: the one missing step.
        code, out = run(cwd=Folder(self, example=True).dir)
        self.assertEqual(code, 0, out)
        self.assertIn("not set up for rocq-pacta yet", out)
        self.assertIn("rocq-pacta init", out)

        # Anywhere inside a project that is set up: the project, and how to open it.
        project = Folder(self, example=True, policy=True).dir
        code, out = run(cwd=project / "theories")
        self.assertEqual(code, 0, out)
        self.assertIn(str(project), out)
        self.assertIn("1 audited theorem", out)
        self.assertIn("rocq-pacta open", out)

    def test_a_command_run_where_there_is_no_project_says_how_to_get_one(self):
        folder = Folder(self, example=True).dir
        # (Not "open": that opens the project as it is, set up or not.)
        for command in (["status"], ["show"], ["serve", "--port", "0"]):
            code, out = run(*command, cwd=folder)
            self.assertEqual(code, 2, out)
            self.assertIn("rocq-pacta init", out)
            self.assertNotIn("Traceback", out)

    @unittest.skipUnless(HAVE_ROCQ, "rocq and dune are required")
    def test_open_says_what_is_wrong_with_a_path_it_cannot_open(self):
        folder = Folder(self, example=True).dir
        code, out = run("open", str(folder / "nowhere"), cwd=folder)
        self.assertEqual(code, 2, out)
        self.assertIn("does not exist", out)
        code, out = run("open", str(folder / "_CoqProject"), cwd=folder)
        self.assertEqual(code, 2, out)
        self.assertIn("not a Rocq source file", out)

    def test_the_project_is_found_from_any_folder_inside_it(self):
        project = Folder(self, example=True, policy=True).dir
        self.assertEqual(start.find_root(project / "theories"), project)
        self.assertEqual(start.find_root(project), project)
        self.assertIsNone(start.find_root(Folder(self).dir))

    def test_init_lists_the_theorems_and_writes_nothing_until_one_is_named(self):
        folder = Folder(self, example=True).dir
        code, out = run("init", cwd=folder)
        self.assertEqual(code, 0, out)
        self.assertIn("sort_correct", out)
        self.assertIn("theories/Check.v", out)
        self.assertIn("rocq-pacta init NAME", out)
        self.assertFalse((folder / "trust.json").exists())

        code, out = run("init", "--find", "INSERT", cwd=folder)
        self.assertEqual(code, 0, out)
        self.assertIn("insert_sorted", out)
        self.assertNotIn("sort_correct", out)

        # A name that is nearly right: say which one was meant, write nothing.
        code, out = run("init", "sort_corect", cwd=folder)
        self.assertEqual(code, 2, out)
        self.assertIn("Example.Check.sort_correct", out)
        self.assertFalse((folder / "trust.json").exists())

    def test_init_offers_the_theorems_nothing_else_uses(self):
        folder = Folder(self).dir
        (folder / "_CoqProject").write_text("-Q theories Demo\ntheories/A.v\ntheories/B.v\n")
        (folder / "theories").mkdir()
        (folder / "theories" / "A.v").write_text(
            "Theorem helper : True. Proof. exact I. Qed.\n"
            "Theorem main : True /\\ True. Proof. split; apply helper. Qed.\n")
        # B states a result of the same name for another model; nothing uses either.
        (folder / "theories" / "B.v").write_text(
            "(* helper is mentioned here only in a comment *)\n"
            "Theorem main : True. Proof. exact I. Qed.\n")
        seen = start.survey(folder, "_CoqProject")
        self.assertEqual(seen["unused"], {"Demo.A.main", "Demo.B.main"})
        self.assertEqual([s["name"] for s in start.likely_results(seen)], ["Demo.A.main", "Demo.B.main"])
        code, out = run("init", cwd=folder)
        self.assertIn("Theorems that no other statement uses", out)
        self.assertNotIn("helper", out.split("Theorems that")[1].split("rocq-pacta init NAME")[0])

    def test_a_library_partly_kept_in_the_project_is_still_a_library(self):
        folder = Folder(self).dir
        (folder / "_CoqProject").write_text("-Q vendor/zify mathcomp.zify\n-Q theories Demo\n"
                                            "vendor/zify/Z.v\ntheories/A.v\n")
        (folder / "vendor" / "zify").mkdir(parents=True)
        (folder / "vendor" / "zify" / "Z.v").write_text("Definition z := 0.\n")
        (folder / "theories").mkdir()
        (folder / "theories" / "A.v").write_text(
            "From mathcomp Require Import ssreflect.\nFrom Demo Require Import A.\n"
            "Theorem t : True. Proof. exact I. Qed.\n")
        libraries = start.survey(folder, "_CoqProject")["libraries"]
        self.assertIn("mathcomp", libraries)
        self.assertNotIn("Demo", libraries)

    def test_init_writes_a_policy_that_opens(self):
        folder = Folder(self, example=True).dir
        code, out = run("init", "sort_correct", cwd=folder)
        self.assertEqual(code, 0, out)
        self.assertIn("Next:  rocq-pacta open", out)
        policy = json.loads((folder / "trust.json").read_text())
        self.assertEqual(policy["theorems"], ["Example.Check.sort_correct"])
        # The file the theorem is stated in is the person's from the start.
        self.assertEqual(policy["spec_modules"], ["Example.Check"])
        self.assertEqual(policy["trusted_libraries"], ["Corelib", "Stdlib"])
        self.assertEqual(policy["coqproject"], "_CoqProject")

        # It is never written over.
        before = (folder / "trust.json").read_bytes()
        code, out = run("init", "sort_is_sorting", cwd=folder)
        self.assertEqual(code, 2, out)
        self.assertIn("already set up", out)
        self.assertEqual((folder / "trust.json").read_bytes(), before)

    def test_audit_adds_and_removes_theorems_and_keeps_the_rest_of_the_file(self):
        folder = Folder(self, example=True).dir
        self.assertEqual(run("init", "sort_correct", cwd=folder)[0], 0)
        policy = json.loads((folder / "trust.json").read_text())
        policy["agent_paths"] = ["theories/Sort*.v"]     # written by hand: it stays
        (folder / "trust.json").write_text(json.dumps(policy, indent=2) + "\n")

        code, out = run("audit", "add", "sort_is_sorting", cwd=folder)
        self.assertEqual(code, 0, out)
        now = json.loads((folder / "trust.json").read_text())
        self.assertEqual(now["theorems"], ["Example.Check.sort_correct", "Example.SortProofs.sort_is_sorting"])
        self.assertEqual(now["spec_modules"], ["Example.Check", "Example.SortProofs"])
        self.assertEqual(now["agent_paths"], ["theories/Sort*.v"])
        self.assertEqual(list(now), list(policy))

        # Taking one out leaves the spec as it was; the last one cannot go.
        self.assertEqual(run("audit", "remove", "sort_correct", cwd=folder)[0], 0)
        now = json.loads((folder / "trust.json").read_text())
        self.assertEqual(now["theorems"], ["Example.SortProofs.sort_is_sorting"])
        self.assertEqual(now["spec_modules"], ["Example.Check", "Example.SortProofs"])
        before = (folder / "trust.json").read_bytes()
        self.assertEqual(run("audit", "remove", "sort_is_sorting", cwd=folder)[0], 2)
        self.assertEqual(run("audit", "add", "no_such_theorem", cwd=folder)[0], 2)
        self.assertEqual((folder / "trust.json").read_bytes(), before)

        # A change is written only over the text it was made from.
        data, base = start.current(folder)
        changed, _ = start.change(data, data["theorems"] + ["Example.Check.sort_correct"],
                                  start.survey(folder, "_CoqProject"))
        (folder / "trust.json").write_text((folder / "trust.json").read_text() + " ")
        with self.assertRaises(ToolError):
            start.rewrite(folder, changed, base)

    @unittest.skipUnless(HAVE_ROCQ, "rocq and dune are required")
    def test_what_init_wrote_is_enough_to_review(self):
        folder = Folder(self, example=True).dir
        code, out = run("init", "sort_correct", cwd=folder)
        self.assertEqual(code, 0, out)
        code, out = run("status", cwd=folder / "theories")     # from inside the project
        self.assertEqual(code, 0, out)
        self.assertIn("Example.Check.sort_correct", out)
        self.assertIn("proved", out)
        self.assertNotIn("NOT PROVED", out)

    def test_init_takes_over_what_the_project_needs_but_not_what_changes_the_logic(self):
        folder = Folder(self)
        folder.write("_CoqProject", "-Q src Mine\n-arg -w -arg -notation-overridden\n"
                                    '-arg "-type-in-type"\nsrc\n')
        folder.write("src/A.v", 'From mathcomp Require Import ssreflect.\n'
                                'From Coq Require Import List.\n'
                                'From Mine Require Import B.\n'
                                '(* From Hidden Require Import X. *)\n'
                                'Declare ML Module "evil".\n'
                                'Module Inner.\n'
                                'Theorem main : True.\nProof. exact I. Qed.\n'
                                'End Inner.\n'
                                'Module Type Sig.\n'
                                'Lemma no_name_of_its_own : True.\nProof. exact I. Qed.\n'
                                'End Sig.\n')
        folder.write("src/B.v", "Lemma helper : True.\nProof. exact I. Qed.\n")
        code, out = run("init", cwd=folder.dir)
        self.assertEqual(code, 0, out)
        self.assertIn("2 theorems and lemmas", out)       # not the one inside the module type
        code, out = run("init", "main", cwd=folder.dir)
        self.assertEqual(code, 0, out)
        policy = json.loads((folder.dir / "trust.json").read_text())
        self.assertEqual(policy["theorems"], ["Mine.A.Inner.main"])
        self.assertEqual(policy["spec_modules"], ["Mine.A"])
        # An installed library the sources import is taken on trust; the
        # project's own name, an old name of the standard library and a name
        # in a comment are not libraries to add.
        self.assertEqual(policy["trusted_libraries"], ["Corelib", "Stdlib", "mathcomp"])
        self.assertEqual(policy["allowed_rocq_args"], ["-w", "-notation-overridden"])
        self.assertIn("-type-in-type, which changes the logic", out)
        self.assertIn("evil", out)
        self.assertNotIn("allowed_plugins", policy)

    def test_init_says_what_is_missing_when_there_is_no_project_file(self):
        code, out = run("init", cwd=Folder(self).dir)
        self.assertEqual(code, 2, out)
        self.assertIn("has no _CoqProject", out)
        self.assertIn("-Q theories MyLib", out)

    def test_a_second_review_desk_takes_another_port(self):
        from rocqpacta.web import listen
        project = Folder(self, example=True, policy=True).dir
        taken = socket.socket()
        self.addCleanup(taken.close)
        taken.bind(("127.0.0.1", 0))
        taken.listen(1)
        port = taken.getsockname()[1]
        # Asked for by number: that port or nothing.
        with self.assertRaises(ToolError) as refused:
            listen(project, port, any_port=False)
        self.assertIn("--port 0", str(refused.exception))
        # Opened without saying which: any port will do.
        server, url = listen(project, port, any_port=True)
        self.addCleanup(server.server_close)
        self.addCleanup(server.rocq_pacta_app.prover.close)
        self.assertNotEqual(server.server_address[1], port)
        self.assertIn(":%d/#token=" % server.server_address[1], url)

    @unittest.skipUnless(HAVE_ROCQ, "rocq and dune are required")
    def test_open_hands_the_browser_the_address_with_its_key(self):
        project = Folder(self, example=True, policy=True).dir
        seen = project.parent / "opened.txt"
        recorder = project.parent / "browser.sh"
        recorder.write_text('#!/bin/sh\nprintf "%%s" "$1" > "%s"\n' % seen)
        recorder.chmod(0o755)
        env = dict(os.environ, PYTHONPATH=str(ROOT), NO_COLOR="1", ROCQ_PACTA_TOKEN="key-for-this-test",
                   BROWSER="%s %%s" % recorder, ROCQ_PACTA_HOME=str(project.parent / "config"))
        proc = subprocess.Popen([sys.executable, "-m", "rocqpacta", "open", "--port", "0"],
                                cwd=str(project / "theories"), env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        try:
            deadline = time.time() + 30
            while time.time() < deadline and not (seen.is_file() and seen.read_text()):
                time.sleep(0.1)
            self.assertTrue(seen.is_file(), "the browser was never asked to open anything")
            self.assertRegex(seen.read_text(), r"^http://127\.0\.0\.1:\d+/#token=key-for-this-test$")
        finally:
            proc.terminate()
            out = proc.communicate(timeout=20)[0]
        self.assertIn("review desk for %s" % project, out)

    @unittest.skipUnless(HAVE_ROCQ, "rocq and dune are required")
    def test_open_on_a_source_file_lands_on_that_file(self):
        project = Folder(self, example=True, policy=True).dir
        home = project.parent / "config"
        env = dict(os.environ, PYTHONPATH=str(ROOT), NO_COLOR="1", ROCQ_PACTA_TOKEN="key-for-this-test",
                   ROCQ_PACTA_HOME=str(home))
        proc = subprocess.Popen([sys.executable, "-m", "rocqpacta", "open", "theories/Sort.v",
                                 "--no-browser", "--port", "0"],
                                cwd=str(project), env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True)
        try:
            lines = [proc.stdout.readline() for _ in range(2)]
        finally:
            proc.terminate()
            proc.communicate(timeout=20)
        self.assertIn("review desk for %s" % project, lines[0])
        self.assertRegex(lines[1].strip(),
                         r"^http://127\.0\.0\.1:\d+/#token=key-for-this-test&go=%23%2Fprove%3Ffile%3Dtheories%2FSort\.v$")
        # Opened from the command line, a project is remembered like any other.
        self.assertIn(str(project), (home / "recent.json").read_text())


if __name__ == "__main__":
    unittest.main()
