from pathlib import Path
import subprocess
import sys

import pytest

from scripts._internal.implementation.check import check_map, read_map


ROOT = Path(__file__).resolve().parents[3]
DOCS = ROOT / "examples/docs"


@pytest.mark.parametrize("name", ["verifier-interface.md", "solver-interface.md"])
def test_bundled_examples_pass(name):
    example = DOCS / name
    result = subprocess.run(
        [sys.executable, ROOT / "scripts/check_interface.py", example], cwd=ROOT, capture_output=True, encoding="utf-8",
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == f"OK {example}\n"


def test_solver_example_maps_python_cpp_and_csharp_without_running_them():
    path = DOCS / "solver-implementation-map.md"
    assert check_map(path) == []
    _, bindings, _ = read_map(path)
    assert {b.source.suffix for b in bindings} == {".py", ".cpp", ".cs"}
    assert {test.path.suffix for b in bindings for test in b.tests} == {".py", ".cpp", ".cs"}
