import Solver.A1.P6_11

open ShortestPath
open scoped Classical

namespace Solver.Traces

abbrev gold2 : Given where
  V := Fin 2
  E := fun _ _ => False
  vertices := ⟨[0, 1], by decide⟩
  w := ⟨fun _ _ => 0, by simp⟩
  s := 0
  t := 1

abbrev gold3 : Given where
  V := Fin 3
  E := fun u v => (u = 0 ∧ (v = 1 ∨ v = 2)) ∨ (u = 1 ∧ v = 2)
  vertices := ⟨[0, 1, 2], by decide⟩
  w := ⟨fun u v => if u.val = 0 ∧ v.val = 2 then 3 else 1, by
    intro u v _
    dsimp only
    split <;> decide⟩
  s := 0
  t := 2

noncomputable def frontiers {D : Given} (σ : Schedule D) : List (List D.V) :=
  (List.range (rounds σ)).map fun n => (sweep σ n).front

private theorem distance_lower {D : Given} (d : D.V → Cost) (m : Memory D) (es : List (Event D))
    (start : ∀ v, d v ≤ m.d v)
    (closed : ∀ e ∈ es, d e.1.2 ≤ d e.1.1 + ↑(D.w.val e.1.1 e.1.2)) :
    ∀ v, d v ≤ (es.foldl relax (beginRound m)).m.d v := by
  suffices ∀ b : Batch D, (∀ v, d v ≤ b.m.d v) → (∀ i v, d v ≤ b.history i v) →
      ∀ v, d v ≤ (es.foldl relax b).m.d v by
    exact this _ start (fun _ => start)
  induction es with
  | nil => intro b hm _; exact hm
  | cons e es ih =>
    intro b hm hh
    let g := b.history e.2 e.1.1 + (↑(D.w.val e.1.1 e.1.2) : Cost)
    have lo : d e.1.2 ≤ g := (closed e (by simp)).trans (add_le_add_left (hh e.2 e.1.1) _)
    have next : ∀ v, d v ≤ (relax b e).m.d v := by
      intro v
      by_cases win : g < b.m.d e.1.2
      · by_cases hv : v = e.1.2
        · subst v
          simpa [relax, commit, g, win, write] using lo
        · simpa [relax, commit, g, win, write, hv] using hm v
      · simpa [relax, commit, g, win] using hm v
    apply ih (fun f hf => closed f (by simp [hf])) _ next
    intro i v
    cases i with
    | zero => exact next v
    | succ i => exact hh i v

private theorem sweep_lower {D : Given} (σ : Schedule D) (n : ℕ) (d : D.V → Cost)
    (start : ∀ v, d v ≤ (sweep σ n).m.d v)
    (closed : ∀ u v, u ∈ (sweep σ n).front → D.E u v → d v ≤ d u + ↑(D.w.val u v)) :
    ∀ v, d v ≤ (sweep σ (n+1)).m.d v := by
  let s := sweep σ n
  let es := σ n s
  apply distance_lower d s.m es.val start
  intro e he
  rcases mem_active.mp (es.property.mem_iff.mp (List.mem_map_of_mem he)) with ⟨hu, edge⟩
  exact closed e.1.1 e.1.2 hu edge

private theorem sweep_empty {D : Given} (σ : Schedule D) (n : ℕ)
    (h : ∀ u v, u ∈ (sweep σ n).front → ¬D.E u v) :
    (sweep σ (n+1)).front = [] := by
  let s := sweep σ n
  have noEdges : active s = [] := by
    apply List.eq_nil_iff_forall_not_mem.mpr
    intro ⟨u,v⟩ he
    exact h u v (mem_active.mp he).1 (mem_active.mp he).2
  have en : (σ n s).val = [] := by
    apply List.length_eq_zero_iff.mp
    simpa [noEdges] using (σ n s).property.length_eq
  change compact (batch σ n s) = []
  simp [batch, en, compact_beginRound]

