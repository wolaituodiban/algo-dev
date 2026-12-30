"""Inspect C++ interfaces and direct resource tests without building or running the inspected project."""

import ast
from functools import cache
from pathlib import Path
import re
import sys

from ...common.paths import ROOT

try:
    from clang import cindex
    from clang.cindex import CursorKind as Kind, TypeKind as Type
except ImportError:
    cindex = None  # Non-C++ maps need no native parser.
else:
    SCOPES = {Kind.NAMESPACE, Kind.LINKAGE_SPEC, Kind.STRUCT_DECL, Kind.CLASS_DECL}
    FUNCTIONS = {Kind.FUNCTION_DECL, Kind.CXX_METHOD}
    INTEGERS = {
        Type.SCHAR, Type.SHORT, Type.INT, Type.LONG, Type.LONGLONG,
        Type.UCHAR, Type.USHORT, Type.UINT, Type.ULONG, Type.ULONGLONG,
    }


EXTENSIONS = {".cc", ".cpp", ".cxx", ".hpp", ".hxx"}
RESOURCE_INCLUDE = ROOT / "resource_touchstone/include"


@cache
def _arguments():
    args = ["-x", "c++", "-std=c++17", "-Werror=return-type"]
    if sys.platform == "win32":
        # MSVC 14.44 requires Clang 19 for builds. Only the syntax reader uses the bundled libclang 18.
        return [*args, "-D_ALLOW_COMPILER_AND_STL_VERSION_MISMATCH"]
    toolchain = (ROOT / "lean-toolchain").read_text(encoding="utf-8").strip().replace("/", "--").replace(":", "---")
    builtin = ROOT / ".elan/toolchains" / toolchain / "include/clang"
    candidates = [Path("/usr/lib/clang/18/include"), builtin]
    candidates.extend(sorted(Path("/usr/lib/clang").glob("*/include"), reverse=True))
    candidates.extend(Path("/usr/lib/gcc").glob("*/*/include"))
    for include in candidates:
        if (include / "stddef.h").is_file():
            args.extend(["-isystem", str(include)])
            break
    return args


def _declarations(scope, paths):
    for node in scope.get_children():
        if not node.location.file or Path(node.location.file.name) not in paths:
            continue
        if node.kind in SCOPES:
            yield from _declarations(node, paths)
        elif node.kind in FUNCTIONS | {Kind.VAR_DECL} and node.is_definition():
            yield node


def _name(node):
    parts = []
    while node and node.kind != Kind.TRANSLATION_UNIT:
        if node.spelling and node.kind != Kind.LINKAGE_SPEC:
            parts.append(node.spelling)
        node = node.semantic_parent
    return ".".join(reversed(parts))


def _location(node):
    loc = node.location
    return Path(loc.file.name).resolve(), loc.line, loc.column


def _resource_header(type_):
    definition = type_.get_declaration().get_definition()
    if not definition or not definition.location.file or _name(definition) != "resource.ResourceTouchstone":
        raise ValueError("ResourceTouchstone 须来自公共头文件 resource_touchstone.hpp")
    header = Path(definition.location.file.name)
    # The verified C++ header includes its C API by a quoted, relative name.
    api = header.with_name("resource_touchstone.h")
    for path, name in ((header, "resource_touchstone.hpp"), (api, api.name)):
        if path.read_bytes() != (RESOURCE_INCLUDE / name).read_bytes():
            raise ValueError(f"公共头文件 {name} 与技能原件字节不同：{path}")
    return header.resolve()


def _body(node):
    return next((c for c in node.get_children() if c.kind == Kind.COMPOUND_STMT), None)


def _unwrap(node):
    while node.kind in {Kind.UNEXPOSED_EXPR, Kind.PAREN_EXPR}:
        children = list(node.get_children())
        if len(children) != 1:
            break
        node = children[0]
    return node


