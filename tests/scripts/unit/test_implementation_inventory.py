import ast
from textwrap import dedent

import pytest

from scripts._internal.implementation.python.inventory import python_inventory


def inventory(tmp_path, source, *, inputs=(), outputs=(), function="f", result_class=None):
    path = tmp_path / "impl.py"
    tree = ast.parse(dedent(source), filename=str(path))
    nodes = tree.body
    for part in function.split("."):
        definition = next(node for node in nodes if getattr(node, "name", None) == part)
        nodes = definition.body
    return python_inventory(
        path, tree, definition, function,
        {"输入": set(inputs), "输出": set(outputs)}, result_class=result_class,
    )


def write_module(tmp_path, name, source):
    path = tmp_path / name
    path.write_text(dedent(source), encoding="utf-8")
    return path


def test_unregistered_function_checks_only_input_ports(tmp_path):
    ports, errors = inventory(
        tmp_path, """
        def f(x, /, extra=0, *, flag=True):
            return (x, extra)
        """, inputs={("x",)}, outputs={("return", 0)},
    )
    assert ports == {"输入": {( "x",), ("extra",), ("flag",)}, "输出": set()}
    assert not any(errors.values())


def test_registered_result_uses_import_alias_and_real_dataclass_fields(tmp_path):
    result_path = write_module(tmp_path, "records.py", """
        from dataclasses import dataclass, field, InitVar, KW_ONLY
        from typing import ClassVar

        @dataclass
        class Base:
            base: int
            internal: str = field(init=False)
            init_only: InitVar[str] = "ignored"
            shared: ClassVar[int] = 1
            _: KW_ONLY
            keyword: bool = True

            @property
            def computed(self) -> int:
                return 1

        @dataclass
        class Result(Base):
            child: float = 0.0
    """)
    ports, errors = inventory(
        tmp_path, """
        from records import Result as Payload
        from typeguard import typechecked as checked

        @checked
        def f(x: int, *, flag: bool = True) -> "Payload":
            return Payload(x)
        """, inputs={("x",), ("flag",)},
        result_class=(result_path, "Result"),
    )
    assert ports["输出"] == {("base",), ("internal",), ("keyword",), ("child",)}
    assert ports["输入"] == {( "x",), ("flag",)}
    assert not any(errors.values())


def test_undecorated_subclass_inherits_dataclass_identity_and_fields(tmp_path):
    result_path = write_module(tmp_path, "records.py", """
        from dataclasses import dataclass

        @dataclass
        class Base:
            base: int

        class Child(Base):
            ignored: str
    """)
    ports, errors = inventory(
        tmp_path, """
        from records import Child
        from typeguard import typechecked

        @typechecked
        def f(x: int) -> Child:
            return Child(x)
        """, result_class=(result_path, "Child"),
    )
    assert ports["输出"] == {( "base",)}
    assert not errors["输出"]


def test_undecorated_multiple_inheritance_uses_nearest_mro_fields(tmp_path):
    result_path = write_module(tmp_path, "records.py", """
        from dataclasses import dataclass

        @dataclass
        class Left:
            left: int

        @dataclass
        class Right:
            right: int

        class Result(Left, Right):
            pass
    """)
    ports, errors = inventory(
        tmp_path, """
        from records import Result
        from typeguard import typechecked

        @typechecked
        def f(x: int) -> Result:
            return Result(x, x)
        """, result_class=(result_path, "Result"),
    )
    assert ports["输出"] == {( "left",)}
    assert not errors["输出"]


def test_decorated_multiple_inheritance_filters_overridden_pseudo_field(tmp_path):
    result_path = write_module(tmp_path, "records.py", """
        from dataclasses import dataclass
        from typing import ClassVar

        @dataclass
        class Base:
            value: int

        @dataclass
        class Left(Base):
            value: ClassVar[int] = 1

        @dataclass
        class Result(Left, Base):
            pass
    """)
    ports, errors = inventory(
        tmp_path, """
        from records import Result
        from typeguard import typechecked

        @typechecked
        def f(x: int) -> Result:
            return Result()
        """, result_class=(result_path, "Result"),
    )
    assert ports["输出"] == set()
    assert not errors["输出"]


