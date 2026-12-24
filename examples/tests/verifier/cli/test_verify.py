import pytest

from examples.tests.common.cli.support import assert_verdict, run_verifier, verifier_graph


def test_verifier_minimal_example_writes_verdict(tmp_path):
    result = run_verifier(tmp_path, verifier_graph(), {"path": [0, 1]})
    assert_verdict(tmp_path, result, 2, True, True, False)


@pytest.mark.parametrize(("changes", "path", "length", "c1", "c2", "no_candidate"), [
    ({}, [], 0, True, False, True),
    ({"target": 0}, [0], 0, True, True, False),
    ({}, [0], 0, True, False, False),
    ({}, [1], 0, True, False, False),
    ({"source": 1, "target": 0}, [1, 0], 7, True, False, False),
    ({"non_edge_weights": [[0, 0, -3.5], [1, 0, 7], [1, 1, 3]]}, [0, 0, 1], -1.5, False, False, False),
    (
        {"edges": [[0, 0, 0], [0, 1, 2], [1, 0, 1], [1, 1, 1]], "non_edge_weights": []},
        [0, 0, 1], 2, False, True, False,
    ),
])
def test_verifier_independent_outputs(tmp_path, changes, path, length, c1, c2, no_candidate):
    result = run_verifier(tmp_path, verifier_graph() | changes, {"path": path})
    assert_verdict(tmp_path, result, length, c1, c2, no_candidate)
