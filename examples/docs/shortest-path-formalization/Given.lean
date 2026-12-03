import Mathlib.Data.Rat.Defs

namespace ShortestPath

structure Given where
  V : Type
  E : V → V → Prop
  vertices : List V
  vertices_nodup : vertices.Nodup
  vertices_complete : ∀ v, v ∈ vertices
  w : V → V → Rat
  w_nonneg : ∀ u v, E u v → 0 ≤ w u v
  s : V
  t : V

end ShortestPath
