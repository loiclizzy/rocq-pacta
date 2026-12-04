(** Human-owned specification.

    Everything defined here is in the trust closure of the audited theorems:
    a reviewer has to read it. Keep it small, and keep notations out of it. *)

From Stdlib Require Import List Sorted Permutation.

(** [f] is a sorting algorithm on natural numbers when its output is ordered
    by [<=] and is a rearrangement of its input. *)
Definition is_sorting_algorithm (f : list nat -> list nat) : Prop :=
  forall l : list nat, Sorted le (f l) /\ Permutation l (f l).
