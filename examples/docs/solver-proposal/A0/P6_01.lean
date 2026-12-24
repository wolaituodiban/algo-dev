import Solver.Output
import Solver.A2.P6_21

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

theorem p6_01 : claim6_01 := by
  intro D σ X h
  obtain ⟨hv,k,a⟩ := (returned σ X).mp h
  exact A2.p6_21 σ k X.P hv a

end Solver.A0
