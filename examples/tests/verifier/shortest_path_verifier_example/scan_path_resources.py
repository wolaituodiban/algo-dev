from contextlib import contextmanager

from examples.common.graph_io import WeightedGraph
from examples.verifier.duplicate import has_duplicate, peak_sample
from examples.verifier.shortest_path_verifier_example import scan_path, scan_path_budget
from resource_touchstone.python.resource_touchstone import ResourceTouchstone, cuda_direct_allocations, cuda_warmup


def warmup():
    from array import array

    if has_duplicate(array("i", [0]), 1) or not peak_sample()[0]:
        raise RuntimeError("CUDA A2 did not execute")


@contextmanager
def workspace():
    yield peak_sample


@cuda_warmup(warmup)
@cuda_direct_allocations(sample=workspace)
def minimum_inputs():
    return WeightedGraph({0: set()}, 0, 0), {(0, 0): 0}, (0,)


@cuda_warmup(warmup)
@cuda_direct_allocations(sample=workspace)
def maximum_inputs():
    vertices = range(33)
    graph = WeightedGraph({v: set(vertices) for v in vertices}, 0, 0)
    weights = {(u, v): 1.0 for u in vertices for v in vertices}
    size = 1 << 24
    path = tuple(vertices) * (size // len(vertices)) + tuple(range(size % len(vertices)))
    return graph, weights, path


def compute_counts():
    path = (0, 31, 32, 0)
    seen = set()
    indices = probes = repeats = 0
    for vertex in path:
        indices += 3
        probes += 2
        repeats += vertex in seen
        seen.add(vertex)
    return len(path) - 1, 0, indices + probes + repeats
