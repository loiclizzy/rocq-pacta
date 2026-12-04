"""Starting with no project open: choosing one, opening a project that is not
set up yet, setting it up from the page, and the two views a project opens
with (what it is made of, what it is checked with)."""

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

from helpers import EXAMPLE, HAVE_ROCQ, ROOT
from test_web import TOKEN, Web

sys.path.insert(0, str(ROOT))
from rocqpacta import insight, locate, start  # noqa: E402
from rocqpacta.toolchain import ToolError  # noqa: E402

THEOREM = "Example.Check.sort_correct"


class Place:
    """A scratch folder with a set-up project, one that is not set up, a
    folder that is no project, and a place for the list of recent projects
    that is not the person's own."""

    def __init__(self, test: unittest.TestCase):
        self.dir = Path(tempfile.mkdtemp(prefix="rocq-pacta-desk-")).resolve()
        test.addCleanup(shutil.rmtree, str(self.dir), True)
        skip = shutil.ignore_patterns(".trust", "*.vo", "*.glob", "*.aux")
        shutil.copytree(str(EXAMPLE), str(self.dir / "ready"), ignore=skip)
        shutil.copytree(str(EXAMPLE), str(self.dir / "raw"),
                        ignore=shutil.ignore_patterns(".trust", "*.vo", "*.glob", "*.aux", "trust.json"))
        (self.dir / "plain").mkdir()
        (self.dir / "plain" / "notes.txt").write_text("not a source\n")
        (self.dir / "plain" / "Lone.v").write_text("Lemma lone : True.\nProof. exact I. Qed.\n")
        (self.dir / ".hidden").mkdir()
        # The person's config and cache folders, for this test only.
        saved = {k: os.environ.get(k) for k in ("ROCQ_PACTA_HOME", "ROCQ_PACTA_CACHE")}
        os.environ["ROCQ_PACTA_HOME"] = str(self.dir / "config")
        os.environ["ROCQ_PACTA_CACHE"] = str(self.dir / "cache")

        def restore():
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        test.addCleanup(restore)

    def web(self, test: unittest.TestCase, project=None) -> Web:
        web = Web(test, project)
        test.addCleanup(lambda: web.server.rocq_pacta_desk.close())
        return web


