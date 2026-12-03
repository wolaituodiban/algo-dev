"""Run the LeanTeX exporter bundled with a formalization directory."""

import json
import os
from pathlib import Path
import subprocess
import tomllib

if __package__:
    from .lean_export_source import LEAN_EXPORT_SOURCE
else:
    from lean_export_source import LEAN_EXPORT_SOURCE


CATEGORIES = ("Given", "Decision", "Derived", "Constraints", "Objective")
SEMANTIC_FILES = ("Given", "Decision", "Derived", "Constraints", "Objective")
SUPPORT_DIR = Path(__file__).resolve().parent.parent


class ExportError(RuntimeError):
    pass


def run(command, cwd, timeout=180, input_text=None):
    try:
        result = subprocess.run(
            [str(part) for part in command],
            cwd=cwd,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            input=input_text,
            check=False,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ExportError(str(error)) from error
    if result.returncode != 0:
        raise ExportError(result.stdout + result.stderr)
    return result


def validate_semantic_directory(source):
    expected = {f"{module}.lean" for module in SEMANTIC_FILES}
    actual = {path.name for path in source.iterdir()}
    if actual != expected:
        missing = sorted(expected - actual)
        extra = sorted(actual - expected)
        raise ExportError(f"Semantic directory whitelist violation: missing={missing}, extra={extra}")


def lake_executable(source):
    toolchain = (source / "lean-toolchain").read_text(encoding="utf-8").strip()
    version = toolchain.rsplit(":v", 1)[-1]
    toolchains = source / ".elan" / "toolchains"
    executable = "lake.exe" if os.name == "nt" else "lake"
    candidates = sorted(toolchains.glob(f"lean-{version}-*/bin/{executable}"))
    candidates += sorted(toolchains.glob(f"leanprover--lean4---v{version}/bin/{executable}"))
    if not candidates:
        raise ExportError("Skill-local Lean toolchain not found; run scripts/setup_environment.sh")
    return candidates[-1]


def lake_requirement(source, name):
    config = tomllib.loads((source / "lakefile.toml").read_text(encoding="utf-8"))
    requirements = [item for item in config.get("require", []) if item.get("name") == name]
    if len(requirements) != 1:
        raise ExportError(f"Expected exactly one {name} requirement")
    return requirements[0]


def validate_dependency(source, config):
    name = config["name"]
    package = source / ".lake" / "packages" / name
    if not package.is_dir():
        raise ExportError(f"{name} is not installed; run scripts/setup_environment.sh")
    checked_out = run(["git", "-C", package, "rev-parse", "HEAD"], source).stdout.strip()
    if checked_out != config["rev"]:
        raise ExportError(f"{name} revision mismatch: expected {config['rev']}, found {checked_out}")
    manifest_path = source / "lake-manifest.json"
    if not manifest_path.exists():
        raise ExportError(f"lake-manifest.json is missing; run scripts/setup_environment.sh")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = [item for item in manifest.get("packages", []) if item.get("name") == name]
    if not entries:
        raise ExportError(f"{name} is missing from lake-manifest.json; run scripts/setup_environment.sh")
    if any(item.get("rev") != config["rev"] for item in entries):
        raise ExportError(f"{name} manifest revision mismatch: expected {config['rev']}")
    return package


def validate_lean_tex(source, lake, config):
    validate_dependency(source, config)


def lean_tex_config(source):
    return lake_requirement(source, "LeanTeX")


def validate_mathlib(source, lake, config):
    package = validate_dependency(source, config)
    basic = package / ".lake" / "build" / "lib" / "lean" / "Mathlib" / "Data" / "Real" / "Basic.olean"
    if not basic.exists():
        raise ExportError("mathlib precompiled cache is missing Real.Basic; run scripts/setup_environment.sh")


def export_formalization(source):
    source = source.resolve()
    validate_semantic_directory(source)
    support = SUPPORT_DIR
    lake = lake_executable(support)
    validate_lean_tex(support, lake, lean_tex_config(support))
    validate_mathlib(support, lake, lake_requirement(support, "mathlib"))
    run([lake, "build", "LeanTeX.Builtins"], support)
    lean = lake.with_name("lean.exe" if os.name == "nt" else "lean")
    build_lib = support / ".lake" / "build" / "lib" / "lean"
    build_lib.mkdir(parents=True, exist_ok=True)
    for module in SEMANTIC_FILES:
        run(
            [
                lake,
                "env",
                lean,
                f"--root={source}",
                source / f"{module}.lean",
                "-o",
                build_lib / f"{module}.olean",
            ],
            support,
        )
    result = run(
        [lake, "env", lean, f"--root={support}", "--stdin"],
        support,
        input_text=LEAN_EXPORT_SOURCE,
    )
    symbols = []
    formulas = []
    for line in result.stdout.splitlines():
        if line.startswith("SYMBOLS\t"):
            symbols = line.rstrip("\n").split("\t")[1:]
        elif line.startswith("FORMULA\t"):
            _, category, formula = line.split("\t", 2)
            formulas.append((category, formula))
    present = {category for category, _ in formulas}
    if not symbols or present != set(CATEGORIES):
        raise ExportError(f"Unexpected exporter output: symbols={symbols}, formulas={formulas}")
    return symbols, formulas
