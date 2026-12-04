(** What the spec accepts and what it rejects, on cases small enough to check
    by eye. None of this is needed by the proof: it is here for the reader of
    [Spec.v], to see the definitions at work. *)

From Stdlib Require Import List Sorted Permutation.
From Example Require Import Spec Sort.
Import ListNotations.

(** The function under verification, run on a small input. *)
Example sort_small : sort [3; 1; 2] = [1; 2; 3].
Proof. reflexivity. Qed.

(** Duplicates are kept: sorting is not deduplication. *)
Example sort_keeps_duplicates : sort [2; 1; 2] = [1; 2; 2].
Proof. reflexivity. Qed.

(** Returning the input unchanged is rejected: the output must be sorted. *)
Example identity_is_not_sorting : ~ is_sorting_algorithm (fun l => l).
Proof.
  intro H. destruct (H [2; 1]) as [S _].
  inversion S as [|? ? ? R]; subst. inversion R as [|? ? L]; subst.
  inversion L as [|? L']; subst. inversion L'.
Qed.

(** Returning an empty list is rejected: no element may be lost. *)
Example dropping_is_not_sorting : ~ is_sorting_algorithm (fun _ => []).
Proof.
  intro H. destruct (H [1]) as [_ P].
  apply Permutation_length in P. discriminate.
Qed.
