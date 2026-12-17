import Verifier.A1.P6_131

namespace Verifier.A1

theorem p6_13 : claim6_13 := by
  intro α _ path i
  exact (p6_131 α path i).1

end Verifier.A1
