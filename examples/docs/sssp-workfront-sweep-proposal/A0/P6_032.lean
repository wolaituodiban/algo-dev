import Solver.Convergence

open ShortestPath
open scoped Classical

namespace Solver.A0

theorem p6_032 : claim6_032 := by
  intro D σ n
  exact ⟨lower_bound σ n, exhausted σ n⟩

end Solver.A0
