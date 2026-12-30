import Verifier.PathProofs
import Verifier.RepeatProofs

namespace Verifier.A1

open ShortestPath

theorem p6_111 : claim6_111 := by
  intro D _ _ X
  exact scanEdges_length D X.P (endpoints D X.P)

theorem p6_112 : claim6_112 := by
  intro D _ _ X
  exact scanEdges_connected D X.P (endpoints D X.P)

theorem p6_113 : claim6_113 := by
  intro D _ _ X h
  have injective : Function.Injective (code D) :=
    fun v _ eq => (List.idxOf_inj (D.vertices.property.2 v)).mp eq
  rw [c1_iff_nodup, ← List.nodup_map_iff injective]
  exact A2.p6_21 Nat _ _ (List.Perm.refl _)

theorem p6_11 : claim6_11 := by
  intro D _ _ X h
  let i := lastIndex X.P h
  have full : i.val + 1 = X.P.length := lastIndex_complete X.P h
  have lengthEq := p6_111 D X i.val i.isLt
  have connected := p6_112 D X i.val i.isLt
  rw [full, List.take_length] at lengthEq connected
  refine ⟨lengthEq, ?_, p6_113 D X h⟩
  simpa only [scanPath, endpoints, Bool.and_eq_true, decide_eq_true_eq, C2, and_assoc] using connected

end Verifier.A1
