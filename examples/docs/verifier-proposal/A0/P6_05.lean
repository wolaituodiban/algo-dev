import Verifier.A1.P6_15

namespace Verifier.A0

theorem p6_05 : claim6_05 := by
  refine ⟨fun _ => rfl, ?_, by decide⟩
  intro n m hn
  rw [bytes, if_neg (Nat.ne_of_gt hn), A1.p6_15.1]

end Verifier.A0
