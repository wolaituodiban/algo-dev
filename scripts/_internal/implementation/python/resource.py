"""Verify resource objects and their pytest entries without importing project code."""

import ast

from ...common.paths import ROOT
from .inventory import Sources, python_function


RESOURCE_HELPER = ROOT / "resource_touchstone/python/resource_touchstone.py"


def resolved_reference(symbols, source, expression):
    """Resolve a source-level name, module alias or class member without importing project code."""
    if not isinstance(expression, (ast.Name, ast.Attribute)):
        return None
    parts = ast.unparse(expression).split(".")
    for cut in range(len(parts), 0, -1):
        found = symbols.symbol(source, ".".join(parts[:cut]))
        if not found:
            continue
        owner, node = found
        for name in parts[cut:]:
            if not isinstance(node, ast.ClassDef):
                return None
            matches = [item for item in node.body if getattr(item, "name", None) == name]
            if len(matches) != 1:
                return None
            node = matches[0]
        return owner, node
    return None


def check_resource_object(path, tree, name, entry, budget, memory):
    symbols = Sources(path, tree)
    source = symbols.source
    assignments = [n for n in tree.body if isinstance(n, (ast.Assign, ast.AnnAssign))
                   and any(isinstance(t, ast.Name) and t.id == name
                           for t in (n.targets if isinstance(n, ast.Assign) else [n.target]))]
    if len(assignments) != 1 or not isinstance(constructor := assignments[0].value, ast.Call):
        raise ValueError(f"{name} 须在登记位置唯一直接构造")
    found = resolved_reference(symbols, source, constructor.func)
    if not found or not isinstance(found[1], ast.ClassDef) or found[1].name != "ResourceTouchstone":
        raise ValueError("构造函数须来自项目复制的 ResourceTouchstone")
    if found[0].path.read_bytes() != RESOURCE_HELPER.read_bytes():
        raise ValueError(f"帮助类文件与技能样例字节不同：{found[0].path}")
    fields = {keyword.arg: keyword.value for keyword in constructor.keywords}
    if constructor.args or len(constructor.keywords) != 5 or fields.keys() != {
        "entry", "budget", "minimum", "maximum", "compute",
    }:
        raise ValueError("构造须使用 entry、budget、minimum、maximum、compute 五个参数")
    for key, registered in (("entry", entry), ("budget", budget)):
        found = resolved_reference(symbols, source, fields[key])
        if not registered or not found or found[0].path != registered[0]:
            raise ValueError(f"{key} 与登记的源码入口不符")
        target = python_function(found[0].tree, registered[1])
        if target is not found[1]:
            raise ValueError(f"{key} 与登记的源码入口不符")
    for key, length, expected in (("minimum", 2, memory.minimum_bytes), ("maximum", 3, memory.maximum_bytes),
                                  ("compute", 2, memory.counts)):
        value = fields[key]
        if not isinstance(value, ast.Tuple) or len(value.elts) != length:
            raise ValueError(f"{key} 须为 {length} 项元组")
        factory = resolved_reference(symbols, source, value.elts[0])
        if not factory or not isinstance(factory[1], ast.FunctionDef):
            raise ValueError(f"{key} 的输入构造或复算函数无法定位")
        args = factory[1].args
        if args.posonlyargs or args.args or args.kwonlyargs or args.vararg or args.kwarg:
            raise ValueError(f"{key} 的输入构造或复算函数须无参")
        try:
            literal = ast.literal_eval(value.elts[1])
        except (ValueError, TypeError):
            literal = None
        if repr(literal) != repr(expected):
            raise ValueError(f"{key} 期望须与方案字面量 {expected!r} 一致")
    allowed = ast.literal_eval(fields["maximum"].elts[2])
    if (type(allowed) is not tuple or not all(type(item) is str for item in allowed)
            or len(allowed) != len(memory.errors) or set(allowed) != memory.errors):
        raise ValueError("maximum 允许的错误须与方案一致")
    return path, constructor.lineno, constructor.col_offset


def check_resource_test(path, tree, function, methods, registered):
    definition = python_function(tree, function, test=True)
    args = definition.args
    positional = [*args.posonlyargs, *args.args]
    if "." in function and positional and positional[0].arg == "self":
        positional = positional[1:]
    if positional or args.kwonlyargs or args.vararg or args.kwarg or definition.decorator_list:
        raise ValueError("资源 pytest 须为无参且无装饰器的测试入口")
    body = definition.body[1:] if ast.get_docstring(definition) is not None else definition.body
    symbols = Sources(path, tree)
    if len(body) != len(methods):
        raise ValueError(f"测试体须依次且仅调用 {', '.join(methods)}")
    for statement, method in zip(body, methods):
        call = statement.value if isinstance(statement, ast.Expr) else None
        if (not isinstance(call, ast.Call) or not isinstance(call.func, ast.Attribute)
                or call.func.attr != method or call.args or call.keywords):
            raise ValueError(f"测试体须依次且仅调用 {', '.join(methods)}")
        found = resolved_reference(symbols, symbols.source, call.func.value)
        if found and isinstance(found[1], ast.AnnAssign):
            found = found[0], found[1].value
        if not found or (found[0].path, found[1].lineno, found[1].col_offset) != registered:
            raise ValueError(f"{method} 须调用登记的试金石对象")
