from examples.verifier.shortest_path_verifier_example import HasDuplicatePrefixResult, has_duplicate_prefix


def test_t8_repeated_prefix():
    result = has_duplicate_prefix((0, 1, 0), 2)
    assert type(result) is HasDuplicatePrefixResult
    assert result == HasDuplicatePrefixResult(duplicate=True)


def test_t9_empty_prefix():
    assert has_duplicate_prefix((0,), 0) == HasDuplicatePrefixResult(duplicate=False)
