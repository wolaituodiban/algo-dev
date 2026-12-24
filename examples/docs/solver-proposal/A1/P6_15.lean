import Solver.Resources

namespace Solver.A1

theorem p6_151 : claim6_151 := by
  intro vertices edges frontier
  change ((vertices + 1) + edges + edges) * 4 + (vertices * 8 + (vertices * 4 + (vertices * 4 + 0))) = _
  omega

theorem p6_152 : claim6_152 := by
  intro vertices
  change vertices * 1 + (vertices * 4 + 0) = _
  omega

theorem p6_153 : claim6_153 := by
  intro vertices edges frontier
  rw [p6_151 edges frontier, p6_152 vertices]
  change ((vertices + 1) + edges + edges) * 4 +
    (vertices * 8 + (vertices * 4 + (vertices * 4 + (vertices * 1 + (vertices * 4 + 0))))) = _
  omega

open Resources in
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
  · intro σ
    rw [formula, (Traces.star_second σ).1, Traces.leaves_length, Traces.gold5, Traces.star_edge_count]
    decide

theorem p6_15 : claim6_15 := by
  intro vertices edges frontier distinct
  have capacity : frontier.length ≤ vertices := by
    have included : (frontier.map Fin.val).toFinset ⊆ Finset.range vertices := by
      intro index member
      obtain ⟨vertex, _, rfl⟩ := List.mem_map.mp (List.mem_toFinset.mp member)
      exact Finset.mem_range.mpr vertex.isLt
    simpa only [List.toFinset_card_of_nodup (List.Nodup.map (@Fin.eq_of_val_eq vertices) distinct),
      List.length_map, Finset.card_range] using Finset.card_le_card included
  have initialized := p6_153 edges frontier
  have relax := p6_154 edges frontier
  have entry := p6_151 edges frontier
  have additional := p6_152 vertices
  have peak := p6_155.1 edges frontier
  refine ⟨?_, ?_, ?_⟩
  · intro phase
    cases phase with
    | entry => omega
    | «initialize» => omega
    | relax => exact Nat.le_refl _
    | compact =>
      change phaseBytes edges frontier .initialize ≤ _
      omega
  · omega
  · omega

end Solver.A1
