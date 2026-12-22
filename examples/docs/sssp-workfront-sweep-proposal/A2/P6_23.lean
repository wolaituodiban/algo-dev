import Solver.A0.P6_01

open ShortestPath
open scoped Classical

namespace Solver.A2

theorem p6_231 : claim6_231 := by
  intro D σ k p hv a
  have t : Tree (finalMemory σ) := (A0.p6_011 σ (rounds σ)).1
  have c := t.back hv a
  refine ⟨c.path.1, c.length, c.length.le.trans (bound c.path.1), ?_⟩
  intro h
  have nil : (finalMemory σ).parent D.t = none := h ▸ t.nil
  exact (a.unique (Back.done nil)).1

theorem p6_23 : claim6_23 := by
  intro D σ hv
  obtain ⟨k,p,a,_⟩ := (A0.p6_011 σ (rounds σ)).2 D.t hv
  exact ⟨k,p,a,(p6_231 σ k p hv a).2.2.1⟩

end Solver.A2
