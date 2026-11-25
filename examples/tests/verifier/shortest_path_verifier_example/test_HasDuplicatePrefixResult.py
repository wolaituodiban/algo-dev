from examples.verifier.shortest_path_verifier_example import HasDuplicatePrefixResult


def test_has_duplicate_prefix_result_field():
    result = HasDuplicatePrefixResult(duplicate=True)
    assert result.duplicate is True
