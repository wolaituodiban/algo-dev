import Mathlib.Data.List.Nodup
import Verifier.Claims

namespace Verifier.A2

theorem p6_211 : claim6_211 := by
  constructor
  · intro α _ order v
    induction order with
    | nil => simp [mark]
    | cons x xs ih => simp [mark, ih]
  · intro v
    omega

theorem p6_21 : claim6_21 := by
  intro α _ path order perm
  rw [← perm.nodup_iff]
  unfold hasDuplicate
  clear perm path
  induction order with
  | nil => simp [mark]
  | cons v vs ih =>
    rw [List.nodup_cons]
    simp only [mark, Bool.or_eq_true, ih, p6_211.1 α vs v]
    tauto

end Verifier.A2
