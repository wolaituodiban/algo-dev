import Solver.Invariant

open ShortestPath
open scoped Classical

namespace Solver.A0

theorem p6_011 : claim6_011 := by
  intro D σ n
  have t := sweepTree σ n
  refine ⟨t, ?_⟩
  intro v hv
  obtain ⟨k,p,c⟩ := t.chain v hv
  exact ⟨k,p,c.empty,c.path⟩

end Solver.A0
