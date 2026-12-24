import Solver.Convergence

open ShortestPath
open scoped Classical

namespace Solver.A2

theorem p6_21 : claim6_21 := by
  intro D σ k p hv a
  have t : Tree (finalMemory σ) := finalTree σ
  exact (simple_iff (X := ⟨p⟩)).mp (t.back hv a).path

end Solver.A2
