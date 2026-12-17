import Solver.Convergence

open ShortestPath
open scoped Classical

namespace Solver.A0

theorem p6_043 : claim6_043 := by
  intro D σ v k p hv a
  exact ((finalTree σ).back hv a).exactCost (finalTight σ)

end Solver.A0
