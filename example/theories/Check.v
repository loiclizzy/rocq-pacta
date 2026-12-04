(** Human-owned final statements.

    Each audited theorem is restated here in terms of [Spec] and closed with
    [exact]. The kernel's conversion check then guarantees that what was
    proved in the agent-owned files is exactly the statement written here. *)

From Example Require Spec Sort SortProofs.

Theorem sort_correct : Spec.is_sorting_algorithm Sort.sort.
Proof. exact SortProofs.sort_is_sorting. Qed.
