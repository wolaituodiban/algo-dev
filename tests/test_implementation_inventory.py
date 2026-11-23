import ast
from textwrap import dedent

import pytest

from scripts.implementation_inventory import python_inventory


def inventory(tmp_path, source, *, inputs=(), outputs=(), function="f"):
    path = tmp_path / "impl.py"
    tree = ast.parse(dedent(source), filename=str(path))
    nodes = tree.body
    for part in function.split("."):
        definition = next(node for node in nodes if getattr(node, "name", None) == part)
        nodes = definition.body
    return python_inventory(path, tree, definition, function, {"输入": set(inputs), "输出": set(outputs)})


def test_inventory_exposes_extra_ports_independently_of_selectors(tmp_path):
    ports, errors = inventory(
        tmp_path, """
        def f(x, /, extra=0, *, flag=True):
            return (x, extra)
        """, inputs={("x",)}, outputs={("return", 0)},
    )
    assert ports == {"输入": {("x",), ("extra",), ("flag",)}, "输出": {("return", 0), ("return", 1)}}
    assert not any(errors.values())


def test_external_record_includes_unused_inputs_and_default_outputs(tmp_path):
    (tmp_path / "records.py").write_text(dedent("""
        from dataclasses import dataclass
        from typing import NamedTuple, ClassVar

        @dataclass
        class Base:
            width: int

        @dataclass
        class Config(Base):
            enabled: bool = True

        class Output(NamedTuple):
            x: int
            ok: bool = True

        @dataclass
        class Result:
            data: Output
            message: str = "default"
            VERSION: ClassVar[int] = 1
        """), encoding="utf-8")
    ports, errors = inventory(
        tmp_path, """
        from records import Config, Output, Result

        def f(cfg: "Config") -> Result:
            return Result(Output(cfg.width))
        """,
        inputs={("cfg", "width"), ("cfg", "ghost")}, outputs={("return", "data", "x")},
    )
    assert ports["输入"] == {("cfg", "width"), ("cfg", "enabled")}
    assert ports["输出"] == {("return", "data", "x"), ("return", "data", "ok"), ("return", "message")}
    assert not any(errors.values())


def test_untyped_field_selection_uses_reads_instead_of_the_requested_names(tmp_path):
    ports, errors = inventory(
        tmp_path, """
        def f(config):
            compute(config.alpha, config.beta)
            config.method()
            return True
        """, inputs={("config", "alpha"), ("config", "fiction")},
    )
    assert ports["输入"] == {("config", "alpha"), ("config", "beta")}
    assert not errors["输入"]
    assert errors["输出"]  # An opaque method may mutate config.


def test_dynamic_field_read_blocks_a_complete_split(tmp_path):
    _, errors = inventory(
        tmp_path, """
        def f(config, key):
            compare(config.enabled, getattr(config, key))
            return True
        """, inputs={("config", "enabled")},
    )
    assert any("动态属性" in detail for detail in errors["输入"])


def test_receivers_follow_method_declarations(tmp_path):
    src = """
    class Worker:
        def f(self, value):
            self.out = value

        @staticmethod
        def g(self, value):
            return self, value

        @classmethod
        def h(cls, value):
            return value

    def f(self):
        return self
    """
    ports, errors = inventory(tmp_path, src, function="Worker.f")
    assert ports == {"输入": {("value",)}, "输出": {("self", "out")}}
    assert not any(errors.values())
    assert inventory(tmp_path, src, function="Worker.g")[0]["输入"] == {("self",), ("value",)}
    assert inventory(tmp_path, src, function="Worker.h")[0]["输入"] == {("value",)}
    assert inventory(tmp_path, src)[0]["输入"] == {("self",)}


@pytest.mark.parametrize("source", [
    "def f(x):\n    if x: return (x,)\n    return x, x",
    "def f(x):\n    if x: result = {'a': x}\n    else: result = {'b': x}\n    return result",
    "def f(x):\n    if x: return x",
    "def f(x):\n    return other(x)",
    "def f(x) -> tuple[int]:\n    return (1, *x)",
    "def f(x) -> tuple[int]:\n    return (1, 2)",
])
def test_unknown_or_different_return_shapes_do_not_pass(tmp_path, source):
    _, errors = inventory(tmp_path, source)
    assert errors["输出"]


def test_same_return_layout_from_multiple_assignments(tmp_path):
    ports, errors = inventory(
        tmp_path, """
        def f(x):
            result = {"stale": 0}
            if x:
                result = {"value": 1, "error": None}
            else:
                result = {"value": 2, "error": "bad"}
            return result
        """,
    )
    assert ports["输出"] == {("return", "value"), ("return", "error")}
    assert not errors["输出"]


def test_variadics_are_unresolved_and_homogeneous_tuple_is_one_value(tmp_path):
    ports, errors = inventory(
        tmp_path, """
        from typing import Tuple

        def f(x, *args, **kwargs) -> Tuple[float, ...]:
            return (1.0, 2.0, *args)
        """,
    )
    assert ports == {"输入": {("x",)}, "输出": {("return",)}}
    assert len(errors["输入"]) == 2
    assert not errors["输出"]


