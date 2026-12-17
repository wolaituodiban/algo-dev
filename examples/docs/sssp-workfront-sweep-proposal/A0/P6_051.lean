import Solver.Resources

namespace Solver.A0

theorem p6_051 : claim6_051 := by
  intro vertices edges
  change ((vertices + 1) + edges + edges) * 4 + (vertices * 8 + (vertices * 4 + (vertices * 4 + 0))) = _
  omega

end Solver.A0
