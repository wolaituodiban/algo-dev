import Solver.Claims

open ShortestPath
open scoped Classical

namespace Solver

variable {D : Given} {m : Memory D} {b : Batch D} {u v x : D.V} {g : Cost}

theorem commit_le (b : Batch D) (u v : D.V) (g : Cost) (x : D.V) :
    (commit b u v g).m.d x ≤ b.m.d x := by
  by_cases h : g < b.m.d v
  · by_cases e : x = v
    · simp [commit, write, h, e, h.le]
    · simp [commit, write, h, e]
  · simp [commit, h]

theorem commit_bound (b : Batch D) (u v : D.V) (g : Cost) :
    (commit b u v g).m.d v ≤ g := by
  by_cases h : g < b.m.d v
  · simp [commit, write, h]
  · simp [commit, h, not_lt.mp h]

theorem Minimum.commitStep (a : Minimum m b) (u v : D.V) (g : Cost) : Minimum m (commit b u v g) := by
  refine ⟨fun x => (commit_le b u v g x).trans (a.previous x), ?_, ?_, ?_⟩
  · intro i j c e
    rcases e with e | ⟨rfl,rfl,rfl⟩
    · exact (commit_le b u v g j).trans (a.candidate i j c e)
    · exact commit_bound b i j c
  · intro x
    by_cases e : x = v ∧ g < b.m.d v
    · obtain ⟨rfl,h⟩ := e
      refine Or.inr ⟨?_,u,?_,?_⟩ <;> simp [commit, h, write, h.trans_le (a.previous x)]
    · have same : (commit b u v g).m.d x = b.m.d x ∧
          (commit b u v g).m.parent x = b.m.parent x := by
        by_cases h : g < b.m.d v
        · simp [commit, write, h, show x ≠ v from fun he => e ⟨he,h⟩]
        · simp [commit, h]
      rw [same.1, same.2]
      rcases a.winner x with h | ⟨h,i,hi,par⟩
      · exact Or.inl h
      · exact Or.inr ⟨h,i,Or.inl hi,par⟩
  · intro x
    by_cases h : g < b.m.d v
    · by_cases e : x = v
      · simp [commit, h, e, write, h.trans_le (a.previous v)]
      · simp [commit, h, e, write, a.marked]
    · simp [commit, h, a.marked]

theorem Minimum.fold (es : List (Event D)) (a : Minimum m b) :
    Minimum m (es.foldl relax b) := by
  induction es generalizing b with
  | nil => exact a
  | cons e es ih => exact ih (a.commitStep _ _ _)

theorem minimum (m : Memory D) (es : List (Event D)) :
    Minimum m (es.foldl relax (beginRound m)) := by
  apply Minimum.fold
  exact ⟨fun _ => le_rfl, fun _ _ _ h => False.elim h, fun _ => Or.inl ⟨rfl,rfl⟩, by simp [beginRound]⟩

theorem mem_compact : x ∈ compact b ↔ b.mark x := by
  simp [compact, D.vertices.property.2]

theorem compact_beginRound (m : Memory D) : compact (beginRound m) = [] :=
  List.eq_nil_iff_forall_not_mem.mpr fun _ h => mem_compact.mp h

end Solver
