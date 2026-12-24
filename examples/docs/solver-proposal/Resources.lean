import Solver.Traces
import Mathlib.Data.Finset.Card

namespace Solver

namespace Resources

inductive Field where
  | graph | weights | distance | parent | frontier | mark | nextFrontier | neighbors
  deriving BEq

def Field.storage : Field → Field
  | .weights => .graph
  | field => field

def Field.slots (vertices edges active : Nat) : Field → Nat
  | .graph => (vertices + 1) + edges + edges
  | .weights => edges
  | .neighbors => active
  | _ => vertices

def Field.bytesPerSlot : Field → Nat
  | .distance => 8
  | .mark => 1
  | _ => 4

def allocatedBytes (vertices edges active : Nat) (fields : List Field) : Nat :=
  ((fields.map Field.storage).eraseDups.map
    (fun field => field.slots vertices edges active * field.bytesPerSlot)).sum

def inputFields : List Field := [.graph, .distance, .parent, .frontier]

def nextFrontierFields : List Field := [.mark, .nextFrontier]

def scratchFields : List Field := [.neighbors]

end Resources

namespace A1

open Resources

inductive AllocationPhase where
  | entry | initialize | relax | compact

def liveFields : AllocationPhase → List Field
  | .entry => inputFields
  | .initialize | .compact => inputFields ++ nextFrontierFields
  | .relax => inputFields ++ nextFrontierFields ++ scratchFields

def phaseBytes {vertices : Nat} (edges : Nat) (frontier : List (Fin vertices))
    (phase : AllocationPhase) : Nat :=
  allocatedBytes vertices edges frontier.length (liveFields phase)

def frontierBytes (vertices : Nat) : Nat :=
  allocatedBytes vertices 0 0 nextFrontierFields

def scratchBytes {vertices : Nat} (frontier : List (Fin vertices)) : Nat :=
  allocatedBytes vertices 0 frontier.length scratchFields

def peakBytes {vertices : Nat} (edges : Nat) (frontier : List (Fin vertices)) : Nat :=
  ([AllocationPhase.entry, .initialize, .relax, .compact].map
    (phaseBytes edges frontier)).foldr max 0

def claim6_151 : Prop :=
  ∀ {vertices : Nat} (edges : Nat) (frontier : List (Fin vertices)),
    phaseBytes edges frontier .entry =
      4 * (vertices + 1 + 2 * edges) + 8 * vertices + 4 * vertices + 4 * vertices

def claim6_152 : Prop :=
  ∀ vertices, frontierBytes vertices = vertices + 4 * vertices

def claim6_153 : Prop :=
  ∀ {vertices : Nat} (edges : Nat) (frontier : List (Fin vertices)),
    phaseBytes edges frontier .initialize =
      phaseBytes edges frontier .entry + frontierBytes vertices

def claim6_154 : Prop :=
  ∀ {vertices : Nat} (edges : Nat) (frontier : List (Fin vertices)),
    phaseBytes edges frontier .relax = phaseBytes edges frontier .initialize + 4 * frontier.length

def claim6_155 : Prop :=
  (∀ {vertices : Nat} (edges : Nat) (frontier : List (Fin vertices)),
    peakBytes edges frontier = 4 * (vertices + 1 + 2 * edges) + 21 * vertices + 4 * frontier.length) ∧
  peakBytes 0 ([0] : List (Fin 2)) = 58 ∧
  (∀ σ : Schedule Traces.gold5, peakBytes (edges Traces.gold5).length (sweep σ 1).front = 77594653)

def claim6_15 : Prop :=
  ∀ {vertices : Nat} (edges : Nat) (frontier : List (Fin vertices)), frontier.Nodup →
    (∀ phase, phaseBytes edges frontier phase ≤ phaseBytes edges frontier .relax) ∧
    peakBytes edges frontier = phaseBytes edges frontier .relax ∧
    peakBytes edges frontier ≤ 4 * (vertices + 1 + 2 * edges) + 25 * vertices

end A1

namespace A0

open Resources

def initialBytes (vertices edges : Nat) : Nat :=
  allocatedBytes vertices edges 0 (inputFields ++ [.weights])

def additionalBytes {vertices : Nat} (frontier : List (Fin vertices)) : Nat :=
  allocatedBytes vertices 0 frontier.length (nextFrontierFields ++ scratchFields)

def peakBytes {vertices : Nat} (edges : Nat) (frontiers : List (List (Fin vertices))) : Nat :=
  (frontiers.map (A1.peakBytes edges)).foldr max (initialBytes vertices edges)

def claim6_051 : Prop :=
  ∀ vertices edges, initialBytes vertices edges = 4 * (vertices + 1 + 2 * edges) + 16 * vertices

def claim6_052 : Prop :=
  ∀ {vertices : Nat} (frontier : List (Fin vertices)),
    additionalBytes frontier = 5 * vertices + 4 * frontier.length

def claim6_053 : Prop :=
  (∀ {vertices : Nat} (edges : Nat) (frontier : List (Fin vertices)),
    A1.peakBytes edges frontier = initialBytes vertices edges + additionalBytes frontier) ∧
  (∀ σ : Schedule Traces.gold2, rounds σ = 1 ∧ Traces.frontiers σ = [[0]]) ∧
  (∀ σ : Schedule Traces.gold3, rounds σ = 3 ∧ Traces.frontiers σ = [[0], [1, 2], [2]]) ∧
  (∀ σ : Schedule Traces.gold5, rounds σ = 2 ∧ Traces.frontiers σ = [[0], Traces.leaves (2 ^ 21)])

def claim6_05 : Prop :=
  (∀ {vertices : Nat} (edges : Nat) (frontiers : List (List (Fin vertices))), frontiers ≠ [] →
    peakBytes edges frontiers =
      4 * (vertices + 1 + 2 * edges) + 21 * vertices +
        4 * (frontiers.map List.length).foldr max 0) ∧
  (∀ σ : Schedule Traces.gold2, peakBytes (edges Traces.gold2).length (Traces.frontiers σ) = 58) ∧
  (∀ σ : Schedule Traces.gold5, peakBytes (edges Traces.gold5).length (Traces.frontiers σ) = 77594653)

end A0

end Solver
