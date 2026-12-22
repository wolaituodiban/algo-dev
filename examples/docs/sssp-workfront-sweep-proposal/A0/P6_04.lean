import Solver.A0.P6_02
import Solver.A0.P6_03

open ShortestPath
open scoped Classical

namespace Solver.A0

theorem p6_041 : claim6_041 := by
  intro D σ n u v h e
  exact inactive_le σ n h e

theorem p6_043 : claim6_043 := by
  intro D σ v k p hv a
  exact ((finalTree σ).back hv a).exactCost (finalTight σ)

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

theorem p6_04 : claim6_04 := by
  intro D σ X h
  obtain ⟨hv,k,a⟩ := (returned σ X).mp h
  have cost := p6_043 σ D.t k X.P hv a
  refine ⟨p6_01 σ X h, ?_⟩
  intro Y hY
  rcases (p6_042 σ D.t).1 with ⟨e,_⟩ | ⟨p,_,e,best⟩
  · exact False.elim (hv e)
  · exact WithTop.coe_le_coe.mp
      ((cost.trans e.symm).le.trans (WithTop.coe_le_coe.mpr (best _ (simple_iff.mpr hY))))

end Solver.A0
