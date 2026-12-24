"""Prepare the native library before using either managed binding."""

import pytest

from scripts._internal.environment.native import build_resources


@pytest.fixture(scope="session", autouse=True)
def native_library():
    build_resources()
