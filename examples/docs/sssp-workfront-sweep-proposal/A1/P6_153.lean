import Solver.A1.P6_151
import Solver.A1.P6_152

namespace Solver.A1

theorem p6_153 : claim6_153 := by
  intro vertices edges frontier
  rw [p6_151 edges frontier, p6_152 vertices]
  change ((vertices + 1) + edges + edges) * 4 +
    (vertices * 8 + (vertices * 4 + (vertices * 4 + (vertices * 1 + (vertices * 4 + 0))))) = _
  omega

end Solver.A1
