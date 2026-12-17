import Verifier.A1.P6_13

namespace Verifier.A0

open ShortestPath

private def comparisonBound : Nat → Nat
  | 0 => 0
  | n + 1 => comparisonBound n + n

private theorem comparisonBound_closed (k : Nat) : comparisonBound (k + 1) = k * (k + 1) / 2 := by
  have doubled : ∀ n : Nat, comparisonBound (n + 1) * 2 = n * (n + 1) := by
    intro n
    induction n with
    | zero => rfl
    | succ n ih =>
      rw [comparisonBound, Nat.add_mul, ih, Nat.mul_comm n (n + 1), ← Nat.mul_add]
  rw [← doubled k, Nat.mul_div_cancel _ (by decide : 0 < 2)]

private theorem checkRepeat_counts {α : Type} [DecidableEq α]
    (path : List α) (i : Fin path.length) (state : State) :
    let counts := (checkRepeat path i state).counts
    counts.edgeIterations = state.counts.edgeIterations ∧
    counts.duplicateCalls ≤ state.counts.duplicateCalls + 1 ∧
    counts.comparisons ≤ state.counts.comparisons + i.val := by
  by_cases marked : state.repeated = true
  · simp [checkRepeat, marked, Nat.le_add_right]
  · simp [checkRepeat, marked, A1.p6_13 α path i]

private theorem scanEdges_counts (D : Given) [DecidableEq D.V] [∀ u v, Decidable (D.E u v)]
    (path : List D.V) (ends : Bool) (n : Nat) (h : n < path.length) :
    let counts := (scanEdges D path ends n h).counts
    counts.edgeIterations = n ∧ counts.duplicateCalls ≤ n ∧ counts.comparisons ≤ comparisonBound n := by
  induction n with
  | zero => simp [scanEdges, comparisonBound]
  | succ n ih =>
    have hn : n < path.length := by omega
    have step := checkRepeat_counts path ⟨n, hn⟩ (scanEdge D path[n] path[n + 1] (scanEdges D path ends n hn))
    simp only [scanEdge] at step
    simp only [scanEdges, comparisonBound]
    obtain ⟨stepIterations, stepCalls, stepComparisons⟩ := step
    obtain ⟨priorIterations, priorCalls, priorComparisons⟩ := ih hn
    exact ⟨stepIterations.trans (congrArg Nat.succ priorIterations),
      stepCalls.trans (Nat.add_le_add_right priorCalls 1),
      stepComparisons.trans (Nat.add_le_add_right priorComparisons n)⟩

theorem scan_with_last_counts (D : Given) [DecidableEq D.V] [∀ u v, Decidable (D.E u v)]
    (path : List D.V) (ends : Bool) (i : Fin path.length) :
    let counts := (checkRepeat path i (scanEdges D path ends i.val i.isLt)).counts
    counts.edgeIterations = i.val ∧ counts.duplicateCalls ≤ i.val + 1 ∧
    counts.comparisons ≤ i.val * (i.val + 1) / 2 := by
  obtain ⟨iterations, calls, comparisons⟩ := scanEdges_counts D path ends i.val i.isLt
  obtain ⟨lastIterations, lastCalls, lastComparisons⟩ :=
    checkRepeat_counts path i (scanEdges D path ends i.val i.isLt)
  exact ⟨lastIterations.trans iterations, lastCalls.trans (Nat.add_le_add_right calls 1),
    lastComparisons.trans (comparisonBound_closed i.val ▸ Nat.add_le_add_right comparisons i.val)⟩

end Verifier.A0
