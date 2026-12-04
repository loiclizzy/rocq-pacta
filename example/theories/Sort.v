(** Implementation under verification (agent-owned).

    The audited theorem is a statement *about* [sort], so a reviewer needs its
    type but not its body: the body may change freely as long as the theorem
    is re-proved. *)

From Stdlib Require Import List Arith.
Import ListNotations.

Fixpoint insert (x : nat) (l : list nat) : list nat :=
  match l with
  | [] => [x]
  | y :: l' => if x <=? y then x :: y :: l' else y :: insert x l'
  end.

Fixpoint sort (l : list nat) : list nat :=
  match l with
  | [] => []
  | x :: l' => insert x (sort l')
  end.