class Opening(unittest.TestCase):
    def test_what_a_path_belongs_to(self):
        place = Place(self)
        ready, raw = place.dir / "ready", place.dir / "raw"
        # A folder, any folder inside a project, a source file of it.
        self.assertEqual(start.locate(ready)["root"], ready)
        self.assertEqual(start.locate(ready / "theories")["root"], ready)
        found = start.locate(ready / "theories" / "Sort.v")
        self.assertEqual((found["root"], found["file"], found["configured"]),
                         (ready, "theories/Sort.v", True))
        # The same for a project nobody has set up: its project file says what it is.
        found = start.locate(raw / "theories" / "Sort.v")
        self.assertEqual((found["root"], found["file"], found["configured"], found["coqproject"]),
                         (raw, "theories/Sort.v", False, "_CoqProject"))
        self.assertFalse(start.locate(raw)["configured"])
        # What cannot be opened says why.
        for path, why in ((place.dir / "plain", "not a Rocq project"),
                          (place.dir / "plain" / "Lone.v", "not part of a Rocq project"),
                          (place.dir / "plain" / "notes.txt", "not a Rocq source file"),
                          (place.dir / "nowhere", "does not exist")):
            with self.assertRaises(ToolError) as refused:
                start.locate(path)
            self.assertIn(why, str(refused.exception))

    def test_a_project_split_over_folders_is_found_from_one_of_its_files(self):
        # The project file sits in a subfolder and reaches its sibling with "..".
        place = Place(self)
        root = place.dir / "split"
        (root / "lib").mkdir(parents=True)
        (root / "app").mkdir()
        (root / "lib" / "L.v").write_text("Definition one := 1.\n")
        (root / "app" / "A.v").write_text("From Lib Require Import L.\nLemma a : one = 1.\nProof. reflexivity. Qed.\n")
        (root / "app" / "_CoqProject").write_text("-Q ../lib Lib\n-Q . App\n../lib/L.v\nA.v\n")
        found = start.locate(root / "app" / "A.v")
        self.assertEqual((found["root"], found["coqproject"], found["file"]),
                         (root, "app/_CoqProject", "app/A.v"))

    def test_a_working_policy_takes_what_the_project_needs_and_audits_nothing(self):
        place = Place(self)
        raw = place.dir / "raw"
        listing = raw / "_CoqProject"
        listing.write_text("-arg -w -arg -notation-overridden -arg -type-in-type\n" + listing.read_text())
        policy = start.policy_for(raw)
        self.assertTrue(policy.draft)
        self.assertEqual(policy.theorems, [])
        self.assertEqual(policy.allowed_rocq_args, ["-w", "-notation-overridden"])   # not the one that changes the logic
        self.assertFalse((raw / "trust.json").exists())
        self.assertFalse(start.policy_for(place.dir / "ready").draft)

    def test_the_spec_is_laid_out_in_rows_from_the_top(self):
        # Top uses Mid and Base; Mid uses Base; a subject's body is not part of
        # what is read, so what only its body mentions ties it to nothing.
        def item(library, mode="full"):
            return {"role": "outside_spec", "library": library, "name": library + ".x", "mode": mode,
                    "lines": 3, "read": False}
        items = {"C:Top.t": item("Top"), "C:Mid.m": item("Mid"), "C:Base.b": item("Base"),
                 "C:Side.s": item("Side", mode="type"), "C:Alone.a": item("Alone")}
        nodes = {"C:Top.t": {"type_deps": ["C:Mid.m"], "body_deps": ["C:Base.b", "C:Outside.o"]},
                 "C:Mid.m": {"type_deps": [], "body_deps": ["C:Base.b", "C:Mid.m"]},
                 "C:Base.b": {"type_deps": [], "body_deps": []},
                 "C:Side.s": {"type_deps": ["C:Base.b"], "body_deps": ["C:Top.t"]},
                 "C:Alone.a": {}}
        row, uses = insight.structure(items, nodes)
        # A module sits one row below the lowest module that uses it.
        self.assertEqual(row, {"Top": 0, "Side": 0, "Alone": 0, "Mid": 1, "Base": 2})
        self.assertEqual(uses, {"Top": {"Mid", "Base"}, "Mid": {"Base"}, "Side": {"Base"}})
        # Every use goes downwards: reading from the top, nothing points back up.
        self.assertTrue(all(row[a] < row[b] for a, targets in uses.items() for b in targets))
        # Only the uses not implied by others are drawn: Top reaches Base through Mid.
        self.assertEqual(insight._direct(uses, row), [["Mid", "Base"], ["Side", "Base"], ["Top", "Mid"]])
        # A circle cannot happen between libraries; if it is reported, nothing loops forever.
        nodes["C:Base.b"]["body_deps"] = ["C:Top.t"]
        row, _ = insight.structure(items, nodes)
        self.assertEqual(set(row), {"Top", "Mid", "Base", "Side", "Alone"})

    def test_what_the_source_says_above_a_declaration(self):
        said = locate._said_above
        # Several comment lines stacked above a declaration are one description.
        self.assertEqual(said("\n\n  (** The per-step predicate: the event   *)\n  (** does not miss its deadline.        *)\n  "),
                         "The per-step predicate: the event does not miss its deadline.")
        self.assertEqual(said("\n(* hard stop *)\n"), "hard stop")
        # A banner, a comment set apart by a blank line, and no comment say nothing about it.
        self.assertIsNone(said("\n(** ========= *)\n"))
        self.assertIsNone(said("\n(** Section heading *)\n\n"))
        self.assertIsNone(said("\n\n"))

    def test_packages_are_matched_to_the_libraries_they_install(self):
        packages = {"rocq-core": "9.1.0", "coq-core": "9.1.0", "rocq-stdlib": "9.0.0",
                    "rocq-mathcomp-ssreflect": "2.5.0", "coq-mathcomp-algebra": "2.5.0", "dune": "3.20"}
        names = lambda lib: [p["name"] for p in insight._library_packages(lib, packages)]
        self.assertEqual(names("Corelib"), ["rocq-core"])
        self.assertEqual(names("Stdlib"), ["rocq-stdlib"])
        self.assertEqual(names("mathcomp"), ["coq-mathcomp-algebra", "rocq-mathcomp-ssreflect"])
        self.assertEqual(names("Unknown"), [])