def _literal(node):
    node = _unwrap(node)
    if node.kind == Kind.INIT_LIST_EXPR:
        return tuple(_literal(c) for c in node.get_children())
    if node.kind in {Kind.STRING_LITERAL, Kind.INTEGER_LITERAL}:
        tokens = list(node.get_tokens())
        if len(tokens) == 1:
            text = tokens[0].spelling
            if node.kind == Kind.STRING_LITERAL:
                return ast.literal_eval(text)
            if match := re.fullmatch(r"(0|[1-9]\d*)[uUlL]*", text):
                return int(match[1])
    raise ValueError("资源期望须为直接字面量")


class TranslationUnit:
    def __init__(self, path: Path, generated=None):
        if cindex is None:
            raise ValueError("缺少 libclang，请在技能目录用 uv run 执行检查")
        path = path.resolve()
        overlays = [(str(generated[0]), generated[1])] if generated else []
        try:
            unit = cindex.Index.create().parse(str(path), args=_arguments(), unsaved_files=overlays)
        except (cindex.TranslationUnitLoadError, cindex.LibclangError) as error:
            raise ValueError(f"Clang 无法解析 {path}：{error}") from error
        for diagnostic in unit.diagnostics:
            if diagnostic.severity >= cindex.Diagnostic.Error:
                raise ValueError(f"C++ 源码解析失败：{diagnostic}")
        self.nodes = list(_declarations(unit.cursor, {path, generated[0]} if generated else {path}))

    def function(self, function):
        matches = [n for n in self.nodes if n.kind in FUNCTIONS and _name(n) == function and _body(n)]
        if len(matches) != 1:
            raise ValueError(f"函数 {function} 应有一个可定位的源码定义，找到 {len(matches)} 个")
        return matches[0]

    def resource(self, name, targets, memory):
        matches = [n for n in self.nodes if n.kind == Kind.VAR_DECL and _name(n) == name]
        if len(matches) != 1:
            raise ValueError(f"{name} 须在登记位置唯一直接构造")
        node = matches[0]
        type_ = node.type.get_canonical()
        if not type_.is_const_qualified() or type_.get_declaration().spelling != "ResourceTouchstone":
            raise ValueError(f"{name} 须为 const ResourceTouchstone")
        header = _resource_header(type_)
        init = next((c for c in node.get_children() if c.kind == Kind.INIT_LIST_EXPR), None)
        fields = list(init.get_children()) if init else []
        if len(fields) != 6:
            raise ValueError("须依次登记入口、预算函数、最小与最大字节数、允许错误及计算量")
        for label, value, target in zip(("entry", "budget"), fields, targets):
            ref = _unwrap(value)
            if (ref.kind != Kind.DECL_REF_EXPR or not ref.referenced
                    or ref.referenced.get_usr() != target.get_usr()
                    or ref.referenced.type.get_canonical().spelling != target.type.get_canonical().spelling
                    or _location(ref.referenced.canonical) != _location(target.canonical)):
                raise ValueError(f"{label} 与登记的源码入口不符")
        for label, index, expected in (("minimum", 2, memory.minimum_bytes), ("maximum", 3, memory.maximum_bytes),
                                       ("compute", 5, memory.counts)):
            if _literal(fields[index]) != expected:
                raise ValueError(f"{label} 期望须与方案字面量 {expected!r} 一致")
        errors = _literal(fields[4])
        errors = (errors,) if isinstance(errors, str) else errors
        if errors != ("|".join(sorted(memory.errors)),):
            raise ValueError("maximum 允许的错误须与方案一致")
        return _location(node), header

    def check_test(self, function, methods, registered):
        test = self.function(function)
        if (test.kind != Kind.FUNCTION_DECL or test.result_type.get_canonical().kind != Type.VOID
                or list(test.get_arguments()) or test.type.is_function_variadic()):
            raise ValueError(f"C++ 测试 {function} 须为无参 void 函数")
        if not methods or not registered:
            return
        location, header = registered
        statements = list(_body(test).get_children())
        diagnostic = f"测试体须依次且仅调用 {', '.join(methods)}"
        if len(statements) != len(methods):
            raise ValueError(diagnostic)
        for statement, method in zip(statements, methods):
            if (statement.kind != Kind.CALL_EXPR or statement.spelling != method or list(statement.get_arguments())
                    or not statement.referenced or statement.referenced.kind != Kind.CXX_METHOD
                    or statement.referenced.is_static_method()):
                raise ValueError(diagnostic)
            member = next(statement.get_children(), None)
            receiver = next(member.get_children(), None) if member and member.kind == Kind.MEMBER_REF_EXPR else None
            receiver = _unwrap(receiver) if receiver else None
            if (not receiver or receiver.kind != Kind.DECL_REF_EXPR or not receiver.referenced
                    or _location(receiver.referenced) != location):
                raise ValueError(f"{method} 须调用登记的试金石对象")
            definition = statement.referenced.get_definition()
            if not definition or not definition.location.file or _location(definition)[0] != header:
                raise ValueError(f"{method} 须来自公共头文件 {header}")


