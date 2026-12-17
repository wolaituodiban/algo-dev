import Solver.Paths
import Solver.A0.P6_021

open ShortestPath
open scoped Classical

namespace Solver.A1

theorem p6_13 : claim6_13 := by
  intro D σ n
  let s := sweep σ n
  have hn : s.front.Nodup := by
    cases n with
    | zero => simp [s, sweep, initial]
    | succ n => exact (A0.p6_021 (sweep σ n).m (σ n (sweep σ n)).val).2.1
  have nd : (edges D).Nodup := (D.vertices.property.1.product D.vertices.property.1).filter _
  have p := (σ n s).property
  refine ⟨hn, bound hn, p.nodup_iff.mpr (nd.filter _), ?_⟩
  have len := p.length_eq
  rw [List.length_map] at len
  exact len.le.trans (List.length_filter_le _ _)

end Solver.A1
