import Solver.Claims
import Mathlib.Data.List.Nodup

open ShortestPath
open scoped Classical

namespace Solver

variable {D : Given} {m : Memory D} {u v x : D.V} {p : List D.V}

theorem bound {p : List D.V} (h : p.Nodup) : p.length ≤ D.vertices.val.length :=
  (List.subperm_of_subset h (show p ⊆ D.vertices.val from fun {a} _ => D.vertices.property.2 a)).length_le

theorem simple_iff {X : Decision D} : Simple D D.t X.P ↔ Feasible X :=
  ⟨fun h => ⟨⟨h.1, fun a _ => D.vertices.property.2 a⟩, h.2⟩, fun h => ⟨h.1.1, h.2⟩⟩

theorem extend (h : p.getLast? = some u) (v : D.V) :
    (Adjacent D (p ++ [v]) ↔ Adjacent D p ∧ D.E u v) ∧
    L D (p ++ [v]) = L D p + D.w.val u v := by
  induction p with
  | nil => simp at h
  | cons a p ih =>
    cases p with
    | nil =>
      have e : a = u := by simpa using h
      simp [Adjacent, L, e]
    | cons b p =>
      have t := ih (by simpa using h)
      simp only [List.cons_append] at t
      simp only [List.cons_append, Adjacent, L, t.1, t.2, and_assoc, add_assoc, and_self]

theorem Walk.extend {p : List D.V} (h : Walk D u p) (e : D.E u v) : Walk D v (p ++ [v]) :=
  ⟨by simp [List.head?_append, h.1], List.getLast?_concat p,
    (Solver.extend h.2.1 v).1.mpr ⟨h.2.2, e⟩⟩

theorem Walk.single (D : Given) : Walk D D.s [D.s] := by
  simp [Walk, Adjacent]

theorem Realized.extend {c : Cost} (h : Realized D u c) (e : D.E u v) :
    Realized D v (c + ↑(D.w.val u v)) := by
  intro hn
  obtain ⟨p,hp,rfl⟩ := h (by intro ht; simp [ht] at hn)
  exact ⟨_, hp.extend e, by rw [(Solver.extend hp.2.1 v).2, WithTop.coe_add]⟩

theorem Earlier.trans (h : Earlier m x u) (hu : Earlier m u v) : Earlier m x v := by
  rcases h with h | ⟨e,h⟩ <;> rcases hu with hu | ⟨f,hu⟩
  · exact Or.inl (h.trans hu)
  · exact Or.inl (h.trans_le f.le)
  · exact Or.inl (e.le.trans_lt hu)
  · exact Or.inr ⟨e.trans f, h.trans hu⟩

theorem Earlier.ne (h : Earlier m u v) : u ≠ v := by
  rintro rfl
  rcases h with h | ⟨_,h⟩ <;> exact lt_irrefl _ h

noncomputable def earlier (m : Memory D) (v : D.V) :=
  D.vertices.val.filter fun x => decide (Earlier m x v)

theorem mem_earlier : x ∈ earlier m v ↔ Earlier m x v := by
  simp [earlier, D.vertices.property.2]

theorem Earlier.lt (h : Earlier m u v) : (earlier m u).length < (earlier m v).length := by
  have hn : (u :: earlier m u).Nodup :=
    List.nodup_cons.mpr ⟨fun he => (mem_earlier.mp he).ne rfl, D.vertices.property.1.filter _⟩
  have hs : u :: earlier m u ⊆ earlier m v := by
    intro a ha
    rcases List.mem_cons.mp ha with rfl | ha
    · exact mem_earlier.mpr h
    · exact mem_earlier.mpr ((mem_earlier.mp ha).trans h)
  exact (List.subperm_of_subset hn hs).length_le

structure Chain (m : Memory D) (v : D.V) (k : ℕ) (p : List D.V) : Prop where
  run : ∀ tail, Back m v tail k (p ++ tail)
  length : k + 1 = p.length
  path : Simple D v p
  order : ∀ x ∈ p, x = v ∨ Earlier m x v
  lower : ↑(L D p) ≤ m.d v
  exactCost : Tight m → ↑(L D p) = m.d v

theorem Tree.chain (t : Tree m) (v : D.V) (hv : m.d v ≠ ⊤) : ∃ k p, Chain m v k p := by
  by_cases h : v = D.s
  · subst v
    refine ⟨0, [D.s], fun _ => .done t.nil, rfl, ⟨by simp, Walk.single D⟩, ?_, ?_, ?_⟩
    · simp
    · simp [L, t.root]
    · simp [L, t.root]
  obtain ⟨u, hu, e, le, lt⟩ := t.branch v hv h
  have fin : m.d u ≠ ⊤ := by
    intro he
    rw [he, WithTop.top_add] at le
    exact hv (top_unique le)
  obtain ⟨k,p,c⟩ := t.chain u fin
  have ord : ∀ x ∈ p, Earlier m x v := by
    intro x hx
    rcases c.order x hx with rfl | hx
    · exact lt
    · exact hx.trans lt
  refine ⟨k+1, p ++ [v], ?_, ?_, ⟨?_, c.path.2.extend e⟩, ?_, ?_, ?_⟩
  · intro tail
    simpa using Back.step hu (c.run (v :: tail))
  · simp [← c.length]
  · apply List.nodup_append.mpr
    refine ⟨c.path.1, by simp, ?_⟩
    intro x hx he
    exact (ord x hx).ne (List.mem_singleton.mp he)
  · intro x hx
    rcases List.mem_append.mp hx with h | h
    · exact Or.inr (ord x h)
    · exact Or.inl (List.mem_singleton.mp h)
  · rw [(extend c.path.2.2.1 v).2, WithTop.coe_add]
    exact (add_le_add_right c.lower _).trans le
  · intro tight
    rw [(extend c.path.2.2.1 v).2, WithTop.coe_add, c.exactCost tight]
    exact le_antisymm le (tight u v e)
termination_by (earlier m v).length
decreasing_by exact lt.lt

theorem Back.unique {tail : List D.V} {k j : ℕ} {p q : List D.V}
    (a : Back m v tail k p) (b : Back m v tail j q) : k = j ∧ p = q := by
  induction a generalizing j with
  | done h =>
    cases b with
    | done => exact ⟨rfl,rfl⟩
    | step h' => simp [h] at h'
  | step h _ ih =>
    cases b with
    | done h' => simp [h] at h'
    | step h' next =>
      have he := Option.some.inj (h.symm.trans h')
      subst_vars
      exact ⟨congrArg Nat.succ (ih next).1, (ih next).2⟩

theorem Chain.empty {k : ℕ} (c : Chain m v k p) : Back m v [] k p := by
  simpa using c.run []

theorem Tree.back {k : ℕ} (t : Tree m) (hv : m.d v ≠ ⊤) (a : Back m v [] k p) :
    Chain m v k p := by
  obtain ⟨j,q,c⟩ := t.chain v hv
  obtain ⟨rfl,rfl⟩ := a.unique c.empty
  exact c

end Solver
