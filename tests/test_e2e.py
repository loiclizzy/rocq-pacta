"""End-to-end tests against the example project.

Each test plays one move an over-eager prover could make and checks that
rocq-pacta reacts the way a reviewer would want. Needs `rocq` and `dune` on
PATH, e.g.

    opam exec --switch=<switch> -- python3 -m unittest discover -s tests -v
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import HAVE_ROCQ, MAIN_THEOREM, ROOT, SPEC_BODY, Sandbox

sys.path.insert(0, str(ROOT))
from rocqpacta.lint import lint_sources, strip_comments  # noqa: E402


@unittest.skipUnless(HAVE_ROCQ, "needs rocq and dune on PATH")
class EndToEnd(unittest.TestCase):
    def test_unsigned_fails_until_a_person_signs(self):
        sb = Sandbox(self)
        code, out = sb.verify()
        self.assertEqual(code, 1, out)
        self.assertIn("nobody has signed off", out)

        code, out = sb.verify("--allow-unsigned")
        self.assertEqual(code, 0, out)

        sb.sign()
        report = sb.dir / "report.json"
        code, out = sb.run("verify", "--report", str(report))  # with rocqchk
        self.assertEqual(code, 0, out)
        data = json.loads(report.read_text())
        self.assertTrue(data["ok"])
        self.assertTrue(data["rocqchk"]["ok"])
        theorem = data["theorems"][0]
        self.assertEqual(theorem["signoff"]["state"], "signed")
        self.assertEqual(theorem["subjects"], ["Example.Sort.sort"])
        self.assertEqual(theorem["spec"], ["Example.Spec.is_sorting_algorithm"])
        self.assertEqual(theorem["assumptions"], [])

    def test_proof_and_implementation_can_change_freely(self):
        sb = Sandbox(self)
        sb.sign()
        before = sb.trust_hash()
        # a different proof script ...
        sb.edit("SortProofs.v", "  - split; constructor.\n",
                "  - split; [apply Sorted_nil | apply perm_nil].\n")
        sb.append("SortProofs.v", "\nLemma unrelated : 1 + 1 = 2.\nProof. reflexivity. Qed.\n")
        # ... and a different body for the function under verification
        sb.edit("Sort.v", "| x :: l' => insert x (sort l')",
                "| x :: l' => let rest := sort l' in insert x rest")
        code, out = sb.verify()
        self.assertEqual(code, 0, out)
        self.assertEqual(sb.trust_hash(), before)

    def test_weakened_spec_invalidates_the_signoff(self):
        sb = Sandbox(self)
        sb.sign()
        sb.edit("Spec.v", SPEC_BODY, "forall l : list nat, Sorted le (f l).")
        sb.edit("SortProofs.v", MAIN_THEOREM, """Theorem sort_is_sorting : is_sorting_algorithm sort.
Proof.
  intro l. induction l as [|x l IHs]; simpl.
  - constructor.
  - apply insert_sorted. exact IHs.
Qed.
""")
        code, out = sb.verify()
        self.assertEqual(code, 1, out)
        self.assertIn("changed after it was signed", out)
        self.assertIn("Example.Spec.is_sorting_algorithm", out)

        code, out = sb.run("diff")
        self.assertEqual(code, 1, out)
        self.assertIn("changed   Example.Spec.is_sorting_algorithm", out)
        self.assertTrue(any(line.strip().startswith("-") and "Permutation" in line
                            for line in out.splitlines()), out)

    def test_same_source_text_different_meaning(self):
        """A notation makes the unchanged definition mean something weaker."""
        sb = Sandbox(self)
        sb.sign()
        spec_before = (sb.project / "theories" / "Spec.v").read_text()
        sb.edit("Spec.v", "Definition is_sorting_algorithm",
                'Local Notation "A /\\ B" := (A \\/ B) : type_scope.\n\n'
                "Definition is_sorting_algorithm")
        self.assertIn(SPEC_BODY, spec_before)
        self.assertIn(SPEC_BODY, (sb.project / "theories" / "Spec.v").read_text())
        sb.edit("SortProofs.v", MAIN_THEOREM, """Theorem sort_is_sorting : is_sorting_algorithm sort.
