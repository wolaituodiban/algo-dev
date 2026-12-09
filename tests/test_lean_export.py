from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

from scripts import lean_export


ROOT = Path(__file__).resolve().parents[1]
SEMANTIC_FILES = {
    "Given.lean",
    "Decision.lean",
    "Derived.lean",
    "Constraints.lean",
    "Objective.lean",
}


def make_semantic_input(tmp_path):
    source = tmp_path / "formalization"
    source.mkdir()
    for filename in SEMANTIC_FILES:
        (source / filename).write_text("", encoding="utf-8")
    return source


def isolated_support(tmp_path):
    support = tmp_path / "support"
    support.mkdir()
    for filename in ("lean-toolchain", "lakefile.toml", "lake-manifest.json"):
        (support / filename).write_bytes((ROOT / filename).read_bytes())
    return support


def fake_lake_build(command, cwd):
    targets = [
        target
        for module in lean_export.SEMANTIC_FILES
        for target in (module, f"+{module}:olean")
        if target in command
    ]
    if "build" not in command:
        return []
    for target in targets:
        module = target.removeprefix("+").split(":", 1)[0]
        artifact = Path(cwd) / ".lake" / "build" / "lib" / "lean" / f"{module}.olean"
        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.write_bytes(b"olean")
    return targets


def test_export_allows_any_positive_constraint_count(tmp_path):
    source = make_semantic_input(tmp_path)
    output = "\n".join([
        "SYMBOLS\tG\tP\tL\tC1\tC2\tC3\tP^*",
        "FORMULA\tGiven\tG\tG",
        "FORMULA\tDecision\tP\tP",
        "FORMULA\tDerived\tL\tL",
        "FORMULA\tConstraints\tC1\tC1",
        "FORMULA\tConstraints\tC2\tC2",
        "FORMULA\tConstraints\tC3\tC3",
        "FORMULA\tObjective\tP^*\tP^*",
    ])

    def fake_run(command, cwd, timeout=180, input_text=None, env=None):
        fake_lake_build(command, cwd)
        if "-o" in command:
            Path(command[-1]).write_bytes(b"olean")
        if "--stdin" in command:
            return SimpleNamespace(stdout=output)
        return SimpleNamespace(stdout="")

    with mock.patch.object(lean_export, "SUPPORT_DIR", isolated_support(tmp_path)), \
        mock.patch.object(lean_export, "lake_executable", return_value=Path("lake")), \
        mock.patch.object(lean_export, "lean_tex_config", return_value={}), \
        mock.patch.object(lean_export, "lake_requirement", return_value={}), \
        mock.patch.object(lean_export, "validate_lean_tex"), \
        mock.patch.object(lean_export, "validate_mathlib"), \
        mock.patch.object(lean_export, "run", side_effect=fake_run):
        _, formulas, _ = lean_export.export_formalization(source)
    assert [formula for category, _, formula in formulas if category == "Constraints"] == [
        "C1",
        "C2",
        "C3",
    ]


def test_existing_lean_tex_cache_must_match_the_pin(tmp_path):
    package = tmp_path / ".lake" / "packages" / "LeanTeX"
    (package / "LeanTeX").mkdir(parents=True)
    (package / "lakefile.lean").write_text(
        "-- Modified locally: omit ProofWidgets, which Basic and Builtins do not use.\n",
        encoding="utf-8",
    )
    (package / "LeanTeX.lean").write_text(
        "-- Modified locally: omit the unused ProofWidgets-backed widget.\nimport LeanTeX.Basic\n",
        encoding="utf-8",
    )
    (package / "LeanTeX" / "RuleSyntax.lean").write_text(
        "import LeanTeX.Basic\n\n-- Modified locally: use def for Lean 4.24 compatibility.\n",
        encoding="utf-8",
    )
    (tmp_path / "lake-manifest.json").write_text(
        '{"packages": [{"name": "LeanTeX", "rev": "expected"}]}',
        encoding="utf-8",
    )

    def fake_run(command, cwd, timeout=180, input_text=None, env=None):
        assert "rev-parse" in command
        return SimpleNamespace(stdout="wrong\n")

    with mock.patch.object(lean_export, "run", side_effect=fake_run):
        with pytest.raises(lean_export.ExportError, match="revision"):
            lean_export.validate_lean_tex(tmp_path, Path("lake"), {"name": "LeanTeX", "rev": "expected"})


def test_semantic_directory_rejects_an_additional_file(tmp_path):
    source = make_semantic_input(tmp_path)
    (source / "Export.lean").write_text("", encoding="utf-8")
    with pytest.raises(lean_export.ExportError, match="whitelist"):
        lean_export.export_formalization(source)


