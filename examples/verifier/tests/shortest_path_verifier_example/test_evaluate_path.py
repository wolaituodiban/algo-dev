from examples.verifier.shortest_path_verifier_example import evaluate_path


def test_t1_path_length():
    graph = {0: {1}, 1: {2}, 2: set()}
    weights = {(0, 1): 2, (1, 2): 3}
    assert evaluate_path(graph, weights, (0, 1, 2)) == (5, True, False)


def test_t2_single_vertex():
    assert evaluate_path({0: set()}, {}, (0,)) == (0, True, False)


def test_t3_repeated_vertex():
    graph = {0: {1, 2}, 1: {0, 2}, 2: set()}
    weights = {(0, 1): 1, (1, 0): 1, (1, 2): 1, (0, 2): 1}
    assert evaluate_path(graph, weights, (0, 1, 0, 2)) == (3, False, False)


def test_t4_empty_path():
    assert evaluate_path({}, {}, ()) == (None, False, True)
