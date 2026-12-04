"""The proof desk: stepping, repair, save, context, and what makes it scale."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import HAVE_ROCQ, ROOT, Sandbox

sys.path.insert(0, str(ROOT))
from rocqpacta.events import EventLog  # noqa: E402
from rocqpacta.lint import strip_comments  # noqa: E402
from rocqpacta.sentences import (closing_parts, continue_script, doc_comment,  # noqa: E402
                                 format_script, open_braces, outline, scopes, skim_prefix,
                                 split_sentences, split_steps)

FILE = "theories/SortProofs.v"
UNFINISHED = """(** [insert] keeps every element. *)
Lemma insert_perm (x : nat) (l : list nat) :
  Permutation (x :: l) (insert x l).
Proof.
  induction l as [|y l IH]; simpl.
  - reflexivity.
  - destruct (x <=? y).
    + reflexivity.
Admitted.

"""


def unfinish(sb: Sandbox, body: str = UNFINISHED) -> None:
    """Replace the proof of insert_perm in the sandbox."""
    path = sb.project / FILE
    text = path.read_text()
    start, end = text.index("Lemma insert_perm"), text.index("Lemma insert_hdrel")
    path.write_text(text[:start] + body + text[end:])


class Text(unittest.TestCase):
    def test_outline(self):
        text = ("Definition x := 1.\nDefinition y : nat.\nProof. exact 2. Defined.\n"
                "Lemma a : True.\nProof.\n  auto.\nAdmitted.\nLemma b : True.\n")
        found = [(p.name, p.status, p.end - p.body) for p in outline(split_sentences(text))]
        self.assertEqual(found, [("y", "proved", 1), ("a", "admitted", 1), ("b", "open", 0)])

    def test_steps_and_layout(self):
        self.assertEqual(split_steps("intros. { simpl. }"), ["intros.", "{ simpl.", "}"])
        self.assertEqual(split_steps("- destruct x. + auto."), ["- destruct x.", "+ auto."])
        script = format_script(["induction l; simpl.", "- reflexivity.", "-destruct b.", "+ auto.",
                                "+ transitivity y.", "* apply f.", "* apply g.", "exact H.", "- lia."])
        self.assertEqual(script.splitlines(), [
            "  induction l; simpl.", "  - reflexivity.", "  - destruct b.", "    + auto.",
            "    + transitivity y.", "      * apply f.", "      * apply g.", "        exact H.",
            "  - lia."])

    def test_scanning_keeps_offsets_lines_and_what_ends_a_sentence(self):
        text = ('(* a. (* nested. *) "*)" still. *) Lemma a : x.+1 = "a. b" (* c. *).\n'
                'Proof.\n  by rewrite a..b... (* d *)\nQed.(* glued *) Next.\n')
        code = strip_comments(text)
        self.assertEqual(len(code), len(text))
        self.assertEqual(code.count("\n"), text.count("\n"))
        self.assertNotIn("nested", code)
        self.assertIn('"a. b"', code)
        got = [(x.text.split()[0], x.line_start, x.line_end) for x in split_sentences(text)]
        # ".+1" and ".." do not end a sentence, "..." does, a period glued to a comment does not.
        self.assertEqual(got, [("Lemma", 1, 1), ("Proof.", 2, 2), ("by", 3, 3), ("Qed.(*", 4, 4)])

    def test_closing_braces_belong_to_the_script_not_to_qed(self):
        text = ("Lemma a : True /\\ True.\nProof.\n  split.\n  { exact I. }\n"
                "  { { exact I. } (* why *)\n  }\nQed.\nLemma b : True.\nProof. exact I. Qed.\n")
        ss = split_sentences(text)
        proofs = outline(ss)
        self.assertEqual([(p.name, p.status) for p in proofs], [("a", "proved"), ("b", "proved")])
        before, length, word = closing_parts(ss[proofs[0].terminator].text)
        self.assertEqual(before.split(), ["}", "}"])   # the comment between them is blanked
        self.assertEqual(ss[proofs[0].terminator].text[word:], "Qed.")
        self.assertEqual(open_braces(["split.", "{ exact I.", "}\n  { { exact I."]), 2)
        self.assertEqual(open_braces(["split.", "{ exact I.", "}\n  { { exact I.", "} (* why *)\n }"]), 0)
        self.assertEqual(open_braces(["rewrite {1}H.", "move=> {x}."]), 0)

    def test_new_steps_continue_the_layout_already_in_the_file(self):
        text = ("  Section S.\n    Lemma a : P.\n    Proof.\n      split.\n      - split.\n"
                "        + (* keep *) one.\n        + two.\n")
        ss = split_sentences(text)
        laid = continue_script(text, 4, ss[3:], ["three.", "- four\n  (with\n     more).", "+ five."])
        self.assertEqual(laid.splitlines(), [
            "          three.", "      - four", "          (with", "             more).",
            "        + five."])

    def test_scopes_and_doc(self):
        text = ("Module M.\nSection S.\nVariable n : nat.\n(** What it is for. *)\n(* note *)\n"
                "Lemma a : n = n.\nProof. reflexivity. Qed.\nEnd S.\nModule N := M.\n"
                "Lemma b : True.\nProof. exact I. Qed.\nEnd M.\nLemma c : True.\n")
        ss = split_sentences(text)
        where = {s.text.split()[1]: scope for s, scope in zip(ss, scopes(ss)) if s.text.startswith("Lemma")}
        self.assertEqual(where["a"], (("Module", "M"), ("Section", "S")))
        self.assertEqual(where["b"], (("Module", "M"),))   # `Module N := M.` opened nothing
        self.assertEqual(where["c"], ())
        index = next(i for i, s in enumerate(ss) if s.text.startswith("Lemma a"))
        self.assertEqual(doc_comment(text, ss, index), "What it is for.")
        self.assertIsNone(doc_comment(text, ss, index + 3))

    def test_skim_admits_only_what_is_safe_to_admit(self):
        text = ("Lemma a : True.\nProof. slow. Qed.\n"            # skipped
                "Definition d : nat.\nProof. exact 1. Defined.\n"  # computes: kept
                "Section S.\nLemma s : True.\nProof. slow. Qed.\nEnd S.\n"  # in a section: kept
                "Lemma b : True.\nProof.\n  slow.\nQed.\n"         # skipped
                "Lemma target : True.\nProof.\n")
        ss = split_sentences(text)
        texts, lines = skim_prefix(ss, len(ss))
        self.assertEqual(texts, [
            "Lemma a : True.", "Admitted.",
            "Definition d : nat.", "Proof.", "exact 1.", "Defined.",
            "Section S.", "Lemma s : True.", "Proof.", "slow.", "Qed.", "End S.",
            "Lemma b : True.", "Admitted.",
            "Lemma target : True.", "Proof."])
        self.assertEqual(len(lines), len(texts))
        self.assertEqual(lines[-2], 13)

    def test_a_step_says_what_it_said_and_not_the_goal_again(self):
        from rocqpacta.prove import own_messages
        echo = "1 goal (ID 112)\n  \n  q : nat\n  ============================\n  P (a q)"
        self.assertEqual(own_messages(echo), "")
        self.assertEqual(own_messages("hello\n" + echo), "hello")
        self.assertEqual(own_messages("hello"), "hello")
        self.assertEqual(own_messages("No more goals."), "")
        self.assertEqual(own_messages("This subproof is complete, but there are some unfocused "
                                      "goals.\nFocus next goal with bullet -."), "")
        # Words about goals in a message are a message.
        self.assertEqual(own_messages("2 goals were solved by auto"), "2 goals were solved by auto")

    def test_mirror_drops_products_without_a_source(self):
        from rocqpacta.toolchain import Project, mirror
        dest = Path(tempfile.mkdtemp())
        (dest / "t").mkdir()
        for name in ("t/A.v", "t/A.vo", "t/.A.aux", "t/Gone.vo", "t/Gone.glob", "t/.Gone.aux", "junk.txt"):
            (dest / name).write_text("old")
        project = Project(root=dest, coqproject="_CoqProject", mappings=[("-Q", "t", "T")],
                          extra_args=[], files=["t/A.v"], modules={"t/A.v": "T.A"})
        mirror({"t/A.v": b"new", "_CoqProject": b"-Q t T\n"}, project, dest)
        left = sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file())
        self.assertEqual(left, ["_CoqProject", "t/.A.aux", "t/A.v", "t/A.vo"])
        self.assertEqual((dest / "t/A.v").read_text(), "new")


@unittest.skipUnless(HAVE_ROCQ, "needs rocq and dune on PATH")
class ProofDesk(unittest.TestCase):
    def setUp(self):
        from rocqpacta.prove import Prover
        self.sb = Sandbox(self)
        unfinish(self.sb)
        self.prover = Prover(self.sb.project)
        self.addCleanup(self.prover.close)

    def test_finish_a_proof_and_write_it_back(self):
        p = self.prover
        statuses = {x["name"]: x["status"] for x in p.outline()["files"][2]["proofs"]}
        self.assertEqual(statuses["insert_perm"], "admitted")

        opened = p.open(FILE, "insert_perm")
        self.assertEqual([s["text"] for s in opened["steps"]],
                         ["induction l as [|y l IH]; simpl.", "- reflexivity.",
                          "- destruct (x <=? y).", "+ reflexivity."])
        self.assertEqual((opened["pending"], opened["error"]), ([], None))
        here = opened["steps"][-1]
        self.assertIn("Focus next goal with bullet +", here["goals"])

        # A step that fails changes nothing and hands back what was not run.
        bad = p.step(here["state"], "+ transitivity (y :: x :: l). * bogus. * auto.")
        self.assertEqual([s["text"] for s in bad["steps"]], ["+ transitivity (y :: x :: l)."])
        self.assertIn("bogus", bad["error"]["message"])
        self.assertEqual(bad["rest"], "* bogus. * auto.")

        # Closing commands go through Save, which also writes the file.
        refused = p.step(here["state"], "Qed.")
        self.assertIn("Use Save", refused["error"]["message"])
        with self.assertRaises(Exception) as caught:
            p.save(here["state"])
        self.assertIn("still open goals", str(caught.exception))

        done = p.step(here["state"], "+ transitivity (y :: x :: l). * apply perm_swap. * apply perm_skip. exact IH")
        self.assertIsNone(done["error"])
        self.assertEqual(done["steps"][-1]["goals"], "No more goals.")
        self.assertEqual(done["steps"][-1]["count"], 0)
        self.assertIn("perm_swap", p.query(here["state"], "Search Permutation cons")["output"])

        saved = p.save(done["steps"][-1]["state"])
        self.assertEqual((saved["file"], saved["closer"], saved["steps"]), (FILE, "Qed.", 8))
        text = (self.sb.project / FILE).read_text()
        self.assertIn("""    + transitivity (y :: x :: l).
      * apply perm_swap.
      * apply perm_skip.
        exact IH.
