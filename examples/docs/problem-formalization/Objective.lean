import Constraints
import Derived

namespace ShortestPath

def Feasible {D : Given} (X : Decision D) : Prop :=
  C1 X ∧ C2 X

def Optimal (D : Given) (X : Decision D) : Prop :=
  Feasible X ∧ ∀ Y : Decision D, Feasible Y → L D X.P ≤ L D Y.P

end ShortestPath
