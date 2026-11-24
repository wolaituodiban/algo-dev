from examples.verifier.shortest_path_verifier_example import has_duplicate_prefix


def test_t5_repeated_prefix():
    assert has_duplicate_prefix((0, 1, 0), 2) is True


def test_t6_empty_prefix():
    assert has_duplicate_prefix((0,), 0) is False
