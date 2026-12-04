"""Checking a spec by cases: questions a person answers without reading Rocq,
whose answers the kernel computes."""

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

from helpers import HAVE_ROCQ, ROOT
from test_web import Web

sys.path.insert(0, str(ROOT))
from rocqpacta import cases  # noqa: E402
from rocqpacta.events import EventLog  # noqa: E402
from rocqpacta.toolchain import ToolError  # noqa: E402

LIMIT = """From Stdlib Require Import Arith.

(** Is [n] within the limit? The limit itself is allowed. *)
Definition within (limit n : nat) : bool := n <=? limit.

(** How much room is left under the limit, if any. *)
Definition verdict (limit n : nat) : option nat :=
  if within limit n then Some (limit - n) else None.

Theorem ok : forall limit n, within limit n = true -> verdict limit n <> None.
Proof. intros limit n H. unfold verdict. rewrite H. discriminate. Qed.

(** The limit itself is within the limit. *)
Example at_the_limit : within 5 5 = true.
Proof. reflexivity. Qed.

Example room_left : verdict 5 3 = Some 2.
Proof. reflexivity. Qed.

(** Is [n] beyond the limit? *)
Definition beyond (limit n : nat) : bool := limit <? n.

Theorem split : forall limit n, beyond limit n = negb (within limit n).
Proof. intros limit n. unfold beyond, within. apply Nat.ltb_antisym. Qed.

(** What is allowed and what is used. *)
Record plan := { cap : nat; used : nat }.

(** Is there room left over in the plan? *)
Definition spare (p : plan) : bool := used p <? cap p.

Theorem spare_fits : forall p, spare p = true -> within (cap p) (used p) = true.
Proof. intros p H. apply Nat.leb_le. apply Nat.ltb_lt in H. apply Nat.lt_le_incl. exact H. Qed.

Definition roomy := {| cap := 5; used := 4 |}.

Example roomy_has_spare : spare roomy = true.
Proof. reflexivity. Qed.

(** [n] fits under the limit: said as a property, with nothing to compute. *)
Definition fits (limit n : nat) : Prop := n <= limit.

(** Not something that can be put as a question: it has no value to compute. *)
Example always : forall n, within n n = true.
Proof. intro n. apply Nat.leb_refl. Qed.
"""
MORE = """From Demo Require Import Limit.

Example far_beyond : within 5 9 = false.
Proof. reflexivity. Qed.

(** Far from where "beyond" begins: this alone would not notice [<=?] for [<?]. *)
Example well_beyond : beyond 5 9 = true.
Proof. reflexivity. Qed.

Example four_fits : fits 5 4.
Proof. unfold fits. repeat constructor. Qed.

Example six_does_not : ~ fits 5 6.
Proof. unfold fits. intro H. repeat (apply le_S_n in H). inversion H. Qed.
"""


def project(test: unittest.TestCase) -> Path:
    root = Path(tempfile.mkdtemp(prefix="rocq-pacta-cases-")).resolve() / "demo"
    test.addCleanup(shutil.rmtree, str(root.parent), True)
    (root / "theories").mkdir(parents=True)
    (root / "_CoqProject").write_text("-Q theories Demo\ntheories/Limit.v\ntheories/More.v\n")
    (root / "theories" / "Limit.v").write_text(LIMIT)
    (root / "theories" / "More.v").write_text(MORE)
    (root / "trust.json").write_text(json.dumps({
        "coqproject": "_CoqProject", "theorems": ["Demo.Limit.ok", "Demo.Limit.split", "Demo.Limit.spare_fits"], "spec_modules": ["Demo.Limit"],
        "trusted_libraries": ["Corelib", "Stdlib"]}) + "\n")
    return root


