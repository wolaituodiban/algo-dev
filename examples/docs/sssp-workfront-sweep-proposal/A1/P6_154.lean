import Solver.Resources

namespace Solver.A1

open Resources

theorem p6_154 : claim6_154 := by
  intro vertices edges frontier
  have scratch : scratchBytes frontier = 4 * frontier.length := by
    change frontier.length * 4 + 0 = _
    omega
  rw [← scratch]
  change
    ((vertices + 1) + edges + edges) * 4 +
      (vertices * 8 + (vertices * 4 + (vertices * 4 + (vertices * 1 + (vertices * 4 + (frontier.length * 4 + 0)))))) =
    (((vertices + 1) + edges + edges) * 4 +
      (vertices * 8 + (vertices * 4 + (vertices * 4 + (vertices * 1 + (vertices * 4 + 0)))))) +
      (frontier.length * 4 + 0)
  omega

end Solver.A1