theorem gold2_trace (σ : Schedule gold2) :
    rounds σ = 1 ∧ frontiers σ = [[0]] := by
  have first : (sweep σ 0).front = [0] := rfl
  have last : (sweep σ 1).front = [] := sweep_empty σ 0 (fun _ _ _ edge => edge)
  have hi := Nat.find_min' (limit σ) (show halted σ 1 from Or.inl last)
  have lo : 1 ≤ rounds σ := by
    by_contra h
    have eq : rounds σ = 0 := by omega
    simpa [eq, halted, first] using stopped σ
  have eq : rounds σ = 1 := le_antisymm hi lo
  refine ⟨eq, ?_⟩
  rw [frontiers, eq]
  change ([0] : List ℕ).map (fun n => (sweep σ n).front) = _
  simp [first]

private noncomputable def gold3_d (t : Cost) (v : Fin 3) : Cost :=
  if v = 0 then 0 else if v = 1 then 1 else t

private theorem gold3_cases (v : Fin 3) : v = 0 ∨ v = 1 ∨ v = 2 := by
  have : ∀ u : Fin 3, u = 0 ∨ u = 1 ∨ u = 2 := by decide
  exact this v

theorem gold3_trace (σ : Schedule gold3) :
    rounds σ = 3 ∧ frontiers σ = [[0], [1, 2], [2]] := by
  have first : (sweep σ 0).front = [0] := rfl
  have firstDist (v : Fin 3) : (sweep σ 0).m.d v = (if v = 0 then 0 else ⊤) := by
    by_cases hv : v = 0 <;> simp [sweep, initial, gold3, hv]
  have step1lo := sweep_lower σ 0 (gold3_d 3)
    (fun v => by rcases gold3_cases v with rfl | rfl | rfl <;> simp [gold3_d, firstDist])
    (fun u v hu edge => by
      have eq : u = 0 := by simpa [first] using hu
      subst u
      change gold3.E 0 v at edge
      rcases gold3_cases v with rfl | rfl | rfl <;> simp [gold3_d] at edge ⊢)
  have step1hi₁ : (sweep σ 1).m.d 1 ≤ 1 := by
    simpa [firstDist, gold3] using
      expanded (D := gold3) σ 0 (u := 0) (v := 1) (by simp [first]) (by simp)
  have step1hi₂ : (sweep σ 1).m.d 2 ≤ 3 := by
    simpa [firstDist, gold3] using
      expanded (D := gold3) σ 0 (u := 0) (v := 2) (by simp [first]) (by simp)
  have step1 : (sweep σ 1).m.d = gold3_d 3 := by
    funext v
    apply le_antisymm _ (step1lo v)
    rcases gold3_cases v with rfl | rfl | rfl
    · simpa [gold3_d, gold3] using (sweepTree σ 1).root.le
    · simpa [gold3_d] using step1hi₁
    · simpa [gold3_d] using step1hi₂
  have second : (sweep σ 1).front = [1, 2] := by
    rw [(A1.p6_11 σ 0).2.2]
    change gold3.vertices.val.filter (fun v => decide ((sweep σ 1).m.d v < (sweep σ 0).m.d v)) = _
    simp [step1, firstDist, gold3, gold3_d]
    decide
  have two : (1 : Cost) + 1 = 2 := by
    change (↑(1 : Rat) : Cost) + ↑(1 : Rat) = ↑(2 : Rat)
    rw [← WithTop.coe_add, one_add_one_eq_two]
  have step2lo := sweep_lower σ 1 (gold3_d 2)
    (fun v => by
      rw [step1]
      rcases gold3_cases v with rfl | rfl | rfl <;> simp [gold3_d]
      decide)
    (fun u v hu edge => by
      simp [second] at hu
      rcases hu with rfl | rfl <;>
        rcases gold3_cases v with rfl | rfl | rfl <;> simp [gold3_d, two] at edge ⊢)
  have step2hi₂ : (sweep σ 2).m.d 2 ≤ 2 := by
    simpa [step1, gold3, gold3_d, two] using
      expanded (D := gold3) σ 1 (u := 1) (v := 2) (by simp [second]) (by simp)
  have step2 : (sweep σ 2).m.d = gold3_d 2 := by
    funext v
    apply le_antisymm _ (step2lo v)
    rcases gold3_cases v with rfl | rfl | rfl
    · simpa [step1, gold3_d] using nonincreasing σ (by decide : 1 ≤ 2) 0
    · simpa [step1, gold3_d] using nonincreasing σ (by decide : 1 ≤ 2) 1
    · simpa [gold3_d] using step2hi₂
  have third : (sweep σ 2).front = [2] := by
    rw [(A1.p6_11 σ 1).2.2]
    change gold3.vertices.val.filter (fun v => decide ((sweep σ 2).m.d v < (sweep σ 1).m.d v)) = _
    simp [step1, step2, gold3, gold3_d]
    decide
  have last : (sweep σ 3).front = [] := by
    apply sweep_empty σ 2
    intro u v hu
    have eq : u = 2 := by simpa [third] using hu
    subst u
    simp
  have hi := Nat.find_min' (limit σ) (show halted σ 3 from Or.inl last)
  have lo : 3 ≤ rounds σ := by
    by_contra h
    have hn : rounds σ = 0 ∨ rounds σ = 1 ∨ rounds σ = 2 := by omega
    rcases hn with hn | hn | hn <;> simpa [hn, halted, gold3, first, second, third] using stopped σ
  have eq : rounds σ = 3 := le_antisymm hi lo
  refine ⟨eq, ?_⟩
  rw [frontiers, eq]
  change ([0, 1, 2] : List ℕ).map (fun n => (sweep σ n).front) = _
  simp [first, second, third]

