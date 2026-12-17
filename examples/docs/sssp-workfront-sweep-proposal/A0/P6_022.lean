import Solver.Convergence

open ShortestPath
open scoped Classical

namespace Solver.A0

theorem p6_022 : claim6_022 := by
  intro D σ n v p h len
  have ub := walk_le σ h len
  rcases le_total n (rounds σ) with le | le
  · rwa [min_eq_left le]
  · rw [min_eq_right le, ← stable σ le (finished σ)]
    exact ub

end Solver.A0
