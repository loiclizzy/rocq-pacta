"""Libraries a project loads that are not installed, and installing them.
Nothing here runs opam for real or touches an opam switch: the repository is
a folder made for the test, and install and plan are stood in for."""

import json
import os
import shutil
import tempfile
import threading
import time
import unittest
from pathlib import Path

from helpers import HAVE_ROCQ, Sandbox
from test_web import Web

from rocqpacta import deps
from rocqpacta.toolchain import CommandLog, ToolError


def scratch(test) -> Path:
    d = Path(tempfile.mkdtemp(prefix="rocq-pacta-deps-")).resolve()
    test.addCleanup(shutil.rmtree, str(d), True)
    return d


def setenv(test, **values):
    saved = {k: os.environ.get(k) for k in values}

    def restore():
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    test.addCleanup(restore)
    for k, v in values.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


class Versions(unittest.TestCase):
    def test_opam_constraints(self):
        wanted = '(>= "9.2" & < "9.3~") | = "dev"'
        self.assertIs(deps.satisfies("9.2.0", wanted), True)
        self.assertIs(deps.satisfies("9.1.0", wanted), False)
        self.assertIs(deps.satisfies("dev", wanted), True)
        self.assertIs(deps.satisfies("9.3~beta", '>= "9.2" & < "9.3~"'), False)
        self.assertIs(deps.satisfies("9.2", ">= weird"), None)
        self.assertLess(deps.compare_versions("1.7.0", "1.10.0"), 0)
        self.assertLess(deps.compare_versions("9.3~beta", "9.3"), 0)


class Packages(unittest.TestCase):
    def test_which_package_installs_a_library(self):
        index = {"Equations": ["coq-equations", "rocq-equations"],
                 "mathcomp.algebra": ["coq-mathcomp-algebra", "rocq-mathcomp-algebra"],
                 "mathcomp.zify": ["coq-mathcomp-zify", "rocq-mathcomp-zify"]}
        self.assertEqual(deps.packages_for("Equations", ["Equations"], index), ["rocq-equations"])
        # A library with parts: the part that holds what was asked for.
        self.assertEqual(deps.packages_for("mathcomp", ["zify"], index), ["rocq-mathcomp-zify"])
        self.assertEqual(deps.packages_for("Nope", ["X"], index), [])
        # A package that tags the whole family is not taken for the part that was asked for,
        # and a module whose part is not named is not guessed at.
        index["mathcomp"] = ["coq-mathcomp-real-closed"]
        self.assertEqual(deps.packages_for("mathcomp", ["zify"], index), ["rocq-mathcomp-zify"])
        self.assertEqual(deps.packages_for("mathcomp", ["ssralg"], index), [])
        self.assertEqual(deps.packages_for("mathcomp", ["mathcomp.algebra.ssralg"], index), ["rocq-mathcomp-algebra"])

    def test_the_repository_index_is_read_once(self):
        root = scratch(self)
        pkg = root / "opam" / "repo" / "default" / "packages" / "coq-foo" / "coq-foo.1.0"
        pkg.mkdir(parents=True)
        (pkg / "opam").write_text('opam-version: "2.0"\ntags: [ "logpath:Foo" ]\n')
        setenv(self, OPAMROOT=str(root / "opam"), ROCQ_PACTA_CACHE=str(root / "cache"))
        self.assertEqual(deps.logpath_index(), {"Foo": ["coq-foo"]})
        self.assertTrue((root / "cache" / "opam-logpaths.json").is_file())
        (pkg / "opam").write_text('tags: [ "logpath:Changed" ]\n')      # the repository did not move:
        self.assertEqual(deps.logpath_index(), {"Foo": ["coq-foo"]})      # the kept index answers

    def test_the_project_opam_file_and_the_ones_beside_its_parts(self):
        root = scratch(self)
        (root / "part").mkdir()
        (root / "part" / "rocq-part.opam").write_text(
            'opam-version: "2.0"\ndepends: [\n  "rocq-core" {(>= "9.2" & < "9.3~")}\n'
            '  "coq-mathcomp-zify" {>= "1.7.0"}\n]\ntags: [ "logpath:part" ]\n')
        from rocqpacta.toolchain import Project
        project = Project(root=root, coqproject="_CoqProject", mappings=[("-R", "part", "part")],
                          extra_args=[], files=[], modules={})
        found = deps.project_opam(root, project)
        self.assertEqual(found[0]["file"], "part/rocq-part.opam")
        self.assertEqual([(d["name"], d["constraint"]) for d in found[0]["depends"]],
                         [("rocq-core", '(>= "9.2" & < "9.3~")'), ("coq-mathcomp-zify", '>= "1.7.0"')])

    def test_a_plan_takes_package_names_only(self):
        with self.assertRaises(ToolError):
            deps.plan(["--switch=elsewhere"], "s")
        with self.assertRaises(ToolError):
            deps.plan([], "s")