def test_same_named_class_from_another_module_is_not_the_registered_identity(tmp_path):
    expected = write_module(tmp_path, "expected.py", """
        from dataclasses import dataclass

        @dataclass
        class Result:
            expected: int
    """)
    write_module(tmp_path, "other.py", """
        from dataclasses import dataclass

        @dataclass
        class Result:
            other: int
    """)
    ports, errors = inventory(
        tmp_path, """
        from other import Result
        from typeguard import typechecked

        @typechecked
        def f(x: int) -> Result:
            return Result(x)
        """, result_class=(expected, "Result"),
    )
    assert ports["输出"] == {( "expected",)}
    assert any("身份不一致" in message for message in errors["输出"])


def test_typeguard_module_alias_and_dataclasses_module_alias_are_resolved(tmp_path):
    source = """
        import dataclasses as dc
        import typeguard as tg

        @dc.dataclass
        class Result:
            value: int

        @tg.typechecked
        def f(x: int) -> Result:
            return Result(x)
    """
    path = tmp_path / "impl.py"
    tree = ast.parse(dedent(source), filename=str(path))
    result_path = path
    ports, errors = inventory(
        tmp_path, source, result_class=(result_path, "Result"),
    )
    assert ports["输出"] == {( "value",)}
    assert not any(errors.values())


@pytest.mark.parametrize("decorator", [
    "@typechecked",
    "@tg.typechecked",
    "@fake.typechecked",
])
def test_only_real_typeguard_decorator_is_accepted(tmp_path, decorator):
    result_path = write_module(tmp_path, "records.py", """
        from dataclasses import dataclass

        @dataclass
        class Result:
            value: int
    """)
    import_line = {
        "@typechecked": "from typeguard import typechecked",
        "@tg.typechecked": "import typeguard as tg",
        "@fake.typechecked": "import fake",
    }[decorator]
    ports, errors = inventory(
        tmp_path, f"""
        from records import Result
        {import_line}

        {decorator}
        def f(x: int) -> Result:
            return Result(x)
        """, result_class=(result_path, "Result"),
    )
    assert ports["输出"] == {( "value",)}
    accepted = decorator != "@fake.typechecked"
    assert (not errors["输出"]) is accepted


def test_function_local_fake_typechecked_does_not_pass(tmp_path):
    result_path = write_module(tmp_path, "records.py", """
        from dataclasses import dataclass

        @dataclass
        class Result:
            value: int
    """)
    _, errors = inventory(
        tmp_path, """
        from records import Result

        def typechecked(function):
            return function

        @typechecked
        def f(x: int) -> Result:
            return Result(x)
        """, result_class=(result_path, "Result"),
    )
    assert any("真实的 typeguard.typechecked" in message for message in errors["输出"])


def test_fake_dataclass_decorator_is_rejected(tmp_path):
    source = """
        from typeguard import typechecked

        def dataclass(cls):
            return cls

        @dataclass
        class Result:
            value: int

        @typechecked
        def f(x: int) -> Result:
            return Result(x)
    """
    path = tmp_path / "impl.py"
    _, errors = inventory(
        tmp_path, source, result_class=(path, "Result"),
    )
    assert errors["输出"]


def test_local_dataclasses_module_cannot_mimic_real_dataclass(tmp_path):
    source = """
        from typeguard import typechecked

        class dataclasses:
            @staticmethod
            def dataclass(cls):
                return cls

        @dataclasses.dataclass
        class Result:
            value: int

        @typechecked
        def f(x: int) -> Result:
            return Result(x)
    """
    path = tmp_path / "impl.py"
    _, errors = inventory(tmp_path, source, result_class=(path, "Result"))
    assert errors["输出"]