def _positions(root, type_, selectors):
    """Expand a record only for explicitly mapped fields, including its remaining public fields."""
    if any(len(p) > len(root) and p[:len(root)] == root for p in selectors):
        fields = [f for f in type_.get_fields() if f.access_specifier == cindex.AccessSpecifier.PUBLIC]
        if fields:
            for field in fields:
                yield from _positions((*root, field.spelling), field.type.get_canonical(), selectors)
            return
    yield root


def inventory(function, selectors):
    ports = {"输入": set(), "输出": set()}
    errors = {"输入": [], "输出": []}
    inputs = selectors.get("输入", set())
    outputs = selectors.get("输出", set())
    if function.type.is_function_variadic():
        errors["输入"].append("无法枚举可变参数")
    for arg in function.get_arguments():
        type_ = arg.type.get_canonical()
        reference = type_.kind == Type.LVALUEREFERENCE
        value = type_.get_pointee() if reference else type_
        if not arg.spelling or value.kind in {Type.POINTER, Type.RVALUEREFERENCE}:
            errors["输入"].append(f"无法枚举形参 {arg.displayname!r}")
            continue
        root = (arg.spelling,)
        writable = reference and not value.is_const_qualified()
        if writable:
            ports["输出"].update(_positions(root, value, outputs))
        # T& may be a pure output. Its input row distinguishes read/write from write-only.
        if not writable or any(p[0] == arg.spelling for p in inputs):
            ports["输入"].update(_positions(root, value, inputs))
    result = function.result_type.get_canonical()
    if result.kind in {Type.POINTER, Type.LVALUEREFERENCE, Type.RVALUEREFERENCE}:
        errors["输出"].append(f"无法确认指针或引用返回值 {result.spelling}")
    elif result.kind != Type.VOID:
        ports["输出"].update(_positions(("return",), result, outputs))
    return ports, errors


def _arguments_for(function, ports):
    roots = {port[0] for port in ports}
    return (arg for arg in function.get_arguments() if arg.spelling in roots)


def signature(function, ports):
    result = []
    for arg in _arguments_for(function, ports):
        expr = next((child for child in arg.get_children() if child.kind.is_expression()), None)
        default = " ".join(t.spelling for t in expr.get_tokens()) if expr else None
        result.append(("仅位置", arg.spelling, default))
    return result


def check_budget(function, outputs):
    if outputs != {("return",)} or function.result_type.get_canonical().kind not in INTEGERS:
        raise ValueError("C++ 预算函数须只返回整数字节数，不得写回形参")


def check_types(entry, budget, ports):
    def parameter_type(arg):
        type_ = arg.type.get_canonical()
        return type_.spelling.removeprefix("const ")

    for left, right in zip(_arguments_for(entry, ports), _arguments_for(budget, ports)):
        if parameter_type(left) != parameter_type(right):
            raise ValueError(f"调用签名不一致：{left.spelling} 类型 {left.type.spelling} 与 {right.type.spelling}")