@unittest.skipUnless(HAVE_ROCQ, "needs rocq on PATH")
class Missing(unittest.TestCase):
    def test_what_the_sources_load_and_nothing_provides(self):
        root = scratch(self)
        lib = root / "installed" / "Present" / "Sub"
        lib.mkdir(parents=True)
        (lib / "There.vo").write_bytes(b"")
        pkg = root / "opam" / "repo" / "default" / "packages" / "rocq-absent" / "rocq-absent.1.0"
        pkg.mkdir(parents=True)
        (pkg / "opam").write_text('tags: [ "logpath:Absent" ]\n')
        setenv(self, ROCQPATH=str(root / "installed"), OPAMROOT=str(root / "opam"),
               ROCQ_PACTA_CACHE=str(root / "cache"), OPAM_SWITCH_PREFIX=None)
        (root / "theories").mkdir()
        (root / "theories" / "A.v").write_text(
            "(* From Ghost Require Import X. *)\n"
            "From Present Require Import There.\n"
            "From Absent Require Import Gone.\n"
            "Require Import Present.Sub.There Absent.Other.\n"
            "From Stdlib Require Import List.\n"
            "Require Import Lists.List.\n"
            "From Demo Require Import B.\n")
        (root / "theories" / "B.v").write_text("Definition b := 0.\n")
        from rocqpacta.toolchain import parse_coqproject
        from rocqpacta import start
        (root / "_CoqProject").write_text("-Q theories Demo\ntheories/A.v\ntheories/B.v\n")
        project = parse_coqproject(root, start.policy_for(root, None))
        found = deps.check(root, project, CommandLog())
        self.assertEqual([(g["library"], sorted(g["modules"])) for g in found["missing"]],
                         [("Absent", ["Absent.Other", "Gone"])])
        self.assertEqual(found["missing"][0]["files"], ["theories/A.v"])
        self.assertEqual([p["name"] for p in found["missing"][0]["packages"]], ["rocq-absent"])
        self.assertEqual(found["command"], "opam install rocq-absent")
        self.assertFalse(found["opam"])          # not inside an opam switch: nothing to run


