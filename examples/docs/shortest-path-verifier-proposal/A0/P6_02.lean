import Verifier.A0.P6_011
import Verifier.A0.P6_021

namespace Verifier.A0

theorem p6_02 : claim6_02 := by
  intro D _ _ X _
  exact ⟨(p6_011 D X).1, fun invalid => ((p6_021 D X).1 invalid).1, (p6_021 D X).2⟩

end Verifier.A0