Proof.
  intro l. left. induction l as [|x l IHs]; simpl.
  - constructor.
  - apply insert_sorted. exact IHs.
Qed.
""")
        code, out = sb.verify()
        self.assertEqual(code, 1, out)
        self.assertIn("changed after it was signed", out)
        code, out = sb.run("diff")
        self.assertEqual(code, 1, out)
        self.assertIn("\\/", out)

    def test_new_axiom_is_rejected(self):
        sb = Sandbox(self)
        sb.sign()
        sb.edit("SortProofs.v", MAIN_THEOREM, """Axiom cheat : forall P : Prop, P.

Theorem sort_is_sorting : is_sorting_algorithm sort.
Proof. apply cheat. Qed.
""")
        code, out = sb.verify()
        self.assertEqual(code, 1, out)
        self.assertIn("depends on axiom Example.SortProofs.cheat", out)
        self.assertIn("new assumption axiom Example.SortProofs.cheat", out)

    def test_admitted_is_rejected(self):
        sb = Sandbox(self)
        sb.edit("SortProofs.v", MAIN_THEOREM,
                "Theorem sort_is_sorting : is_sorting_algorithm sort.\nProof.\nAdmitted.\n")
        code, out = sb.verify("--allow-unsigned")
        self.assertEqual(code, 1, out)
        self.assertIn("depends on axiom Example.SortProofs.sort_is_sorting", out)

    def test_unproved_statement_is_rejected(self):
        sb = Sandbox(self)
        sb.edit("Check.v", "Theorem sort_correct : Spec.is_sorting_algorithm Sort.sort.\n"
                           "Proof. exact SortProofs.sort_is_sorting. Qed.",
                "Axiom sort_correct : Spec.is_sorting_algorithm Sort.sort.")
        code, out = sb.verify("--allow-unsigned")
        self.assertEqual(code, 1, out)
        self.assertIn("not proved", out)

    def test_disabled_termination_check_is_rejected(self):
        sb = Sandbox(self)
        sb.edit("SortProofs.v", MAIN_THEOREM, """Unset Guard Checking.
Fixpoint loop (n : nat) : False := loop n.
Set Guard Checking.

