"""Words into Rocq: a statement said in plain language becomes a draft that
Rocq has compiled, after the questions it needed; a hint becomes proof steps.
The writer is a stand-in here: what is tested is everything around it."""

import json
import unittest

from helpers import HAVE_ROCQ, ROOT, Sandbox
from test_web import Web

import sys
sys.path.insert(0, str(ROOT))
from rocqpacta import words  # noqa: E402
from rocqpacta.events import EventLog  # noqa: E402


class Parts(unittest.TestCase):
    def test_a_draft_states_one_thing_and_assumes_nothing(self):
        ok = {"kind": "theorem", "name": "sorted_twice", "rocq": "Theorem sorted_twice : forall l, sort (sort l) = sort l."}
        self.assertIsNone(words.tidy(ok))
        self.assertEqual(words.addition(ok), ok["rocq"] + "\nAdmitted.")
        for rocq, why in (("Axiom a : False.", "Axiom"), ("Theorem t : True. Proof. exact I. Qed.", "one sentence"),
                          ("Theorem t : True", "period"), ("Require Import Foo. Theorem t : True.", "Require"),
                          ("", "empty")):
            self.assertIn(why, words.tidy(dict(ok, rocq=rocq)) or "", rocq)
        self.assertIn("not a name", words.tidy(dict(ok, name="two words")))
        definition = {"kind": "definition", "name": "small", "rocq": "Definition small (n : nat) : Prop := n < 3."}
        self.assertIsNone(words.tidy(definition))
        self.assertEqual(words.addition(definition), definition["rocq"])

    def test_it_goes_at_the_end_inside_the_module_the_file_ends_with(self):
        self.assertEqual(words.place("Definition a := 1.\n", "Definition b := a."),
                         "Definition a := 1.\n\nDefinition b := a.\n")
        inside = words.place("Module M.\nDefinition a := 1.\nEnd M.\n", "Definition b := a.")
        self.assertEqual(inside, "Module M.\nDefinition a := 1.\n\nDefinition b := a.\n\nEnd M.\n")

    def test_steps_stop_at_what_may_not_be_there(self):
        said = []

        def writer(kind, system, prompt, schema):
            said.append((kind, prompt))
            return {"steps": ["intros l", "- induction l.", "simpl", "Qed.", "auto."], "says": "By induction."}
        words.MODEL = writer
        self.addCleanup(setattr, words, "MODEL", None)
        got = words.proof_steps("Lemma x : P.", ["intro n."], "1 goal\n  P", "by induction on l", "")
        self.assertEqual(got, {"steps": ["intros l.", "- induction l.", "simpl."], "says": "By induction."})
        self.assertEqual(said[0][0], "proof")
        for part in ("Lemma x : P.", "intro n.", "1 goal", "by induction on l"):
            self.assertIn(part, said[0][1])


