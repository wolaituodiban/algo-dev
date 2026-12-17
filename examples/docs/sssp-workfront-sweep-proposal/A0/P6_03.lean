import Solver.A0.P6_031
import Solver.A0.P6_032
import Solver.A2.P6_23

open ShortestPath
open scoped Classical

namespace Solver.A0

theorem p6_03 : claim6_03 := by
  intro D σ
  have emp := (p6_032 σ D.vertices.val.length).2 le_rfl
  have stop : (sweep σ (rounds σ)).front = [] := finished σ
  refine ⟨le_of_not_gt (fun h => ((p6_031 σ).2.2.1 _ h).1 emp), stop, ?_, ?_⟩
  · by_cases h : (finalMemory σ).d D.t = ⊤
    · exact ⟨.unreachable, by simp [result, stop, h]⟩
    · obtain ⟨k,p,a,_⟩ := A2.p6_23 σ h
      refine ⟨.path ⟨p⟩, ?_⟩
      rw [result, ite_eq_right (not_not.mpr stop), ite_eq_right h]
      exact ⟨k,p,a,rfl⟩
  · by_cases h : (finalMemory σ).d D.t = ⊤ <;> simp [result, stop, h]

end Solver.A0
