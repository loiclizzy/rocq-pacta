"""Spec evidence: examples, probes, and mutation of the definitions."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import HAVE_ROCQ, ROOT, Sandbox

sys.path.insert(0, str(ROOT))
from rocqpacta.evidence import find_examples  # noqa: E402
from rocqpacta.mutate import mutants_of  # noqa: E402
from rocqpacta.toolchain import Project  # noqa: E402

THEOREM = "Example.Check.sort_correct"


def mutate_text(sentence: str):
    return mutants_of("C:x", "Lib.x", "a.v", sentence, 0, len(sentence))


class Mutants(unittest.TestCase):
    def test_each_mutant_is_one_small_readable_change(self):
        text = ('Definition ok (f : nat -> nat) : Prop := (* a <= b *)\n'
                '  forall n, f n <= n + 1 /\\ "x <= y" = "x <= y".')
        found = {(m.operator, m.after) for m in mutate_text(text)}
        self.assertIn(("<= to <", 'forall n, f n < n + 1 /\\ "x <= y" = "x <= y".'), found)
        self.assertIn(("and to or", 'forall n, f n <= n + 1 \\/ "x <= y" = "x <= y".'), found)
        self.assertIn(("forall to exists", 'exists n, f n <= n + 1 /\\ "x <= y" = "x <= y".'), found)
        self.assertIn(("number + 1", 'forall n, f n <= n + 2 /\\ "x <= y" = "x <= y".'), found)
        self.assertIn(("= to <>", 'forall n, f n <= n + 1 /\\ "x <= y" <> "x <= y".'), found)
        operators = [m.operator for m in mutate_text(text)]
        # Nothing inside the comment or the strings, and ":=" and "->" are left alone.
        self.assertEqual(operators.count("<= to <"), 1)
        self.assertEqual(operators.count("= to <>"), 1)
        self.assertNotIn("> to >=", operators)
        for m in mutate_text(text):
            self.assertEqual(m.line, 2)
            self.assertEqual(m.span, (1, 2))

    def test_the_declared_name_and_other_syntax_are_not_mutated(self):
        self.assertEqual(mutate_text("Definition le := 3."), [mutate_text("Definition le := 3.")[0]])
        self.assertEqual([m.operator for m in mutate_text("Definition le := 3.")], ["number + 1"])
        operators = [m.operator for m in mutate_text(
            "Definition f (p : nat * nat) := let '(a, b) := p in if a <=? b then p.1 else x.+1.")]
        self.assertEqual(sorted(operators), ["<=? to <?", "number + 1"])   # the 1 of x.+1, not p.1

    def test_dropping_a_constructor(self):
        text = ("Inductive step : nat -> nat -> Prop :=\n"
                "  | once n : step n (S n)\n"
                "  | twice n : step n (S (S n))\n"
                "  | same n (H : {m | m = n}) : step n n.")
        dropped = [m for m in mutate_text(text) if m.operator == "drop a constructor"]
        self.assertEqual([m.before for m in dropped],
                         ["| once n : step n (S n)", "| twice n : step n (S (S n))",
                          "| same n (H : {m | m = n}) : step n n"])
        self.assertTrue(dropped[2].text.rstrip().endswith("(S (S n))\n  ."))
        self.assertNotIn("twice", dropped[1].text)
        first_unbarred = [m for m in mutate_text("Variant c := red | green.")
                          if m.operator == "drop a constructor"]
        self.assertEqual([" ".join(m.text.split()) for m in first_unbarred],
                         ["Variant c := green.", "Variant c := red ."])
        for untouched in ("Inductive one := only.", "Record r := { a : nat }.",
                          "Inductive a := A | B with b := C | D."):
            self.assertEqual([m for m in mutate_text(untouched) if m.operator == "drop a constructor"], [])


class Examples(unittest.TestCase):
    def test_examples_are_found_under_the_name_the_kernel_uses(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "t").mkdir()
            (root / "t" / "A.v").write_text(
                "Example top : True. Proof. exact I. Qed.\n"
                "Module M.\nSection S.\n(* Example hidden : True. *)\n"
                "#[local] Example inner : True. Proof. exact I. Qed.\nEnd S.\nEnd M.\n"
                "Module Type Sig.\nExample in_sig : True. Proof. exact I. Qed.\nEnd Sig.\n"
                "Module F (X : Sig).\nExample in_functor : True. Proof. exact I. Qed.\nEnd F.\n"
                "Lemma not_an_example : True. Proof. exact I. Qed.\n")
            project = Project(root, "_CoqProject", [("-Q", "t", "Lib")], [], ["t/A.v"],
                              {"t/A.v": "Lib.A"})
            found = [(e["name"], e["line"]) for e in find_examples(project)]
        self.assertEqual(found, [("Lib.A.top", 1), ("Lib.A.M.inner", 5)])


EXTRA_SPEC = """
(** Grows by at most one. *)
Definition bounded (f : nat -> nat) : Prop := forall n : nat, f n <= n + 1.
"""
EXTRA_CHECK = """
From Stdlib Require Import Lia.
Theorem id_bounded : Spec.bounded (fun n => n).
Proof. intro n. lia. Qed.