theorem gold2_edge_count : (edges gold2).length = 0 := by simp [edges, gold2]

theorem gold3_edge_count : (edges gold3).length = 3 := by simp [edges, gold3, List.product]

abbrev star (n : ℕ) : Given where
  V := Fin (n + 1)
  E := fun u v => u = 0 ∧ v ≠ 0
  vertices := ⟨List.finRange _, List.nodup_finRange _, List.mem_finRange⟩
  w := ⟨fun _ _ => 1, by simp⟩
  s := 0
  t := Fin.last n

abbrev gold5 := star (2 ^ 21)

def leaves (n : ℕ) : List (Fin (n + 1)) := (List.finRange n).map Fin.succ

theorem leaves_length (n : ℕ) : (leaves n).length = n := by simp [leaves]

private theorem leaf_ne_zero {n : ℕ} {v : Fin (n + 1)} (h : v ∈ leaves n) : v ≠ 0 := by
  obtain ⟨u, _, rfl⟩ := List.mem_map.mp h
  exact Fin.succ_ne_zero u

theorem star_edge_count (n : ℕ) : (edges (star n)).length = n := by
  let keep := fun (D : Given) (e : D.V × D.V) => decide (D.E e.1 e.2)
  let p := keep (star n)
  have rest : ((leaves n).product (List.finRange (n + 1))).filter p = [] := by
    apply List.filter_eq_nil_iff.mpr
    intro ⟨u,v⟩ h
    simp [p, keep, leaf_ne_zero (List.mem_product.mp h).1]
  have row : ((leaves n).map (Prod.mk 0)).filter p = (leaves n).map (Prod.mk 0) := by
    apply List.filter_eq_self.mpr
    intro e he
    obtain ⟨v, hv, rfl⟩ := List.mem_map.mp he
    simp [p, keep, leaf_ne_zero hv]
  change (((List.finRange (n + 1)).product (List.finRange (n + 1))).filter p).length = _
  have vertices : List.finRange (n + 1) = 0 :: leaves n := List.finRange_succ
  rw [vertices] at rest ⊢
  change ((((0 :: leaves n).map (Prod.mk 0)) ++ (leaves n).product (0 :: leaves n)).filter p).length = _
  rw [List.filter_append, rest, List.append_nil, List.map_cons]
  change (((0, 0) :: (leaves n).map (Prod.mk 0)).filter p).length = _
  rw [List.filter_cons_of_neg (by simp [p, keep]), row, List.length_map, leaves_length]

