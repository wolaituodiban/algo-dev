import Solver.Model

open ShortestPath
open scoped Classical

namespace Solver

variable {D : Given}

def Walk (D : Given) (v : D.V) (p : List D.V) : Prop :=
  p.head? = some D.s ∧ p.getLast? = some v ∧ Adjacent D p

def Simple (D : Given) (v : D.V) (p : List D.V) : Prop :=
  p.Nodup ∧ Walk D v p

def Realized (D : Given) (v : D.V) (c : Cost) : Prop :=
  c ≠ ⊤ → ∃ p, Walk D v p ∧ ↑(L D p) = c

def Earlier (m : Memory D) (u v : D.V) : Prop :=
  m.d u < m.d v ∨ m.d u = m.d v ∧ m.stamp u < m.stamp v

structure Tree (m : Memory D) : Prop where
  root : m.d D.s = 0
  nil : m.parent D.s = none
  nonneg : ∀ v, 0 ≤ m.d v
  time : ∀ v, m.stamp v ≤ m.clock
  branch : ∀ v, m.d v ≠ ⊤ → v ≠ D.s →
    ∃ u, m.parent v = some u ∧ D.E u v ∧ m.d u + ↑(D.w.val u v) ≤ m.d v ∧ Earlier m u v
  walk : ∀ v, Realized D v (m.d v)

structure Minimum (m : Memory D) (b : Batch D) : Prop where
  previous : ∀ v, b.m.d v ≤ m.d v
  candidate : ∀ u v g, b.sent u v g → b.m.d v ≤ g
  winner : ∀ v, (b.m.d v = m.d v ∧ b.m.parent v = m.parent v) ∨
    (b.m.d v < m.d v ∧ ∃ u, b.sent u v (b.m.d v) ∧ b.m.parent v = some u)
  marked : ∀ v, b.mark v ↔ b.m.d v < m.d v

def Best (D : Given) (v : D.V) (d : Cost) : Prop :=
  (d = ⊤ ∧ ¬∃ p, Simple D v p) ∨
  ∃ p, Simple D v p ∧ ↑(L D p) = d ∧ ∀ q, Simple D v q → L D p ≤ L D q

def Tight (m : Memory D) : Prop :=
  ∀ u v, D.E u v → m.d v ≤ m.d u + ↑(D.w.val u v)

def scans (σ : Schedule D) (n : ℕ) : Prop :=
  let s := sweep σ n
  s.front.Nodup ∧ s.front.length ≤ D.vertices.val.length ∧
    ((σ n s).val.map Prod.fst).Nodup ∧ (σ n s).val.length ≤ (edges D).length

namespace A0

def claim6_01 : Prop :=
  ∀ {D : Given} (σ : Schedule D) (X : Decision D), result σ (.path X) → Feasible X

def claim6_011 : Prop :=
  ∀ {D : Given} (σ : Schedule D) (n : ℕ),
    let m := (sweep σ n).m
    Tree m ∧ ∀ v, m.d v ≠ ⊤ → ∃ k p, Back m v [] k p ∧ Simple D v p

def claim6_02 : Prop :=
  ∀ {D : Given} (σ : Schedule D),
    ((∃ X : Decision D, Feasible X) ↔ ∃ X, result σ (.path X)) ∧
    (result σ .unreachable ↔ ¬∃ X : Decision D, Feasible X)

def claim6_021 : Prop :=
  ∀ {D : Given} (m : Memory D) (es : List (Event D)),
    let b := es.foldl relax (beginRound m)
    Minimum m b ∧ (compact b).Nodup ∧ ∀ v, v ∈ compact b ↔ b.m.d v < m.d v

def claim6_022 : Prop :=
  ∀ {D : Given} (σ : Schedule D) (n : ℕ) (v : D.V) (p : List D.V),
    Walk D v p → p.length ≤ n + 1 → (sweep σ (min n (rounds σ))).m.d v ≤ ↑(L D p)

