import Solver.A2.P6_231

open ShortestPath
open scoped Classical

namespace Solver.A2

theorem p6_23 : claim6_23 := by
  intro D σ hv
  obtain ⟨k,p,a,_⟩ := (A0.p6_011 σ (rounds σ)).2 D.t hv
  exact ⟨k,p,a,(p6_231 σ k p hv a).2.2.1⟩

end Solver.A2
