import Solver.A0.P6_051
import Solver.A0.P6_052
import Solver.A1.P6_155

namespace Solver.A0

theorem p6_053 : claim6_053 := by
  refine ⟨?_, Traces.gold2_trace, Traces.gold3_trace⟩
  intro vertices edges frontier
  rw [Solver.A1.p6_155.1 edges frontier, p6_051 vertices edges, p6_052 frontier]
  omega

end Solver.A0
