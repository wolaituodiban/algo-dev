from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_formalization.py"
EXAMPLE = ROOT / "examples" / "docs" / "shortest-path-formalization.md"


def test_shortest_path_formalization_builds():
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(EXAMPLE)],
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.startswith("OK ")
