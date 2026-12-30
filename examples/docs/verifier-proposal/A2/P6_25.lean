import Verifier.Claims

namespace Verifier.A2

theorem p6_25 : claim6_25 := by
  refine ⟨?_, by decide, by decide⟩
  intro n m
  unfold bytes
  omega

end Verifier.A2
