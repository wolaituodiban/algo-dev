import Verifier.A1.P6_11

namespace Verifier.A1

theorem p6_12 : claim6_12 := by
  intro D _ _ X h
  obtain ⟨_, connected, repeated⟩ := p6_11 D X h
  constructor
  · intro invalid
    refine ⟨repeated.mpr invalid, exists_first_duplicate X.P ?_⟩
    rwa [c1_iff_nodup, nodup_iff_no_duplicate, not_not] at invalid
  · intro invalid
    exact Bool.eq_false_iff.mpr (fun pass => invalid (connected.mp pass))

end Verifier.A1
