import Verifier.CostProofs
import Verifier.A2.P6_23

namespace Verifier.A1

theorem p6_13 : claim6_13 := by
  intro D _ _ X h
  let i := lastIndex X.P h
  refine ⟨edge_count D X.P (endpoints D X.P) i.val i.isLt, rfl, ?_⟩
  simpa only [scanPath, List.length_map] using (A2.p6_23 Nat (X.P.map (code D))).1

end Verifier.A1
