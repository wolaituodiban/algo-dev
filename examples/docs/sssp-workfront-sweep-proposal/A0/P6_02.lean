import Solver.Atomic
import Solver.Convergence
import Solver.A0.P6_01
import Solver.A2.P6_23
import Mathlib.Data.List.Nodup

open ShortestPath
open scoped Classical

namespace Solver.A0

theorem p6_021 : claim6_021 := by
  intro D m es
  have a := minimum m es
  exact ⟨a, D.vertices.property.1.filter _, fun v => mem_compact.trans (a.marked v)⟩

theorem p6_022 : claim6_022 := by
  intro D σ n v p h len
  exact stopped_walk_le σ h len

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