Qed.

Lemma insert_hdrel""", text)
        self.assertNotIn("Admitted", text)
        self.assertIsNone(p.check_file(FILE))
        code, out = self.sb.verify("--allow-unsigned")
        self.assertEqual(code, 0, out)
        last = EventLog(self.sb.project).entries()[-1]
        self.assertEqual((last["actor"], last["event"], last["data"]["lemma"]), ("human", "proof_saved", "insert_perm"))

    def test_a_step_reports_its_messages_without_reprinting_the_goal(self):
        p = self.prover
        here = p.open(FILE, "insert_perm")["steps"][-1]
        # The toplevel prints the goals again after a step that changes them;
        # the desk has a pane for the goals and must not show them twice.
        moved = p.step(here["state"], "+ transitivity (y :: x :: l).")["steps"][0]
        self.assertEqual(moved["messages"], "")
        self.assertIn("====", moved["goals"])
        said = p.step(moved["state"], 'idtac "hello".')["steps"][0]
        self.assertEqual(said["messages"], "hello")

    def test_saving_touches_only_what_changed(self):
        """A proof desk that rewrote every proof it saved would bury the real
        change in the diff: what was in the file and still stands stays as it
        is, comments and layout included."""
        path = self.sb.project / FILE
        path.write_text(path.read_text() + """
