import Verifier.Model

namespace Verifier

open ShortestPath

namespace A2

def DuplicateAt {α : Type} (path : List α) (i : Fin path.length) : Prop :=
  ∃ j : Fin path.length, j.val < i.val ∧ path[j.val] = path[i.val]

def Exits {α : Type} (path : List α) (target : α) (limit : Nat) (result : ScanResult) : Prop :=
  (result.found = true ∧
    ∃ j < limit, path[j]? = some target ∧ (∀ q < j, path[q]? ≠ some target) ∧ result.comparisons = j + 1) ∨
  (result.found = false ∧ (∀ j < limit, path[j]? ≠ some target) ∧ result.comparisons = limit)

def claim6_21 : Prop :=
  ∀ (α : Type) [DecidableEq α] (path : List α) (i : Fin path.length),
    (hasDuplicatePrefix path i).found = true ↔ DuplicateAt path i

def claim6_211 : Prop :=
  ∀ (α : Type) [DecidableEq α] (path : List α) (i : Fin path.length),
    Exits path path[i.val] i.val (hasDuplicatePrefix path i)

def claim6_23 : Prop :=
  ∀ (α : Type) [DecidableEq α] (path : List α) (i : Fin path.length),
    (hasDuplicatePrefix path i).comparisons ≤ i.val

def claim6_231 : Prop :=
  ∀ (α : Type) [DecidableEq α] (path : List α) (i : Fin path.length),
    let result := hasDuplicatePrefix path i
    result.comparisons ≤ i.val ∧ (i.val = 0 → result = ⟨false, 0⟩)

end A2

namespace A1

def DuplicateBefore {α : Type} (path : List α) (n : Nat) : Prop :=
  ∃ i : Fin path.length, i.val < n ∧ A2.DuplicateAt path i

def claim6_11 : Prop :=
  ∀ (D : Given) [DecidableEq D.V] [∀ u v, Decidable (D.E u v)] (X : Decision D) (h : X.P ≠ []),
    let final := scanPath D X h
    final.length = L D X.P ∧ (final.connected = true ↔ C2 X) ∧ (final.repeated = true ↔ ¬ C1 X)

def claim6_111 : Prop :=
  ∀ (D : Given) [DecidableEq D.V] [∀ u v, Decidable (D.E u v)] (X : Decision D)
    (n : Nat) (h : n < X.P.length),
    (scanEdges D X.P (endpoints D X.P) n h).length = L D (X.P.take (n + 1))

def claim6_112 : Prop :=
  ∀ (D : Given) [DecidableEq D.V] [∀ u v, Decidable (D.E u v)] (X : Decision D)
    (n : Nat) (h : n < X.P.length),
    (scanEdges D X.P (endpoints D X.P) n h).connected = true ↔
      endpoints D X.P = true ∧ Adjacent D (X.P.take (n + 1))

def claim6_113 : Prop :=
  ∀ (D : Given) [DecidableEq D.V] [∀ u v, Decidable (D.E u v)] (X : Decision D)
    (n : Nat) (h : n < X.P.length),
    (scanEdges D X.P (endpoints D X.P) n h).repeated = true ↔ DuplicateBefore X.P n

def claim6_12 : Prop :=
  ∀ (D : Given) [DecidableEq D.V] [∀ u v, Decidable (D.E u v)] (X : Decision D) (h : X.P ≠ []),
    let final := scanPath D X h
    (¬ C1 X →
      final.repeated = true ∧ ∃ i : Fin X.P.length, A2.DuplicateAt X.P i ∧
        ∀ j : Fin X.P.length, j.val < i.val → ¬ A2.DuplicateAt X.P j) ∧
    (¬ C2 X → final.connected = false)

def claim6_13 : Prop :=
  ∀ (D : Given) [DecidableEq D.V] [∀ u v, Decidable (D.E u v)] (X : Decision D) (h : X.P ≠ []),
    let counts := (scanPath D X h).counts
    let k := X.P.length - 1
    counts.edgeIterations = k ∧ counts.duplicateCalls ≤ k + 1 ∧ counts.comparisons ≤ k * (k + 1) / 2

end A1

namespace A0

def claim6_01 : Prop :=
  ∀ (D : Given) [DecidableEq D.V] [∀ u v, Decidable (D.E u v)] (X : Decision D),
    Feasible X → evaluatePath D X = ⟨L D X.P, true, true, false⟩

def claim6_011 : Prop :=
  ∀ (D : Given) [DecidableEq D.V] [∀ u v, Decidable (D.E u v)] (X : Decision D),
    X.P = [] → evaluatePath D X = ⟨0, true, false, true⟩ ∧ L D X.P = 0 ∧ C1 X ∧ ¬ C2 X

def claim6_012 : Prop :=
  ∀ (D : Given) [DecidableEq D.V] [∀ u v, Decidable (D.E u v)] (X : Decision D) (h : X.P ≠ []),
    let final := A1.scanPath D X h
    evaluatePath D X = ⟨final.length, !final.repeated, final.connected, false⟩

def claim6_02 : Prop :=
  ∀ (D : Given) [DecidableEq D.V] [∀ u v, Decidable (D.E u v)] (X : Decision D),
    (¬ C1 X ∨ ¬ C2 X) →
    let result := evaluatePath D X
    result.length = L D X.P ∧ (result.empty = true ↔ X.P = []) ∧
    (¬ C1 X → result.simple = false) ∧ (¬ C2 X → result.connected = false)

def claim6_03 : Prop :=
  ∀ (D : Given) [DecidableEq D.V] [∀ u v, Decidable (D.E u v)] (X : Decision D),
    let counts := (run D X).2
    let k := X.P.length - 1
    counts.edgeIterations = k ∧ counts.duplicateCalls ≤ X.P.length ∧ counts.comparisons ≤ k * (k + 1) / 2

end A0

end Verifier
