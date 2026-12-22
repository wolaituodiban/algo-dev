"""Build the proposal's numbered proofs and audit the elaborated declarations."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import re
import shutil
import tempfile

if __package__:
    from . import lean_export as lean
else:
    import lean_export as lean


OBLIGATIONS = ("健全性", "完备性", "终止性", "最优性", "资源峰值")
MAIN = re.compile(r"(6\.([0-9]+)([1-5]))\s+(" + "|".join(OBLIGATIONS) + r")。\s*")


@dataclass(frozen=True)
class Proposition:
    algorithm: str
    number: str
    obligation: str
    refuted: bool

    def entry(self, role):
        scope = f"{role}.{self.algorithm}"
        suffix = self.number.replace(".", "_")
        module = f"{scope}.{proof_stem(self.algorithm, self.obligation)}"
        return module, f"{scope}.claim{suffix}", f"{scope}.p{suffix}", str(self.refuted).lower()


def proof_stem(algorithm, obligation):
    return f"P6_{algorithm[1:]}{obligation}"


def propositions(chapter):
    """Resolve decimal numbers inside the enclosing A section, including resource lemmas."""
    items = []
    issues = []
    seen = set()
    algorithm = obligation = None
    for line in chapter.splitlines():
        line = line.strip()
        if heading := re.match(r"### 6\.([0-9]+)\s", line):
            algorithm = "A" + heading[1]
            obligation = None
            continue
        if not algorithm or not line.startswith("6."):
            continue
        match = re.fullmatch(r"(6\.[0-9]+)\s+(.+)", line)
        if not match:
            issues.append(f"{algorithm}: invalid proposition: {line}")
            continue
        number, body = match.groups()
        key = (algorithm, number)
        if key in seen:
            issues.append(f"{algorithm}: duplicate proposition {number}")
        seen.add(key)
        main = MAIN.match(line)
        if main:
            if main[2] != algorithm[1:] or main[4] != OBLIGATIONS[int(main[3]) - 1]:
                issues.append(f"{algorithm} {number}: wrong obligation")
                obligation = None
                continue
            obligation = main[3]
            body = line[main.end():]
            if exempt := re.match(r"(N/A|不承诺)(?:。|——)", body):
                allowed = ("最优性",) if exempt[1] == "不承诺" else ("完备性", "最优性", "资源峰值")
                if main[4] not in allowed or not body[exempt.end():].strip():
                    issues.append(f"{algorithm} {number}: invalid exemption or missing reason")
                obligation = None
                continue
        elif not obligation or not number.startswith(f"6.{algorithm[1:]}{obligation}"):
            issues.append(f"{algorithm} {number}: outside its obligation")
            continue
        if body.startswith("待证"):
            issues.append(f"{algorithm} {number}: unresolved proposition")
            continue
        refuted = body.startswith("不成立。")
        if not body.removeprefix("不成立。").strip() or (
            not refuted and body.startswith(("不成立", "N/A", "不承诺"))
        ):
            issues.append(f"{algorithm} {number}: missing assertion or invalid status")
        if refuted and main and main[4] != "最优性":
            issues.append(f"{algorithm} {number}: required obligation refuted")
        items.append(Proposition(algorithm, number, obligation, refuted))
    return items, issues


def proof_sources(directory, role, items):
    algorithms = {item.algorithm for item in items}
    expected = {
        f"{algorithm}/{proof_stem(algorithm, index)}.lean"
        for algorithm in algorithms for index in range(1, len(OBLIGATIONS) + 1)
    }
    sources = {}
    issues = []
    if not directory.is_dir():
        return {}, [f"missing proof directory {directory}"]
    for path in sorted(directory.rglob("*")):
        relative = path.relative_to(directory).as_posix()
        if relative in algorithms and path.is_dir():
            continue
        if not path.is_file():
            issues.append(f"unexpected proof directory {path}")
            continue
        if relative in expected:
            expected.remove(relative)
        elif not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*\.lean", relative):
            issues.append(f"unexpected proof file or directory {path}")
            continue
        module = role + "." + relative[:-5].replace("/", ".")
        sources[module] = path.read_bytes()
    issues.extend(f"missing proof {directory / name}" for name in sorted(expected))
    return sources, issues


def audit_inputs(modules, entries):
    inventory = "".join(f"M\t{name}\n" for name in modules)
    inventory += "".join("T\t" + "\t".join(row) + "\n" for row in entries)
    data = inventory.encode()
    # The input filename makes a manifest-only change invalidate Lake's audit trace.
    filename = f"audit-{sha256(data).hexdigest()}.tsv"
    imports = "".join(f"import {name}\n" for name in modules)
    audit = Path(__file__).with_name("ProofAudit.lean").read_text(encoding="utf-8")
    command = f'\nrun_cmd ProofAudit.check (include_str "{filename}")\n'
    return (imports + audit + command).encode(), filename, data


def build_proofs(sources, entries):
    support = lean.SUPPORT_DIR
    lake = lean.checked_lake(support)
    cache = support / ".lake" / "proof-cache"
    cache.mkdir(parents=True, exist_ok=True)
    audit, filename, data = audit_inputs(sources, entries)
    modules = {**sources, "ProofAudit": audit}

    # Reuse Lake traces only for identical module inventories. Deleted imports must never survive.
    def artifacts(names):
        return cache / lean.cache_key(support, [name.encode() for name in names], "proofs")

    previous = artifacts(modules)
    with tempfile.TemporaryDirectory(dir=cache) as workspace:
        root = Path(workspace)
        build = root / "build"
        try:
            previous.rename(build)
        except FileNotFoundError:
            upstream = artifacts(name for name in modules if not name.startswith("Solver."))
            if upstream != previous and upstream.is_dir():
                # Lake still checks every input hash. Another check may borrow the cache concurrently.
                seed = root / "seed"
                try:
                    shutil.copytree(upstream, seed)
                except (FileNotFoundError, shutil.Error):
                    pass
                else:
                    seed.rename(build)
        inventory = root / filename
        inventory.write_bytes(data)
        for name, content in modules.items():
            target = root.joinpath(*name.split(".")).with_suffix(".lean")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        roots = list(dict.fromkeys(name.split(".")[0] for name in modules))
        try:
            lean.build_modules(
                support, lake, root, build, "Proofs", roots, ["+ProofAudit:olean"], timeout=max(180, 60 * len(modules)),
            )
        finally:
            if inventory.read_bytes() != data:
                raise lean.ExportError("Inventory changed during proof checking")
            # A failed theorem need not invalidate its successfully built prerequisites.
            if build.is_dir():
                try:
                    build.rename(previous)
                except OSError:
                    if not previous.is_dir():
                        raise


def check_proofs(contract, proposals, check_contract):
    """Use one immutable set of S1 files and the referenced proposal trees, without rewriting Markdown."""
    def snapshot():
        source = lean.lean_source(contract, contract.read_text(encoding="utf-8"))
        if source is None:
            raise lean.ExportError(f"{contract}: missing or ambiguous S1 Lean source")
        lean.validate_semantic_directory(source)
        sources = dict(zip(lean.SEMANTIC_FILES, lean.semantic_sources(source), strict=True))
        entries = []
        issues = []
        for path, role, chapter in proposals:
            items, errors = propositions(chapter)
            files, missing = proof_sources(path.with_suffix(""), role, items)
            issues.extend(f"{path}: {error}" for error in errors + missing)
            sources.update(files)
            entries.extend(item.entry(role) for item in items)
        return sources, entries, issues

    try:
        sources, entries, issues = snapshot()
        # Include formula validation in the interval covered by the two source snapshots.
        if check_contract(contract, read_only=True):
            issues.append(f"invalid or stale contract {contract}")
        if issues:
            return issues
        build_proofs(sources, entries)
        if snapshot() != (sources, entries, []):
            return ["Lean sources changed during proof checking"]
    except (OSError, UnicodeError, ValueError, lean.ExportError) as error:
        return [str(error)]
    return []