Section Deep.
  Variable n : nat.

  Lemma braces : (n = n /\\ True) /\\ True.
  Proof.
    split.
    { split.
      { reflexivity. }   (* first *)
      (* a comment between steps *)
      { exact I. }
    }
    exact I.
  Admitted.

  Lemma last_brace : True /\\ True.
  Proof.
    split.
    { exact I. }
    { exact I. }
  Qed.

  Lemma partly : (True /\\ True) /\\ n = n.
  Proof.
    split.
    - split.
      + (* keep me *) exact I.
      + idtac.
  Admitted.
End Deep.
""")
        p = self.prover
        before = path.read_text()

        opened = p.open(FILE, "braces")
        self.assertEqual((opened["pending"], opened["error"]), ([], None))
        saved = p.save(opened["steps"][-1]["state"])
        self.assertEqual((saved["kept"], saved["written"], saved["changed"]), (5, 0, True))
        after = path.read_text()
        self.assertEqual(after, before.replace("    exact I.\n  Admitted.", "    exact I.\n  Qed."))

        # The brace in front of Qed is a step of the script: without it Qed is refused.
        opened = p.open(FILE, "last_brace")
        self.assertEqual([s["text"] for s in opened["steps"]][-1], "}")
        self.assertEqual([s["braces"] for s in opened["steps"]], [0, 1, 1, 0])
        with self.assertRaises(Exception) as caught:
            p.save(opened["steps"][-2]["state"])
        self.assertIn("a brace is still open", str(caught.exception))
        saved = p.save(opened["steps"][-1]["state"])
        self.assertFalse(saved["changed"])
        self.assertEqual(path.read_text(), after)

        opened = p.open(FILE, "partly")
        done = p.step(opened["steps"][-1]["state"], "exact I. - reflexivity")
        self.assertIsNone(done["error"])
        saved = p.save(done["steps"][-1]["state"])
        self.assertEqual((saved["kept"], saved["written"]), (4, 2))
        self.assertIn("""      + (* keep me *) exact I.
      + idtac.
        exact I.
    - reflexivity.
  Qed.
