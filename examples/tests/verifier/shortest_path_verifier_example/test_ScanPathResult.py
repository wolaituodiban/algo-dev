from dataclasses import FrozenInstanceError

import pytest

from examples.verifier.shortest_path_verifier_example import ScanPathResult


def test_scan_path_result_fields():
    result = ScanPathResult(length=-2, c2_satisfied=False, duplicate=True)
    assert result.length == -2
    assert result.c2_satisfied is False
    assert result.duplicate is True
    with pytest.raises(FrozenInstanceError):
        result.duplicate = False
