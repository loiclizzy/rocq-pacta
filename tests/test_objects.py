"""The store of compiled files shared by a project's build directories, and
parallel compilation."""

import json
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path

from helpers import HAVE_ROCQ, Sandbox

from rocqpacta.objects import KEEP_DAYS, STATE_FILE, Store, referenced
from rocqpacta.toolchain import imported_roots, library_fingerprint, CommandLog


class Roots(unittest.TestCase):
    def test_libraries_named_in_requires(self):
        text = ("(* From Fake Require Import X. *)\n"
                "From mathcomp Require Import ssreflect ssrnat.\n"
                "Require Import Coq.Lists.List Equations.Prop.Equations.\n"
                "Require Export Local.\n"
                "Require Import HB.structures. From Corelib Require Import Init.\n")
        self.assertEqual(imported_roots(text), ["Corelib", "Equations", "HB", "Stdlib", "mathcomp"])


class Fingerprint(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="rocq-pacta-libs-"))
        self.addCleanup(shutil.rmtree, str(self.dir), True)
        (self.dir / "Foo" / "sub").mkdir(parents=True)
        self.vo = self.dir / "Foo" / "sub" / "a.vo"
        self.vo.write_bytes(b"one")
        self.saved = os.environ.get("ROCQPATH")
        os.environ["ROCQPATH"] = str(self.dir)
        self.addCleanup(self._restore)

    def _restore(self):
        if self.saved is None:
            os.environ.pop("ROCQPATH", None)
        else:
            os.environ["ROCQPATH"] = self.saved

    @unittest.skipUnless(HAVE_ROCQ, "needs rocq on PATH")
    def test_upgrading_a_library_changes_it(self):
        before = library_fingerprint({"Foo"}, CommandLog())
        self.assertEqual(before, library_fingerprint({"Foo"}, CommandLog()))
        self.vo.write_bytes(b"two, longer")
        self.assertNotEqual(before, library_fingerprint({"Foo"}, CommandLog()))

    @unittest.skipUnless(HAVE_ROCQ, "needs rocq on PATH")
    def test_a_library_the_project_does_not_load_is_not_counted(self):
        before = library_fingerprint({"Bar"}, CommandLog())
        self.vo.write_bytes(b"two, longer")
        self.assertEqual(before, library_fingerprint({"Bar"}, CommandLog()))


class Sweep(unittest.TestCase):
    def setUp(self):
        self.trust = Path(tempfile.mkdtemp(prefix="rocq-pacta-sweep-")) / ".trust"
        self.addCleanup(shutil.rmtree, str(self.trust.parent), True)
        self.store = Store(self.trust / "objects")

    def _object(self, key: str, size: int, age_days: float) -> Path:
        folder = self.store.path / key[:2] / key
        folder.mkdir(parents=True)
        (folder / "vo").write_bytes(b"x" * size)
        then = time.time() - age_days * 24 * 3600
        os.utime(str(folder), (then, then))
        return folder

    def test_drops_only_old_unused_objects_once_the_store_is_large(self):
        used = self._object("aa" + "0" * 62, 100, 30)
        old = self._object("bb" + "0" * 62, 1000, KEEP_DAYS + 1)
        recent = self._object("cc" + "0" * 62, 1000, 1)
        tree = self.trust / "build" / "src"
        tree.mkdir(parents=True)
        (tree / STATE_FILE).write_text(json.dumps({"//deps": {}, "a.v": used.name}))
        self.assertEqual(referenced(self.trust), {used.name})

        dropped = self.store.sweep(force=True)
        self.assertEqual(dropped, [old.name])
        self.assertTrue(used.is_dir())
        self.assertTrue(recent.is_dir())
        self.assertFalse(old.is_dir())

    def test_a_small_store_is_left_alone(self):
        used = self._object("aa" + "0" * 62, 1000, 1)
        old = self._object("bb" + "0" * 62, 100, KEEP_DAYS + 1)
        tree = self.trust / "build" / "src"
        tree.mkdir(parents=True)
        (tree / STATE_FILE).write_text(json.dumps({"a.v": used.name}))
        self.assertEqual(self.store.sweep(force=True), [])
        self.assertTrue(old.is_dir())

    def test_read_only_store_never_sweeps(self):
        self._object("bb" + "0" * 62, 100, KEEP_DAYS + 1)
        self.assertEqual(Store(self.store.path, writable=False).sweep(force=True), [])


