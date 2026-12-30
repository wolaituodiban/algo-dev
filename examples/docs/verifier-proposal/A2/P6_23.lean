import Verifier.Claims

namespace Verifier.A2

theorem p6_23 : claim6_23 := by
  intro α _ path
  induction path with
  | nil => simp [mark]
  | cons v vs ih =>
    simp only [mark, List.length_cons]
    split <;> omega

end Verifier.A2