def a_case(**changes) -> dict:
    case = {"id": "c1", "example": "Demo.Limit.at_the_limit", "short": "at_the_limit", "file": "theories/Limit.v",
            "line": 12, "said": "The limit itself is within the limit.", "asked": "(within 5 5)", "type": "bool",
            "answer": "true", "claimed": "true", "fixtures": {}, "point": 5,
            "sweep": [[4, "true"], [5, "true"], [6, "false"]],
            "about": {"name": "Demo.Limit.within", "key": "C:Demo.Limit.within", "theorem": "Demo.Limit.ok",
                      "said": "Is [n] within the limit?", "params": ["limit", "n"], "where": None},
            "alternatives": [{"answer": "false", "mutants": [{"id": "m1", "name": "Demo.Limit.within",
                                                              "file": "theories/Limit.v", "line": 4,
                                                              "operator": "<=? to <?", "before": "n <=? limit",
                                                              "after": "n <? limit"}]}],
            "decoys": ["false"], "tried": 2}
    case.update(changes)
    return case


class Parts(unittest.TestCase):
    def test_what_the_kernel_prints_is_read_back(self):
        n = "@@rtX"
        out = "\n".join([
            n + " BEGIN 0 asked", "(within 5", "   5)", n + " END",
            n + " BEGIN 0 answer", "true", n + " END",
            n + " BEGIN 0 fixture", "Limit.five", n + " MID", "5", n + " END",
            n + " BEGIN 0 point", "0", n + " MID", "5", n + " END",
            n + " BEGIN 0 sweep", "0", n + " MID", "4", n + " MID", "(within 5 4)", n + " MID", "true", n + " END",
            n + " BEGIN 0 sweep", "0%nat", n + " MID", "6%nat", n + " MID", "(within 5", "  6)", n + " MID", "false", n + " END",
            n + " BEGIN 0 point", "1", n + " MID", "5", n + " END",
            n + " BEGIN 0 sweep", "1", n + " MID", "7", n + " MID", "(within 7 5)", n + " MID", "true", n + " END",
            "noise that is not ours",
            n + " BEGIN 3 answer", "(Some 2)", n + " END"])
        got = cases._read(out, n)
        self.assertEqual(got[0]["asked"], "(within 5 5)")           # one line, however it was wrapped
        self.assertEqual((got[0]["answer"], got[0]["point"]), ("true", 5))
        self.assertEqual(got[0]["sweep"], [[4, "true"], [6, "false"]])
        # The numbers around each argument, counted from the last, with the question each one makes.
        self.assertEqual(got[0]["near"], {0: [[4, "(within 5 4)", "true"], [6, "(within 5 6)", "false"]],
                                          1: [[7, "(within 7 5)", "true"]]})
        self.assertEqual(got[0]["points"], {0: 5, 1: 5})
        self.assertEqual(got[0]["fixtures"], {"Limit.five": "5"})
        self.assertEqual(got[3]["answer"], "(Some 2)")

    def test_a_proof_never_stands_in_the_way_of_asking(self):
        text = "Lemma a : True.\nProof. exact I. Qed.\nDefinition b := 1.\nLemma c : b = 1.\nProof. reflexivity. Defined.\n"
        skimmed = cases._skim(text)
        self.assertIn("Lemma a : True.\nAdmitted.", skimmed)
        self.assertNotIn("exact I", skimmed)
        self.assertIn("Definition b := 1.", skimmed)
        self.assertIn("reflexivity. Defined.".split()[0], skimmed)      # what ends in Defined may be computed with: kept

    def test_argument_names_and_the_cases_of_an_enumeration(self):
        self.assertEqual(cases._params("f = fun a b => a\n     : nat -> nat -> nat\n\nArguments f a%_nat_scope {T} [u] b"),
                         ["a", "b"])
        self.assertIsNone(cases._params("x = 3 : nat"))
        colour = "Inductive colour : Set :=\n    Green : colour\n  | Yellow : colour\n  | Mixed : nat -> colour."
        nodes = {"M:Demo.colour": {"kind": "inductive", "printed": ["Demo.colour", "Demo.Green", "Demo.Yellow", "Demo.Mixed"],
                                   "pretty_full": colour.replace("    Green", "  | Green")}}
        # Another case of the same enumeration that stands alone; not one that needs something more.
        self.assertEqual(cases._decoys("Demo.Green", nodes), ["Demo.Yellow"])
        self.assertEqual(cases._decoys("true", nodes), ["false"])
        self.assertEqual(cases._decoys("(Some 2)", nodes), ["None"])
        self.assertEqual(cases._decoys("[:: 1; 2]", nodes), [])

    def test_a_question_does_not_give_its_answer_away(self):
        raw = {"cases": [a_case()], "stats": {}, "examples": 1, "seconds": 0}
        seen = cases.view(raw, {"answers": {}})
        case = seen["cases"][0]
        self.assertEqual(sorted(case["options"]), ["false", "true"])
        self.assertTrue(case["blind"])
        for hidden in ("answer", "sweep", "said", "claimed", "changes", "origins"):
            self.assertNotIn(hidden, case)
        self.assertEqual((seen["counts"]["open"], seen["ruled_out"], seen["could_rule_out"]), (1, 0, 1))
        # The order of the answers says nothing: it is the same every time and does not put the spec's first.
        orders = {tuple(cases.view({"cases": [a_case(id="c%d" % i)], "stats": {}, "examples": 1, "seconds": 0},
                                   {"answers": {}})["cases"][0]["options"]) for i in range(12)}
        self.assertEqual(len(orders), 2)
        # With nothing to choose between, the answer is shown and confirmed.
        alone = cases.view({"cases": [a_case(alternatives=[], decoys=[])], "stats": {}, "examples": 1, "seconds": 0},
                           {"answers": {}})["cases"][0]
        self.assertEqual((alone["blind"], alone["answer"]), (False, "true"))

    def test_an_answer_is_a_verdict_and_agreeing_rules_the_other_reading_out(self):
        root = Path(tempfile.mkdtemp(prefix="rocq-pacta-answers-"))
        self.addCleanup(shutil.rmtree, str(root), True)
        raw = {"cases": [a_case()], "stats": {}, "examples": 1, "seconds": 0}
        self.assertEqual(cases.answer(root, raw, "c1", "true", "Ada")["verdict"], "agree")
        seen = cases.view(raw, cases.load_answers(root))
        case = seen["cases"][0]
        self.assertEqual((seen["counts"]["agree"], seen["ruled_out"]), (1, 1))
        self.assertEqual((case["answer"], case["point"], case["said"]), ("true", 5, "The limit itself is within the limit."))
        self.assertEqual(case["changes"]["false"][0]["after"], "n <? limit")

        self.assertEqual(cases.answer(root, raw, "c1", "false", "Ada")["verdict"], "differ")
        seen = cases.view(raw, cases.load_answers(root))
        self.assertEqual((seen["counts"]["differ"], seen["ruled_out"]), (1, 0))      # a disagreement rules nothing out
        self.assertEqual(cases.answer(root, raw, "c1", "?", "Ada")["verdict"], "unclear")
        self.assertEqual(cases.answer(root, raw, "c1", "!", "Ada")["verdict"], "differ")
        with self.assertRaises(ToolError):
            cases.answer(root, raw, "c1", "maybe", "Ada")
        with self.assertRaises(ToolError):
            cases.answer(root, raw, "gone", "true", "Ada")
        # An answer belongs to its question and to the spec's answer: change either and it is open again.
        moved = {"cases": [a_case(id="c2")], "stats": {}, "examples": 1, "seconds": 0}
        self.assertEqual(cases.view(moved, cases.load_answers(root))["counts"]["open"], 1)
        cases.forget(root, "c1")
        self.assertEqual(cases.load_answers(root)["answers"], {})


