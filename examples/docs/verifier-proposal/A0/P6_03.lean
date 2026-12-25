import Verifier.A1.P6_13

namespace Verifier.A0

theorem p6_03 : claim6_03 := by
  intro D _ _ X
  by_cases h : X.P = []
  · simp [run, h]
  · simp only [run, dite_eq_right h]
    obtain ⟨iterations, calls, comparisons⟩ := A1.p6_13 D X h
    have := List.length_pos_iff.mpr h
    exact ⟨iterations, by omega, comparisons⟩

end Verifier.A0