End Deep.""", path.read_text())
        self.assertIsNone(p.check_file(FILE))

    def test_repairing_a_broken_proof_starts_at_the_break(self):
        unfinish(self.sb, UNFINISHED.replace("    + reflexivity.\nAdmitted.", "    + reflexivity.\n    + apply IH.\nQed."))
        opened = self.prover.open(FILE, "insert_perm")
        self.assertEqual(len(opened["steps"]), 4)
        self.assertEqual(opened["pending"], ["+ apply IH."])
        self.assertIn("Unable to unify", opened["error"]["message"])
        # A later proof can still be opened: the broken one above it is admitted, not replayed.
        later = self.prover.open(FILE, "insert_sorted")
        self.assertIsNone(later["error"])
        self.assertEqual(later["steps"][-1]["goals"], "No more goals.")

    def test_save_refuses_a_file_that_changed_above_the_proof(self):
        opened = self.prover.open(FILE, "insert_perm")
        done = self.prover.step(opened["steps"][-1]["state"], "+ transitivity (y :: x :: l); auto using perm_swap.")
        self.assertEqual(done["steps"][-1]["goals"], "No more goals.")
        path = self.sb.project / FILE
        path.write_text(path.read_text().replace("Import ListNotations.", "Import ListNotations.\nDefinition extra := 0."))
        with self.assertRaises(Exception) as caught:
            self.prover.save(done["steps"][-1]["state"])
        self.assertIn("changed on disk", str(caught.exception))

    def test_context_says_where_it_is_and_what_needs_it(self):
        from rocqpacta.policy import Policy
        from rocqpacta.toolchain import analyze
        policy = Policy.load(self.sb.project)
        dump = analyze(self.sb.project, policy, fresh=True, with_rocqchk=False).dump
        audited = ["Example.Check.sort_correct"]

        c = self.prover.context(FILE, "insert_hdrel", dump["graph"], audited)
        self.assertEqual((c["module"], c["position"], c["of"], c["previous"], c["next"]),
                         ("Example.SortProofs", 2, 4, "insert_perm", "insert_sorted"))
        chain = [x["name"] for x in c["graph"]["needed_by"][0]["chain"]]
        self.assertEqual(chain, ["Example.Check.sort_correct", "Example.SortProofs.sort_is_sorting",
                                 "Example.SortProofs.insert_sorted", "Example.SortProofs.insert_hdrel"])
        self.assertEqual([x["lemma"] for x in c["graph"]["used_by"]], ["insert_sorted"])
        self.assertEqual(c["graph"]["needed_by"][0]["chain"][2]["file"], FILE)

        c = self.prover.context(FILE, "insert_perm", dump["graph"], audited)
        self.assertEqual(c["doc"], "[insert] keeps every element.")
        self.assertEqual(c["status"], "admitted")
        self.assertEqual(len(c["graph"]["needed_by"][0]["chain"]), 3)

        # The audited theorem itself: what a person signs, not a lemma for something else.
        c = self.prover.context("theories/Check.v", "sort_correct", dump["graph"], audited)
        self.assertTrue(c["graph"]["audited"])
        self.assertFalse(self.prover.context(FILE, "insert_perm", dump["graph"], audited)["graph"]["audited"])

        # A lemma nothing audited depends on is said to be just that.
        with open(str(self.sb.project / FILE), "a") as handle:
            handle.write("\nLemma spare : 1 + 1 = 2.\nProof. reflexivity. Qed.\n")
        c = self.prover.context(FILE, "spare", dump["graph"], audited)
        self.assertEqual(c["graph"], {"known": False, "needed_by": [], "used_by": [], "uses": []})
        self.assertIsNone(self.prover.context(FILE, "spare", None, audited)["graph"])


@unittest.skipUnless(HAVE_ROCQ, "needs rocq and dune on PATH")
class Incremental(unittest.TestCase):
    @staticmethod
    def compiled(analysis):
        return [e["cmd"][-1] for e in analysis.log.entries
                if e["cmd"][:2] == ["rocq", "compile"] and "TrustDriver" not in e["cmd"][-1]]

    def test_only_what_changed_is_rebuilt_and_the_answer_matches_a_clean_build(self):
        from rocqpacta.closure import build_trust_base
        from rocqpacta.policy import Policy
        from rocqpacta.toolchain import analyze
        sb = Sandbox(self)
        policy = Policy.load(sb.project)

        def trust_hash(analysis):
            return build_trust_base(analysis.dump, analysis.dump["roots"][0], policy).trust_hash

        first = analyze(sb.project, policy, fresh=True, with_rocqchk=False)
        self.assertEqual(len(self.compiled(first)), 4)
        again = analyze(sb.project, policy, fresh=True, with_rocqchk=False)
        self.assertEqual(self.compiled(again), [])

        # Touch the proofs: the spec and the implementation are not recompiled.
        sb.append("SortProofs.v", "\nLemma unrelated : 1 + 1 = 2.\nProof. reflexivity. Qed.\n")
        third = analyze(sb.project, policy, fresh=True, with_rocqchk=False)
        self.assertEqual(self.compiled(third), ["theories/SortProofs.v", "theories/Check.v"])

        clean = analyze(sb.project, policy, fresh=True, with_rocqchk=False, clean=True)
        self.assertEqual(len(self.compiled(clean)), 4)
        self.assertEqual(trust_hash(third), trust_hash(clean))
        self.assertEqual(third.dump["graph"]["roots"], ["C:Example.Check.sort_correct"])
        # Nothing was built inside the project's own source tree.
        self.assertEqual(list(sb.project.glob("theories/*.vo")), [])

    def test_a_broken_file_is_reported_with_its_line(self):
        from rocqpacta.policy import Policy
        from rocqpacta.toolchain import ToolError, analyze
        sb = Sandbox(self)
        sb.edit("SortProofs.v", "    + apply insert_sorted. exact IHs.", "    + exact IHs.")
        with self.assertRaises(ToolError) as caught:
            analyze(sb.project, Policy.load(sb.project), fresh=True, with_rocqchk=False)
        self.assertIn("theories/SortProofs.v does not compile (line 47)", str(caught.exception))


@unittest.skipUnless(HAVE_ROCQ, "needs rocq and dune on PATH")
class ProofDeskOverHttp(unittest.TestCase):
    def test_prove_from_the_page(self):
        from test_web import Web
        sb = Sandbox(self)
        unfinish(sb)
        web = Web(self, sb.project)
        state = web.ready()
        self.assertEqual(state["unproved_total"], 1)
        self.assertEqual(state["unproved"][0]["name"], "insert_perm")
        # The admitted lemma shows up as an assumption of the theorem, with a way to prove it.
        _, theorem = web.request("/api/theorem?name=Example.Check.sort_correct")
        link = next(a for a in theorem["assumptions"] if a["name"].endswith("insert_perm"))["prove"]
        self.assertEqual(link, {"file": FILE, "lemma": "insert_perm"})
        _, context = web.request("/api/proof/context?file=%s&lemma=insert_perm" % FILE)
        self.assertTrue(context["graph_current"])
        self.assertEqual(context["graph"]["needed_by"][0]["theorem"], "Example.Check.sort_correct")

        status, opened = web.request("/api/proof/open", {"file": FILE, "lemma": "insert_perm"})
        self.assertEqual(status, 200, opened)
        here = opened["steps"][-1]["state"]
        status, tried = web.request("/api/proof/step", {"state": here, "text": "+ auto", "timeout": 1})
        self.assertEqual(tried["steps"][0]["text"], "+ auto.")
        status, found = web.request("/api/proof/step", {"state": here, "text": "Search Permutation cons"})
        self.assertIn("perm_swap", found["output"])
        self.assertEqual(found["steps"], [])
        status, done = web.request("/api/proof/step", {
            "state": here, "text": "+ transitivity (y :: x :: l); auto using perm_swap."})
        self.assertEqual(done["steps"][-1]["goals"], "No more goals.")
        status, out = web.request("/api/proof/save", {"state": "s999"})
        self.assertEqual(status, 409, out)
        status, saved = web.request("/api/proof/save", {"state": done["steps"][-1]["state"]})
        self.assertEqual(status, 200, saved)

        state = web.ready()
        self.assertEqual(state["unproved_total"], 0)
        self.assertEqual(state["counts"]["axioms"], 0)
        self.assertEqual(web.request("/api/proof/open", {"file": "../x.v", "lemma": "y"})[0], 409)
        self.assertEqual(web.request("/api/proof/open", {"file": FILE, "lemma": "y"}, token="no")[0], 401)


if __name__ == "__main__":
    unittest.main()
