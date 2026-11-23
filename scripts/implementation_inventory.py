"""Enumerate a Python function's static interface without importing its source."""

from __future__ import annotations

import ast
from collections.abc import Collection, Iterator
from dataclasses import dataclass, field
from pathlib import Path
import tokenize


Position = tuple[str | int, ...]
Function = ast.FunctionDef | ast.AsyncFunctionDef
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
SCOPES = (*FUNCTIONS, ast.ClassDef, ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
RETURN = ("return",)


def _local_nodes(node: ast.AST) -> Iterator[ast.AST]:
    for child in ast.iter_child_nodes(node):
        yield child
        if not isinstance(child, SCOPES):
            yield from _local_nodes(child)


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
    "tuple-data": {"count", "index"},
    "set-data": {"copy", "issubset", "issuperset", "isdisjoint"},
    "tensor-data": {"clone", "detach", "to", "tolist", "cpu", "numpy", "contiguous", "reshape", "flatten"},
    "ndarray-data": {"copy", "tolist", "reshape", "flatten"},
}
MUTABLE = {
    "unknown", "opaque", "dynamic", "list-data", "dict-data", "set-data",
    "tensor-data", "ndarray-data", "bytearray-data", "protocol-data", "record",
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
        if (source.path, name) in seen or not name or (found := self.symbol(source, name)) is None:
            return UNKNOWN
        owner, definition = found
        seen = seen | {(source.path, name)}
        if isinstance(definition, ast.ClassDef):
            return self._record(owner, definition, seen)
        if isinstance(definition, ast.AnnAssign):
            return self.annotation(owner, definition.value, seen)
        if isinstance(definition, ast.expr):
            return self.annotation(owner, definition, seen)
        return UNKNOWN

    def _record(self, source: Source, node: ast.ClassDef, seen: frozenset) -> Shape:
        is_dataclass = any(
            source.qualify(_name(item.func if isinstance(item, ast.Call) else item)) == ("dataclasses", "dataclass")
            for item in node.decorator_list
        )
        named_tuple = {("typing", "NamedTuple"), ("typing_extensions", "NamedTuple")}
        if not is_dataclass and not any(source.qualify(_name(base)) in named_tuple for base in node.bases):
            return UNKNOWN
        fields = {}
        for base in reversed(node.bases):
            if source.qualify(_name(base)) in named_tuple | {("object",), ("builtins", "object")}:
                continue
            shape = self.annotation(source, base, seen)
            if shape.kind != "record":
                return UNKNOWN
            fields.update(shape.children)
        exclusions = {"ClassVar", "InitVar", "KW_ONLY"}
        for item in node.body:
            if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                annotation = item.annotation
                marker = annotation.value if isinstance(annotation, ast.Subscript) else annotation
                if isinstance(marker, ast.Constant) and isinstance(marker.value, str):
                    marker_name = marker.value.partition("[")[0]
                else:
                    marker_name = _name(marker)
                if source.qualify(marker_name)[-1] in exclusions:
                    fields.pop(item.target.id, None)
                else:
                    fields[item.target.id] = self.annotation(source, annotation, seen)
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
        self.returns: list[tuple[int, Shape]] = []
        self.writes: set[Position] = set()
        self.reads: dict[Position, set[str]] = {}
        self.input_unknown: set[Position] = set()
        self.output_unknown: set[int] = set()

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

    def observe_escape(self, node: ast.Call, env: dict[str, Value]) -> None:
        name = _name(node.func)
        if _builtin(self.source, name, env) in READ_ONLY_BUILTINS | {"setattr", "delattr", "vars"}:
            return
        arguments = [*node.args, *(item.value for item in node.keywords)]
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
            arguments.append(node.func.value)
        for argument in arguments:
            subject = argument.value if isinstance(argument, ast.Starred) else argument
            value = self.value(subject, env)
            if len(value.origin) == 1 and value.shape.kind.removeprefix("optional-") in MUTABLE:
                self.output_unknown.add(node.lineno)
            if not value.origin and value.shape.kind in {"list", "dict", "record"}:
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
            self.observe_escape(node, env)
            if isinstance(node.func, ast.Attribute):
                target = self.value(node.func.value, env)
                kind = target.shape.kind.removeprefix("optional-")
                if target.origin and node.func.attr in MUTATORS.get(kind, ()):
                    self.writes.add(target.origin)
                if kind in {"list", "dict"} and node.func.attr in MUTATORS[f"{kind}-data"]:
                    self.replace_shape(node.func.value, self.mutate_literal(node, target.shape, env), env)
            builtin = _builtin(self.source, _name(node.func), env)
            if builtin in {"getattr", "setattr", "delattr", "vars"} and node.args:
                parent = self.value(node.args[0], env).origin
                if not parent:
                    continue
                attr = node.args[1] if len(node.args) > 1 else None
                if isinstance(attr, ast.Constant) and isinstance(attr.value, str):
                    if builtin == "getattr":
                        self.reads.setdefault(parent, set()).add(attr.value)
                    else:
                        self.writes.add((*parent, attr.value))
                elif builtin in {"setattr", "delattr"}:
                    self.output_unknown.add(node.lineno)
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
            if origin := self.value(target, env).origin:
                self.writes.add(origin)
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
                value = self.value(statement.value, env) if statement.value is not None else Value(NONE)
                shape = DATA if value.shape == UNKNOWN and len(value.origin) == 1 and isinstance(
                    statement.value, ast.Name,
                ) else value.shape
                self.returns.append((statement.lineno, shape))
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
                # General exception and pattern control flow can change reaching definitions.
                # Retain visible returns/writes but fail closed on this unsupported flow.
                self.output_unknown.add(statement.lineno)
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
                    if prior.origin and prior.shape.kind in MUTATORS:
                        self.writes.add(prior.origin)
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


def _ports(
    shape: Shape, position: Position, selectors: set[Position], errors: list[str],
    *, known_value: bool = False, expand: bool = False, inputs: Interface | None = None,
) -> set[Position]:
    requested = any(len(path) > len(position) and path[:len(position)] == position for path in selectors)
    if not requested and not expand:
        if not known_value and shape.kind in {"unknown", "conflict"}:
            errors.append(f"{_location(position)} 的实际结构无法静态确定")
        return {position}
    children = shape.children
    if not children and requested and inputs is not None and shape == UNKNOWN:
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
            ports.update(_ports(child, (*position, key), selectors, errors, known_value=True, inputs=inputs))
        return ports
    if requested and shape.kind not in {"tuple", "list", "dict", "record"}:
        errors.append(f"{_location(position)} 未知或没有可枚举的子端口")
    if position == RETURN and shape.kind in {"none", "unknown", "opaque", "dynamic", "conflict", "maybe-none"}:
        return set()
    return {position}


def python_inventory(
    source_path: Path, tree: ast.Module, definition: Function, function: str,
    selectors: dict[str, set[Position]],
) -> tuple[dict[str, set[Position]], dict[str, list[str]]]:
    """Return source-derived input/output positions and reasons completeness is unknown.

    A selector can open a record at a different depth. Its field names never
    contribute to the inventory. Only the checked source and local declarations do.
    """
    sources = Sources(source_path, tree)
    args = definition.args
    receiver = _receiver(tree, definition, sources.source)
    annotations = {arg.arg: sources.annotation(sources.source, arg.annotation)
                   for arg in (*args.posonlyargs, *args.args, *args.kwonlyargs)}
    interface = Interface(sources)
    env = {name: Value(shape, (name,)) for name, shape in annotations.items()}
    errors: dict[str, list[str]] = {"输入": [], "输出": []}
    ports: dict[str, set[Position]] = {"输入": set(), "输出": set()}
    for argument, prefix in ((args.vararg, "*"), (args.kwarg, "**")):
        if argument is not None:
            errors["输入"].append(f"{function} 的 {prefix}{argument.arg} 没有固定调用接口")
    if any(isinstance(node, (ast.Yield, ast.YieldFrom)) for node in _local_nodes(ast.Module(body=definition.body))):
        errors["输出"].append(f"{function} 的生成器输出无法静态枚举")
    if interface.suite(definition.body, env) is not None:
        interface.returns.append((definition.end_lineno or definition.lineno, NONE))
    for name, shape in annotations.items():
        if name != receiver:
            ports["输入"].update(_ports(shape, (name,), selectors.get("输入", set()), errors["输入"],
                                      known_value=True, inputs=interface))
    declared = sources.annotation(sources.source, definition.returns)
    layouts = []
    for line, actual in interface.returns:
        shape = _constrain(actual, declared)
        details: list[str] = []
        layout = _ports(shape, RETURN, selectors.get("输出", set()), details, expand=True)
        errors["输出"].extend(f"第 {line} 行：{detail}" for detail in details)
        layouts.append(layout)
        ports["输出"].update(layout)
    if layouts and any(layout != layouts[0] for layout in layouts[1:]):
        errors["输出"].append(f"{function} 的正常返回分支端口结构不一致")
    for line in sorted(interface.output_unknown):
        errors["输出"].append(f"第 {line} 行存在无法静态枚举的输出或写回")
    ports["输出"].update(interface.writes)
    return ports, {direction: list(dict.fromkeys(details)) for direction, details in errors.items()}
