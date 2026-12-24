import Verifier.Model

namespace Verifier

open ShortestPath

namespace A1

def DuplicateAt {α : Type} (path : List α) (i : Fin path.length) : Prop :=
  ∃ j : Fin path.length, j.val < i.val ∧ path[j.val] = path[i.val]

def Exits {α : Type} (path : List α) (target : α) (limit : Nat) (result : ScanResult) : Prop :=
  (result.found = true ∧
    ∃ j < limit, path[j]? = some target ∧ (∀ q < j, path[q]? ≠ some target) ∧ result.comparisons = j + 1) ∨
  (result.found = false ∧ (∀ j < limit, path[j]? ≠ some target) ∧ result.comparisons = limit)

def claim6_11 : Prop :=
  ∀ (α : Type) [DecidableEq α] (path : List α) (i : Fin path.length),
    (hasDuplicatePrefix path i).found = true ↔ DuplicateAt path i

def claim6_111 : Prop :=
  ∀ (α : Type) [DecidableEq α] (path : List α) (i : Fin path.length),
    Exits path path[i.val] i.val (hasDuplicatePrefix path i)

def claim6_13 : Prop :=
  ∀ (α : Type) [DecidableEq α] (path : List α) (i : Fin path.length),
    (hasDuplicatePrefix path i).comparisons ≤ i.val

def claim6_131 : Prop :=
  ∀ (α : Type) [DecidableEq α] (path : List α) (i : Fin path.length),
    let result := hasDuplicatePrefix path i
    result.comparisons ≤ i.val ∧ (i.val = 0 → result = ⟨false, 0⟩)

end A1

namespace A0

def DuplicateBefore {α : Type} (path : List α) (n : Nat) : Prop :=
  ∃ i : Fin path.length, i.val < n ∧ A1.DuplicateAt path i

def claim6_01 : Prop :=
  ∀ (D : Given) [DecidableEq D.V] [∀ u v, Decidable (D.E u v)] (X : Decision D),
    Feasible X →
    let result := evaluatePath D X
    result.length = L D X.P ∧ result.simple = true ∧ result.connected = true

def claim6_011 : Prop :=
  ∀ (D : Given) [DecidableEq D.V] [∀ u v, Decidable (D.E u v)] (X : Decision D),
    let result := evaluatePath D X
    result.length = L D X.P ∧ (result.empty = true ↔ X.P = []) ∧
    (X.P = [] → result = ⟨0, true, false, true⟩ ∧ C1 X ∧ ¬ C2 X) ∧
    ∀ (ends : Bool) (n : Nat) (h : n < X.P.length),
      (scanEdges D X.P ends n h).length = L D (X.P.take (n + 1))

def claim6_012 : Prop :=
  ∀ (D : Given) [DecidableEq D.V] [∀ u v, Decidable (D.E u v)] (X : Decision D),
    ((evaluatePath D X).simple = true ↔ C1 X) ∧
    ∀ (ends : Bool) (n : Nat) (h : n < X.P.length),
      (scanEdges D X.P ends n h).repeated = true ↔ DuplicateBefore X.P n

def claim6_013 : Prop :=
  ∀ (D : Given) [DecidableEq D.V] [∀ u v, Decidable (D.E u v)] (X : Decision D),
    (evaluatePath D X).connected = true ↔ C2 X

def claim6_02 : Prop :=
  ∀ (D : Given) [DecidableEq D.V] [∀ u v, Decidable (D.E u v)] (X : Decision D),
    (¬ C1 X ∨ ¬ C2 X) →
    let result := evaluatePath D X
    result.length = L D X.P ∧ (¬ C1 X → result.simple = false) ∧ (¬ C2 X → result.connected = false)

def claim6_021 : Prop :=
  ∀ (D : Given) [DecidableEq D.V] [∀ u v, Decidable (D.E u v)] (X : Decision D),
    let result := evaluatePath D X
    (¬ C1 X →
      result.simple = false ∧ ∃ i : Fin X.P.length, A1.DuplicateAt X.P i ∧
        ∀ j : Fin X.P.length, j.val < i.val → ¬ A1.DuplicateAt X.P j) ∧
    (¬ C2 X → result.connected = false)

def claim6_03 : Prop :=
  ∀ (D : Given) [DecidableEq D.V] [∀ u v, Decidable (D.E u v)] (X : Decision D),
    let counts := (run D X).2
    let k := X.P.length - 1
    counts.edgeIterations ≤ k ∧ counts.duplicateCalls ≤ X.P.length ∧ counts.comparisons ≤ k * (k + 1) / 2

def claim6_031 : Prop :=
  ∀ (D : Given) [DecidableEq D.V] [∀ u v, Decidable (D.E u v)] (X : Decision D),
    let counts := (run D X).2
    (X.P = [] → counts = ⟨0, 0, 0⟩) ∧
    (X.P ≠ [] →
      let k := X.P.length - 1
      counts.edgeIterations = k ∧ counts.duplicateCalls ≤ k + 1 ∧ counts.comparisons ≤ k * (k + 1) / 2)

end A0

end Verifier
