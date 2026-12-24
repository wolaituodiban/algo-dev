import Verifier.Claims

namespace Verifier.A0

open ShortestPath

@[simp] theorem checkRepeat_length {α : Type} [DecidableEq α]
    (path : List α) (i : Fin path.length) (state : State) :
    (checkRepeat path i state).length = state.length := by
  unfold checkRepeat
  split <;> rfl

@[simp] theorem checkRepeat_connected {α : Type} [DecidableEq α]
    (path : List α) (i : Fin path.length) (state : State) :
    (checkRepeat path i state).connected = state.connected := by
  unfold checkRepeat
  split <;> rfl

theorem lastIndex_complete {α : Type} (path : List α) (nonempty : path ≠ []) :
    (lastIndex path nonempty).val + 1 = path.length := by
  have := List.length_pos_iff.mpr nonempty
  change path.length - 1 + 1 = path.length
  omega

private theorem take_nonempty {α : Type} (path : List α) (n : Nat) (h : n < path.length) :
    path.take (n + 1) ≠ [] := by
  apply List.length_pos_iff.mp
  rw [List.length_take, Nat.min_eq_left (by omega)]
  omega

private theorem last_take {α : Type} (path : List α) (n : Nat) (h : n < path.length) :
    (path.take (n + 1)).getLast (take_nonempty path n h) = path[n] := by
  simp [List.getLast_take, List.getElem?_eq_getElem h]

private theorem length_append_singleton (D : Given) (path : List D.V) (a : D.V) (h : path ≠ []) :
    L D (path ++ [a]) = L D path + D.w.1 (path.getLast h) a := by
  induction path with
  | nil => exact (h rfl).elim
  | cons u tail ih =>
    cases tail with
    | nil => simp [L, List.getLast]
    | cons v vs =>
      change D.w.1 u v + L D ((v :: vs) ++ [a]) =
        D.w.1 u v + L D (v :: vs) + D.w.1 ((v :: vs).getLast (by simp)) a
      rw [ih (by simp), add_assoc]

private theorem length_take_step (D : Given) (path : List D.V) (n : Nat) (h : n + 1 < path.length) :
    L D (path.take (n + 2)) = L D (path.take (n + 1)) + D.w.1 path[n] path[n + 1] := by
  rw [List.take_succ_eq_append_getElem h, length_append_singleton D _ _ (take_nonempty path n (by omega))]
  rw [last_take path n (by omega)]

theorem scanEdges_length (D : Given) [DecidableEq D.V] [∀ u v, Decidable (D.E u v)]
    (path : List D.V) (ends : Bool) (n : Nat) (h : n < path.length) :
    (scanEdges D path ends n h).length = L D (path.take (n + 1)) := by
  induction n with
  | zero => cases path <;> simp [scanEdges, L] at *
  | succ n ih =>
    simp only [scanEdges, scanEdge, checkRepeat_length]
    rw [ih (by omega), length_take_step D path n h]

private theorem adjacent_append_singleton (D : Given) (path : List D.V) (a : D.V) (h : path ≠ []) :
    Adjacent D (path ++ [a]) ↔ Adjacent D path ∧ D.E (path.getLast h) a := by
  induction path with
  | nil => exact (h rfl).elim
  | cons u tail ih =>
    cases tail with
    | nil => simp [Adjacent, List.getLast]
    | cons v vs =>
      change (D.E u v ∧ Adjacent D ((v :: vs) ++ [a])) ↔
        (D.E u v ∧ Adjacent D (v :: vs)) ∧ D.E ((v :: vs).getLast (by simp)) a
      simp only [ih (by simp), and_assoc]

private theorem adjacent_take_step (D : Given) (path : List D.V) (n : Nat) (h : n + 1 < path.length) :
    Adjacent D (path.take (n + 2)) ↔ Adjacent D (path.take (n + 1)) ∧ D.E path[n] path[n + 1] := by
  rw [List.take_succ_eq_append_getElem h, adjacent_append_singleton D _ _ (take_nonempty path n (by omega))]
  rw [last_take path n (by omega)]

theorem scanEdges_connected (D : Given) [DecidableEq D.V] [∀ u v, Decidable (D.E u v)]
    (path : List D.V) (ends : Bool) (n : Nat) (h : n < path.length) :
    (scanEdges D path ends n h).connected = true ↔ ends = true ∧ Adjacent D (path.take (n + 1)) := by
  induction n with
  | zero =>
    cases path with
    | nil => simp at h
    | cons v vs => simp [scanEdges, Adjacent]
  | succ n ih =>
    simp only [scanEdges, scanEdge, checkRepeat_connected, Bool.and_eq_true, decide_eq_true_eq]
    rw [ih (by omega), adjacent_take_step D path n h, and_assoc]

end Verifier.A0
