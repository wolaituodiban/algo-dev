import Solver.Invariant
import Solver.A0.P6_021

open ShortestPath
open scoped Classical

namespace Solver

variable {D : Given} {u v : D.V}

theorem recorded {b : Batch D} (es : List (Event D))
    (h : (u,v) ∈ es.map Prod.fst ∨ ∃ g, b.sent u v g) :
    ∃ g, (es.foldl relax b).sent u v g := by
  induction es generalizing b with
  | nil => exact h.resolve_left (by simp)
  | cons e es ih =>
    apply ih
    rcases h with h | ⟨g,h⟩
    · rcases List.mem_cons.mp h with eq | tail
      · exact Or.inr ⟨_, Or.inr ⟨congrArg Prod.fst eq,congrArg Prod.snd eq,rfl⟩⟩
      · exact Or.inl tail
    · exact Or.inr ⟨g,Or.inl h⟩

theorem expanded (σ : Schedule D) (n : ℕ) (hu : u ∈ (sweep σ n).front) (e : D.E u v) :
    (sweep σ (n+1)).m.d v ≤ (sweep σ n).m.d u + ↑(D.w.val u v) := by
  let s := sweep σ n
  let es := σ n s
  have activeEdge := es.property.mem_iff.mpr (mem_active.mpr ⟨hu,e⟩)
  obtain ⟨g,hg⟩ := recorded (b := beginRound s.m) es.val (Or.inl activeEdge)
  have a := batchInvariant σ n s (sweepTree σ n)
  exact ((A0.p6_021 s.m es.val).1.candidate u v g hg).trans (a.candidates u v g hg).2

theorem front_iff (σ : Schedule D) (n : ℕ) (v : D.V) :
    v ∈ (sweep σ (n+1)).front ↔ (sweep σ (n+1)).m.d v < (sweep σ n).m.d v :=
  (A0.p6_021 (sweep σ n).m (σ n (sweep σ n)).val).2.2 v

theorem nonincreasing (σ : Schedule D) {i j : ℕ} (h : i ≤ j) (v : D.V) :
    (sweep σ j).m.d v ≤ (sweep σ i).m.d v := by
  induction h with
  | refl => exact le_rfl
  | @step n _ ih =>
    exact ((A0.p6_021 (sweep σ n).m (σ n (sweep σ n)).val).1.previous v).trans ih

theorem stable (σ : Schedule D) {i j : ℕ} (h : i ≤ j) (endAt : (sweep σ i).front = []) :
    sweep σ j = sweep σ i := by
  induction h with
  | refl => rfl
  | @step n _ ih =>
    let s := sweep σ n
    have done : s.front = [] := (congrArg State.front ih).trans endAt
    have none : active s = [] := by simp [active, done]
    have hp := (σ n s).property.length_eq.trans (congrArg List.length none)
    rw [List.length_map, List.length_nil] at hp
    have emp := List.length_eq_zero_iff.mp hp
    suffices sweep σ (n+1) = s from this.trans ih
    change State.mk (batch σ n s).m (compact (batch σ n s)) = s
    have bm : batch σ n s = beginRound s.m := by simp [batch, emp]
    rw [bm]
    have fc : compact (beginRound s.m) = s.front := by simp [compact, beginRound, done]
    rw [fc]
    rfl

theorem stopped (σ : Schedule D) : halted σ (rounds σ) := Nat.find_spec (limit σ)

theorem byLimit (σ : Schedule D) : rounds σ ≤ D.vertices.val.length + 1 :=
  Nat.find_min' (limit σ) (Or.inr le_rfl)

end Solver