class StartPage(unittest.TestCase):
    def test_the_desk_starts_with_no_project_and_opens_one(self):
        place = Place(self)
        web = place.web(self)
        status, state = web.request("/api/state")
        self.assertEqual((status, state["open"]), (200, False))
        # Nothing about a project can be asked, and the page is told why.
        status, refused = web.request("/api/theorem?name=" + THEOREM)
        self.assertEqual(status, 409)
        self.assertIn("no project is open", refused["error"])
        self.assertEqual(web.request("/api/home", token=None)[0], 401)
        self.assertEqual(web.request("/api/browse?path=/", token=None)[0], 401)

        status, home = web.request("/api/home")
        self.assertEqual((status, home["open"], home["recent"]), (200, None, []))
        self.assertTrue(home["example"].endswith("example"))

        # What cannot be opened is refused with the reason.
        status, refused = web.request("/api/open", {"path": str(place.dir / "plain")})
        self.assertEqual(status, 409)
        self.assertIn("not a Rocq project", refused["error"])
        self.assertEqual(web.request("/api/state")[1]["open"], False)

        status, opened = web.request("/api/open", {"path": str(place.dir / "ready" / "theories" / "Sort.v")})
        self.assertEqual(status, 200, opened)
        self.assertEqual((opened["name"], opened["configured"], opened["file"]),
                         ("ready", True, "theories/Sort.v"))
        state = web.request("/api/state")[1]
        self.assertEqual((state["open"], state["project"]["name"], state["project"]["configured"]),
                         (True, "ready", True))
        # It is remembered, in the place set aside for that and nowhere else.
        recent = web.request("/api/home")[1]["recent"]
        self.assertEqual([(r["name"], r["configured"], r["theorems"]) for r in recent], [("ready", True, 1)])
        self.assertTrue((place.dir / "config" / "recent.json").is_file())

        status, closed = web.request("/api/close", {})
        self.assertEqual((status, closed["open"]), (200, False))
        self.assertEqual(web.request("/api/state")[1]["open"], False)

    def test_browsing_completes_a_path_and_shows_only_what_can_be_opened(self):
        place = Place(self)
        web = place.web(self)

        def listing(path):
            from urllib.parse import quote
            status, got = web.request("/api/browse?path=" + quote(path))
            self.assertEqual(status, 200, got)
            return got
        got = listing(str(place.dir) + "/")
        marks = {e["name"]: (e["kind"], e["mark"]) for e in got["entries"]}
        self.assertEqual(marks, {"plain": ("folder", None), "raw": ("folder", "rocq"),
                                 "ready": ("folder", "project")})          # no .hidden, no config
        # Half a name: the folder that exists, and what is left to match.
        got = listing(str(place.dir) + "/re")
        self.assertEqual((got["rest"], got["base"].rstrip("/")), ("re", str(place.dir)))
        # Inside a folder: sources are listed, other files are not.
        got = listing(str(place.dir / "plain") + "/")
        self.assertEqual([(e["name"], e["kind"]) for e in got["entries"]], [("Lone.v", "file")])
        # The folder itself, when it can be opened, and the project a folder is inside.
        self.assertEqual(listing(str(place.dir / "ready") + "/")["here"]["mark"], "project")
        self.assertTrue(listing(str(place.dir / "ready" / "theories") + "/")["here"]["above"].endswith("ready"))
        self.assertIn("is not a folder", listing(str(place.dir / "nowhere") + "/")["error"])

    def test_the_system_folder_chooser_says_what_was_chosen(self):
        place = Place(self)
        web = place.web(self)
        picked = place.dir / "picked.txt"
        chooser = place.dir / "chooser.sh"
        # Stands in for Finder or zenity: prints the folder written in a file,
        # or exits 1 like a cancelled dialog when there is none.
        chooser.write_text('#!/bin/sh\n[ -s "%s" ] || exit 1\ncat "%s"\n' % (picked, picked))
        chooser.chmod(0o755)
        saved = {k: os.environ.get(k) for k in ("ROCQ_PACTA_CHOOSER", "SSH_CONNECTION", "SSH_TTY")}

        def restore():
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        self.addCleanup(restore)
        os.environ["ROCQ_PACTA_CHOOSER"] = str(chooser)

        self.assertTrue(web.request("/api/home")[1]["chooser"])
        self.assertEqual(web.request("/api/choose", {"from": str(place.dir)}, token=None)[0], 401)
        self.assertEqual(web.request("/api/choose", {"from": str(place.dir)})[1], {"path": None})

        picked.write_text(str(place.dir / "ready" / "theories") + "\n")
        got = web.request("/api/choose", {"from": str(place.dir)})[1]
        self.assertEqual((got["path"], got["mark"]), (str(place.dir / "ready" / "theories"), None))
        self.assertTrue(got["above"].endswith("ready"))      # inside a project: the page opens it

        picked.write_text(str(place.dir / "plain") + "\n")
        got = web.request("/api/choose", {"from": str(place.dir)})[1]
        self.assertEqual((got["mark"], got["above"]), (None, None))   # the page lists it and says why

        # Reached over ssh, with no chooser named: there is no screen to show one on.
        os.environ.pop("ROCQ_PACTA_CHOOSER")
        os.environ["SSH_CONNECTION"] = "10.0.0.1 22 10.0.0.2 22"
        self.assertFalse(web.request("/api/home")[1]["chooser"])
        status, refused = web.request("/api/choose", {"from": str(place.dir)})
        self.assertEqual(status, 409)
        self.assertIn("type the path instead", refused["error"])

    @unittest.skipUnless(HAVE_ROCQ, "rocq and dune are required")
    def test_a_project_can_be_opened_before_it_is_set_up_and_set_up_from_the_page(self):
        place = Place(self)
        raw = place.dir / "raw"
        web = place.web(self)
        status, opened = web.request("/api/open", {"path": str(raw)})
        self.assertEqual((status, opened["configured"]), (200, False))
        state = web.ready()
        self.assertEqual((state["project"]["configured"], state["theorems"], state["build"]["status"]),
                         (False, [], "ready"))

        # It can be looked at: its files and its proofs, with nothing audited.
        project = web.request("/api/project")[1]
        self.assertFalse(project["configured"])
        self.assertEqual(project["summary"]["theorems"], 0)
        self.assertEqual(project["summary"]["proofs"]["total"], project["summary"]["proofs"]["proved"])
        self.assertGreater(project["summary"]["proofs"]["total"], 3)
        self.assertEqual({f["part"] for f in project["files"]}, {"unreached"})
        # Its proofs can be worked on.
        outline = web.request("/api/proof/outline")[1]
        self.assertIn("theories/SortProofs.v", [f["file"] for f in outline["files"]])
        status, proof = web.request("/api/proof/open", {"file": "theories/SortProofs.v", "lemma": "insert_sorted"})
        self.assertEqual(status, 200, proof)
        # Looking and trying a proof wrote nothing into the project: the build is kept outside.
        from rocqpacta import places
        self.assertFalse((raw / ".trust").exists())
        kept = places.outside(raw)
        self.assertTrue((kept / "prove").is_dir() and (kept / "objects").is_dir())
        self.assertEqual(web.request("/api/workspaces/new", {"name": "bot"})[0], 409)   # the gate needs a policy
        # And what it is checked with can be seen.
        env = web.request("/api/env")[1]
        self.assertTrue(env["toolchain"]["rocq"])
        self.assertEqual((env["policy"]["configured"], env["project"]["coqproject"]), (False, "_CoqProject"))
        self.assertEqual([l["name"] for l in env["libraries"]], ["Corelib", "Stdlib"])
        # Nothing can be signed: there is no theorem to sign.
        self.assertIn(web.request("/api/sign", {"theorem": THEOREM})[0], (400, 409))
        self.assertFalse((raw / ".trust" / "signoffs.json").exists())

        # Setting up: the theorems to choose from, the file as it would be written, then the file.
        setup = web.request("/api/setup")[1]
        self.assertIn(THEOREM, [s["name"] for s in setup["statements"]])
        status, draft = web.request("/api/setup", {"theorems": ["sort_correct"]})
        self.assertEqual((status, draft["written"]), (200, False))
        self.assertEqual(draft["policy"]["theorems"], [THEOREM])
        self.assertFalse((raw / "trust.json").exists())
        self.assertEqual(web.request("/api/setup", {"theorems": ["no_such_theorem"], "write": True})[0], 400)
        self.assertFalse((raw / "trust.json").exists())
        status, done = web.request("/api/setup", {"theorems": ["sort_correct"], "write": True})
        self.assertEqual((status, done["written"]), (200, True))
        # Set up: what was kept outside moved in, so nothing is compiled twice.
        self.assertTrue((raw / ".trust" / "prove").is_dir() and (raw / ".trust" / "objects").is_dir())
        self.assertTrue((raw / ".trust" / ".gitignore").is_file())
        self.assertFalse(kept.exists())
        status, proof = web.request("/api/proof/open", {"file": "theories/SortProofs.v", "lemma": "insert_sorted"})
        self.assertEqual(status, 200, proof)
        self.assertEqual(json.loads((raw / "trust.json").read_text()), draft["policy"])
        # Once set up, writing the same list again changes nothing and is refused.
        self.assertEqual(web.request("/api/setup", {"theorems": ["sort_correct"], "write": True})[0], 400)

        # The project is now audited, without being opened again.
        for _ in range(600):
            state = web.request("/api/state")[1]
            if state["project"]["configured"] and state["build"]["status"] == "ready" and state["theorems"]:
                break
            time.sleep(0.2)
        self.assertEqual([t["name"] for t in state["theorems"]], [THEOREM])
        project = web.request("/api/project")[1]
        depends = project["summary"]["depends"]
        self.assertGreater(depends["read"], 0)
        self.assertGreater(depends["kernel"], 0)
        self.assertGreater(depends["trusted"], 0)
        # Every file has its part: Spec holds what a person reads, the proofs are the kernel's.
        parts = {f["file"]: f["part"] for f in project["files"]}
        self.assertEqual(parts["theories/Spec.v"], "read")
        self.assertEqual(parts["theories/SortProofs.v"], "kernel")
        self.assertEqual(project["theorems"][0]["statement"].strip(), "Spec.is_sorting_algorithm Sort.sort")
        self.assertEqual(sum(m["definitions"] for m in project["to_read"]), depends["read"])
        self.assertEqual(web.request("/api/env")[1]["policy"]["theorems"], 1)

        # The global view: the modules a person reads, in rows from the top,
        # and where a reader starts.
        arch = project["architecture"]
        modules = {m["module"]: m for m in arch["modules"]}
        self.assertEqual(sum(m["definitions"] for m in arch["modules"]), depends["read"])
        self.assertEqual(arch["theorems"][0]["name"], THEOREM)
        self.assertIn("Example.Spec", arch["theorems"][0]["names"])     # the statement is written in it
        self.assertEqual(modules["Example.Spec"]["named"], [THEOREM])
        self.assertEqual(modules["Example.Spec"]["row"], 0)
        self.assertEqual(arch["rows"], 1 + max(m["row"] for m in arch["modules"]))
        for a, b in arch["edges"]:
            self.assertLess(modules[a]["row"], modules[b]["row"])
        # A click on a module lands on a definition of that module in a review sheet,
        # and the sheet lists its definitions in the order of the rows.
        sheet = web.request("/api/theorem?name=" + THEOREM)[1]
        keys = {i["key"]: i for i in sheet["items"]}
        for m in arch["modules"]:
            self.assertEqual(m["open"]["theorem"], THEOREM)
            # Which theorems rest on it: the module counts as signed when they all are.
            self.assertEqual(m["theorems"], [THEOREM])
            self.assertEqual(keys[m["open"]["at"]]["library"], m["module"])
        # The map is part of the project, and says how much.
        self.assertGreater(arch["project_modules"], len(arch["modules"]))
        # The whole project: every module, by what it imports, with its part.
        whole = project["project_architecture"]
        everything = {m["module"]: m for m in whole["modules"]}
        self.assertEqual(len(everything), len(project["files"]))
        self.assertEqual(everything["Example.Spec"]["part"], "read")
        self.assertEqual(everything["Example.SortProofs"]["part"], "kernel")
        self.assertIn(THEOREM, sum((m["holds"] for m in whole["modules"]), []))
        for a, b in whole["edges"]:
            self.assertLess(everything[a]["row"], everything[b]["row"])
        self.assertTrue(whole["edges"])                                  # imports were read
        self.assertEqual(min(m["row"] for m in whole["modules"]), 0)
        for role in ("subject", "spec", "outside_spec"):
            rows = [i["row"] for i in sheet["items"] if i["role"] == role]
            self.assertEqual(rows, sorted(rows))

        # More theorems can be audited later: the list starts from what is audited now.
        setup = web.request("/api/setup")[1]
        self.assertEqual((setup["configured"], setup["current"]), (True, [THEOREM]))
        more = "Example.SortProofs.sort_is_sorting"
        status, change = web.request("/api/setup", {"theorems": [THEOREM, "sort_is_sorting"]})
        self.assertEqual(status, 200, change)
        self.assertEqual(change["change"], {"added": [more], "removed": [], "spec_added": ["Example.SortProofs"]})
        before = (raw / "trust.json").read_text()
        # Written only over the text it was shown from.
        self.assertEqual(web.request("/api/setup", {"theorems": [THEOREM, more], "write": True})[0], 409)
        self.assertEqual(web.request("/api/setup", {"theorems": [], "write": True, "base": change["base"]})[0], 400)
        self.assertEqual((raw / "trust.json").read_text(), before)
        status, done = web.request("/api/setup", {"theorems": [THEOREM, more], "write": True, "base": change["base"]})
        self.assertEqual((status, done["written"]), (200, True), done)
        written = json.loads((raw / "trust.json").read_text())
        self.assertEqual(written["theorems"], [THEOREM, more])
        self.assertEqual(written["spec_modules"], json.loads(before)["spec_modules"] + ["Example.SortProofs"])
        self.assertEqual(list(written), list(json.loads(before)))      # same keys, same order
        self.assertEqual(web.request("/api/setup", {"theorems": [more], "write": True, "base": change["base"]})[0], 409)
        events = [json.loads(l) for l in (raw / ".trust" / "log" / "events.jsonl").read_text().splitlines()]
        self.assertEqual([e["data"]["added"] for e in events if e["event"] == "policy_changed"], [[more]])
        for _ in range(600):
            state = web.request("/api/state")[1]
            if state["build"]["status"] == "ready" and len(state["theorems"]) == 2:
                break
            time.sleep(0.2)
        self.assertEqual(sorted(t["name"] for t in state["theorems"]), sorted([THEOREM, more]))
        # Taking one out keeps the spec as it was.
        base = web.request("/api/setup", {"theorems": [THEOREM]})[1]
        self.assertEqual(base["change"], {"added": [], "removed": [more], "spec_added": []})
        status, done = web.request("/api/setup", {"theorems": [THEOREM], "write": True, "base": base["base"]})
        self.assertEqual(status, 200, done)
        self.assertEqual(json.loads((raw / "trust.json").read_text())["spec_modules"], written["spec_modules"])

    @unittest.skipUnless(HAVE_ROCQ, "rocq and dune are required")
    def test_a_statement_is_taken_apart_and_says_what_its_source_says(self):
        # For a reader who does not read Rocq: what the statement is about,
        # what it assumes, what it claims; and the author's words above the
        # definitions. Nothing of it is rephrased.
        place = Place(self)
        ready = place.dir / "ready"
        check = ready / "theories" / "Check.v"
        check.write_text(check.read_text() + """
From Stdlib Require Import List Sorted Permutation.

(** Sorting keeps the length, and what comes out is ordered. *)
Theorem conditional : forall (l : list nat) (n : nat),
  n = length l -> length (Sort.sort l) = n /\\ Sorted le (Sort.sort l).
Proof.
  intros l n H. destruct (sort_correct l) as [Hs Hp]. split.
  - rewrite H. symmetry. apply Permutation_length. exact Hp.
  - exact Hs.
Qed.
""")
        policy = json.loads((ready / "trust.json").read_text())
        policy["theorems"].append("Example.Check.conditional")
        (ready / "trust.json").write_text(json.dumps(policy, indent=2) + "\n")
        web = place.web(self, ready)
        state = web.ready()
        self.assertEqual(state["build"]["error"], None)

        sheet = web.request("/api/theorem?name=Example.Check.conditional")[1]
        parts = sheet["parts"]
        self.assertEqual([(p["kind"], p["name"], p["text"]) for p in parts["pieces"][:2]],
                         [("given", "l", "list nat"), ("given", "n", "nat")])
        # A premise is told from a variable by being a proposition.
        premise = parts["pieces"][2]
        self.assertEqual((premise["kind"], " ".join(premise["text"].split())), ("assuming", "n = length l"))
        # A claim that is a conjunction is given as its parts.
        self.assertEqual(len(parts["then"]), 2)
        self.assertIn("= n", parts["then"][0])
        self.assertIn("Sorted", parts["then"][1])
        self.assertEqual(sheet["said"], "Sorting keeps the length, and what comes out is ordered.")

        # A statement with nothing to take apart is its own claim.
        plain = web.request("/api/theorem?name=" + THEOREM)[1]
        self.assertEqual((plain["parts"]["pieces"], plain["parts"]["then"]), ([], ["Spec.is_sorting_algorithm Sort.sort"]))
        self.assertEqual(plain["parts"]["then_math"][0][1][1], "Example.Spec.is_sorting_algorithm")
        # The definitions it names, and what the source says above them.
        named = [i for i in plain["items"] if i["key"] in plain["named"]]
        self.assertEqual(sorted(i["name"] for i in named), ["Example.Sort.sort", "Example.Spec.is_sorting_algorithm"])
        spec = next(i for i in named if i["name"].endswith("is_sorting_algorithm"))
        self.assertTrue(spec["said"].startswith("[f] is a sorting algorithm on natural numbers"))
        self.assertIn("rearrangement of its input", spec["said"])

    @unittest.skipUnless(HAVE_ROCQ, "rocq and dune are required")
    def test_reading_shows_in_the_project_view(self):
        place = Place(self)
        web = place.web(self, place.dir / "ready")
        web.ready()
        before = web.request("/api/project")[1]["summary"]
        self.assertEqual(before["read_done"], 0)
        sheet = web.request("/api/theorem?name=" + THEOREM)[1]
        item = next(i for i in sheet["items"] if i.get("content"))
        status, _ = web.request("/api/read", {"items": [{"key": item["key"], "content": item["content"]}], "read": True})
        self.assertEqual(status, 200)
        after = web.request("/api/project")[1]
        self.assertEqual(after["summary"]["read_done"], 1)
        self.assertEqual(sum(m["read"] for m in after["to_read"]), 1)


if __name__ == "__main__":
    unittest.main()
