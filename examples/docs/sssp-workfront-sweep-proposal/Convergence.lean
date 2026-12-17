import Solver.A0.P6_041
import Solver.A0.P6_011

open ShortestPath
open scoped Classical

namespace Solver

variable {D : Given}

theorem edge_le (σ : Schedule D) (n : ℕ) {u v : D.V} (e : D.E u v) :
    (sweep σ (n+1)).m.d v ≤ (sweep σ n).m.d u + ↑(D.w.val u v) := by
  by_cases h : u ∈ (sweep σ n).front
  · exact expanded σ n h e
  · exact (nonincreasing σ (Nat.le_succ n) v).trans (A0.p6_041 σ n u v h e)

theorem walk_le (σ : Schedule D) {n : ℕ} {v : D.V} {p : List D.V} (h : Walk D v p)
    (len : p.length ≤ n+1) : (sweep σ n).m.d v ≤ ↑(L D p) := by
  induction p using List.reverseRecOn generalizing n v with
  | nil => simp [Walk] at h
  | append_singleton p x ih =>
    have last : x = v := by simpa using h.2.1
    subst x
    by_cases emp : p = []
    · subst p
      have e : v = D.s := by simpa using h.1
      simp [e, L, (sweepTree σ n).root]
    let u := p.getLast emp
    have hu : p.getLast? = some u := List.getLast?_eq_some_getLast emp
    have first : p.head? = some D.s := by
      have hp := h.1
      cases p with
      | nil => contradiction
      | cons => simpa using hp
    have ex := extend hu v
    obtain ⟨adj,e⟩ := ex.1.mp h.2.2
    simp only [List.length_append, List.length_singleton] at len
    cases n with
    | zero => simp at len; contradiction
    | succ n =>
      have pre := ih (v := u) (n := n) ⟨first,hu,adj⟩ (by omega)
      rw [ex.2, WithTop.coe_add]
      exact (edge_le σ n e).trans (add_le_add_left pre _)

theorem lower_bound (σ : Schedule D) (n : ℕ) (v : D.V) (hv : (sweep σ n).m.d v ≠ ⊤) :
    ∃ p, Simple D v p ∧ p.length ≤ D.vertices.val.length ∧ ↑(L D p) ≤ (sweep σ n).m.d v := by
  obtain ⟨k,p,c⟩ := (A0.p6_011 σ n).1.chain v hv
  exact ⟨p,c.path,bound c.path.1,c.lower⟩

theorem exhausted (σ : Schedule D) (n : ℕ) (h : D.vertices.val.length ≤ n) :
    (sweep σ n).front = [] := by
  cases n with
  | zero => exact False.elim (not_le_of_gt (List.length_pos_of_mem (D.vertices.property.2 D.s)) h)
  | succ n =>
    apply List.eq_nil_iff_forall_not_mem.mpr
    intro v hv
    have better := (front_iff σ n v).mp hv
    have finite := (better.trans_le le_top).ne
    obtain ⟨p,hp,len,le⟩ := lower_bound σ (n+1) v finite
    exact not_le_of_gt better ((walk_le σ hp.2 (len.trans h)).trans le)

theorem finished (σ : Schedule D) : (sweep σ (rounds σ)).front = [] := by
  rcases stopped σ with emp | lim
  · exact emp
  · exact exhausted σ _ (Nat.le_of_succ_le lim)

theorem finalTree (σ : Schedule D) : Tree (finalMemory σ) := (A0.p6_011 σ (rounds σ)).1

theorem finalTight (σ : Schedule D) : Tight (finalMemory σ) := by
  intro u v e
  exact A0.p6_041 σ _ u v (by simp [finished]) e

end Solver
