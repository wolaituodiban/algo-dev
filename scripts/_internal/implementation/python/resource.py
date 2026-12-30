"""Resolve adapter imports and factories without importing project code."""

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


def check_adapter(path, tree, entry, budget):
    symbols = Sources(path, tree)
    source = symbols.source
    helper = symbols.symbol(source, "ResourceTouchstone")
    if not helper or not isinstance(helper[1], ast.ClassDef) or helper[1].name != "ResourceTouchstone":
        raise ValueError("须导入公共 ResourceTouchstone")
    if helper[0].path.read_bytes() != RESOURCE_HELPER.read_bytes():
        raise ValueError(f"帮助类文件与技能原件字节不同：{helper[0].path}")
    for key, (file, name) in (("entry", entry), ("budget", budget)):
        found = resolved_reference(symbols, source, ast.parse(name, mode="eval").body)
        if not found or found[0].path != file or python_function(found[0].tree, name) is not found[1]:
            raise ValueError(f"{key} 与登记的源码入口不符")
    for name in ("minimum_inputs", "maximum_inputs", "compute_counts"):
        factory = symbols.symbol(source, name)
        if not factory or not isinstance(factory[1], ast.FunctionDef):
            raise ValueError(f"无法定位 {name}")
        args = factory[1].args
        if args.posonlyargs or args.args or args.kwonlyargs or args.vararg or args.kwarg:
            raise ValueError(f"{name} 须无参")
