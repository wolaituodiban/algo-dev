import Verifier.CostProofs

namespace Verifier.A0

theorem p6_031 : claim6_031 := by
  intro D _ _ X
  constructor
  · intro empty
    simp [run, empty]
  · intro nonempty
    simp only [run, dite_eq_right nonempty]
    exact scan_with_last_counts D X.P (endpoints D X.P) (lastIndex X.P nonempty)

end Verifier.A0
