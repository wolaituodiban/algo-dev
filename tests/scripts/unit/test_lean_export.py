from contextlib import contextmanager
import json
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

from scripts._internal.lean import export as lean_export


ROOT = Path(__file__).resolve().parents[3]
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
        for module in (*lean_export.SEMANTIC_FILES, lean_export.RENDERER.stem)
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


@contextmanager
def simulated_export(tmp_path, constraints=("C1",)):
    """Capture the exporter's commands while simulating the requested Lean modules."""
    rows = [
        ["Given", "G", "G"],
        ["Decision", "P", "P"],
        ["Derived", "L", "L"],
        *(["Constraints", name, name] for name in constraints),
        ["Objective", "P^*", "P^*"],
    ]
    output = "LEAN_EXPORT\t" + json.dumps([[symbol for _, symbol, _ in rows], rows, []])
    log = SimpleNamespace(commands=[], builds=[], direct_compiles=[])

    def fake_run(command, cwd, timeout=180, input_text=None, env=None):
        command = [str(part) for part in command]
        log.commands.append(command)
        targets = fake_lake_build(command, cwd)
        if targets:
            log.builds.append(targets)
        if "-o" in command:
            log.direct_compiles.append(command)
            Path(command[-1]).write_bytes(b"olean")
        return SimpleNamespace(stdout=output if "--stdin" in command else "")

    with mock.patch.object(lean_export, "SUPPORT_DIR", isolated_support(tmp_path)), \
        mock.patch.object(lean_export, "lake_executable", return_value=Path("lake")), \
        mock.patch.object(lean_export, "lake_requirement", return_value={}), \
        mock.patch.object(lean_export, "validate_mathlib"), \
        mock.patch.object(lean_export, "run", side_effect=fake_run):
        yield log


def test_export_allows_any_positive_constraint_count(tmp_path):
    source = make_semantic_input(tmp_path)
    with simulated_export(tmp_path, constraints=("C1", "C2", "C3")):
        _, formulas, _ = lean_export.export_formalization(source)
    assert [formula for category, _, formula in formulas if category == "Constraints"] == [
        "C1",
        "C2",
        "C3",
    ]


def test_installed_mathlib_must_match_the_pin(tmp_path):
    package = tmp_path / ".lake" / "packages" / "mathlib"
    package.mkdir(parents=True)
    with mock.patch.object(lean_export, "run", return_value=SimpleNamespace(stdout="wrong")):
        with pytest.raises(lean_export.ExportError, match="revision"):
            lean_export.validate_mathlib(tmp_path, {"name": "mathlib", "rev": "expected"})


def test_toolchain_must_match_mathlib(tmp_path):
    package = tmp_path / "mathlib"
    package.mkdir()
    (tmp_path / "lean-toolchain").write_text("current", encoding="utf-8")
    (package / "lean-toolchain").write_text("other", encoding="utf-8")
    with mock.patch.object(lean_export, "validate_dependency", return_value=package):
        with pytest.raises(lean_export.ExportError, match="same Lean toolchain"):
            lean_export.validate_mathlib(tmp_path, {})


def test_renderer_change_invalidates_formulas_and_reuses_semantic_modules(tmp_path, monkeypatch):
    source = make_semantic_input(tmp_path)
    renderer = tmp_path / "FormulaRenderer.lean"
    renderer.write_bytes(lean_export.RENDERER.read_bytes())
    monkeypatch.setattr(lean_export, "RENDERER", renderer)
    with simulated_export(tmp_path) as log:
        lean_export.export_formalization(source)
        log.builds.clear()
        renderer.write_bytes(renderer.read_bytes() + b"\n")
        lean_export.export_formalization(source)
        assert log.builds == [["+FormulaRenderer:olean"]]
        assert sum(command[-1] == "--stdin" for command in log.commands) == 2


def test_semantic_directory_rejects_an_additional_file(tmp_path):
    source = make_semantic_input(tmp_path)
    (source / "Export.lean").write_text("", encoding="utf-8")
    with pytest.raises(lean_export.ExportError, match="whitelist"):
        lean_export.export_formalization(source)


def test_export_does_not_install_or_update_dependencies(tmp_path):
    source = make_semantic_input(tmp_path)
    with simulated_export(tmp_path) as log:
        lean_export.export_formalization(source)
    for command in log.commands:
        assert "clone" not in command
        assert "checkout" not in command
        assert "update" not in command
        assert "cache" not in command


def test_identical_successful_export_is_reused(tmp_path):
    source = make_semantic_input(tmp_path)
    with simulated_export(tmp_path) as log:
        expected = lean_export.export_formalization(source)
        command_count = len(log.commands)
        actual = lean_export.export_formalization(source)
    assert actual == expected
    assert len(log.commands) == command_count


def test_lake_builds_only_missing_modules_in_one_command(tmp_path):
    source = make_semantic_input(tmp_path)
    with simulated_export(tmp_path) as log:
        lean_export.export_formalization(source)
        expected = [f"+{module}:olean" for module in lean_export.SEMANTIC_FILES]
        assert log.builds == [[*expected, "+FormulaRenderer:olean"]]
        log.builds.clear()
        (source / "Objective.lean").write_text("changed", encoding="utf-8")
        lean_export.export_formalization(source)
        assert log.builds == [["+Objective:olean"]]
        log.builds.clear()
        (source / "Derived.lean").write_text("changed", encoding="utf-8")
        lean_export.export_formalization(source)
    assert log.builds == [["+Derived:olean", "+Constraints:olean", "+Objective:olean"]]
    assert not log.direct_compiles
