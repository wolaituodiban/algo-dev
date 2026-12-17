import Verifier.A0.P6_012
import Verifier.A0.P6_013

namespace Verifier.A0

theorem p6_021 : claim6_021 := by
  intro D _ _ X
  constructor
  · intro invalid
    refine ⟨Bool.eq_false_iff.mpr (fun pass => invalid ((p6_012 D X).1.mp pass)), ?_⟩
    apply exists_first_duplicate
    by_contra noDuplicate
    exact invalid ((c1_iff_nodup D X).mpr ((nodup_iff_no_duplicate X.P).mpr noDuplicate))
  · intro invalid
    exact Bool.eq_false_iff.mpr (fun pass => invalid ((p6_013 D X).mp pass))

end Verifier.A0
