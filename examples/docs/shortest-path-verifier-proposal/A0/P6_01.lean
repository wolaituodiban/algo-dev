import Verifier.A0.P6_011
import Verifier.A0.P6_012
import Verifier.A0.P6_013

namespace Verifier.A0

theorem p6_01 : claim6_01 := by
  intro D _ _ X feasible
  exact ⟨(p6_011 D X).1, (p6_012 D X).1.mpr feasible.1, (p6_013 D X).mpr feasible.2⟩

end Verifier.A0
