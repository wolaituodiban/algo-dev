from examples.verifier.shortest_path_verifier_example import evaluate_path, evaluate_path_budget
from resource_touchstone.python.resource_touchstone import ResourceTouchstone, cuda_direct_allocations, cuda_warmup
from . import scan_path_resources as scan


@cuda_warmup(scan.warmup)
@cuda_direct_allocations
def minimum_inputs():
    graph, weights, _ = scan.minimum_inputs()
    return graph, weights, ()


@cuda_warmup(scan.warmup)
@cuda_direct_allocations(sample=scan.workspace)
def maximum_inputs():
    return scan.maximum_inputs()


def compute_counts():
    return scan.compute_counts()
