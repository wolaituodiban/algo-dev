from examples.common.graph_io import WeightedGraph


def line_graph():
    graph = WeightedGraph({0: {1}, 1: {2}, 2: set()}, source=0, target=2)
    weights = {(u, v): 0 for u in range(3) for v in range(3)}
    weights.update({(0, 1): 2, (1, 2): 3})
    return graph, weights
