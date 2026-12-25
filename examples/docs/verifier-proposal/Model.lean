import Objective

namespace Verifier

open ShortestPath

namespace A2

structure ScanResult where
  found : Bool
  comparisons : Nat

-- A2-L1–6: consume the strict prefix in order and return at the first match.
def scan {α : Type} [DecidableEq α] (target : α) : Nat → List α → ScanResult
  | 0, _ => ⟨false, 0⟩
  | _ + 1, [] => ⟨false, 0⟩
  | n + 1, v :: vs =>
    if v = target then ⟨true, 1⟩
    else
      let rest := scan target n vs
      ⟨rest.found, rest.comparisons + 1⟩

def hasDuplicatePrefix {α : Type} [DecidableEq α] (path : List α) (i : Fin path.length) : ScanResult :=
  scan path[i.val] i.val path

end A2

namespace A1

structure Counts where
  edgeIterations : Nat
  duplicateCalls : Nat
  comparisons : Nat

structure State where
  length : Rat
  connected : Bool
  repeated : Bool
  counts : Counts

-- A1-L7–8: the disjunction can skip the query after a repeat is found.
def checkRepeat {α : Type} [DecidableEq α] (path : List α) (i : Fin path.length) (state : State) : State :=
  if state.repeated then state
  else
    let query := A2.hasDuplicatePrefix path i
    let counts := state.counts
    { state with
      repeated := query.found
      counts := { counts with
        duplicateCalls := counts.duplicateCalls + 1
        comparisons := counts.comparisons + query.comparisons } }

def scanEdge (D : Given) [∀ u v, Decidable (D.E u v)] (u v : D.V) (state : State) : State :=
  { state with
    length := state.length + D.w.1 u v
    connected := state.connected && decide (D.E u v)
    counts := { state.counts with edgeIterations := state.counts.edgeIterations + 1 } }

-- A1-L1–7: the state after n iterations, visiting edge indices 0 through n−1.
def scanEdges (D : Given) [DecidableEq D.V] [∀ u v, Decidable (D.E u v)] (path : List D.V) (ends : Bool) :
    (n : Nat) → n < path.length → State
  | 0, _ => ⟨0, ends, false, ⟨0, 0, 0⟩⟩
  | n + 1, h =>
    have hn : n < path.length := Nat.lt_trans (Nat.lt_succ_self n) h
    let state := scanEdges D path ends n hn
    checkRepeat path ⟨n, hn⟩ (scanEdge D path[n] path[n + 1] state)

def endpoints (D : Given) [DecidableEq D.V] (path : List D.V) : Bool :=
  decide (path.head? = some D.s) && decide (path.getLast? = some D.t)

def lastIndex {α : Type} (path : List α) (h : path ≠ []) : Fin path.length :=
  ⟨path.length - 1, by
    have := List.length_pos_iff.mpr h
    omega⟩

-- A1-L8–9: include the last vertex even for a singleton.
def scanPath (D : Given) [DecidableEq D.V] [∀ u v, Decidable (D.E u v)] (X : Decision D)
    (h : X.P ≠ []) : State :=
  let i := lastIndex X.P h
  let state := scanEdges D X.P (endpoints D X.P) i.val i.isLt
  checkRepeat X.P i state

end A1

namespace A0

structure Result where
  length : Rat
  simple : Bool
  connected : Bool
  empty : Bool

-- A0-L1–6: report the counts of the same scan that produced the verdicts.
def run (D : Given) [DecidableEq D.V] [∀ u v, Decidable (D.E u v)] (X : Decision D) : Result × A1.Counts :=
  if h : X.P = [] then (⟨0, true, false, true⟩, ⟨0, 0, 0⟩)
  else
    let final := A1.scanPath D X h
    (⟨final.length, !final.repeated, final.connected, false⟩, final.counts)

def evaluatePath (D : Given) [DecidableEq D.V] [∀ u v, Decidable (D.E u v)] (X : Decision D) : Result :=
  (run D X).1

end A0

end Verifier
