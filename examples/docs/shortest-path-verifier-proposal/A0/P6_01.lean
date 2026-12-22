import Verifier.PathProofs
import Verifier.RepeatProofs

namespace Verifier.A0

open ShortestPath

theorem p6_011 : claim6_011 := by
  intro D _ _ X
  have scanned := scanEdges_length D X.P
  by_cases empty : X.P = []
  · have result : evaluatePath D X = ⟨0, true, false, true⟩ := by simp [evaluatePath, run, empty]
    rw [result]
    refine ⟨by simp [L, empty], by simp [empty], ?_, scanned⟩
    intro _
    simp [C1, C2, empty]
  · let i := lastIndex X.P empty
    have lengthEq := scanned (endpoints D X.P) i.val i.isLt
    rw [lastIndex_complete X.P empty, List.take_length] at lengthEq
    refine ⟨?_, by simp [evaluatePath, run, empty], fun h => (empty h).elim, scanned⟩
    simpa only [evaluatePath, run, dite_eq_right empty, checkRepeat_length] using lengthEq

theorem p6_012 : claim6_012 := by
  intro D _ _ X
  refine ⟨?_, scanEdges_repeated D X.P⟩
  rw [c1_iff_nodup]
  by_cases empty : X.P = []
  · simp [evaluatePath, run, empty]
  · let i := lastIndex X.P empty
    let state := scanEdges D X.P (endpoints D X.P) i.val i.isLt
    have marked : (checkRepeat X.P i state).repeated = true ↔ DuplicateBefore X.P X.P.length := by
      rw [checkRepeat_iff, scanEdges_repeated D X.P (endpoints D X.P) i.val i.isLt,
        ← duplicateBefore_succ X.P i, lastIndex_complete X.P empty]
    rw [nodup_iff_no_duplicate, ← marked]
    simp only [evaluatePath, run, dite_eq_right empty]
    change (!(checkRepeat X.P i state).repeated) = true ↔ (checkRepeat X.P i state).repeated ≠ true
    cases (checkRepeat X.P i state).repeated <;> simp

theorem p6_013 : claim6_013 := by
  intro D _ _ X
  by_cases empty : X.P = []
  · simp [evaluatePath, run, C2, empty]
  · let i := lastIndex X.P empty
    have connected := scanEdges_connected D X.P (endpoints D X.P) i.val i.isLt
    rw [lastIndex_complete X.P empty, List.take_length] at connected
    simpa only [evaluatePath, run, dite_eq_right empty, checkRepeat_connected, endpoints,
      Bool.and_eq_true, decide_eq_true_eq, C2, and_assoc] using connected

theorem p6_01 : claim6_01 := by
  intro D _ _ X feasible
  exact ⟨(p6_011 D X).1, (p6_012 D X).1.mpr feasible.1, (p6_013 D X).mpr feasible.2⟩

end Verifier.A0