def test_local_typeguard_module_cannot_mimic_typechecked(tmp_path):
    source = """
        from dataclasses import dataclass

        class typeguard:
            @staticmethod
            def typechecked(function):
                return function

        @dataclass
        class Result:
            value: int

        @typeguard.typechecked
        def f(x: int) -> Result:
            return Result(x)
    """
    path = tmp_path / "impl.py"
    _, errors = inventory(tmp_path, source, result_class=(path, "Result"))
    assert any("真实的 typeguard.typechecked" in message for message in errors["输出"])


def test_local_modules_cannot_mimic_dataclasses_or_typeguard(tmp_path):
    write_module(tmp_path, "dataclasses.py", """
        def dataclass(cls):
            return cls
    """)
    write_module(tmp_path, "typeguard.py", """
        def typechecked(function):
            return function
    """)
    source = """
        import dataclasses
        import typeguard

        @dataclasses.dataclass
        class Result:
            value: int

        @typeguard.typechecked
        def f(x: int) -> Result:
            return Result(x)
    """
    path = tmp_path / "impl.py"
    _, errors = inventory(tmp_path, source, result_class=(path, "Result"))
    assert len(errors["输出"]) >= 2


def test_conditional_class_field_annotation_is_rejected(tmp_path):
    source = """
        from dataclasses import dataclass
        from typeguard import typechecked

        @dataclass
        class Result:
            value: int
            if include_extra:
                extra: str

        @typechecked
        def f(x: int) -> Result:
            return Result(x)
    """
    path = tmp_path / "impl.py"
    ports, errors = inventory(tmp_path, source, result_class=(path, "Result"))
    assert ports["输出"] == set()
    assert errors["输出"]


def test_registered_function_requires_all_business_parameter_annotations(tmp_path):
    result_path = write_module(tmp_path, "records.py", """
        from dataclasses import dataclass

        @dataclass
        class Result:
            value: int
    """)
    _, errors = inventory(
        tmp_path, """
        from records import Result
        from typeguard import typechecked

        @typechecked
        def f(x: int, *, flag=True) -> Result:
            return Result(x)
        """, result_class=(result_path, "Result"),
    )
    assert any("flag 缺少参数注解" in message for message in errors["输入"])


@pytest.mark.parametrize("return_annotation", ["", "int", "Other"])
def test_missing_or_wrong_return_annotation_is_reported(tmp_path, return_annotation):
    result_path = write_module(tmp_path, "records.py", """
        from dataclasses import dataclass

        @dataclass
        class Result:
            value: int
    """)
    annotation = f" -> {return_annotation}" if return_annotation else ""
    _, errors = inventory(
        tmp_path, f"""
        from records import Result
        from typeguard import typechecked

        @typechecked
        def f(x: int){annotation}:
            return Result(x)
        """, result_class=(result_path, "Result"),
    )
    assert errors["输出"]


def test_unregistered_functions_do_not_inspect_returns_or_require_typeguard(tmp_path):
    ports, errors = inventory(tmp_path, """
        def f(config):
            yield getattr(config, "value")
    """)
    assert ports == {"输入": {( "config",)}, "输出": set()}
    assert not any(errors.values())


def test_empty_dataclass_has_no_output_ports(tmp_path):
    path = tmp_path / "impl.py"
    source = """
        from dataclasses import dataclass
        from typeguard import typechecked

        @dataclass
        class Result:
            pass

        @typechecked
        def f(x: int) -> Result:
            return Result()
    """
    ports, errors = inventory(tmp_path, source, result_class=(path, "Result"))
    assert ports["输出"] == set()
    assert not errors["输出"]


def test_untyped_input_selection_uses_reads_instead_of_requested_names(tmp_path):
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


def test_dynamic_field_read_blocks_a_complete_input_split(tmp_path):
    _, errors = inventory(
        tmp_path, """
        def f(config, key):
            compare(config.enabled, getattr(config, key))
            return True
        """, inputs={("config", "enabled")},
    )
    assert any("动态属性" in detail for detail in errors["输入"])
