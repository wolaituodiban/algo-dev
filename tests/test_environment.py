from pathlib import Path
import re
import subprocess
import tomllib

import pytest

from scripts import lean_export


ROOT = Path(__file__).resolve().parents[1]


def test_environment_configuration_is_centralized():
    assert (ROOT / "lakefile.toml").is_file()
    assert (ROOT / "lean-toolchain").is_file()
    assert (ROOT / "lake-manifest.json").is_file()
    assert (ROOT / "scripts" / "setup_environment.sh").is_file()
    assert (ROOT / "elan-release.env").is_file()
    assert not (ROOT / "scripts" / "setup_environment.py").exists()
    assert not (ROOT / "scripts" / "lean_formalization").exists()


def test_lake_must_come_from_the_skill_local_elan_home(tmp_path):
    (tmp_path / "lean-toolchain").write_bytes((ROOT / "lean-toolchain").read_bytes())
    with pytest.raises(lean_export.ExportError, match="setup_environment"):
        lean_export.lake_executable(tmp_path)


def test_semantic_modules_compile_in_document_order():
    assert lean_export.SEMANTIC_FILES == (
        "Given",
        "Decision",
        "Derived",
        "Constraints",
        "Objective",
    )


def test_mathlib_is_a_pinned_internal_dependency():
    config = tomllib.loads((ROOT / "lakefile.toml").read_text(encoding="utf-8"))
    requirements = [item for item in config["require"] if item["name"] == "mathlib"]
    assert len(requirements) == 1
    assert re.fullmatch(r"[0-9a-f]{40}", requirements[0]["rev"])
    assert (ROOT / "lean-toolchain").read_text().strip() == (
        ROOT / ".lake/packages/mathlib/lean-toolchain"
    ).read_text().strip()


def test_real_and_extended_real_are_available():
    lake = lean_export.lake_executable(ROOT)
    lean = lake.with_name("lean" + lake.suffix)
    result = subprocess.run(
        [str(lake), "env", str(lean), "--stdin"],
        cwd=ROOT,
        input="import Mathlib.Data.Real.Basic\nimport Mathlib.Data.ENNReal.Basic\n#check Real\n#check ENNReal\n",
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Real : Type" in result.stdout
    assert "ENNReal : Type" in result.stdout