@unittest.skipUnless(HAVE_ROCQ, "needs rocq and dune on PATH")
class Writing(unittest.TestCase):
    def setUp(self):
        self.sb = Sandbox(self)
        self.web = Web(self, self.sb.project)
        self.web.ready()
        self.asked = []
        self.replies = []

        def writer(kind, system, prompt, schema):
            self.asked.append((kind, prompt))
            return self.replies.pop(0)
        words.MODEL = writer
        self.addCleanup(setattr, words, "MODEL", None)

    def test_words_become_a_statement_rocq_has_compiled(self):
        web, file = self.web, "theories/SortProofs.v"
        before = (self.sb.project / file).read_text()
        seen = web.request("/api/words")[1]
        self.assertTrue(seen["writer"]["ok"])
        self.assertIn(file, seen["files"])
        self.assertIn("theories/Spec.v", seen["spec_files"])
        self.assertEqual(web.request("/api/words/spec", {"words": "x", "file": file}, token=None)[0], 401)
        self.assertEqual(web.request("/api/words/spec", {"words": "x", "file": "../etc/passwd"})[0], 400)

        # The words can be read two ways: the writer asks, and nothing is drafted.
        question = {"question": "Should sorting twice give the same list, or only the same elements?",
                    "options": ["the same list", "the same elements"]}
        self.replies = [{"questions": [question], "kind": "theorem", "name": "", "rocq": "", "says": ""}]
        status, got = web.request("/api/words/spec", {"words": "sorting twice changes nothing", "file": file})
        self.assertEqual((status, got.get("questions")), (200, [question]))
        self.assertIn("sorting twice changes nothing", self.asked[0][1])
        self.assertIn(before.strip()[:60], self.asked[0][1])        # the writer is shown the file it writes for

        # Answered. The first draft names something that does not exist; Rocq says so, the
        # writer is told, and the second draft compiles.
        bad = {"questions": [], "kind": "theorem", "name": "sort_twice",
               "rocq": "Theorem sort_twice : forall l, sorted_again (sort l) = sort l.", "says": "Sorting twice is sorting once."}
        good = dict(bad, rocq="Theorem sort_twice : forall l : list nat, sort (sort l) = sort l.")
        self.replies = [bad, good]
        answers = [{"question": question["question"], "answer": "the same list"}]
        status, got = web.request("/api/words/spec", {"words": "sorting twice changes nothing", "file": file, "answers": answers})
        self.assertEqual(status, 200, got)
        self.assertEqual((got["error"], got["rounds"], got["draft"]["rocq"]), (None, 2, good["rocq"]))
        self.assertEqual(got["draft"]["added"], good["rocq"] + "\nAdmitted.")
        self.assertIn("the same list", self.asked[1][1])
        self.assertIn("sorted_again", self.asked[2][1])            # its own draft, with what Rocq answered
        self.assertIn("What Rocq answered", self.asked[2][1])
        # Nothing has been written.
        self.assertEqual((self.sb.project / file).read_text(), before)

        # A draft that never compiles is shown with what Rocq says, and cannot be added.
        self.replies = [bad, bad, bad]
        status, stuck = web.request("/api/words/spec", {"words": "again", "file": file})
        self.assertEqual((status, stuck["rounds"]), (200, 3))
        self.assertIn("sorted_again", stuck["error"])
        self.assertEqual(web.request("/api/words/add", dict(file=file, **bad))[0], 409)
        self.assertEqual(web.request("/api/words/add", dict(file=file, kind="theorem", name="a", rocq="Axiom a : False."))[0], 409)
        self.assertEqual((self.sb.project / file).read_text(), before)

        # Adding puts it in the file, unproved, and says where.
        status, added = web.request("/api/words/add", {"file": file, "kind": "theorem", "name": "sort_twice", "rocq": good["rocq"]})
        self.assertEqual(status, 200, added)
        after = (self.sb.project / file).read_text()
        self.assertTrue(after.startswith(before.rstrip("\n")[:200]))
        self.assertIn(good["rocq"] + "\nAdmitted.", after)
        self.assertEqual(after.splitlines()[added["line"] - 1], good["rocq"])
        events = [(e["actor"], e["event"]) for e in EventLog(self.sb.project).entries()]
        self.assertIn(("agent", "words_drafted"), events)
        self.assertIn(("human", "words_added"), events)

    def test_a_larger_result_is_an_outline_rocq_has_compiled(self):
        web, file = self.web, "theories/SortProofs.v"
        before = (self.sb.project / file).read_text()
        lemma = {"kind": "lemma", "name": "sort_keeps", "rocq": "Lemma sort_keeps : forall l : list nat, Permutation l (sort l).",
                 "says": "Sorting keeps every element."}
        plan = {"questions": [], "look_up": [], "existing": ["insert_perm", "sort", "nothing_like_this"], "items": [lemma],
                "name": "sort_length", "rocq": "Theorem sort_length : forall l : list nat, length (sort l) = length l.",
                "proof": ["intro l.", "symmetry.", "apply Permutation_length.", "apply sort_keeps."], "says": "Sorting keeps the length."}
        wrong = dict(plan, proof=["intro l.", "apply sort_keeps."])

        # The first outline's proof of the result does not go through; Rocq says so, and the second does.
        self.replies = [wrong, plan]
        status, got = web.request("/api/words/plan", {"words": "sorting keeps the length", "file": file})
        self.assertEqual(status, 200, got)
        self.assertEqual((got["error"], got["linked"], got["rounds"]), (None, True, 2))
        # The writer was shown what the file and the files it loads already have, as they are stated.
        self.assertIn("Lemma insert_perm", self.asked[0][1])
        self.assertIn("Fixpoint sort", self.asked[0][1])
        self.assertIn("theories/Sort.v", self.asked[0][1])
        self.assertIn("What Rocq answered", self.asked[1][1])
        # What it stands on is what the project really has, with where it is; a name it made up is dropped.
        self.assertEqual([(e["name"], e["file"]) for e in got["plan"]["existing"]],
                         [("insert_perm", "theories/SortProofs.v"), ("sort", "theories/Sort.v")])
        added = got["plan"]["added"]
        self.assertIn(lemma["rocq"] + "\nAdmitted.", added)
        self.assertTrue(added.rstrip().endswith("apply sort_keeps.\nQed."))
        self.assertEqual((self.sb.project / file).read_text(), before)

        # An outline whose result cannot be proved from its lemmas is kept only as statements, and said to be unchecked.
        self.replies = [wrong, wrong, wrong]
        status, loose = web.request("/api/words/plan", {"words": "again", "file": file})
        self.assertEqual((status, loose["linked"], loose["rounds"]), (200, False, 3))
        self.assertTrue(loose["plan"]["added"].rstrip().endswith(plan["rocq"] + "\nAdmitted."))
        self.assertIn("sort_keeps", loose["error"] + loose["plan"]["added"])

        # Not an outline: an axiom among the lemmas, a proof that gives up.
        bad = dict(plan, items=[dict(lemma, rocq="Axiom sort_keeps : False.")])
        self.assertEqual(web.request("/api/words/plan/add", dict(file=file, linked=True, **bad))[0], 409)
        self.assertEqual(web.request("/api/words/plan/add", dict(file=file, linked=True, **dict(plan, proof=["admit."])))[0], 409)
        self.assertEqual(web.request("/api/words/plan/add", dict(file=file, linked=True, **wrong))[0], 409)   # Rocq refuses it
        self.assertEqual((self.sb.project / file).read_text(), before)

        status, done = web.request("/api/words/plan/add", dict(file=file, linked=True, **plan))
        self.assertEqual(status, 200, done)
        self.assertEqual((done["name"], done["unproved"]), ("sort_length", ["sort_keeps"]))
        after = (self.sb.project / file).read_text()
        self.assertIn(added, after)
        events = [(e["actor"], e["event"]) for e in EventLog(self.sb.project).entries()]
        self.assertIn(("agent", "words_planned"), events)
        self.assertIn(("human", "words_plan_added"), events)

    def test_in_a_large_project_the_writer_asks_what_to_see(self):
        known = [{"name": "fact_%d" % k, "kind": "Lemma", "file": "A.v", "line": k, "said": None,
                  "text": "Lemma fact_%d : %s." % (k, "x" * 400)} for k in range(200)]
        plan = {"questions": [], "existing": ["fact_7"], "items": [], "name": "t", "rocq": "Theorem t : True.",
                "proof": ["exact I."], "says": "True."}
        self.replies = [dict(plan, look_up=["fact_7", "fact_9"], rocq="", name="", proof=[]), dict(plan, look_up=[])]
        got = words.draft_plan("A.v", "", "something", [], known, lambda added: None)
        self.assertEqual((got["linked"], got["rounds"]), (True, 1))
        # First only the names; then the two it asked for, written out.
        self.assertIn("fact_150", self.asked[0][1])
        self.assertNotIn("x" * 400, self.asked[0][1])
        self.assertIn("Lemma fact_7 : " + "x" * 400, self.asked[1][1])
        self.assertNotIn("Lemma fact_8 :", self.asked[1][1])

    def test_a_hint_becomes_steps_the_desk_runs(self):
        self.replies = [{"steps": ["intros.", "admit.", "auto."], "says": "Introduce, then finish."}]
        status, got = self.web.request("/api/words/proof", {"statement": "Lemma a : True.", "goals": "1 goal\n  True",
                                                            "words": "trivial", "done": []})
        self.assertEqual((status, got["steps"], got["says"]), (200, ["intros."], "Introduce, then finish."))
        self.assertEqual(self.web.request("/api/words/proof", {"statement": "Lemma a : True.", "goals": "g"})[0], 400)


if __name__ == "__main__":
    unittest.main()