@unittest.skipUnless(HAVE_ROCQ, "needs rocq and dune on PATH")
class Page(unittest.TestCase):
    def setUp(self):
        self.sb = Sandbox(self)
        spec = self.sb.project / "theories" / "Sort.v"
        spec.write_text("From Absent Require Import Gone.\n" + spec.read_text())
        root = self.sb.dir
        pkg = root / "opam" / "repo" / "default" / "packages" / "rocq-absent" / "rocq-absent.1.0"
        pkg.mkdir(parents=True)
        (pkg / "opam").write_text('tags: [ "logpath:Absent" ]\n')
        setenv(self, OPAMROOT=str(root / "opam"), ROCQ_PACTA_CACHE=str(root / "cache"),
               OPAM_SWITCH_PREFIX=str(root / "opam" / "test-switch"))
        self.web = Web(self, self.sb.project)
        self.web.ready()
        self.saved = (deps.plan, deps.install, deps._opam, deps.installed_packages)
        self.addCleanup(self.restore)
        deps._opam = lambda: "/usr/bin/opam"
        deps.installed_packages = lambda switch: {}

    def restore(self):
        deps.plan, deps.install, deps._opam, deps.installed_packages = self.saved

    def test_missing_libraries_are_shown_before_anything_builds(self):
        status, found = self.web.request("/api/deps")
        self.assertEqual(status, 200, found)
        self.assertEqual([g["library"] for g in found["missing"]], ["Absent"])
        self.assertEqual(found["suggested"], ["rocq-absent"])
        self.assertEqual(found["switch"], "test-switch")
        self.assertEqual(self.web.request("/api/deps", token=None)[0], 401)

    def test_the_page_installs_only_what_changes_nothing_installed(self):
        def impure(packages, switch):
            return {"packages": packages, "error": None, "pure": False, "command": "opam install x",
                    "actions": [{"kind": "downgrade", "name": "rocq-stdlib", "version": "9.2.0", "to": "9.0.0"},
                                {"kind": "install", "name": "rocq-absent", "version": "1.0", "to": None}]}
        ran = []

        def fake_install(packages, switch, line):
            ran.append((packages, switch))
            line("installing rocq-absent")
            return 0
        deps.plan, deps.install = impure, fake_install
        status, refused = self.web.request("/api/deps/install", {"packages": ["rocq-absent"]})
        self.assertEqual(status, 409)
        self.assertIn("already installed", refused["error"])
        self.assertEqual(ran, [])
        # A refused install leaves nothing behind that says one is going on.
        self.assertEqual(self.web.request("/api/state")[1]["install"]["status"], "idle")

        asked = []

        def pure(packages, switch):
            asked.append(packages)
            return {"packages": packages, "error": None, "pure": True, "command": "opam install rocq-absent",
                    "actions": [{"kind": "install", "name": "rocq-absent", "version": "1.0", "to": None}]}
        deps.plan = pure
        # Someone changed the switch by hand: what opam said before no longer holds.
        state = self.sb.dir / "opam" / "test-switch" / ".opam-switch" / "switch-state"
        state.parent.mkdir(parents=True)
        state.write_text("changed\n")
        release = threading.Event()

        def slow_install(packages, switch, line):
            release.wait(5)
            return fake_install(packages, switch, line)
        deps.install = slow_install
        # The page asks what installing would do as soon as it shows the card;
        # the install that follows uses the same answer while the switch is unchanged.
        self.assertTrue(self.web.request("/api/deps/plan", {"packages": ["rocq-absent"]})[1]["pure"])
        status, started = self.web.request("/api/deps/install", {"packages": ["rocq-absent"]})
        self.assertEqual((status, started["status"]), (200, "running"), started)
        self.assertEqual(len(asked), 1)
        # A second click while it runs starts nothing.
        status, again = self.web.request("/api/deps/install", {"packages": ["rocq-absent"]})
        self.assertEqual(status, 409)
        self.assertIn("already running", again["error"])
        release.set()
        for _ in range(100):
            inst = self.web.request("/api/state")[1]["install"]
            if inst["status"] != "running":
                break
            time.sleep(0.05)
        self.assertEqual(inst["status"], "done")
        self.assertEqual(inst["lines"], ["installing rocq-absent"])
        self.assertEqual(ran, [(["rocq-absent"], "test-switch")])
        self.assertTrue(inst["finished_at"])
        # The build that follows says why it runs.
        seen = set()
        for _ in range(200):
            build = self.web.request("/api/state")[1]["build"]
            seen.add(build["reason"])
            if build["status"] != "building":
                break
            time.sleep(0.05)
        self.assertIn("libraries", seen)
        log = (self.sb.project / ".trust" / "log" / "events.jsonl").read_text()
        self.assertIn('"packages_installed"', log)


if __name__ == "__main__":
    unittest.main()
