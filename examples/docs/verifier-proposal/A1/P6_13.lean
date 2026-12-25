import Verifier.CostProofs

namespace Verifier.A1

theorem p6_13 : claim6_13 := by
  intro D _ _ X h
  exact scan_with_last_counts D X.P (endpoints D X.P) (lastIndex X.P h)

end Verifier.A1
