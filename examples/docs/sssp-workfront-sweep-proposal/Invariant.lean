import Solver.Paths
import Solver.Atomic

open ShortestPath
open scoped Classical

namespace Solver

variable {D : Given} {m : Memory D} {b : Batch D} {u v : D.V}

theorem tree_initial (D : Given) : Tree (initial D).m := by
  refine ⟨by simp [initial], rfl, ?_, fun _ => le_rfl, ?_, ?_⟩
  · intro v
    by_cases h : v = D.s <;> simp [initial, h]
  · intro v hv h
    simp [initial, h] at hv
  · intro v hv
    by_cases h : v = D.s
    · subst v
      exact ⟨_, Walk.single D, by simp [initial, L]⟩
    · simp [initial, h] at hv

theorem Tree.updated (t : Tree m) {g : Cost} (e : D.E u v)
    (le : m.d u + ↑(D.w.val u v) ≤ g) (walk : Realized D v g) (won : g < m.d v) :
    Tree (write m u v g) := by
  have hw : (0 : Cost) ≤ ↑(D.w.val u v) := by
    rw [← WithTop.coe_zero, WithTop.coe_le_coe]
    exact D.w.property u v e
  have ug := (le_add_of_nonneg_right hw).trans le
  have nn := (t.nonneg u).trans ug
  have sv : D.s ≠ v := by
    rintro rfl
    exact (not_lt_of_ge nn) (by simpa [t.root] using won)
  have uv : u ≠ v := by
    rintro rfl
    exact (not_lt_of_ge ug) won
  refine ⟨by simp [write, sv, t.root], by simp [write, sv, t.nil], ?_, ?_, ?_, ?_⟩
  · intro x
    by_cases h : x = v <;> simp [write, h, nn, t.nonneg]
  · intro x
    by_cases h : x = v
    · simp [write, h]
    · simpa [write, h] using (t.time x).trans (Nat.le_succ m.clock)
  · intro x hx hs
    by_cases h : x = v
    · subst x
      refine ⟨u, by simp [write], e, by simpa [write, uv] using le, ?_⟩
      simp only [Earlier, write, Function.update_self, Function.update_of_ne uv]
      exact ug.lt_or_eq.imp_right fun eq => ⟨eq, Nat.lt_succ_of_le (t.time u)⟩
    obtain ⟨y,hy,edge,cost,order⟩ := t.branch x (by simpa [write, h] using hx) hs
    refine ⟨y, by simpa [write, h] using hy, edge, ?_, ?_⟩
    · by_cases e' : y = v
      · subst y
        simpa [write, h] using (add_le_add_right won.le _).trans cost
      · simpa [write, h, e'] using cost
    · by_cases e' : y = v
      · subst y
        apply Or.inl
        have le' : m.d v ≤ m.d x := order.elim LT.lt.le (fun a => a.1.le)
        simpa [write, h] using won.trans_le le'
      · simpa [Earlier, write, h, e'] using order
  · intro x
    by_cases h : x = v
    · simpa [write, h] using walk
    · simpa [write, h] using t.walk x

structure Invariant (m : Memory D) (b : Batch D) : Prop where
  tree : Tree b.m
  history : ∀ i x, b.m.d x ≤ b.history i x ∧ b.history i x ≤ m.d x ∧ Realized D x (b.history i x)
  candidates : ∀ x y c, b.sent x y c → Realized D y c ∧ c ≤ m.d x + ↑(D.w.val x y)

theorem beginInvariant (t : Tree m) : Invariant m (beginRound m) :=
  ⟨t, fun _ x => ⟨le_rfl,le_rfl,t.walk x⟩, fun _ _ _ h => False.elim h⟩

theorem Invariant.step (a : Invariant m b) {i : ℕ} (e : D.E u v) :
    Invariant m (relax b ((u,v),i)) := by
  let g := b.history i u + ↑(D.w.val u v)
  obtain ⟨before,after,walk⟩ := a.history i u
  have w : Realized D v g := walk.extend e
  have t : Tree (commit b u v g).m := by
    by_cases h : g < b.m.d v
    · simpa [commit, h] using a.tree.updated e (add_le_add_right before _) w h
    · simpa [commit, h] using a.tree
  change Invariant m (commit b u v g)
  refine ⟨t, ?_, ?_⟩
  · intro k x
    cases k with
    | zero =>
      have prior := a.history 0 x
      exact ⟨le_rfl, (commit_le b u v g x).trans (prior.1.trans prior.2.1), t.walk x⟩
    | succ k =>
      obtain ⟨lo,hi,real⟩ := a.history k x
      exact ⟨(commit_le b u v g x).trans lo,hi,real⟩
  · intro x y c hc
    rcases hc with hc | ⟨rfl,rfl,rfl⟩
    · exact a.candidates _ _ _ hc
    · exact ⟨w, add_le_add_right after _⟩

theorem Invariant.fold (a : Invariant m b) (es : List (Event D))
    (h : ∀ e ∈ es, D.E e.1.1 e.1.2) : Invariant m (es.foldl relax b) := by
  induction es generalizing b with
  | nil => exact a
  | cons e es ih =>
    exact ih (a.step (i := e.2) (h e (List.mem_cons_self _ _))) (fun x hx => h x (List.mem_cons_of_mem _ hx))

theorem mem_active {s : State D} : (u,v) ∈ active s ↔ u ∈ s.front ∧ D.E u v := by
  simp [active, edges, List.mem_product, D.vertices.property.2, and_comm]

theorem batchInvariant (σ : Schedule D) (n : ℕ) (s : State D) (t : Tree s.m) :
    Invariant s.m (batch σ n s) := by
  apply (beginInvariant t).fold
  intro e he
  exact (mem_active.mp ((σ n s).property.mem_iff.mp (List.mem_map_of_mem Prod.fst he))).2

theorem sweepTree (σ : Schedule D) (n : ℕ) : Tree (sweep σ n).m := by
  induction n with
  | zero => exact tree_initial D
  | succ n ih => exact (batchInvariant σ n _ ih).tree

end Solver
