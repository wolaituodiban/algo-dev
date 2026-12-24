"""Enumerate a Python function's static interface without importing its source."""

from __future__ import annotations

import ast
from collections.abc import Collection, Iterator
from dataclasses import dataclass, field
from pathlib import Path
import tokenize

from ..model import Position, SourceInterface


EXTENSIONS = {".py", ".pyw"}
Function = ast.FunctionDef | ast.AsyncFunctionDef
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
FUNCTION_SCOPES = (*FUNCTIONS, ast.ClassDef, ast.Lambda)
SCOPES = (*FUNCTION_SCOPES, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)


def _local_nodes(node: ast.AST, scopes: tuple[type, ...] = SCOPES) -> Iterator[ast.AST]:
    for child in ast.iter_child_nodes(node):
        yield child
        if not isinstance(child, scopes):
            yield from _local_nodes(child, scopes)


def _name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute) and (parent := _name(node.value)):
        return f"{parent}.{node.attr}"
    return ""


@dataclass(frozen=True)
class Shape:
    kind: str
    children: tuple[tuple[str | int, Shape], ...] = ()

    def child(self, key: str | int) -> Shape:
        return dict(self.children).get(key, UNKNOWN)


UNKNOWN = Shape("unknown")
DYNAMIC = Shape("dynamic")
OPAQUE = Shape("opaque")
DATA = Shape("data")
NONE = Shape("none")
SCALARS = {"bool", "int", "float", "complex", "str", "bytes", "range"}
READ_ONLY_BUILTINS = SCALARS | {
    "abs", "all", "any", "dict", "frozenset", "getattr", "hasattr", "hash", "id",
    "isinstance", "issubclass", "len", "list", "max", "min", "ord", "chr", "repr", "set", "sum", "tuple",
}
READ_ONLY_METHODS = {
    "dict-data": {"get", "keys", "values", "items", "copy"},
    "list-data": {"count", "index", "copy"},
}
COLLECTIONS = {
    "list": "list-data", "List": "list-data",
    "dict": "dict-data", "Dict": "dict-data",
    "set": "set-data", "Set": "set-data",
    "frozenset": "data", "FrozenSet": "data", "Sequence": "protocol-data",
    "Mapping": "protocol-data", "MutableMapping": "protocol-data",
    "MutableSequence": "protocol-data", "MutableSet": "protocol-data",
    "Iterable": "protocol-data", "Collection": "protocol-data", "Iterator": "protocol-data",
}
MUTATORS = {
    "list-data": {"append", "extend", "insert", "remove", "pop", "clear", "sort", "reverse"},
    "dict-data": {"clear", "pop", "popitem", "setdefault", "update"},
    "set-data": {"add", "clear", "discard", "pop", "remove", "update", "intersection_update",
                 "difference_update", "symmetric_difference_update"},
}


def _structured(kind: str, children: Iterator[tuple[str | int, Shape]]) -> Shape:
    return Shape(kind, tuple(children))


@dataclass
class Source:
    path: Path
    tree: ast.Module
    symbols: dict[str, ast.AST] = field(init=False)
    imports: dict[str, tuple[str, ...]] = field(init=False)

    def __post_init__(self) -> None:
        self.symbols = {}
        self.imports = {}
        for node in self.tree.body:
            if isinstance(node, ast.Import):
                for item in node.names:
                    parts = tuple(item.name.split("."))
                    self.imports[item.asname or parts[0]] = parts if item.asname else parts[:1]
            elif isinstance(node, ast.ImportFrom):
                prefix = (node.module or "").split(".") if node.module else []
                if node.level:
                    prefix = ["." * node.level, *prefix]
                for item in node.names:
                    self.imports[item.asname or item.name] = (*prefix, item.name)
            elif isinstance(node, (*FUNCTIONS, ast.ClassDef)):
                self.symbols[node.name] = node
                self.imports.pop(node.name, None)
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        self.symbols[target.id] = node.value
                        self.imports.pop(target.id, None)
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                self.symbols[node.target.id] = node
                self.imports.pop(node.target.id, None)

    def qualify(self, name: str) -> tuple[str, ...]:
        base, *tail = name.split(".")
        return (*self.imports.get(base, (base,)), *tail)


ClassRef = tuple[Source, str, ast.ClassDef]
FieldSpec = tuple[Source, ast.AST, str]


def _builtin(source: Source, name: str, local_names: Collection[str]) -> str:
    root = name.split(".", 1)[0]
    if root in local_names or root in source.symbols:
        return ""
    qualified = source.qualify(name)
    return qualified[-1] if qualified[:-1] in {(), ("builtins",)} else ""


def _read_only_function(source: Source, function: Function) -> bool:
    """Prove only simple bodies that cannot pass control to a user function."""
    if isinstance(function, ast.AsyncFunctionDef) or function.decorator_list:
        return False
    body = list(_local_nodes(ast.Module(body=function.body)))
    unsafe = (*SCOPES, ast.AugAssign, ast.Await, ast.Delete, ast.Global, ast.Nonlocal,
              ast.Yield, ast.YieldFrom, ast.With, ast.AsyncWith, ast.Import, ast.ImportFrom)
    if any(isinstance(node, unsafe) for node in body):
        return False
    if any(isinstance(node, (ast.Attribute, ast.Subscript)) and not isinstance(node.ctx, ast.Load)
           for node in body):
        return False
    args = function.args
    local_names = {node.arg for node in (*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg)
                   if node is not None}
    local_names.update(node.id for node in body if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store))
    # Permit only a small group of direct built-ins needed by simple scans and reductions.
    builtins = SCALARS | {"abs", "all", "any", "enumerate", "len", "max", "min", "sum"}
    return all(_builtin(source, _name(node.func), local_names) in builtins
               for node in body if isinstance(node, ast.Call))


