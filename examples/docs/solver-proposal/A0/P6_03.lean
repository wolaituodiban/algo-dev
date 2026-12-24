import Solver.Convergence
import Solver.A1.P6_13
import Solver.A2.P6_23

open ShortestPath
open scoped Classical

namespace Solver.A0

theorem p6_031 : claim6_031 := by
  intro D σ
  refine ⟨List.length_erase_of_mem (D.vertices.property.2 D.s), byLimit σ, ?_, ?_⟩
  · intro n hn
    exact ⟨fun e => Nat.find_min (limit σ) hn (Or.inl e), A1.p6_13 σ n⟩
  · intro h
    simp [result, h]

theorem p6_032 : claim6_032 := by
  intro D σ n
  exact ⟨lower_bound σ n, exhausted σ n⟩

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
