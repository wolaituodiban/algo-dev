import Constraints

namespace ShortestPath

def L (D : Given) : List D.V → Rat
  | [] => 0
  | [_] => 0
  | u :: v :: vs => D.w u v + L D (v :: vs)

def Feasible {D : Given} (X : Decision D) : Prop :=
  C1 X ∧ C2 X

end ShortestPath