Theorem never : forall n : nat, n < 0 -> Spec.bounded (fun _ => n).
Proof. intros n H. lia. Qed.

Theorem small_is_bounded : forall c : nat, c <= 1 -> Spec.bounded (fun _ => c).
Proof. intros c H n. lia. Qed.
"""


ONLY_ID = EXTRA_CHECK[:EXTRA_CHECK.index("Theorem never")]


def extend(sb: Sandbox, theorems, check: str = EXTRA_CHECK) -> None:
    sb.append("Spec.v", EXTRA_SPEC)
    sb.append("Check.v", check)
    policy = sb.project / "trust.json"
    data = json.loads(policy.read_text())
    data["theorems"] += ["Example.Check." + t for t in theorems]
    policy.write_text(json.dumps(data))


def section(out: str, theorem: str) -> str:
    """The part of `show` output that belongs to one theorem."""
    start = out.index("\n" + theorem + "\n") if not out.startswith(theorem) else 0
    end = out.find("\n" + "=" * 72, start)
    return out[start:end if end >= 0 else len(out)]


@unittest.skipUnless(HAVE_ROCQ, "needs rocq and dune on PATH")
class Evidence(unittest.TestCase):
    def test_examples_and_probes_on_the_review_sheet(self):
        sb = Sandbox(self, examples=True)
        extend(sb, ["id_bounded", "never", "small_is_bounded"])
        sb.append("Examples.v", """
Example one_is_small : bounded (fun _ => 1).
Proof. apply Check.small_is_bounded. constructor. Qed.

Example unfinished : bounded (fun _ => 0).
Admitted.