class Sources:
    def __init__(self, path: Path, tree: ast.Module) -> None:
        self.source = Source(path.resolve(), tree)
        self.cache: dict[Path, Source | None] = {self.source.path: self.source}
        self.mro_cache: dict[tuple[Path, str], list[ClassRef] | None] = {}
        self.field_cache: dict[
            tuple[Path, str], tuple[dict[str, FieldSpec], bool] | None,
        ] = {}

    def _load(self, path: Path) -> Source | None:
        path = path.resolve()
        if path not in self.cache:
            try:
                with tokenize.open(str(path)) as stream:
                    self.cache[path] = Source(path, ast.parse(stream.read(), filename=str(path)))
            except (OSError, SyntaxError, UnicodeError, ValueError):
                self.cache[path] = None
        return self.cache[path]

    def symbol(self, source: Source, name: str) -> tuple[Source, ast.AST] | None:
        if name in source.symbols:
            return source, source.symbols[name]
        parts = source.qualify(name)
        if len(parts) < 2:
            return None
        if parts[0].startswith("."):
            level = len(parts[0])
            if level > len(source.path.parents):
                return None
            roots = (source.path.parents[level - 1],)
            parts = parts[1:]
        else:
            roots = source.path.parents
        if not parts[:-1]:
            return None
        for root in roots:
            module = root.joinpath(*parts[:-1])
            for candidate in (module.with_suffix(".py"), module / "__init__.py"):
                if candidate.is_file() and (loaded := self._load(candidate)):
                    if parts[-1] in loaded.symbols:
                        return loaded, loaded.symbols[parts[-1]]
            if any((root / marker).exists() for marker in (".git", "pyproject.toml")):
                break
        return None

    def _class_member(
        self, source: Source, node: ast.ClassDef, name: str, tail: list[str],
    ) -> tuple[Source, str, ast.ClassDef] | None:
        for part in tail:
            matches = [item for item in node.body
                       if isinstance(item, ast.ClassDef) and item.name == part]
            if len(matches) != 1:
                return None
            node = matches[0]
            name = f"{name}.{part}"
        return source, name, node

    def _definition_class(
        self, source: Source, name: str, definition: ast.AST, tail: list[str], seen: frozenset,
    ) -> tuple[Source, str, ast.ClassDef] | None:
        if isinstance(definition, ast.ClassDef):
            return self._class_member(source, definition, name, tail)
        if isinstance(definition, ast.AnnAssign):
            definition = definition.value
        if isinstance(definition, ast.expr):
            found = self.resolve_class(source, definition, seen)
            if found and tail:
                return self._class_member(found[0], found[2], found[1], tail)
            return found
        return None

    def _lookup_class(
        self, source: Source, name: str, seen: frozenset = frozenset(),
    ) -> tuple[Source, str, ast.ClassDef] | None:
        base, *tail = name.split(".")
        key = (source.path, name)
        if key in seen:
            return None
        seen = seen | {key}
        if base in source.symbols:
            return self._definition_class(source, base, source.symbols[base], tail, seen)
        if base not in source.imports:
            return None
        parts = source.qualify(name)
        if parts and parts[0].startswith("."):
            level = len(parts[0])
            if level > len(source.path.parents):
                return None
            roots = (source.path.parents[level - 1],)
            parts = parts[1:]
        else:
            roots = source.path.parents
        for root in roots:
            for boundary in range(len(parts) - 1, -1, -1):
                module_parts, member_parts = parts[:boundary], parts[boundary:]
                module = root.joinpath(*module_parts) if module_parts else root
                candidates = ((module.with_suffix(".py"), module / "__init__.py")
                              if module_parts else (root / "__init__.py",))
                for candidate in candidates:
                    if not candidate.is_file() or not (loaded := self._load(candidate)):
                        continue
                    found = self._lookup_class(loaded, ".".join(member_parts), seen)
                    if found:
                        return found
            if any((root / marker).exists() for marker in (".git", "pyproject.toml")):
                break
        return None

    def resolve_class(
        self, source: Source, annotation: ast.AST | None, seen: frozenset = frozenset(),
    ) -> tuple[Source, str, ast.ClassDef] | None:
        if isinstance(annotation, ast.Constant) and isinstance(annotation.value, str):
            try:
                annotation = ast.parse(annotation.value, mode="eval").body
            except SyntaxError:
                return None
        if isinstance(annotation, ast.Subscript):
            annotation = annotation.value
        if not isinstance(annotation, (ast.Name, ast.Attribute)):
            return None
        return self._lookup_class(source, _name(annotation), seen)

    def class_at(
        self, path: Path, name: str,
    ) -> tuple[Source, str, ast.ClassDef] | None:
        source = self._load(path)
        return self._lookup_class(source, name) if source else None

    @staticmethod
    def _decorated_dataclass(source: Source, node: ast.ClassDef) -> bool:
        return any(Sources._imported_as(
            source, _name(item.func if isinstance(item, ast.Call) else item),
            ("dataclasses", "dataclass"),
        ) for item in node.decorator_list)

    @staticmethod
    def _imported_as(source: Source, name: str, qualified: tuple[str, ...]) -> bool:
        root = name.split(".", 1)[0]
        if root not in source.imports or root in source.symbols:
            return False
        if source.qualify(name) != qualified:
            return False
        module = qualified[0]
        for directory in source.path.parents:
            if (directory / f"{module}.py").is_file() or (directory / module).is_dir():
                return False
            if any((directory / marker).exists() for marker in (".git", "pyproject.toml")):
                break
        return True

    @staticmethod
    def _field_marker(source: Source, annotation: ast.AST) -> str:
        if isinstance(annotation, ast.Constant) and isinstance(annotation.value, str):
            try:
                annotation = ast.parse(annotation.value, mode="eval").body
            except SyntaxError:
                return ""
        marker = annotation.value if isinstance(annotation, ast.Subscript) else annotation
        name = _name(marker)
        if any(Sources._imported_as(source, name, item)
               for item in (("typing", "ClassVar"), ("typing_extensions", "ClassVar"))):
            return "classvar"
        if Sources._imported_as(source, name, ("dataclasses", "InitVar")):
            return "initvar"
        if Sources._imported_as(source, name, ("dataclasses", "KW_ONLY")):
            return "kw_only"
        return ""

    @staticmethod
    def _known_empty_base(source: Source, expression: ast.AST) -> bool:
        base = expression.value if isinstance(expression, ast.Subscript) else expression
        name = _name(base)
        if name == "object" and name not in source.symbols and name not in source.imports:
            return True
        builtins = {"BaseException", "Exception", "RuntimeError", "ValueError", "TypeError",
                    "list", "dict", "tuple", "set", "frozenset", "int", "str", "float"}
        if name in builtins and name not in source.symbols and name not in source.imports:
            return True
        return any(Sources._imported_as(source, name, item) for item in (
            ("builtins", "object"), ("typing", "Generic"),
            ("typing_extensions", "Generic"), ("typing", "Protocol"),
            ("typing_extensions", "Protocol"), ("abc", "ABC"),
        ))

    @staticmethod
    def _class_key(info: ClassRef) -> tuple[Path, str]:
        return info[0].path, info[1]

    def _class_mro(self, info: ClassRef, active: frozenset = frozenset()) -> list[ClassRef] | None:
        key = self._class_key(info)
        if key in active:
            return None
        if key in self.mro_cache:
            cached = self.mro_cache[key]
            return None if cached is None else list(cached)
        active = active | {key}
        source, _, node = info
        bases = []
        for expression in node.bases:
            if self._known_empty_base(source, expression):
                continue
            base = self.resolve_class(source, expression)
            if base is None:
                self.mro_cache[key] = None
                return None
            bases.append(base)
        sequences = []
        for base in bases:
            mro = self._class_mro(base, active)
            if mro is None:
                self.mro_cache[key] = None
                return None
            sequences.append(mro)
        sequences.append(list(bases))
        result = [info]
        while any(sequences):
            tail_keys = {self._class_key(item) for other in sequences for item in other[1:]}
            candidate = next((sequence[0] for sequence in sequences
                              if sequence and self._class_key(sequence[0]) not in tail_keys), None)
            if candidate is None:
                self.mro_cache[key] = None
                return None
            result.append(candidate)
            candidate_key = self._class_key(candidate)
            sequences = [sequence[1:] if sequence and self._class_key(sequence[0]) == candidate_key
                         else sequence for sequence in sequences]
        self.mro_cache[key] = list(result)
        return result

    @staticmethod
    def _has_nested_annotation(node: ast.AST) -> bool:
        stack = list(ast.iter_child_nodes(node))
        while stack:
            child = stack.pop()
            if isinstance(child, SCOPES):
                continue
            if isinstance(child, ast.AnnAssign) and isinstance(child.target, ast.Name):
                return True
            stack.extend(ast.iter_child_nodes(child))
        return False

    @staticmethod
    def _uses_annotations_name(node: ast.AST) -> bool:
        stack = list(ast.iter_child_nodes(node))
        while stack:
            child = stack.pop()
            if isinstance(child, SCOPES):
                continue
            if isinstance(child, ast.Name) and child.id == "__annotations__":
                return True
            stack.extend(ast.iter_child_nodes(child))
        return False

    def _declared_fields(self, source: Source, node: ast.ClassDef) -> dict[str, FieldSpec] | None:
        if any(not isinstance(statement, SCOPES) and self._uses_annotations_name(statement)
               for statement in node.body):
            return None
        fields: dict[str, FieldSpec] = {}
        kw_only_count = 0
        controls = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith,
                    ast.Try, ast.TryStar, ast.Match)
        for statement in node.body:
            if isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name):
                marker = self._field_marker(source, statement.annotation)
                if marker == "kw_only":
                    kw_only_count += 1
                    continue
                fields[statement.target.id] = (source, statement.annotation, marker or "field")
            elif isinstance(statement, controls) and self._has_nested_annotation(statement):
                return None
        if kw_only_count > 1:
            return None
        return fields

    def _field_map(self, info: ClassRef, active: frozenset = frozenset()) -> tuple[dict[str, FieldSpec], bool] | None:
        key = self._class_key(info)
        if key in active:
            return None
        if key in self.field_cache:
            cached = self.field_cache[key]
            return None if cached is None else (dict(cached[0]), cached[1])
        active = active | {key}
        mro = self._class_mro(info)
        if mro is None:
            self.field_cache[key] = None
            return None
        source, _, node = info
        if not self._decorated_dataclass(source, node):
            for base in mro[1:]:
                inherited = self._field_map(base, active)
                if inherited is None:
                    self.field_cache[key] = None
                    return None
                if inherited[1]:
                    self.field_cache[key] = (dict(inherited[0]), True)
                    return inherited
            self.field_cache[key] = ({}, False)
            return {}, False

        fields: dict[str, FieldSpec] = {}
        for base in reversed(mro[1:]):
            inherited = self._field_map(base, active)
            if inherited is None:
                self.field_cache[key] = None
                return None
            if inherited[1]:
                fields.update(inherited[0])
        own = self._declared_fields(source, node)
        if own is None:
            self.field_cache[key] = None
            return None
        fields.update(own)
        self.field_cache[key] = (dict(fields), True)
        return fields, True

    def dataclass_fields(
        self, source: Source, node: ast.ClassDef, name: str | None = None,
    ) -> dict[str, tuple[Source, ast.AST]] | None:
        field_map = self._field_map((source, name or node.name, node))
        if field_map is None or not field_map[1]:
            return None
        return {field_name: (field_source, annotation)
                for field_name, (field_source, annotation, kind) in field_map[0].items()
                if kind == "field"}

    def annotation(self, source: Source, node: ast.AST | None, seen: frozenset = frozenset()) -> Shape:
        if node is None:
            return UNKNOWN
        if isinstance(node, ast.Constant):
            if node.value is None:
                return NONE
            if isinstance(node.value, str):
                try:
                    return self.annotation(source, ast.parse(node.value, mode="eval").body, seen)
                except SyntaxError:
                    return UNKNOWN
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
            return _union(self.annotation(source, item, seen) for item in (node.left, node.right))
        base = node.value if isinstance(node, ast.Subscript) else node
        name = _name(base)
        qualified = source.qualify(name)
        canonical = qualified[-1] if qualified[:-1] in {
            (), ("builtins",), ("typing",), ("typing_extensions",), ("collections", "abc"),
        } and name.split(".", 1)[0] not in source.symbols else ""
        if isinstance(node, ast.Subscript):
            args = node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
            if canonical == "Annotated" and args:
                return self.annotation(source, args[0], seen)
            if canonical == "Optional" and len(args) == 1:
                return _union(iter((self.annotation(source, args[0], seen), NONE)))
            if canonical == "Union":
                return _union(self.annotation(source, item, seen) for item in args)
            if canonical in {"tuple", "Tuple"}:
                if len(args) == 2 and isinstance(args[1], ast.Constant) and args[1].value is Ellipsis:
                    return Shape("tuple-data")
                return _structured("tuple", ((i, self.annotation(source, item, seen)) for i, item in enumerate(args)))
        if canonical in SCALARS:
            return DATA
        if canonical == "bytearray":
            return Shape("bytearray-data")
        if qualified == ("torch", "Tensor"):
            return Shape("tensor-data")
        if qualified == ("numpy", "ndarray"):
            return Shape("ndarray-data")
        if canonical in COLLECTIONS:
            return Shape(COLLECTIONS[canonical])
        if canonical in {"None", "NoneType"}:
            return NONE
        if (source.path, name) in seen or not name:
            return UNKNOWN
        if class_ref := self._lookup_class(source, name):
            if (class_ref[0].path, class_ref[1]) in seen:
                return UNKNOWN
            seen = seen | {(class_ref[0].path, class_ref[1])}
            return self._record(class_ref[0], class_ref[2], seen, class_ref[1])
        if (found := self.symbol(source, name)) is None:
            return UNKNOWN
        owner, definition = found
        seen = seen | {(source.path, name)}
        if isinstance(definition, ast.AnnAssign):
            return self.annotation(owner, definition.value, seen)
        if isinstance(definition, ast.expr):
            return self.annotation(owner, definition, seen)
        return UNKNOWN

    def _record(
        self, source: Source, node: ast.ClassDef, seen: frozenset, name: str,
    ) -> Shape:
        fields = self.dataclass_fields(source, node, name)
        if fields is not None:
            return _structured(
                "record",
                ((name, self.annotation(owner, annotation, seen))
                 for name, (owner, annotation) in fields.items()),
            )
        named_tuple = {("typing", "NamedTuple"), ("typing_extensions", "NamedTuple")}
        if not any(source.qualify(_name(base)) in named_tuple for base in node.bases):
            return UNKNOWN
        fields = {}
        for base in reversed(node.bases):
            if source.qualify(_name(base)) in named_tuple | {("object",), ("builtins", "object")}:
                continue
            shape = self.annotation(source, base, seen)
            if shape.kind != "record":
                return UNKNOWN
            fields.update(shape.children)
        for item in node.body:
            if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                fields[item.target.id] = self.annotation(source, item.annotation, seen)
        return _structured("record", iter(fields.items()))


