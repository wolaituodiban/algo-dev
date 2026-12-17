import Solver.A1.P6_153
import Solver.A1.P6_154

namespace Solver.A1

theorem p6_155 : claim6_155 := by
  have formula : ∀ (vertices edges : Nat) (frontier : List (Fin vertices)),
      peakBytes edges frontier =
        4 * (vertices + 1 + 2 * edges) + 21 * vertices + 4 * frontier.length := by
    intro vertices edges frontier
    change max (phaseBytes edges frontier .entry)
      (max (phaseBytes edges frontier .initialize)
        (max (phaseBytes edges frontier .relax) (max (phaseBytes edges frontier .initialize) 0))) = _
    rw [p6_154 edges frontier, p6_153 edges frontier, p6_151 edges frontier, p6_152 vertices]
    omega
  refine ⟨fun {vertices} => formula vertices, ?_, ?_⟩
  · rw [formula]
    decide
  · rw [formula]
    decide

end Solver.A1
