import Verifier.A1.P6_13

namespace Verifier.A0

theorem p6_03 : claim6_03 := by
  intro D _ _ X
  by_cases h : X.P = []
  · simp [run, h]
  · simpa only [run, dite_eq_right h, if_neg h] using A1.p6_13 D X h

end Verifier.A0
