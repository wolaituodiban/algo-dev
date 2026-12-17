"""Compile S1 and render the elaborated declarations in an isolated Lean environment."""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import tomllib

LEAN_EXPORT_SOURCE = Path(__file__).with_name("ExportFormalization.lean").read_text(encoding="utf-8")
RENDERER = Path(__file__).with_name("FormulaRenderer.lean")
CATEGORIES = ("Given", "Decision", "Derived", "Constraints", "Objective")
SEMANTIC_FILES = ("Given", "Decision", "Derived", "Constraints", "Objective")
SUPPORT_DIR = Path(__file__).resolve().parent.parent
LEAN_SOURCE_LINE = re.compile(r"^\*\*Lean 语义源\*\*：`([^`]+)`", re.MULTILINE)
LEAN_SOURCE = re.compile(
    r"\A# [^\r\n]+\r?\n\r?\n\*\*Lean 语义源\*\*：`([^`]+)`[^\r\n]*(?:\r?\n|$)"
)


class ExportError(RuntimeError):
    pass


def lean_source(path, text):
    match = LEAN_SOURCE.search(text)
    if match is None or len(LEAN_SOURCE_LINE.findall(text)) != 1:
        return None
    return path.parent / match.group(1)


def run(command, cwd, timeout=180, input_text=None, env=None):
    try:
        result = subprocess.run(
            [str(part) for part in command],
            cwd=cwd,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            input=input_text,
            env=env,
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


def validate_mathlib(source, config):
    package = validate_dependency(source, config)
    toolchain = (source / "lean-toolchain").read_text(encoding="utf-8").strip()
    if (package / "lean-toolchain").read_text(encoding="utf-8").strip() != toolchain:
        raise ExportError("Project and mathlib must use the same Lean toolchain")
    basic = package / ".lake" / "build" / "lib" / "lean" / "Mathlib" / "Data" / "Real" / "Basic.olean"
    if not basic.exists():
        raise ExportError("mathlib precompiled cache is missing Real.Basic; run scripts/setup_environment.sh")


def semantic_sources(source):
    return tuple((source / f"{module}.lean").read_bytes() for module in SEMANTIC_FILES)


def cache_key(support, sources, kind):
    digest = hashlib.sha256()
    values = [(support / filename).read_bytes() for filename in (
        "lean-toolchain",
        "lakefile.toml",
        "lake-manifest.json",
    )]
    values.extend(sources)
    values.append(kind.encode("utf-8"))
    for value in values:
        digest.update(len(value).to_bytes(8, "big"))
        digest.update(value)
    return digest.hexdigest()


def write_cache(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f"{path.name}.", delete=False) as file:
            temporary = Path(file.name)
            file.write(content)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def parse_export(output):
    symbols = []
    formulas = []
    consumed = []
    for line in output.splitlines():
        if line.startswith("SYMBOLS\t"):
            symbols = line.rstrip("\n").split("\t")[1:]
        elif line.startswith("FORMULA\t"):
            _, category, symbol, formula = line.split("\t", 3)
            formulas.append((category, symbol, formula.replace("⏎", "\n")))
        elif line.startswith("CONSUMED\t"):
            _, category, symbol = line.split("\t", 2)
            consumed.append((category, symbol))
    present = {category for category, _, _ in formulas}
    formula_symbols = {symbol for _, symbol, _ in formulas}
    if not symbols or present != set(CATEGORIES) or formula_symbols != set(symbols):
        raise ExportError(f"Unexpected exporter output: symbols={symbols}, formulas={formulas}")
    if not {symbol for _, symbol in consumed}.issubset(formula_symbols):
        raise ExportError("Consumed symbols are not a subset of exported symbols")
    return symbols, formulas, consumed


def checked_lake(support):
    lake = lake_executable(support)
    validate_mathlib(support, lake_requirement(support, "mathlib"))
    return lake


def build_modules(support, lake, root, build, library, roots, targets, *, env=None, timeout=180):
    """Resolve pinned dependencies from the skill while isolating sources and build products."""
    config = (support / "lakefile.toml").read_text(encoding="utf-8").replace(
        "defaultTargets = []", f'defaultTargets = []\nbuildDir = "{build.as_posix()}"', 1,
    )
    config += f'\n[[lean_lib]]\nname = "{library}"\nsrcDir = "{root.as_posix()}"\nroots = {json.dumps(roots)}\n'
    lakefile = root / "lakefile.toml"
    lakefile.write_text(config, encoding="utf-8")
    run(
        [lake, "--keep-toolchain", "--dir", support, "--file", lakefile, "build", *targets],
        root, env=env, timeout=timeout,
    )


def export_formalization(source):
    source = source.resolve()
    validate_semantic_directory(source)
    sources = semantic_sources(source)
    support = SUPPORT_DIR
    lake = checked_lake(support)
    cache = support / ".lake" / "formalization-cache" / "v2"
    exported = export_snapshot(sources, support, lake, cache)
    if semantic_sources(source) != sources:
        raise ExportError("Semantic sources changed during export")
    return exported


def export_snapshot(sources, support, lake, cache):
    renderer = RENDERER.read_bytes()
    export_key = cache_key(support, (*sources, renderer), LEAN_EXPORT_SOURCE)
    export_cache = cache / "exports" / f"{export_key}.txt"
    try:
        return parse_export(export_cache.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ExportError):
        pass
    lean = lake.with_name("lean.exe" if os.name == "nt" else "lean")
    env = os.environ.copy()
    env.update(line.split("=", 1) for line in run([lake, "env"], support).stdout.splitlines() if "=" in line)
    shared_lib = (support / ".lake/build/lib/lean").resolve()
    dependency_paths = [p for p in env.get("LEAN_PATH", "").split(os.pathsep)
                        if p and (support / p).resolve() != shared_lib]
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=cache) as workspace:
        build = Path(workspace)
        build_lib = build / ".lake" / "build" / "lib" / "lean"
        build_lib.mkdir(parents=True)
        missing = []
        module_caches = {}
        inputs = {name: sources[:index + 1] for index, name in enumerate(SEMANTIC_FILES)}
        inputs[RENDERER.stem] = (renderer,)
        for module, dependencies in inputs.items():
            module_cache = cache / "modules" / f"{cache_key(support, dependencies, module)}.olean"
            module_caches[module] = module_cache
            try:
                (build_lib / f"{module}.olean").write_bytes(module_cache.read_bytes())
            except FileNotFoundError:
                (build / f"{module}.lean").write_bytes(dependencies[-1])
                missing.append(module)
        if missing:
            targets = [f"+{module}:olean" for module in missing]
            build_modules(
                support, lake, build, build_lib.parent.parent, "Formalization", missing, targets, env=env,
            )
            for module in missing:
                write_cache(module_caches[module], (build_lib / f"{module}.olean").read_bytes())
        env["LEAN_PATH"] = os.pathsep.join([str(build_lib), *dependency_paths])
        result = run([lean, f"--root={build}", "--stdin"], support, input_text=LEAN_EXPORT_SOURCE, env=env)
    exported = parse_export(result.stdout)
    write_cache(export_cache, result.stdout.encode("utf-8"))
    return exported
