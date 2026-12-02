import Derived

namespace ShortestPath

def Optimal (D : Given) (X : Decision D) : Prop :=
  Feasible X ∧ ∀ Y : Decision D, Feasible Y → L D X.P ≤ L D Y.P

end ShortestPath
