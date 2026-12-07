import Decision

namespace ShortestPath

def Adjacent (D : Given) : List D.V → Prop
  | [] => False
  | [_] => True
  | u :: v :: vs => D.E u v ∧ Adjacent D (v :: vs)

def C1 {D : Given} (X : Decision D) : Prop :=
  X.P.Nodup ∧ ∀ v ∈ X.P, v ∈ D.vertices.1

def C2 {D : Given} (X : Decision D) : Prop :=
  X.P.head? = some D.s ∧ X.P.getLast? = some D.t ∧ Adjacent D X.P

end ShortestPath