def _union(shapes: Iterator[Shape]) -> Shape:
    all_shapes = set(shapes)
    if len(all_shapes) == 1:
        return next(iter(all_shapes))
    if NONE in all_shapes and len(all_shapes) == 2:
        (shape,) = all_shapes - {NONE}
        if shape.kind.endswith("-data") or shape == DATA:
            return Shape(f"optional-{shape.kind}")
    return UNKNOWN


def _constrain(actual: Shape, declared: Shape) -> Shape:
    if actual == OPAQUE:
        kind = declared.kind.removeprefix("optional-")
        return declared if kind == "data" or kind.endswith("-data") else actual
    if actual == DYNAMIC:
        kind = declared.kind.removeprefix("optional-")
        return declared if kind in {"list-data", "dict-data", "tuple-data"} else actual
    if actual.kind == "conflict":
        return actual
    if actual == UNKNOWN or actual == declared:
        return declared
    if declared == UNKNOWN:
        return actual
    if declared.kind.startswith("optional-"):
        return declared if actual.kind in {"none", "maybe-none"} else _constrain(
            actual, Shape(declared.kind.removeprefix("optional-")),
        )
    if actual.kind == "maybe-none":
        return actual if declared == UNKNOWN else Shape("conflict")
    if declared.kind == f"{actual.kind}-data":
        return declared
    if declared.kind == actual.kind and dict(declared.children).keys() == dict(actual.children).keys():
        return _structured(declared.kind, ((key, _constrain(shape, declared.child(key)))
                                           for key, shape in actual.children))
    if declared == DATA and not actual.children and actual != NONE:
        return DATA
    return Shape("conflict", actual.children)


