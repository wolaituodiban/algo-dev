from examples.verifier.shortest_path_verifier_example import EvaluatePathResult


def test_evaluate_path_result_fields():
    result = EvaluatePathResult(length=2, constraint_satisfied=True, no_candidate=False)
    assert (result.length, result.constraint_satisfied, result.no_candidate) == (2, True, False)