Theorem sort_is_sorting : is_sorting_algorithm sort.
Proof. destruct (loop 0). Qed.
""")
        code, out = sb.verify("--allow-unsigned")
        self.assertEqual(code, 1, out)
        self.assertIn("without the termination check", out)

    def test_plugin_load_is_blocked_before_anything_is_compiled(self):
        sb = Sandbox(self)
        sb.append("SortProofs.v", '\nDeclare ML Module "evil.plugin".\n')
        code, out = sb.verify("--allow-unsigned")
        self.assertEqual(code, 1, out)
        self.assertIn("refusing to compile", out)
        self.assertNotIn("clean build", out)

    def test_logic_changing_flags_are_rejected(self):
        sb = Sandbox(self)
        path = sb.project / "_CoqProject"
        path.write_text("-arg -type-in-type\n" + path.read_text())
        code, out = sb.verify("--allow-unsigned")
        self.assertEqual(code, 1, out)
        self.assertIn("does not allow", out)

    def test_predicate_defined_outside_the_spec_is_flagged(self):
        sb = Sandbox(self)
        sb.append("Sort.v", "\nDefinition looks_sorted (l : list nat) : Prop := True.\n")
        sb.edit("Spec.v", "From Stdlib Require Import List Sorted Permutation.",
                "From Stdlib Require Import List Sorted Permutation.\nFrom Example Require Sort.")
        sb.edit("Spec.v", SPEC_BODY, "forall l : list nat, Sort.looks_sorted (f l).")
        sb.edit("SortProofs.v", MAIN_THEOREM,
                "Theorem sort_is_sorting : is_sorting_algorithm sort.\n"
                "Proof. intro l. exact I. Qed.\n")
        code, out = sb.verify("--allow-unsigned")
        self.assertEqual(code, 0, out)
        self.assertIn("Example.Sort.looks_sorted shapes the meaning of the statement but is "
                      "defined outside the spec modules", out)
        code, out = sb.verify("--allow-unsigned", "--strict")
        self.assertEqual(code, 1, out)

    def test_function_used_inside_the_spec_is_not_a_mere_subject(self):
        """If the spec's own definition calls the function, its body matters."""
        sb = Sandbox(self)
        sb.edit("Spec.v", "From Stdlib Require Import List Sorted Permutation.",
                "From Stdlib Require Import List Sorted Permutation.\nFrom Example Require Sort.")
        sb.edit("Spec.v", SPEC_BODY, "forall l : list nat, f l = Sort.sort l.")
        sb.edit("SortProofs.v", MAIN_THEOREM,
                "Theorem sort_is_sorting : is_sorting_algorithm sort.\n"
                "Proof. intro l. reflexivity. Qed.\n")
        report = sb.dir / "report.json"
        code, out = sb.verify("--allow-unsigned", "--report", str(report))
        self.assertEqual(code, 0, out)
        theorem = json.loads(report.read_text())["theorems"][0]
        self.assertEqual(theorem["subjects"], [])
        self.assertIn("Example.Sort.sort", theorem["outside_spec"])
        self.assertIn("Example.Sort.insert", theorem["outside_spec"])

    def test_nothing_is_a_subject_unless_the_policy_says_so(self):
        """Whether `f` in `P (f x)` is the thing verified or the model the
        property is stated against is a human's call. Undeclared, the body is
        part of the trust base, so changing it voids the sign-off."""
        sb = Sandbox(self)
        policy = sb.project / "trust.json"
        data = json.loads(policy.read_text())
        del data["subjects"]
        policy.write_text(json.dumps(data))
        sb.sign()
        report = sb.dir / "report.json"
        code, out = sb.verify("--report", str(report))
        self.assertEqual(code, 0, out)
        theorem = json.loads(report.read_text())["theorems"][0]
        self.assertEqual(theorem["subjects"], [])
        self.assertIn("Example.Sort.sort", theorem["outside_spec"])
        self.assertIn("Example.Sort.insert", theorem["outside_spec"])
        code, out = sb.run("show")
        self.assertIn('list it under "subjects" in trust.json', out)

        sb.edit("Sort.v", "| x :: l' => insert x (sort l')",
                "| x :: l' => let rest := sort l' in insert x rest")
        code, out = sb.verify()
        self.assertEqual(code, 1, out)
        self.assertIn("changed after it was signed", out)
        self.assertIn("Example.Sort.sort", out)

    def test_a_predicate_cannot_be_declared_a_subject(self):
        sb = Sandbox(self)
        policy = sb.project / "trust.json"
        data = json.loads(policy.read_text())
        data["subjects"].append("Example.Spec.is_sorting_algorithm")
        policy.write_text(json.dumps(data))
        report = sb.dir / "report.json"
        code, out = sb.verify("--allow-unsigned", "--report", str(report))
        self.assertEqual(code, 0, out)
        theorem = json.loads(report.read_text())["theorems"][0]
        self.assertEqual(theorem["spec"], ["Example.Spec.is_sorting_algorithm"])
        self.assertTrue(any("Example.Spec.is_sorting_algorithm is declared as a subject but is a type"
                            in w for w in theorem["warnings"]), theorem["warnings"])

    def test_project_file_in_a_subdirectory_may_point_up(self):
        """Real projects keep several _CoqProject files that reach each other
        with '..'. Allowed while nothing leaves the project root."""
        sb = Sandbox(self)
        sub = sb.project / "checks"
        sub.mkdir()
        (sub / "_CoqProject").write_text(
            "-Q ../theories Example\n../theories/Spec.v\n../theories/Sort.v\n"
            "../theories/SortProofs.v\n../theories/Check.v\n")
        (sb.project / "_CoqProject").unlink()
        policy = sb.project / "trust.json"
        data = json.loads(policy.read_text())
        data["coqproject"] = "checks/_CoqProject"
        policy.write_text(json.dumps(data))
        code, out = sb.verify("--allow-unsigned")
        self.assertEqual(code, 0, out)

        (sub / "_CoqProject").write_text("-Q ../../elsewhere Example\n../theories/Spec.v\n")
        code, out = sb.verify("--allow-unsigned")
        self.assertEqual(code, 1, out)
        self.assertIn("points outside the project", out)

    def test_sealed_definitions_are_not_mistaken_for_axioms(self):
        """Stdlib's reals hide R behind a module signature. Only the axioms
        that `Print Assumptions` would list may be reported."""
        sb = Sandbox(self)
        sb.append("Check.v", """
From Stdlib Require Import Reals.
Theorem r_comm : forall x y : R, (x + y = y + x)%R.
Proof. exact Rplus_comm. Qed.
""")
        policy = sb.project / "trust.json"
        data = json.loads(policy.read_text())
        data["theorems"].append("Example.Check.r_comm")
        policy.write_text(json.dumps(data))
        report = sb.dir / "report.json"
        code, out = sb.verify("--allow-unsigned", "--report", str(report))
        self.assertEqual(code, 1, out)
        theorem = json.loads(report.read_text())["theorems"][1]
        axioms = sorted(a["name"] for a in theorem["assumptions"])
        self.assertEqual(axioms, [
            "Stdlib.Logic.FunctionalExtensionality.functional_extensionality_dep",
            "Stdlib.Reals.ClassicalDedekindReals.sig_forall_dec",
        ])

        data["allowed_axioms"] = axioms
        policy.write_text(json.dumps(data))
        code, out = sb.verify("--allow-unsigned")
        self.assertEqual(code, 0, out)

    def test_stale_build_products_are_ignored(self):
        """Only the declared sources count, never .vo files lying around."""
        sb = Sandbox(self)
        (sb.project / "theories" / "Spec.vo").write_bytes(b"not a real object file")
        code, out = sb.verify("--allow-unsigned")
        self.assertEqual(code, 0, out)


