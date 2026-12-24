import Mathlib.Data.Rat.Defs

namespace ShortestPath

structure Given where
  V : Type
  E : V → V → Prop
  vertices : {xs : List V // xs.Nodup ∧ ∀ v, v ∈ xs}
  w : {f : V → V → Rat // ∀ u v, E u v → 0 ≤ f u v}
  s : V
  t : V

end ShortestPath
