import Solver.Resources

namespace Solver.A1

theorem p6_152 : claim6_152 := by
  intro vertices
  change vertices * 1 + (vertices * 4 + 0) = _
  omega

end Solver.A1