@dataclass(frozen=True)
class Value:
    shape: Shape = UNKNOWN
    origin: Position = ()
    literal: int | None = None


def _merge(a: Shape, b: Shape) -> Shape:
    if a == b:
        return a
    if OPAQUE in (a, b):
        return OPAQUE
    if UNKNOWN in (a, b):
        return UNKNOWN
    if DYNAMIC in (a, b):
        return DYNAMIC
    if NONE in (a, b) and not (a.children or b.children):
        return Shape("maybe-none")
    if a.kind == b.kind:
        left, right = dict(a.children), dict(b.children)
        if left.keys() == right.keys():
            return _structured(a.kind, ((key, _merge(child, right[key])) for key, child in left.items()))
        return _structured("conflict", iter((left | right).items()))
    return Shape("conflict")


def _join(left: dict[str, Value], right: dict[str, Value]) -> dict[str, Value]:
    result = {}
    for name in left.keys() | right.keys():
        a, b = left.get(name, Value()), right.get(name, Value())
        result[name] = Value(
            _merge(a.shape, b.shape), a.origin if a.origin == b.origin else (),
            a.literal if a.literal == b.literal else None,
        )
    return result


class Interface:
    def __init__(self, sources: Sources) -> None:
        self.sources = sources
        self.source = sources.source
        self.reads: dict[Position, set[str]] = {}
        self.input_unknown: set[Position] = set()

    def _call(self, node: ast.Call, env: dict[str, Value]) -> Shape:
        name = _name(node.func)
        builtin = _builtin(self.source, name, env)
        if name.split(".", 1)[0] in env:
            return OPAQUE
        if builtin == "dict" and not node.args:
            if any(item.arg is None for item in node.keywords):
                return DYNAMIC
            return _structured("dict", ((item.arg, self.value(item.value, env).shape) for item in node.keywords))
        if builtin in {"tuple", "list"} and len(node.args) <= 1 and not node.keywords:
            if not node.args:
                return Shape(builtin)
            original = self.value(node.args[0], env).shape
            if original.kind in {"tuple", "list"}:
                return Shape(builtin, original.children)
            return DYNAMIC
        if builtin == "dict":
            return DYNAMIC
        if (record := self.sources.annotation(self.source, node.func)).kind == "record":
            return record
        if found := self.sources.symbol(self.source, name):
            owner, definition = found
            if isinstance(definition, FUNCTIONS):
                shape = self.sources.annotation(owner, definition.returns)
                return OPAQUE if shape == UNKNOWN else shape
        if builtin in SCALARS | {"len", "hash", "ord", "chr", "isinstance", "issubclass"}:
            return DATA
        return OPAQUE

    def value(self, node: ast.AST, env: dict[str, Value]) -> Value:
        if isinstance(node, ast.Name):
            return env.get(node.id, Value())
        if isinstance(node, ast.Attribute):
            base = self.value(node.value, env)
            shape = OPAQUE if base.shape in {OPAQUE, DYNAMIC} else base.shape.child(node.attr)
            return Value(shape, (*base.origin, node.attr) if base.origin else ())
        if isinstance(node, ast.Subscript):
            base = self.value(node.value, env)
            if base.shape in {OPAQUE, DYNAMIC}:
                return Value(OPAQUE, base.origin)
            if isinstance(node.slice, ast.Constant) and type(node.slice.value) in {str, int}:
                return Value(base.shape.child(node.slice.value), base.origin)
            return Value(origin=base.origin)
        if isinstance(node, ast.Constant):
            return Value(NONE if node.value is None else DATA)
        if isinstance(node, (ast.Tuple, ast.List)):
            if any(isinstance(item, ast.Starred) for item in node.elts):
                return Value(DYNAMIC)
            kind = "tuple" if isinstance(node, ast.Tuple) else "list"
            shape = _structured(kind, ((i, self.value(item, env).shape) for i, item in enumerate(node.elts)))
            return Value(shape, literal=id(node) if kind == "list" else None)
        if isinstance(node, ast.Dict):
            if not all(isinstance(key, ast.Constant) and type(key.value) in {str, int} for key in node.keys):
                return Value(DYNAMIC)
            # A later occurrence of the same literal key overwrites the earlier value.
            fields = {key.value: self.value(item, env).shape for key, item in zip(node.keys, node.values)}
            return Value(_structured("dict", iter(fields.items())), literal=id(node))
        if isinstance(node, ast.IfExp):
            a, b = self.value(node.body, env), self.value(node.orelse, env)
            return _join({"value": a}, {"value": b})["value"]
        if isinstance(node, ast.Call):
            shape = self._call(node, env)
            return Value(shape, literal=id(node) if shape.kind in {"list", "dict", "record"} else None)
        if isinstance(node, ast.ListComp):
            return Value(Shape("list-data"))
        if isinstance(node, ast.DictComp):
            return Value(Shape("dict-data"))
        if isinstance(node, (ast.Set, ast.SetComp)):
            return Value(Shape("set-data"))
        if isinstance(node, (ast.Compare, ast.JoinedStr)) or isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return Value(DATA)
        if isinstance(node, ast.BinOp):
            a, b = self.value(node.left, env).shape, self.value(node.right, env).shape
            if isinstance(node.op, ast.Add) and a.kind == b.kind and a.kind in {"tuple", "list"}:
                return Value(_structured(a.kind, enumerate(shape for _, shape in (*a.children, *b.children))))
            if DATA in (a, b) and all(not item.children for item in (a, b)):
                return Value(DATA)
        if isinstance(node, ast.UnaryOp) and self.value(node.operand, env).shape == DATA:
            return Value(DATA)
        return Value()

    def replace_shape(self, target: ast.expr, shape: Shape, env: dict[str, Value]) -> None:
        current = self.value(target, env)
        for name, value in env.items():
            if (isinstance(target, ast.Name) and name == target.id
                    or current.literal is not None and current.literal == value.literal):
                env[name] = Value(shape, value.origin, value.literal)

    def mutate_literal(self, node: ast.Call, shape: Shape, env: dict[str, Value]) -> Shape:
        method = node.func.attr
        args = node.args
        if method == "clear" and not (args or node.keywords):
            return Shape(shape.kind)
        if shape.kind == "dict" and method == "update" and len(args) <= 1:
            other = self.value(args[0], env).shape if args else Shape("dict")
            if other.kind == "dict" and all(item.arg is not None for item in node.keywords):
                fields = dict(shape.children) | dict(other.children)
                fields.update((item.arg, self.value(item.value, env).shape) for item in node.keywords)
                return _structured("dict", iter(fields.items()))
        if shape.kind == "dict" and method == "pop" and args and isinstance(args[0], ast.Constant):
            fields = dict(shape.children)
            key = args[0].value
            if type(key) in {int, str}:
                fields.pop(key, None)
                return _structured("dict", iter(fields.items()))
        if shape.kind != "list" or node.keywords:
            return DYNAMIC
        elements = [item for _, item in shape.children]
        if method == "append" and len(args) == 1 and not isinstance(args[0], ast.Starred):
            elements.append(self.value(args[0], env).shape)
        elif method == "extend" and len(args) == 1:
            sequence = self.value(args[0], env).shape
            if sequence.kind not in {"list", "tuple"}:
                return DYNAMIC
            elements.extend(item for _, item in sequence.children)
        elif method == "pop" and not args and elements:
            elements.pop()
        elif method == "pop" and len(args) == 1 and isinstance(args[0], ast.Constant):
            index = args[0].value
            if type(index) is not int or not -len(elements) <= index < len(elements):
                return DYNAMIC
            elements.pop(index)
        else:
            return DYNAMIC
        return _structured("list", enumerate(elements))

    def observe_local_layouts(self, node: ast.Call, env: dict[str, Value]) -> None:
        """Track whether a call can change the field layout of a locally built result."""
        arguments = [*node.args, *(item.value for item in node.keywords)]
        if isinstance(node.func, ast.Attribute):
            arguments.append(node.func.value)
        local_results = []
        for argument in arguments:
            subject = argument.value if isinstance(argument, ast.Starred) else argument
            value = self.value(subject, env)
            if not value.origin and value.shape.kind in {"list", "dict", "record"}:
                local_results.append(subject)
        if not local_results:
            return
        name = _name(node.func)
        if _builtin(self.source, name, env) in READ_ONLY_BUILTINS | {"setattr", "delattr", "vars"}:
            return
        if name.split(".", 1)[0] not in env and (known := self.sources.symbol(self.source, name)):
            owner, definition = known
            if isinstance(definition, FUNCTIONS) and _read_only_function(owner, definition):
                return
        if isinstance(node.func, ast.Attribute):
            receiver = self.value(node.func.value, env)
            kind = receiver.shape.kind.removeprefix("optional-")
            container_kind = f"{kind}-data" if kind in {"list", "dict", "tuple"} else kind
            if node.func.attr in READ_ONLY_METHODS.get(container_kind, ()):
                return
            if node.func.attr in MUTATORS.get(container_kind, ()):
                return
        for subject in local_results:
            self.replace_shape(subject, DYNAMIC, env)

    def observe(self, expression: ast.AST, env: dict[str, Value]) -> None:
        nodes = [expression, *_local_nodes(expression)]
        callees = {id(item.func) for item in nodes if isinstance(item, ast.Call)}
        for node in nodes:
            if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load) and id(node) not in callees:
                parent = self.value(node.value, env).origin
                if parent:
                    self.reads.setdefault(parent, set()).add(node.attr)
            if not isinstance(node, ast.Call):
                continue
            self.observe_local_layouts(node, env)
            if isinstance(node.func, ast.Attribute):
                target = self.value(node.func.value, env)
                kind = target.shape.kind.removeprefix("optional-")
                if kind in {"list", "dict"} and node.func.attr in MUTATORS[f"{kind}-data"]:
                    self.replace_shape(node.func.value, self.mutate_literal(node, target.shape, env), env)
            builtin = _builtin(self.source, _name(node.func), env)
            if builtin in {"getattr", "vars"} and node.args:
                parent = self.value(node.args[0], env).origin
                if not parent:
                    continue
                attr = node.args[1] if len(node.args) > 1 else None
                if isinstance(attr, ast.Constant) and isinstance(attr.value, str):
                    self.reads.setdefault(parent, set()).add(attr.value)
                else:
                    self.input_unknown.add(parent)

    def assign(self, target: ast.AST, value: Value, env: dict[str, Value], *, delete: bool = False) -> None:
        if isinstance(target, ast.Name):
            env[target.id] = value
        elif isinstance(target, (ast.Tuple, ast.List)):
            for i, item in enumerate(target.elts):
                self.assign(item, Value(value.shape.child(i)), env)
        elif isinstance(target, (ast.Attribute, ast.Subscript)):
            self.observe(target, env)
            if self.value(target, env).origin:
                return
            shape = self.value(target.value, env).shape
            if shape.kind not in {"dict", "list", "record"}:
                return
            fields = dict(shape.children)
            if isinstance(target, ast.Attribute) and shape.kind == "record":
                key = target.attr
            elif isinstance(target, ast.Subscript) and isinstance(target.slice, ast.Constant):
                key = target.slice.value
            else:
                key = None
            if type(key) not in {str, int} or shape.kind == "list" and (delete or key not in fields):
                self.replace_shape(target.value, DYNAMIC, env)
                return
            if delete:
                fields.pop(key, None)
            else:
                fields[key] = value.shape
            self.replace_shape(target.value, _structured(shape.kind, iter(fields.items())), env)

    def suite(self, statements: list[ast.stmt], env: dict[str, Value]) -> dict[str, Value] | None:
        env = dict(env)
        for statement in statements:
            if isinstance(statement, ast.Return):
                if statement.value is not None:
                    self.observe(statement.value, env)
                return None
            if isinstance(statement, ast.Raise):
                return None
            if isinstance(statement, (ast.If, ast.For, ast.AsyncFor, ast.While)):
                is_if = isinstance(statement, ast.If)
                is_for = isinstance(statement, (ast.For, ast.AsyncFor))
                self.observe(statement.iter if is_for else statement.test, env)
                body_env = dict(env)
                if is_for:
                    self.assign(statement.target, Value(), body_env)
                left = self.suite(statement.body, body_env)
                right = self.suite(statement.orelse, env)
                if left is None and right is None and is_if:
                    return None
                if not is_if:
                    left = _join(env, left) if left is not None else env
                env = _join(left, right) if left is not None and right is not None else (left or right or {})
                continue
            if isinstance(statement, (ast.With, ast.AsyncWith)):
                for item in statement.items:
                    self.observe(item.context_expr, env)
                    if item.optional_vars:
                        self.assign(item.optional_vars, Value(), env)
                if (env := self.suite(statement.body, env)) is None:
                    return None
                continue
            if isinstance(statement, (ast.Try, ast.TryStar, ast.Match)):
                for child in ast.iter_child_nodes(statement):
                    if isinstance(child, ast.stmt):
                        self.suite([child], env)
                    elif isinstance(child, (ast.ExceptHandler, ast.match_case)):
                        self.suite(child.body, env)
                continue
            if isinstance(statement, (*FUNCTIONS, ast.ClassDef)):
                env[statement.name] = Value()
                continue
            self.observe(statement, env)
            if isinstance(statement, ast.Assign):
                value = self.value(statement.value, env)
                for target in statement.targets:
                    self.assign(target, value, env)
            elif isinstance(statement, ast.AnnAssign):
                actual = self.value(statement.value, env) if statement.value else Value()
                shape = _constrain(actual.shape, self.sources.annotation(self.source, statement.annotation))
                self.assign(statement.target, Value(shape, actual.origin, actual.literal), env)
            elif isinstance(statement, ast.AugAssign):
                if isinstance(statement.target, ast.Name):
                    prior = env.get(statement.target.id, Value())
                    if prior.shape.kind not in MUTATORS:
                        env[statement.target.id] = Value(prior.shape)
                else:
                    self.assign(statement.target, Value(), env)
            elif isinstance(statement, ast.Delete):
                for target in statement.targets:
                    self.assign(target, Value(), env, delete=True)
        return env


