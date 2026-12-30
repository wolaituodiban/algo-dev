import Objective

namespace Verifier

open ShortestPath

namespace A2

-- One Boolean cell is the bit selected by the injective vertex encoding.
structure Bitmap (α : Type) where
  seen : α → Bool
  found : Bool
  visits : Nat
  writes : Nat

-- A2-L1–8. Linearize atomic updates in any order, from the tail to the head.
def mark {α : Type} [DecidableEq α] : List α → Bitmap α
  | [] => ⟨fun _ => false, false, 0, 0⟩
  | v :: vs =>
    let prior := mark vs
    let hit := prior.seen v
    ⟨fun x => decide (x = v) || prior.seen x, prior.found || hit,
      prior.visits + 1, prior.writes + 1 + if hit then 1 else 0⟩

def hasDuplicate {α : Type} [DecidableEq α] (path : List α) : Bool := (mark path).found

def bytes (n m : Nat) : Nat := n * 4 + ((m + 31) / 32) * 4 + 4

end A2

namespace A1

structure Counts where
  edgeIterations : Nat
  duplicateCalls : Nat
  visits : Nat

structure State where
  length : Rat
  connected : Bool
  repeated : Bool
  counts : Counts

def scanEdge (D : Given) [∀ u v, Decidable (D.E u v)] (u v : D.V) (state : State) : State :=
  { state with
    length := state.length + D.w.1 u v
    connected := state.connected && decide (D.E u v)
    counts := { state.counts with edgeIterations := state.counts.edgeIterations + 1 } }

-- A1-L1–5: the state after n iterations, visiting edge indices 0 through n−1.
def scanEdges (D : Given) [DecidableEq D.V] [∀ u v, Decidable (D.E u v)] (path : List D.V) (ends : Bool) :
    (n : Nat) → n < path.length → State
  | 0, _ => ⟨0, ends, false, ⟨0, 0, 0⟩⟩
  | n + 1, h =>
    have hn : n < path.length := Nat.lt_trans (Nat.lt_succ_self n) h
    let state := scanEdges D path ends n hn
    scanEdge D path[n] path[n + 1] state

def endpoints (D : Given) [DecidableEq D.V] (path : List D.V) : Bool :=
  decide (path.head? = some D.s) && decide (path.getLast? = some D.t)

def lastIndex {α : Type} (path : List α) (h : path ≠ []) : Fin path.length :=
  ⟨path.length - 1, by
    have := List.length_pos_iff.mpr h
    omega⟩

def code (D : Given) [DecidableEq D.V] (v : D.V) := D.vertices.val.idxOf v

-- A1-L6–7: exactly one whole-path invocation after the ordered edge sum.
def scanPath (D : Given) [DecidableEq D.V] [∀ u v, Decidable (D.E u v)] (X : Decision D)
    (h : X.P ≠ []) : State :=
  let i := lastIndex X.P h
  let state := scanEdges D X.P (endpoints D X.P) i.val i.isLt
  let bits := A2.mark (X.P.map (code D))
  { state with repeated := bits.found, counts := { state.counts with duplicateCalls := 1, visits := bits.visits } }

def bytes (n m : Nat) : Nat := A2.bytes n m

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

def bytes (n m : Nat) : Nat := if n = 0 then 0 else A1.bytes n m

end A0

end Verifier