@unittest.skipUnless(HAVE_ROCQ, "needs rocq and dune on PATH")
class Shared(unittest.TestCase):
    def setUp(self):
        from rocqpacta.policy import Policy
        from rocqpacta.toolchain import mirror, parse_coqproject, read_sources
        self.sb = Sandbox(self)
        self.root = self.sb.project
        self.project = parse_coqproject(self.root, Policy.load(self.root))
        self.sources = read_sources(self.project)
        self.mirror = mirror

    def tree(self, name: str, project=None) -> Path:
        path = self.root / ".trust" / name
        self.mirror(self.sources, project or self.project, path)
        return path

    def build(self, where: Path, store, project=None, **kw):
        from rocqpacta.toolchain import build_incremental
        return build_incremental(project or self.project, where, CommandLog(), store=store, **kw)

    def test_a_second_directory_copies_instead_of_compiling(self):
        store = Store.for_project(self.root)
        first = self.build(self.tree("one"), store)
        self.assertTrue(first.ok, first.error)
        self.assertEqual(len(first.compiled), len(self.project.files))
        second = self.build(self.tree("two"), Store.for_project(self.root, writable=False))
        self.assertTrue(second.ok, second.error)
        self.assertEqual((second.compiled, second.reused), ([], len(self.project.files)))
        for f in self.project.files:
            vo = f[:-2] + ".vo"
            self.assertEqual((self.root / ".trust" / "one" / vo).read_bytes(),
                             (self.root / ".trust" / "two" / vo).read_bytes())
        last = json.loads((store.path / "last-build.json").read_text())
        self.assertEqual((last["where"], last["compiled"]), ("one", len(self.project.files)))

    def test_a_read_only_directory_adds_nothing(self):
        store = Store.for_project(self.root, writable=False)
        built = self.build(self.tree("agent"), store)
        self.assertTrue(built.ok, built.error)
        self.assertFalse(store.path.exists() and any(store.path.iterdir()))

    def test_the_module_name_is_part_of_the_key(self):
        from dataclasses import replace
        self.build(self.tree("one"), Store.for_project(self.root))
        renamed = replace(self.project, mappings=[(flag, d, "Other") for flag, d, _ in self.project.mappings],
                          modules={f: "Other" + m[m.index("."):] for f, m in self.project.modules.items()})
        # The sources say "From Example", so the renamed copy does not get far;
        # what matters is that no file compiled as Example.X is taken for Other.X.
        again = self.build(self.tree("two", renamed), Store.for_project(self.root), project=renamed,
                           keep_going=True)
        self.assertEqual(again.reused, 0)
        self.assertIn("theories/Spec.v", again.compiled)

    def test_parallel_and_one_at_a_time_agree(self):
        from rocqpacta.toolchain import jobs, set_jobs
        before = jobs()
        self.addCleanup(set_jobs, before)
        set_jobs(1)
        one = self.build(self.tree("serial"), None)
        set_jobs(4)
        many = self.build(self.tree("parallel"), None)
        self.assertTrue(one.ok and many.ok)
        self.assertEqual(sorted(one.compiled), sorted(many.compiled))
        state = lambda name: {k: v for k, v in json.loads(
            (self.root / ".trust" / name / STATE_FILE).read_text()).items() if not k.startswith("//")}
        self.assertEqual(state("serial"), state("parallel"))

    def test_a_failure_is_reported_and_its_dependents_wait(self):
        from rocqpacta.toolchain import set_jobs, jobs
        before = jobs()
        self.addCleanup(set_jobs, before)
        set_jobs(4)
        where = self.tree("broken")
        spec = where / "theories" / "Spec.v"
        spec.write_text(spec.read_text() + "\nDefinition broken : nat := true.\n")
        built = self.build(where, Store.for_project(self.root))
        self.assertFalse(built.ok)
        self.assertEqual(built.error["file"], "theories/Spec.v")
        state = json.loads((where / STATE_FILE).read_text())
        self.assertNotIn("theories/Spec.v", state)
        self.assertNotIn("theories/Check.v", state)   # requires Spec: never started

    def test_progress_says_what_is_running(self):
        seen = []
        self.build(self.tree("one"), None,
                   progress=lambda phase, done, of, file, running=None, eta=None:
                   seen.append((phase, done, of, tuple(running or ()))))
        self.assertTrue(seen)
        self.assertTrue(all(phase == "compile" and of == len(self.project.files) for phase, _, of, _ in seen))
        self.assertEqual(seen[-1][1], len(self.project.files))
        self.assertTrue(any(running for _, _, _, running in seen))

    def test_listing_mutants_compiles_nothing(self):
        code, out = self.sb.run("mutate", "--list")
        self.assertEqual(code, 0, out)
        self.assertFalse((self.root / ".trust" / "mutate" / "src").exists())


if __name__ == "__main__":
    unittest.main()