def _receiver(tree: ast.Module, definition: Function, source: Source) -> str | None:
    first = [*definition.args.posonlyargs, *definition.args.args]
    if not first:
        return None
    decorators = [source.qualify(_name(node)) for node in definition.decorator_list]
    if any(name in {("staticmethod",), ("builtins", "staticmethod")} for name in decorators):
        return None
    for owner in ast.walk(tree):
        if isinstance(owner, ast.ClassDef) and any(node is definition for node in _local_nodes(owner)):
            return first[0].arg
    return None


def _location(position: Position) -> str:
    return "".join(f"[{part}]" if isinstance(part, int) else (f".{part}" if i else part)
                   for i, part in enumerate(position))


def _input_ports(
    shape: Shape, position: Position, selectors: set[Position], errors: list[str], inputs: Interface,
) -> set[Position]:
    if not any(len(path) > len(position) and path[:len(position)] == position for path in selectors):
        return {position}
    children = shape.children
    if not children and shape == UNKNOWN:
        children = tuple((name, UNKNOWN) for name in sorted(inputs.reads.get(position, ())))
        if position in inputs.input_unknown:
            errors.append(f"{_location(position)} 存在动态属性读取，无法证明字段全集")
    if shape.kind in {"unknown", "opaque", "dynamic", "conflict", "maybe-none"} and (
        not children or shape.kind != "unknown"
    ):
        errors.append(f"{_location(position)} 的实际结构无法静态确定")
    if children:
        ports = set()
        for key, child in children:
            ports.update(_input_ports(child, (*position, key), selectors, errors, inputs))
        return ports
    if shape.kind not in {"tuple", "list", "dict", "record"}:
        errors.append(f"{_location(position)} 未知或没有可枚举的子端口")
    return {position}


