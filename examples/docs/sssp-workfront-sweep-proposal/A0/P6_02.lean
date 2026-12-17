import Solver.A0.P6_01

open ShortestPath
open scoped Classical

namespace Solver.A0

theorem p6_02 : claim6_02 := by
  intro D σ
  have iffPath : (∃ X : Decision D, Feasible X) ↔ ∃ X, result σ (.path X) := by
    constructor
    · rintro ⟨X,hX⟩
      have hv := finite_of_walk σ (simple_iff.mpr hX).2
      obtain ⟨k,p,a,_⟩ := A2.p6_23 σ hv
      exact ⟨⟨p⟩, (returned σ _).mpr ⟨hv,k,a⟩⟩
    · rintro ⟨X,hX⟩
      exact ⟨X,p6_01 σ X hX⟩
  refine ⟨iffPath, ?_⟩
  rw [iffPath]
  by_cases h : (finalMemory σ).d D.t = ⊤
  · simp [result, finished, h]
  · obtain ⟨k,p,a,_⟩ := A2.p6_23 σ h
    have found : ∃ X, result σ (.path X) := ⟨⟨p⟩, (returned σ _).mpr ⟨h,k,a⟩⟩
    exact iff_of_false (by simp [result, finished, h]) (not_not.mpr found)

end Solver.A0
