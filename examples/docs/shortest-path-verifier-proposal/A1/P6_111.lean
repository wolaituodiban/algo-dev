import Verifier.PrefixProofs

namespace Verifier.A1

theorem p6_111 : claim6_111 := by
  intro α _ path i
  exact scan_exits path[i.val] i.val path (Nat.le_of_lt i.isLt)

end Verifier.A1