def _has_typechecked(source: Source, definition: Function) -> bool:
    for decorator in definition.decorator_list:
        target = decorator.func if isinstance(decorator, ast.Call) else decorator
        if Sources._imported_as(source, _name(target), ("typeguard", "typechecked")):
            return True
    return False


def python_inventory(
    source_path: Path, tree: ast.Module, definition: Function, function: str,
    selectors: dict[str, set[Position]], *, result_class: tuple[Path, str] | None = None,
) -> tuple[dict[str, set[Position]], dict[str, list[str]]]:
    """Enumerate input fields and a registered dataclass result without imports."""
    sources = Sources(source_path, tree)
    args = definition.args
    receiver = _receiver(tree, definition, sources.source)
    parameters = [*args.posonlyargs, *args.args, *args.kwonlyargs]
    if args.vararg is not None:
        parameters.append(args.vararg)
    if args.kwarg is not None:
        parameters.append(args.kwarg)
    annotations = {arg.arg: sources.annotation(sources.source, arg.annotation) for arg in parameters}
    errors: dict[str, list[str]] = {"输入": [], "输出": []}
    ports: dict[str, set[Position]] = {"输入": set(), "输出": set()}
    for argument, prefix in ((args.vararg, "*"), (args.kwarg, "**")):
        if argument is not None:
            errors["输入"].append(f"{function} 的 {prefix}{argument.arg} 没有固定调用接口")
    if result_class is not None:
        for argument in parameters:
            if argument.arg != receiver and argument.annotation is None:
                errors["输入"].append(f"{function} 的 {argument.arg} 缺少参数注解")
        if not _has_typechecked(sources.source, definition):
            errors["输出"].append(f"{function} 未使用真实的 typeguard.typechecked")
        declared_result = sources.resolve_class(sources.source, definition.returns)
        registered = sources.class_at(*result_class)
        if registered is None:
            errors["输出"].append(f"登记的 dataclass {result_class[0]}::{result_class[1]} 无法解析")
        elif (result_fields := sources.dataclass_fields(
            registered[0], registered[2], registered[1],
        )) is None:
            errors["输出"].append(
                f"登记的返回类 {result_class[0]}::{result_class[1]} 不是可确认字段的 dataclass",
            )
        else:
            ports["输出"] = {(name,) for name in result_fields}
            if declared_result is None:
                errors["输出"].append(f"{function} 的返回注解未解析到登记的 dataclass")
            elif (declared_result[0].path, declared_result[1]) != (
                registered[0].path, registered[1],
            ):
                errors["输出"].append(f"{function} 的返回注解与登记的 dataclass 身份不一致")
    interface = Interface(sources)
    inputs = selectors.get("输入", set())
    if any(len(path) > 1 for path in inputs):
        env = {name: Value(shape, (name,)) for name, shape in annotations.items()}
        interface.suite(definition.body, env)
    for name, shape in annotations.items():
        if name != receiver:
            ports["输入"].update(_input_ports(shape, (name,), inputs, errors["输入"], interface))
    return ports, {direction: list(dict.fromkeys(details)) for direction, details in errors.items()}