@unittest.skipUnless(HAVE_ROCQ, "rocq and dune are required")
class Asking(unittest.TestCase):
    def test_examples_become_questions_with_answers_from_nearby_specs(self):
        root = project(self)
        web = Web(self, root)
        self.addCleanup(lambda: web.server.rocq_pacta_desk.close())
        state = web.ready()
        self.assertEqual(state["build"]["error"], None)
        for _ in range(900):
            status, seen = web.request("/api/cases")
            self.assertEqual(status, 200, seen)
            if seen["status"] != "working":
                break
            time.sleep(0.2)
        self.assertEqual(seen["status"], "ready", seen)
        by = {c["short"]: c for c in seen["cases"] if not c["derived"] and c["kind"] != "pattern"}
        # Every example but the general claim becomes a question: five with a value to compute, two as yes or no.
        self.assertEqual(sorted(by), ["at_the_limit", "far_beyond", "four_fits", "room_left", "roomy_has_spare",
                                      "six_does_not", "well_beyond"])
        self.assertEqual(seen["examples"], 8)

        # A search next to the examples: "beyond 5 9" does not notice <=? for <?, "beyond 5 5" does,
        # and no example says which is right there. So that situation is asked too, and said to be made.
        made = {c["short"]: c for c in seen["cases"] if c["derived"]}
        self.assertEqual(sorted(made), ["roomy_has_spare", "well_beyond"])
        near = made["well_beyond"]
        self.assertEqual((near["asked"], near["derived"]["param"], near["derived"]["was"], near["derived"]["value"]),
                         ("(beyond 5 5)", "n", 9, 5))
        self.assertEqual(sorted(near["options"]), ["false", "true"])
        self.assertNotIn("answer", near)
        # The same search inside an example's data: the plan with what is allowed lowered to what is
        # used is where "spare" would answer differently with <=? for <?.
        inside = made["roomy_has_spare"]
        self.assertEqual((inside["asked"], inside["derived"]["data"], inside["derived"]["param"],
                          inside["derived"]["was"], inside["derived"]["value"]),
                         ("(spare ({| cap := 4; used := 4 |}))", "roomy", "cap", 5, 4))
        self.assertEqual(seen["stats"]["derived"], 2)
        self.assertEqual(seen["could_rule_out"], 4)     # the limit, the subtraction, and the two only the search found

        # A regularity instead of a single case: going up from 1, "within 5 n" is true and then is not.
        # From which n on? The spec says 6; excluding the limit would say 5.
        rules = [c for c in seen["cases"] if c["kind"] == "pattern"]
        self.assertEqual(len(rules), 3)
        rule = next(c for c in rules if c["short"] == "at_the_limit" and c["pattern"]["param"] == "n")
        self.assertEqual((rule["pattern"]["type"], rule["pattern"]["from"], rule["pattern"]["to"], rule["pattern"]["start"]),
                         ("threshold", 1, 16, "true"))
        self.assertEqual(sorted(rule["options"]), ["5", "6", "7", "never"])
        self.assertNotIn("lemma", rule["pattern"])
        self.assertNotIn("sweep", rule)
        status, said = web.request("/api/cases/answer", {"id": rule["id"], "choice": "6", "reviewer": "Ada"})
        rule = next(c for c in said["cases"] if c["id"] == rule["id"])
        self.assertEqual(rule["answered"]["verdict"], "agree")
        self.assertEqual(rule["changes"]["5"][0]["operator"], "<=? to <?")
        # What the kernel computed is sixteen cases; that it is so for every n is a claim, written out to be proved.
        self.assertEqual(rule["pattern"]["lemma"], "forall n : nat, n < 6 -> (within 5) n = true")
        self.assertEqual(web.request("/api/cases/answer", {"id": rule["id"], "choice": None})[0], 200)

        # What the questions reach, of the definitions there are to read.
        self.assertEqual((seen["coverage"]["of"], seen["coverage"]["tested"], seen["coverage"]["reached"],
                          seen["coverage"]["untouched"]), (6, 4, 2, 0))
        self.assertEqual(seen["coverage"]["reached_names"], ["Demo.Limit.cap", "Demo.Limit.used"])

        # An example that states something without computing: whether it is so is asked, and the proof answers.
        self.assertEqual((by["six_does_not"]["kind"], by["six_does_not"]["asked"]), ("claim", "Limit.fits 5 6"))
        self.assertEqual(sorted(by["four_fits"]["options"]), ["does not hold", "holds"])
        self.assertNotIn("answer", by["four_fits"])
        status, said = web.request("/api/cases/answer", {"id": by["six_does_not"]["id"], "choice": "holds", "reviewer": "Ada"})
        six = next(c for c in said["cases"] if c["short"] == "six_does_not")
        self.assertEqual((six["answered"]["verdict"], six["answer"]), ("differ", "does not hold"))
        self.assertEqual(web.request("/api/cases/answer", {"id": six["id"], "choice": None})[0], 200)

        limit = by["at_the_limit"]
        self.assertEqual(limit["about"]["name"], "Demo.Limit.within")
        self.assertEqual(limit["about"]["params"], ["limit", "n"])
        self.assertTrue(limit["about"]["said"].startswith("Is [n] within the limit?"))
        self.assertEqual(sorted(limit["options"]), ["false", "true"])
        self.assertNotIn("answer", limit)

        # "Some 8" is what the spec would say if it added where it subtracts: the kernel computed it.
        room = by["room_left"]
        self.assertEqual(sorted(o.strip("()") for o in room["options"]), ["None", "Some 2", "Some 8"])

        # Agreeing with the spec at the limit rules out the reading that excludes the limit.
        status, seen = web.request("/api/cases/answer", {"id": limit["id"], "choice": "true", "reviewer": "Ada"})
        self.assertEqual(status, 200, seen)
        limit = next(c for c in seen["cases"] if c["id"] == limit["id"])
        self.assertEqual((limit["answered"]["verdict"], limit["answer"], limit["point"]), ("agree", "true", 5))
        self.assertEqual(limit["changes"]["false"][0]["operator"], "<=? to <?")
        self.assertEqual(limit["said"], "The limit itself is within the limit.")
        self.assertEqual((seen["counts"]["agree"], seen["ruled_out"]), (1, 1))
        # The picture: the same question for the numbers around 5, true up to the limit and false beyond.
        sweep = dict(limit["sweep"])
        self.assertEqual((sweep[4], sweep[5], sweep[6]), ("true", "true", "false"))
        self.assertEqual(len(sweep), 16)

        # Expecting what the changed spec gives is a disagreement, and says which line makes the difference.
        other = next(o for o in room["options"] if "8" in o)
        status, seen = web.request("/api/cases/answer", {"id": room["id"], "choice": other, "reviewer": "Ada"})
        room = next(c for c in seen["cases"] if c["id"] == room["id"])
        self.assertEqual(room["answered"]["verdict"], "differ")
        self.assertEqual(room["changes"][other][0]["operator"], "- to +")
        self.assertIn("limit + n", room["changes"][other][0]["after"])
        self.assertEqual(seen["counts"]["differ"], 1)

        # The example in another file is asked too, through a rebuild of what lies between.
        far = by["far_beyond"]
        self.assertEqual(sorted(far["options"]), ["false", "true"])

        # What was answered is on record, and can be taken back.
        self.assertEqual(sorted(json.loads((root / ".trust" / "answers.json").read_text())["answers"]),
                         sorted([limit["id"], room["id"]]))
        events = [e["event"] for e in EventLog(root).entries()]
        self.assertEqual(events.count("case_answered"), 4)
        self.assertEqual(web.request("/api/cases/answer", {"id": limit["id"], "choice": "maybe"})[0], 409)
        status, seen = web.request("/api/cases/answer", {"id": limit["id"], "choice": None})
        self.assertEqual((status, seen["counts"]["agree"], seen["ruled_out"]), (200, 0, 0))
        # Nothing was written to the sources.
        self.assertEqual((root / "theories" / "Limit.v").read_text(), LIMIT)
        self.assertFalse((root / ".trust" / "cases-run").exists())
        # The answers are a record to share, like a sign-off; the builds they were computed in are not.
        ignored = (root / ".trust" / ".gitignore").read_text().split()
        self.assertIn("cases-run/", ignored)
        self.assertNotIn("answers.json", ignored)


if __name__ == "__main__":
    unittest.main()