def test_definite_mutation_and_no_phantom_output_for_calls(tmp_path):
    ports, errors = inventory(
        tmp_path, """
        from dataclasses import dataclass

        @dataclass
        class Record:
            status: bool
            notes: list[str]

        def f(out, item, data: Record, read_only):
            alias = out
            alias[0] = item
            data.status = True
            data.notes.append("updated")
            len(read_only)
        """,
    )
    assert ports["输出"] == {("out",), ("data", "status"), ("data", "notes")}
    assert not any(errors.values())


def test_record_literal_uses_definite_key_insertions_and_aliases(tmp_path):
    ports, errors = inventory(
        tmp_path, """
        def f(x):
            result = {"a": x, "stale": 0}
            alias = result
            alias["b"] = x
            del alias["stale"]
            return result
        """, outputs={("return", "a")},
    )
    assert ports["输出"] == {("return", "a"), ("return", "b")}
    assert not errors["输出"]


def test_list_append_exposes_the_added_slot(tmp_path):
    ports, errors = inventory(tmp_path, """
        def f():
            values = [1]
            values.append(2)
            return values
        """, outputs={("return", 0)},
    )
    assert ports["输出"] == {("return", 0), ("return", 1)}
    assert not errors["输出"]


@pytest.mark.parametrize("operation", ['values.extend(x)', 'values[1:] = [3, 4]'])
def test_mutation_does_not_preserve_a_stale_literal_layout(tmp_path, operation):
    source = f"def f(x):\n    values = [1]\n    {operation}\n    return values"
    _, errors = inventory(tmp_path, source, outputs={("return", 0)})
    assert errors["输出"]


def test_dict_update_exposes_the_added_key(tmp_path):
    ports, errors = inventory(tmp_path, """
        def f(x):
            result = {"ok": x}
            result.update({"extra": x}, detail=x)
            return result
        """, outputs={("return", "ok")},
    )
    assert ports["输出"] == {("return", "ok"), ("return", "extra"), ("return", "detail")}
    assert not errors["输出"]


def test_conditional_key_deletion_reports_uncertainty(tmp_path):
    ports, errors = inventory(tmp_path, """
        def f(x):
            result = {"ok": x}
            if x:
                del result["ok"]
            return result
        """, outputs={("return", "ok")},
    )
    assert ports["输出"] == {("return", "ok")}
    assert errors["输出"]


def test_mutable_return_escaping_to_opaque_call_invalidates_literal_keys(tmp_path):
    _, errors = inventory(tmp_path, """
        def f(x):
            result = {"ok": x}
            alias = result
            alter(alias)
            return result
        """, outputs={("return", "ok")},
    )
    assert errors["输出"]


def test_callee_must_supply_evidence_for_structured_result(tmp_path):
    ports, errors = inventory(tmp_path, """
        def f(x) -> tuple[int]:
            return external(x)
        """, outputs={("return", 0)},
    )
    assert ports["输出"] == set()
    assert errors["输出"]


def test_opaque_call_with_direct_mutable_parameter_has_unknown_writeback(tmp_path):
    ports, errors = inventory(tmp_path, """
        def f(buf, count: int):
            alias = buf
            external(alias)
            external(count)
        """,
    )
    assert ports["输出"] == set()
    assert len(errors["输出"]) == 1
    assert "写回" in errors["输出"][0]


@pytest.mark.parametrize("body", ["out.append(1)", "out[0] = 1"])
def test_local_mutating_helper_may_write_back_to_a_parameter(tmp_path, body):
    source = f"def alter(out):\n    {body}\n\ndef f(out):\n    alter(out)"
    ports, errors = inventory(tmp_path, source)
    assert ports["输出"] == set()
    assert errors["输出"]


def test_local_mutating_helper_invalidates_literal_output(tmp_path):
    ports, errors = inventory(tmp_path, """
        def alter(result):
            result["extra"] = 5

        def f(x):
            result = {"ok": x}
            alter(result)
            return result
        """, outputs={("return", "ok")},
    )
    assert not ports["输出"]
    assert errors["输出"]


def test_container_method_read_only_evidence_depends_on_the_receiver(tmp_path):
    source = """
    class Custom:
        def get(self, key):
            self.changed = True

    def typed_builtin(mapping: dict[str, int]):
        mapping.get("a")

    def user_method(mapping: Custom):
        mapping.get("a")
    """
    assert not inventory(tmp_path, source, function="typed_builtin")[1]["输出"]
    assert inventory(tmp_path, source, function="user_method")[1]["输出"]


def test_trivial_local_scan_is_read_only(tmp_path):
    ports, errors = inventory(tmp_path, """
        def search(path, target):
            for index in range(len(path)):
                if path[index] == target:
                    return True
            return False

        def f(path, target):
            search(path, target)
        """,
    )
    assert ports["输出"] == set()
    assert not errors["输出"]
