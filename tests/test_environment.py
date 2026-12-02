from pathlib import Path

import pytest

from scripts import lean_export


ROOT = Path(__file__).resolve().parents[1]


def test_environment_configuration_is_centralized():
    assert (ROOT / "lakefile.toml").is_file()
    assert (ROOT / "lean-toolchain").is_file()
    assert (ROOT / "lake-manifest.json").is_file()
    assert (ROOT / "scripts" / "setup_environment.py").is_file()
    assert not (ROOT / "scripts" / "lean_formalization").exists()


def test_lake_must_come_from_the_skill_local_elan_home(tmp_path):
    (tmp_path / "lean-toolchain").write_text("leanprover/lean4:v4.24.0\n", encoding="utf-8")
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
