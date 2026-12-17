import Solver.A1.P6_155

namespace Solver.A1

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