theorem star_second {n : ℕ} (σ : Schedule (star n)) :
    (sweep σ 1).front = leaves n ∧
    (∀ v : Fin (n + 1), (sweep σ 1).m.d v = if v = 0 then 0 else 1) ∧
    (∀ v : Fin (n + 1), (sweep σ 1).m.parent v = if v = 0 then none else some 0) ∧
    (∀ u v, u ∈ (sweep σ 1).front → ¬(star n).E u v) := by
  have tree := sweepTree σ 1
  have leaf (v : Fin (n + 1)) (hv : v ≠ 0) :
      (sweep σ 1).m.d v = 1 ∧ (sweep σ 1).m.parent v = some 0 := by
    have hi : (sweep σ 1).m.d v ≤ 1 := by
      simpa [star, sweep, initial] using
        expanded (D := star n) σ 0 (u := 0) (v := v) (by simp [sweep, initial, star]) ⟨rfl, hv⟩
    have finite : (sweep σ 1).m.d v ≠ ⊤ := ne_of_lt (hi.trans_lt (by simp))
    obtain ⟨u, parent, ⟨rfl, _⟩, lo, _⟩ := tree.branch v finite hv
    refine ⟨le_antisymm hi ?_, parent⟩
    rw [show (sweep σ 1).m.d 0 = 0 from tree.root] at lo
    simpa [star] using lo
  have dist (v : Fin (n + 1)) : (sweep σ 1).m.d v = if v = 0 then 0 else 1 := by
    split
    · subst v; exact tree.root
    · exact (leaf v ‹_›).1
  have front : (sweep σ 1).front = leaves n := by
    rw [(A1.p6_11 σ 0).2.2]
    let p := fun v : Fin (n + 1) => decide ((sweep σ 1).m.d v < (sweep σ 0).m.d v)
    change (List.finRange (n + 1)).filter p = _
    have start : sweep σ 0 = initial (star n) := rfl
    rw [List.finRange_succ, List.filter_cons_of_neg (by simp [p, dist, start, initial, star])]
    apply List.filter_eq_self.mpr
    intro v hv
    simp [p, dist, start, initial, star, leaf_ne_zero hv]
  refine ⟨front, dist, ?_, ?_⟩
  · intro v
    split
    · subst v; exact tree.nil
    · exact (leaf v ‹_›).2
  · intro u v hu h
    exact leaf_ne_zero (front ▸ hu) h.1

theorem star_trace {n : ℕ} (hn : 0 < n) (σ : Schedule (star n)) :
    rounds σ = 2 ∧ frontiers σ = [[0], leaves n] := by
  have first : (sweep σ 0).front = [0] := rfl
  obtain ⟨second, _, _, terminal⟩ := star_second σ
  have hi := Nat.find_min' (limit σ) (show halted σ 2 from Or.inl (sweep_empty σ 1 terminal))
  have lo : 2 ≤ rounds σ := by
    by_contra h
    have nonempty : leaves n ≠ [] := by
      intro he
      simpa [he] using hn.trans_eq (leaves_length n).symm
    have hn' : rounds σ = 0 ∨ rounds σ = 1 := by omega
    rcases hn' with e | e <;> simpa [e, halted, first, second, nonempty, star] using stopped σ
  have eq : rounds σ = 2 := le_antisymm hi lo
  refine ⟨eq, ?_⟩
  rw [frontiers, eq]
  change ([0, 1] : List ℕ).map (fun n => (sweep σ n).front) = _
  simp [first, second]

end Solver.Traces
