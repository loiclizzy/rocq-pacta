(** Proofs (agent-owned). Nothing in this file needs human review: the kernel
    checks it, and the audited statement lives in [Check.v]. *)

From Stdlib Require Import List Arith Sorted Permutation Lia.
From Example Require Import Spec Sort.
Import ListNotations.

Lemma insert_perm (x : nat) (l : list nat) :
  Permutation (x :: l) (insert x l).
Proof.
  induction l as [|y l IH]; simpl.
  - reflexivity.
  - destruct (x <=? y).
    + reflexivity.
    + transitivity (y :: x :: l).
      * apply perm_swap.
      * apply perm_skip. exact IH.
Qed.

Lemma insert_hdrel (x y : nat) (l : list nat) :
  y <= x -> HdRel le y l -> HdRel le y (insert x l).
Proof.
  intros Hyx Hhd. destruct l as [|z l]; simpl.
  - constructor. exact Hyx.
  - destruct (x <=? z); constructor.
    + exact Hyx.
    + inversion Hhd. assumption.
Qed.

Lemma insert_sorted (x : nat) (l : list nat) :
  Sorted le l -> Sorted le (insert x l).
Proof.
  induction 1 as [|y l Hs IH Hhd]; simpl.
  - repeat constructor.
  - destruct (x <=? y) eqn:E.
    + apply Nat.leb_le in E. repeat constructor; assumption.
    + apply Nat.leb_gt in E. constructor.
      * exact IH.
      * apply insert_hdrel; [lia | exact Hhd].
Qed.

Theorem sort_is_sorting : is_sorting_algorithm sort.
Proof.
  intro l. induction l as [|x l [IHs IHp]]; simpl.
  - split; constructor.
  - split.
    + apply insert_sorted. exact IHs.
    + transitivity (x :: sort l).
      * apply perm_skip. exact IHp.
      * apply insert_perm.
Qed.
