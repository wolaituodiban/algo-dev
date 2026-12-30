from pathlib import Path
import subprocess
import sys

import pytest

from scripts._internal.implementation.check import check_map, read_map, read_proposal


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


def test_resource_examples_generate_each_language_and_each_case(tmp_path):
    import shutil

    for name in ("examples", "resource_touchstone"):
        shutil.copytree(ROOT / name, tmp_path / name, ignore=shutil.ignore_patterns("__pycache__"))
    cases = {
        ("solver", "A0"): ("test_workfront_sweep_resources_generated.py", "test_t"),
        ("solver", "A1"): ("relax_frontier_tests.resources.inc", "test_t"),
        ("verifier", "A0"): ("test_evaluate_path_resources_generated.py", "test_t"),
        ("verifier", "A1"): ("test_scan_path_resources_generated.py", "test_t"),
        ("verifier", "A2"): ("DuplicateResources.g.cs", "T"),
    }
    for role in ("solver", "verifier"):
        path = tmp_path / "examples/docs" / f"{role}-implementation-map.md"
        proposal, bindings, problems = read_map(path)
        assert not problems
        specs, problems = read_proposal(proposal)
        assert not problems
        outputs = {}
        for binding in bindings:
            memory = specs[binding.algorithm].memory
            if not memory:
                assert not binding.adapter
                continue
            name, prefix = cases.pop((role, binding.algorithm))
            output = binding.adapter.with_name(name)
            data = output.read_bytes()
            for stone in (memory.minimum, memory.maximum, memory.compute):
                assert (prefix + stone[1:]).encode() in data
                assert all(t.stone != stone for t in binding.tests)
            outputs[output] = data
            output.unlink()
        assert check_map(path) == []
        assert all(p.read_bytes() == data for p, data in outputs.items())
        for output in outputs:
            output.write_bytes(b"stale")
        assert check_map(path) == []
        assert all(p.read_bytes() == data for p, data in outputs.items())
    assert not cases
