import Solver.Resources

namespace Solver.A0

theorem p6_052 : claim6_052 := by
  intro vertices frontier
  change vertices * 1 + (vertices * 4 + (frontier.length * 4 + 0)) = _
  omega

end Solver.A0
