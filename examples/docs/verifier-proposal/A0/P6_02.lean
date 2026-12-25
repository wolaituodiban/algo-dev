import Verifier.A0.P6_01
import Verifier.A1.P6_12

namespace Verifier.A0

theorem p6_02 : claim6_02 := by
  intro D _ _ X _
  by_cases h : X.P = []
  · obtain ⟨result, lengthEq, simple, _⟩ := p6_011 D X h
    rw [result]
    exact ⟨lengthEq.symm, by simp [h], fun invalid => (invalid simple).elim, fun _ => rfl⟩
  · obtain ⟨repeated, disconnected⟩ := A1.p6_12 D X h
    rw [p6_012 D X h]
    exact ⟨(A1.p6_11 D X h).1, by simp [h], fun invalid => by simp [(repeated invalid).1], disconnected⟩

end Verifier.A0
