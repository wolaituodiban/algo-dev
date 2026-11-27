from examples.solver.workfront_sweep import CSRWithFrontiers, workfront_sweep, workfront_sweep_budget
from examples.tests.resource_touchstone import ResourceTouchstone
from examples.tests.solver import EMPTY_CSR, THREE_VERTEX_CSR


def minimum_inputs():
    return CSRWithFrontiers(EMPTY_CSR, (1,)), 0, 1


def target_inputs():
    return CSRWithFrontiers(THREE_VERTEX_CSR, (1, 2, 1)), 0, 2


def compute_counts():
    graph, source, _ = target_inputs()
    vertices = 3  # Vertices s, m, t of the declared compute input.
    offsets = graph[:vertices + 1]
    edge_count = offsets[-1]
    columns = graph[vertices + 1:vertices + 1 + edge_count]
    weights = graph[vertices + 1 + edge_count:]
    distances = [float("inf")] * vertices
    distances[source] = 0
    frontier = {source}
    additions = rounds = 0
    while frontier:
        following = set()
        for u in frontier:
            for i in range(offsets[u], offsets[u + 1]):
                v = columns[i]
                candidate = distances[u] + weights[i]
                additions += 1
                if candidate < distances[v]:
                    distances[v] = candidate
                    following.add(v)
        frontier = following
        rounds += 1
    return additions, 0, 1 + rounds


RESOURCE = ResourceTouchstone(
    entry=workfront_sweep,
    budget=workfront_sweep_budget,
    minimum=(minimum_inputs, 58),
    maximum=(target_inputs, 111, ("CUDA错误2",)),
    compute=(compute_counts, (3, 0, 4)),
)


def test_t4_minimum_memory():
    RESOURCE.assert_minimum_budget()
    RESOURCE.assert_minimum()


def test_t5_maximum_memory():
    RESOURCE.assert_maximum_budget()
    RESOURCE.assert_upper()
    RESOURCE.assert_lower()
