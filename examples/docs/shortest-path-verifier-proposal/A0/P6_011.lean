import Verifier.PathProofs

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

end Verifier.A0
