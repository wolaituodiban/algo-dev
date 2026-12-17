import Solver.A0.P6_01
import Solver.A0.P6_042

open ShortestPath
open scoped Classical

namespace Solver.A0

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