Axiom cheat : forall P : Prop, P.
Example cheated : bounded (fun _ => 7).
Proof. apply cheat. Qed.
""")
        sb.edit("Examples.v", "From Example Require Import Spec Sort.",
                "From Example Require Import Spec Sort.\nFrom Example Require Check.")
        code, out = sb.run("show")
        self.assertEqual(code, 0, out)

        main = section(out, THEOREM)
        self.assertIn("premises    none", main)
        self.assertIn("statement   not provable by trivial automation", main)
        self.assertIn("examples    1 of 1 definition to read has one", main)
        self.assertIn("e.g.  sort_small : Sort.sort (3 :: 1 :: 2 :: nil) = (1 :: 2 :: 3 :: nil)", main)
        self.assertIn("not   identity_is_not_sorting : ~ Spec.is_sorting_algorithm", main)
        self.assertLess(main.index("Sort.sort : list nat -> list nat"), main.index("e.g.  sort_small"))

        # The premise n < 0 can never hold; trivial automation finds that out.
        never = section(out, "Example.Check.never")
        self.assertIn("premises    contradict each other", never)
        self.assertIn("this theorem can never be applied", never)

        # A theorem with a premise, and an example that applies it with nothing left open.
        small = section(out, "Example.Check.small_is_bounded")
        self.assertIn("premises    shown to hold by an example", small)
        self.assertIn("applied in  1 example", small)
        self.assertNotIn("No example applies this theorem", small)
        self.assertIn("unfinished (it is not proved (Admitted or Axiom))", small)
        self.assertIn("cheated (its proof rests on Example.Examples.cheat)", small)
        self.assertNotIn("e.g.  cheated", out)

        # id_bounded says very little, and the probe says so.
        self.assertIn("statement   provable by trivial automation", section(out, "Example.Check.id_bounded"))

    def test_a_conditional_theorem_nobody_applies_is_pointed_out(self):
        sb = Sandbox(self, examples=True)
        extend(sb, ["small_is_bounded"])
        code, out = sb.run("show", "small_is_bounded")
        self.assertEqual(code, 0, out)
        self.assertIn("premises    no contradiction found", out)
        self.assertIn("No example applies this theorem with every premise discharged", out)

    def test_a_signoff_remembers_the_examples_its_reviewer_saw(self):
        sb = Sandbox(self, examples=True)
        sb.sign()
        record = json.loads((sb.project / ".trust" / "signoffs.json").read_text())["signoffs"][THEOREM]
        self.assertEqual(sorted(record["evidence"]["examples"]), [
            "Example.Examples.dropping_is_not_sorting", "Example.Examples.identity_is_not_sorting",
            "Example.Examples.sort_keeps_duplicates", "Example.Examples.sort_small"])

        # Examples are not part of the trust base: losing one does not void the
        # sign-off, but the sheet says what the reviewer saw and is gone.
        sb.edit("Examples.v", "Example sort_small : sort [3; 1; 2] = [1; 2; 3].",
                "Example sort_small : sort [2; 1] = [1; 2].")
        text = (sb.project / "theories" / "Examples.v").read_text()
        start = text.index("(** Returning an empty list is rejected")
        (sb.project / "theories" / "Examples.v").write_text(text[:start])
        code, out = sb.verify()
        self.assertEqual(code, 0, out)
        code, out = sb.run("show")
        self.assertIn("since the sign-off", out)
        self.assertIn("Example.Examples.dropping_is_not_sorting is gone", out)
        self.assertIn("Example.Examples.sort_small states something else now", out)


@unittest.skipUnless(HAVE_ROCQ, "needs rocq and dune on PATH")
class Mutation(unittest.TestCase):
    def test_unnoticed_alternatives_are_found_and_an_example_closes_them(self):
        sb = Sandbox(self, examples=True)
        extend(sb, ["id_bounded"], ONLY_ID)
        code, out = sb.run("mutate", "--jobs", "2")
        self.assertEqual(code, 0, out)
        self.assertIn("7 mutants of 2 definitions", out)
        self.assertIn("unnoticed  2", out)
        # The examples reject "sorted or a permutation"; the proof alone would only break.
        self.assertRegex(out, r"noticed\s+Example\.Spec\.is_sorting_algorithm\s+and to or "
                              r"\(line \d+\)\s+by example identity_is_not_sorting")
        self.assertRegex(out, r"noticed\s+Example\.Spec\.bounded\s+\+ to - \(line \d+\)\s+by proof id_bounded")
        self.assertIn("+ Definition bounded (f : nat -> nat) : Prop := forall n : nat, f n < n + 1.", out)
        self.assertIn("+ Definition bounded (f : nat -> nat) : Prop := forall n : nat, f n <= n + 2.", out)
        self.assertFalse((sb.project / ".trust" / "mutate" / "run").exists())
        before = (sb.project / "theories" / "Spec.v").read_text()

        # Nothing is run twice.
        code, out = sb.run("mutate")
        self.assertIn("0 mutants run now, 7 with a current result", out)

        code, out = sb.run("show", "id_bounded")
        self.assertIn("mutants     4 alternatives tried, 2 would go unnoticed", out)
        self.assertIn("unnoticed alternative (<= to <, line", out)

        # One example at the boundary tells both alternatives from the original.
        sb.append("Examples.v", """
From Stdlib Require Import Lia.
Example successor_is_bounded : bounded S.
Proof. intro n. lia. Qed.
Example plus_two_is_not : ~ bounded (fun n => n + 2).
Proof. intro H. specialize (H 0). simpl in H. lia. Qed.
""")
        code, out = sb.run("mutate", "--only", "bounded")
        self.assertEqual(code, 0, out)
        self.assertIn("unnoticed  0", out)
        self.assertRegex(out, r"<= to < \(line \d+\)\s+by example successor_is_bounded")
        self.assertRegex(out, r"number \+ 1 \(line \d+\)\s+by example plus_two_is_not")
        self.assertEqual((sb.project / "theories" / "Spec.v").read_text(), before)

    def test_list_shows_the_plan_without_running_it(self):
        sb = Sandbox(self, examples=True)
        code, out = sb.run("mutate", "--list")
        self.assertEqual(code, 0, out)
        self.assertIn("3 mutants of 1 definition", out)
        self.assertIn("Sorted lt (f l)", out)
        self.assertFalse((sb.project / ".trust" / "mutate" / "results.json").exists())


if __name__ == "__main__":
    unittest.main()
