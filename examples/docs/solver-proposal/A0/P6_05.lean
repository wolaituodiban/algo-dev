import Solver.A1.P6_15

namespace Solver.A0

theorem p6_051 : claim6_051 := by
  intro vertices edges
  change Solver.A1.phaseBytes edges ([] : List (Fin vertices)) .entry = _
  rw [Solver.A1.p6_151]
  omega

theorem p6_052 : claim6_052 := by
  intro vertices frontier
  change vertices * 1 + (vertices * 4 + (frontier.length * 4 + 0)) = _
  omega

theorem p6_053 : claim6_053 := by
  refine ⟨?_, Traces.gold2_trace, Traces.gold3_trace, Traces.star_trace (by decide)⟩
  intro vertices edges frontier
  rw [Solver.A1.p6_155.1 edges frontier, p6_051 vertices edges, p6_052 frontier]
  omega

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
    rw [(p6_053.2.2.2 σ).2, formula _ _ _ (List.cons_ne_nil _ _)]
    rw [Traces.gold5, Traces.star_edge_count]
    simp only [List.map_cons, List.map_nil, List.foldr_cons, List.foldr_nil, Traces.leaves_length]
    decide

end Solver.A0