def python_function(
    tree: ast.Module, function: str, *, test: bool = False,
) -> ast.FunctionDef | ast.AsyncFunctionDef:
    nodes = [tree]
    *scopes, name = function.split(".")
    for scope_name in scopes:
        kinds = (ast.ClassDef,) if test else (ast.ClassDef, *FUNCTIONS)
        nodes = [node for scope in nodes for node in _local_nodes(scope, FUNCTION_SCOPES)
                 if isinstance(node, kinds) and node.name == scope_name]
    definitions = [node for scope in nodes for node in _local_nodes(scope, FUNCTION_SCOPES)
                   if isinstance(node, FUNCTIONS) and node.name == name]
    if test and not name.startswith("test"):
        raise ValueError(f"{function} 不是以 test 开头的单元测试函数")
    if len(definitions) != 1:
        raise ValueError(f"函数 {function} 应有一个 Python 定义，找到 {len(definitions)} 个")
    return definitions[0]


def check_entry(path: Path, tree: ast.Module, function: str, role: str) -> None:
    definition = python_function(tree, function, test=(role == "测试入口"))
    if definition.decorator_list:
        symbols = Source(path, tree)
        for decorator in definition.decorator_list:
            name = decorator.func if isinstance(decorator, ast.Call) else decorator
            if symbols.qualify(ast.unparse(name)) == ("pytest", "fixture"):
                raise ValueError(f"{function} 是 pytest fixture，不能登记为{role}")


