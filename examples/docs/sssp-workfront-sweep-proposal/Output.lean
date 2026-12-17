import Solver.A0.P6_03
import Solver.A0.P6_022

open ShortestPath
open scoped Classical

namespace Solver

variable {D : Given}

theorem returned (σ : Schedule D) (X : Decision D) :
    result σ (.path X) ↔ (finalMemory σ).d D.t ≠ ⊤ ∧ ∃ k, Back (finalMemory σ) D.t [] k X.P := by
  have stop := (A0.p6_03 σ).2.1
  by_cases h : (finalMemory σ).d D.t = ⊤
  · simp [result, stop, h]
  rw [result, ite_eq_right (not_not.mpr stop), ite_eq_right h]
  constructor
  · rintro ⟨k,p,a,e⟩
    cases e
    exact ⟨h,k,a⟩
  · rintro ⟨_,k,a⟩
    exact ⟨k,X.P,a,rfl⟩

theorem final_le (σ : Schedule D) {v : D.V} {p : List D.V} (hp : Walk D v p) :
    (finalMemory σ).d v ≤ ↑(L D p) :=
  (nonincreasing σ (min_le_right p.length (rounds σ)) v).trans
    (A0.p6_022 σ p.length v p hp (Nat.le_succ p.length))

theorem finite_of_walk (σ : Schedule D) {v : D.V} {p : List D.V} (hp : Walk D v p) :
    (finalMemory σ).d v ≠ ⊤ :=
  ((final_le σ hp).trans_lt (WithTop.coe_lt_top _)).ne

end Solver
