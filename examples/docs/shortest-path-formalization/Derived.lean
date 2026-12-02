import Decision

namespace ShortestPath

def L (D : Given) : List D.V → Rat
  | [] => 0
  | [_] => 0
  | u :: v :: vs => D.w u v + L D (v :: vs)

end ShortestPath