def interface(
    path: Path, source: ast.Module, function: str, selectors: dict[str, set[Position]],
    *, result_class: tuple[Path, str] | None = None,
) -> SourceInterface:
    definition = python_function(source, function)
    ports, errors = python_inventory(path, source, definition, function, selectors, result_class=result_class)
    return SourceInterface(definition.lineno, ports, errors, {})


def default_key(value: ast.expr | None, sources: Sources) -> str | None:
    if value is None:
        return None
    try:
        return repr(ast.literal_eval(value))
    except (ValueError, TypeError):
        pass
    if isinstance(value, (ast.Name, ast.Attribute)):
        name = ast.unparse(value)
        symbol = sources.symbol(sources.source, name)
        if symbol is not None:
            origin, node = symbol
            if isinstance(node, ast.expr):
                try:
                    return repr(ast.literal_eval(node))
                except (ValueError, TypeError):
                    pass
            return f"{origin.path}::{sources.source.qualify(name)[-1]}"
        qualified = sources.source.qualify(name)
        if name.split(".")[0] in sources.source.imports and not qualified[0].startswith("."):
            return ".".join(qualified)
    raise ValueError(f"无法静态确认默认值 {ast.unparse(value)}")


def signature(
    path: Path, function: str, source: ast.Module, ports: set[Position], *, native_call: bool,
) -> list[tuple[str, str, str | None]]:
    args = python_function(source, function).args
    positional = [*args.posonlyargs, *args.args]
    defaults = [None] * (len(positional) - len(args.defaults)) + args.defaults
    roots = {port[0] for port in ports}
    symbols = Sources(path, source)
    signature = []
    for i, (argument, default) in enumerate(zip(positional, defaults)):
        if argument.arg in roots:
            kind = "仅位置" if native_call or i < len(args.posonlyargs) else "位置或关键字"
            signature.append((kind, argument.arg, default_key(default, symbols)))
    for argument, default in sorted(zip(args.kwonlyargs, args.kw_defaults), key=lambda pair: pair[0].arg):
        signature.append(("仅关键字", argument.arg, default_key(default, symbols)))
    return signature
