import Solver.Resources

namespace Solver.A1

theorem p6_151 : claim6_151 := by
  intro vertices edges frontier
  change ((vertices + 1) + edges + edges) * 4 + (vertices * 8 + (vertices * 4 + (vertices * 4 + 0))) = _
  omega

end Solver.A1