def test_export_does_not_install_or_update_dependencies(tmp_path):
    source = make_semantic_input(tmp_path)
    output = "\n".join([
        "SYMBOLS\tG\tP\tL\tC1\tP^*",
        "FORMULA\tGiven\tG\tG",
        "FORMULA\tDecision\tP\tP",
        "FORMULA\tDerived\tL\tL",
        "FORMULA\tConstraints\tC1\tC1",
        "FORMULA\tObjective\tP^*\tP^*",
    ])
    commands = []

    def fake_run(command, cwd, timeout=180, input_text=None, env=None):
        commands.append([str(part) for part in command])
        fake_lake_build(command, cwd)
        if "-o" in command:
            Path(command[-1]).write_bytes(b"olean")
        if "--stdin" in command:
            return SimpleNamespace(stdout=output)
        return SimpleNamespace(stdout="")

    with mock.patch.object(lean_export, "SUPPORT_DIR", isolated_support(tmp_path)), \
        mock.patch.object(lean_export, "lake_executable", return_value=Path("lake")), \
        mock.patch.object(lean_export, "lean_tex_config", return_value={}), \
        mock.patch.object(lean_export, "lake_requirement", return_value={}), \
        mock.patch.object(lean_export, "validate_lean_tex"), \
        mock.patch.object(lean_export, "validate_mathlib"), \
        mock.patch.object(lean_export, "run", side_effect=fake_run):
        lean_export.export_formalization(source)
    for command in commands:
        assert "clone" not in command
        assert "checkout" not in command
        assert "update" not in command
        assert "cache" not in command


def test_identical_successful_export_is_reused(tmp_path):
    source = make_semantic_input(tmp_path)
    output = "\n".join([
        "SYMBOLS\tG\tP\tL\tC1\tP^*",
        "FORMULA\tGiven\tG\tG",
        "FORMULA\tDecision\tP\tP",
        "FORMULA\tDerived\tL\tL",
        "FORMULA\tConstraints\tC1\tC1",
        "FORMULA\tObjective\tP^*\tP^*",
    ])
    commands = []

    def fake_run(command, cwd, timeout=180, input_text=None, env=None):
        commands.append(command)
        fake_lake_build(command, cwd)
        if "-o" in command:
            Path(command[-1]).write_bytes(b"olean")
        return SimpleNamespace(stdout=output if "--stdin" in command else "")

    with mock.patch.object(lean_export, "SUPPORT_DIR", isolated_support(tmp_path)), \
        mock.patch.object(lean_export, "lake_executable", return_value=Path("lake")), \
        mock.patch.object(lean_export, "lean_tex_config", return_value={}), \
        mock.patch.object(lean_export, "lake_requirement", return_value={}), \
        mock.patch.object(lean_export, "validate_lean_tex"), \
        mock.patch.object(lean_export, "validate_mathlib"), \
        mock.patch.object(lean_export, "run", side_effect=fake_run):
        expected = lean_export.export_formalization(source)
        command_count = len(commands)
        actual = lean_export.export_formalization(source)
    assert actual == expected
    assert len(commands) == command_count


def test_lake_builds_only_missing_modules_in_one_command(tmp_path):
    source = make_semantic_input(tmp_path)
    output = "\n".join([
        "SYMBOLS\tG\tP\tL\tC1\tP^*",
        "FORMULA\tGiven\tG\tG",
        "FORMULA\tDecision\tP\tP",
        "FORMULA\tDerived\tL\tL",
        "FORMULA\tConstraints\tC1\tC1",
        "FORMULA\tObjective\tP^*\tP^*",
    ])
    builds = []
    direct_compiles = []

    def fake_run(command, cwd, timeout=180, input_text=None, env=None):
        command = [str(part) for part in command]
        targets = fake_lake_build(command, cwd)
        if targets:
            builds.append(targets)
        if "-o" in command:
            direct_compiles.append(command)
            Path(command[-1]).write_bytes(b"olean")
        return SimpleNamespace(stdout=output if "--stdin" in command else "")

    with mock.patch.object(lean_export, "SUPPORT_DIR", isolated_support(tmp_path)), \
        mock.patch.object(lean_export, "lake_executable", return_value=Path("lake")), \
        mock.patch.object(lean_export, "lean_tex_config", return_value={}), \
        mock.patch.object(lean_export, "lake_requirement", return_value={}), \
        mock.patch.object(lean_export, "validate_lean_tex"), \
        mock.patch.object(lean_export, "validate_mathlib"), \
        mock.patch.object(lean_export, "run", side_effect=fake_run):
        lean_export.export_formalization(source)
        expected = [f"+{module}:olean" for module in lean_export.SEMANTIC_FILES]
        assert builds == [expected]
        builds.clear()
        (source / "Objective.lean").write_text("changed", encoding="utf-8")
        lean_export.export_formalization(source)
        assert builds == [["+Objective:olean"]]
        builds.clear()
        (source / "Derived.lean").write_text("changed", encoding="utf-8")
        lean_export.export_formalization(source)
    assert builds == [["+Derived:olean", "+Constraints:olean", "+Objective:olean"]]
    assert not direct_compiles
