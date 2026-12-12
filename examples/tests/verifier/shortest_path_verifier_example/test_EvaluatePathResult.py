from examples.verifier.shortest_path_verifier_example import EvaluatePathResult


def test_evaluate_path_result_fields():
    result = EvaluatePathResult(length=2, c1_satisfied=True, c2_satisfied=False, no_candidate=False)
    assert result.length == 2
    assert result.c1_satisfied is True
    assert result.c2_satisfied is False
    assert result.no_candidate is False
