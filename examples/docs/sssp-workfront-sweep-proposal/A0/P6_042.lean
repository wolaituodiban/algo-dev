import Solver.Output
import Solver.A0.P6_043

open ShortestPath
open scoped Classical

namespace Solver.A0

theorem p6_042 : claim6_042 := by
  intro D σ v
  constructor
  · by_cases h : (finalMemory σ).d v = ⊤
    · refine Or.inl ⟨h, ?_⟩
      rintro ⟨p,hp⟩
      exact finite_of_walk σ hp.2 h
    obtain ⟨k,p,c⟩ := (finalTree σ).chain v h
    have cost := p6_043 σ v k p h c.empty
    refine Or.inr ⟨p,c.path,cost,?_⟩
    intro q hq
    exact WithTop.coe_le_coe.mp (cost.le.trans (final_le σ hq.2))
  · intro p hp best
    have le := p6_022 σ (p.length - 1) v p hp.2 (by omega)
    have fin := (le.trans_lt (WithTop.coe_lt_top _)).ne
    obtain ⟨q,hq,_,lb⟩ := (p6_032 σ _).1 v fin
    exact le_antisymm le ((WithTop.coe_le_coe.mpr (best q hq)).trans lb)

end Solver.A0