def claim6_03 : Prop :=
  ∀ {D : Given} (σ : Schedule D), rounds σ ≤ D.vertices.val.length ∧
    (sweep σ (rounds σ)).front = [] ∧ (∃ a, result σ a) ∧ ¬result σ .error

def claim6_031 : Prop :=
  ∀ {D : Given} (σ : Schedule D),
    (D.vertices.val.erase D.s).length = D.vertices.val.length - 1 ∧
    rounds σ ≤ D.vertices.val.length + 1 ∧
    (∀ n < rounds σ, (sweep σ n).front ≠ [] ∧ scans σ n) ∧
    ((sweep σ (rounds σ)).front ≠ [] → result σ .error)

def claim6_032 : Prop :=
  ∀ {D : Given} (σ : Schedule D) (n : ℕ),
    (∀ v, (sweep σ n).m.d v ≠ ⊤ → ∃ p, Simple D v p ∧
      p.length ≤ D.vertices.val.length ∧ ↑(L D p) ≤ (sweep σ n).m.d v) ∧
    (D.vertices.val.length ≤ n → (sweep σ n).front = [])

def claim6_04 : Prop :=
  ∀ {D : Given} (σ : Schedule D) (X : Decision D), result σ (.path X) → Optimal D X

def claim6_041 : Prop :=
  ∀ {D : Given} (σ : Schedule D) (n : ℕ) (u v : D.V),
    u ∉ (sweep σ n).front → D.E u v →
    (sweep σ n).m.d v ≤ (sweep σ n).m.d u + ↑(D.w.val u v)

def claim6_042 : Prop :=
  ∀ {D : Given} (σ : Schedule D) (v : D.V),
    Best D v ((finalMemory σ).d v) ∧ ∀ p, Simple D v p →
      (∀ q, Simple D v q → L D p ≤ L D q) →
      (sweep σ (min (p.length - 1) (rounds σ))).m.d v = ↑(L D p)

def claim6_043 : Prop :=
  ∀ {D : Given} (σ : Schedule D) (v : D.V) (k : ℕ) (p : List D.V),
    (finalMemory σ).d v ≠ ⊤ → Back (finalMemory σ) v [] k p →
    ↑(L D p) = (finalMemory σ).d v

end A0

namespace A1

def claim6_11 : Prop :=
  ∀ {D : Given} (σ : Schedule D) (n : ℕ),
    let s := sweep σ n
    let b := batch σ n s
    Minimum s.m b ∧ (∀ u v g, b.sent u v g → Realized D v g ∧
      (g ≠ ⊤ → ∃ p, Simple D v p ∧ ↑(L D p) ≤ g)) ∧
    (sweep σ (n + 1)).front = D.vertices.val.filter (fun v => decide (b.m.d v < s.m.d v))

def claim6_13 : Prop :=
  ∀ {D : Given} (σ : Schedule D) (n : ℕ), scans σ n

end A1

namespace A2

def claim6_21 : Prop :=
  ∀ {D : Given} (σ : Schedule D) (k : ℕ) (p : List D.V), (finalMemory σ).d D.t ≠ ⊤ →
    Back (finalMemory σ) D.t [] k p → Feasible (D := D) ⟨p⟩

def claim6_23 : Prop :=
  ∀ {D : Given} (σ : Schedule D), (finalMemory σ).d D.t ≠ ⊤ →
    ∃ k p, Back (finalMemory σ) D.t [] k p ∧ k + 1 ≤ D.vertices.val.length

def claim6_231 : Prop :=
  ∀ {D : Given} (σ : Schedule D) (k : ℕ) (p : List D.V), (finalMemory σ).d D.t ≠ ⊤ →
    Back (finalMemory σ) D.t [] k p →
    p.Nodup ∧ k + 1 = p.length ∧ k + 1 ≤ D.vertices.val.length ∧ (D.s = D.t → k = 0)

end A2
end Solver
