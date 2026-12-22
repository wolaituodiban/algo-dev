import Verifier.A0.P6_01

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

theorem p6_02 : claim6_02 := by
  intro D _ _ X _
  exact ⟨(p6_011 D X).1, fun invalid => ((p6_021 D X).1 invalid).1, (p6_021 D X).2⟩

end Verifier.A0