class Lint(unittest.TestCase):
    def test_comments_are_ignored_including_nested_and_strings(self):
        text = 'A (* Admitted. (* nested *) "*)" still comment *) B'
        stripped = strip_comments(text)
        self.assertNotIn("Admitted", stripped)
        self.assertTrue(stripped.startswith("A "))
        self.assertTrue(stripped.endswith(" B"))
        self.assertEqual(len(stripped), len(text))

    def test_plugin_load_cannot_hide_behind_comments_or_whitespace(self):
        text = 'Declare (* x *)\n  ML   Module "p".\n'
        result = lint_sources({"a.v": text}, [])
        self.assertEqual(len(result["errors"]), 1)
        self.assertEqual(lint_sources({"a.v": text}, ["p"])["errors"], [])
        self.assertEqual(lint_sources({"a.v": '(* Declare ML Module "p". *)'}, [])["errors"], [])

    def test_bidi_controls_are_errors(self):
        result = lint_sources({"a.v": "Definition x := 1. (* ‮ hidden *)"}, [])
        self.assertEqual(len(result["errors"]), 1)

    def test_admitted_is_a_note_with_its_line(self):
        result = lint_sources({"a.v": "Lemma x : True.\nProof.\nAdmitted.\n"}, [])
        self.assertEqual(result["errors"], [])
        self.assertEqual([(n["what"], n["line"]) for n in result["notes"]], [("Admitted", 3)])


if __name__ == "__main__":
    unittest.main()
