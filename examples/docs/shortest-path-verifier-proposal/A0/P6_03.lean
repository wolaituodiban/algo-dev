import Verifier.A0.P6_031
import Verifier.PathProofs

namespace Verifier.A0

theorem p6_03 : claim6_03 := by
  intro D _ _ X
  by_cases empty : X.P = []
  · simp [(p6_031 D X).1 empty]
  · obtain ⟨iterations, calls, comparisons⟩ := (p6_031 D X).2 empty
    have lengthEq : X.P.length - 1 + 1 = X.P.length := lastIndex_complete X.P empty
    exact ⟨iterations.le, lengthEq ▸ calls, comparisons⟩

end Verifier.A0
