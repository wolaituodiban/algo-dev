import Solver.A0.P6_053

namespace Solver.A0

theorem p6_05 : claim6_05 := by
  have formula : ∀ (vertices edges : Nat) (frontiers : List (List (Fin vertices))), frontiers ≠ [] →
      peakBytes edges frontiers =
        4 * (vertices + 1 + 2 * edges) + 21 * vertices + 4 * (frontiers.map List.length).foldr max 0 := by
    intro vertices edges frontiers nonempty
    have initial := p6_051 vertices edges
    induction frontiers with
    | nil => contradiction
    | cons frontier remaining ih =>
      have call := p6_053.1 edges frontier
      have additional := p6_052 frontier
      change max (Solver.A1.peakBytes edges frontier) (peakBytes edges remaining) =
        4 * (vertices + 1 + 2 * edges) + 21 * vertices +
          4 * max frontier.length ((remaining.map List.length).foldr max 0)
      cases remaining with
      | nil =>
        change max (Solver.A1.peakBytes edges frontier) (initialBytes vertices edges) =
          4 * (vertices + 1 + 2 * edges) + 21 * vertices + 4 * max frontier.length 0
        omega
      | cons next rest =>
        rw [ih (by simp)]
        omega
  refine ⟨fun {vertices} => formula vertices, ?_, ?_⟩
  · intro σ
    rw [Traces.gold2_edge_count, (p6_053.2.1 σ).2, formula _ _ _ (by simp)]
    decide
  · intro σ
    rw [Traces.gold3_edge_count, (p6_053.2.2 σ).2, formula _ _ _ (by simp)]
    decide

end Solver.A0
