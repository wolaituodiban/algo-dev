from pathlib import Path
import subprocess
import sys

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_implementation_map.py"
PROPOSAL = """# 示例验证器方案
## 5. 工程化逻辑

```text
### 5.99 fenced heading
Algorithm A0: Run
```

### 5.0 Run（A0）

**输入变量表**

| 变量 | 符号 | CPU对象属性 | GPU张量形状 | 语义 |
|---|---|---|---|---|
| 输入值 | x | | | 给定 |
| 配置 | cfg | | | 给定 |

**输出变量表**

| 变量 | 符号 | CPU对象属性 | GPU张量形状 | 语义 |
|---|---|---|---|---|
| 长度 | length | | | 计算结果 |
| 有效性 | valid | | | 判定结果 |

**中间变量表**

| 变量 | 符号 | CPU对象属性 | GPU张量形状 | 语义 |
|---|---|---|---|---|
| 临时量 | t | | | 不参与映射 |

```text
Algorithm A0: Run(x, cfg)
```

### 5.2 Update（A2）

**输入变量表**

| 变量 | 符号 | CPU对象属性 | GPU张量形状 | 语义 |
|---|---|---|---|---|
| 缓冲区 | out | | | 输入 |
| 新值 | x | | | 输入 |

**输出变量表**

| 变量 | 符号 | CPU对象属性 | GPU张量形状 | 语义 |
|---|---|---|---|---|
| 更新后缓冲区 | out | | | 写回 |

#### 5.2.1 Setup（A2.1）

**输入变量表**

无

**输出变量表**

| 变量 | 符号 | CPU对象属性 | GPU张量形状 | 语义 |
|---|---|---|---|---|
| 就绪 | ready | | | 运行状态 |

## 6. 正确性
### 6.0 Run（A0）
"""

MAPPING = """# 示例方案实现映射

方案：`../design/方案.md`

## A0 Run

函数：`../src/实现.py::Pipeline.run`

| 方向 | 方案变量 | 代码变量 |
|---|---|---|
| 输入 | 输入值 | `x` |
| 输入 | 配置 | config |
| 输出 | 长度 | length |
| 输出 | 有效性 | `return[1]` |

## A2

函数：`../src/实现.py`::`update`

| 方向 | 方案变量 | 代码变量 |
|---|---|---|
| 输入 | 缓冲区 | out |
| 输入 | 新值 | value |
| 输出 | 更新后缓冲区 | out |

## A2.1 Setup

函数：../src/实现.py::setup

| 方向 | 方案变量 | 代码变量 |
|---|---|---|
| 输出 | 就绪 | ready |
"""

SOURCE = """raise RuntimeError('Source must never be executed by the checker')

@unknown.decorator
class Pipeline:
    @unknown.decorator
    async def run(self, x, /, *, config):
        length = x + 1
        valid = bool(config)
        return length, valid

def update(out, value):
    out[0] = value

def setup():
    result = {"ready": True}
    return result
"""


@pytest.fixture
def files(tmp_path):
    paths = {}
    for role, relative, text in (
        ("map", "map/映射.md", MAPPING),
        ("proposal", "design/方案.md", PROPOSAL),
        ("source", "src/实现.py", SOURCE),
    ):
        path = tmp_path / relative
        path.parent.mkdir()
        path.write_text(text, encoding="utf-8")
        paths[role] = path
    return paths


def run_map(files):
    mapping = files["map"]
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(mapping.relative_to(mapping.parent.parent))],
        cwd=mapping.parent.parent,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )


def replace(path, original, replacement):
    text = path.read_text(encoding="utf-8")
    assert original in text
    path.write_text(text.replace(original, replacement, 1), encoding="utf-8")


def test_cli_resolves_paths_relative_to_map_and_includes_nested_sections(files):
    result = run_map(files)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == "校验通过\n"
    assert result.stderr == ""


@pytest.mark.parametrize("proposal_path", ["../design/方案.md", "../design/缺失.md"])
def test_cli_reports_every_extra_line_even_when_proposal_is_unreadable(files, proposal_path):
    mapping = files["map"]
    content = MAPPING.replace("../design/方案.md", proposal_path)
    content = content.replace("# 示例方案实现映射", "标题之前的说明\n# 示例方案实现映射")
    content = content.replace("## A0 Run", "A7 额外接收 device。\n<!-- 备注 -->\n## A0 Run")
    content = content.replace("函数：", "> 接口说明\n函数：", 1)
    content += "\n- 附注\n"
    mapping.write_text(content, encoding="utf-8")
    result = run_map(files)
    extras = {"标题之前的说明", "A7 额外接收 device。", "<!-- 备注 -->", "> 接口说明", "- 附注"}
    expected = [
        f"{Path('map') / '映射.md'} 第 {number} 行：检验不通过，存在映射格式之外的内容：{line}"
        for number, line in enumerate(content.splitlines(), 1) if line in extras
    ]
    reported = result.stdout.splitlines()
    assert sorted(line for line in reported if "检验不通过" in line) == sorted(expected)
    assert len(reported) == len(expected) + int("缺失" in proposal_path)
    assert result.returncode == 1
    assert result.stderr == ""


def test_cli_does_not_read_code_examples_as_mapping_content(files):
    content = MAPPING.replace("## A0 Run", "```md\n## A42\n函数：fake.py::fake\n```\n## A0 Run")
    files["map"].write_text(content + "    | 输入 | 附注 | extra |\n", encoding="utf-8")
    result = run_map(files)
    assert result.returncode == 1
    assert result.stderr == ""
    lines = result.stdout.splitlines()
    assert len(lines) == 5
    assert all("检验不通过" in line for line in lines)
    assert any("函数：fake.py::fake" in line for line in lines)
    assert any("附注" in line for line in lines)


def test_cli_reports_extra_text_and_missing_variable_together(files):
    replace(files["map"], "| 输出 | 就绪 | ready |", "待补变量")
    result = run_map(files)
    assert result.returncode == 1
    assert "检验不通过，存在映射格式之外的内容：待补变量" in result.stdout
    assert "A2.1 缺少输出映射：就绪" in result.stdout
    assert "校验通过" not in result.stdout
    assert result.stderr == ""


@pytest.mark.parametrize(
    ("original", "replacement", "diagnostic"),
    [
        ("## A2.1 Setup", "## A2 Setup", "重复定义 A2 小节"),
        ("## A2.1 Setup", "## A2.2 Setup", "缺少 A2.1 小节"),
        ("## A2.1 Setup", "## A9 Setup", "A9 不在方案第五章中"),
        ("## A2.1 Setup", "### A2.1 Setup", "检验不通过，存在映射格式之外的内容：### A2.1 Setup"),
        ("| 输出 | 就绪 | ready |", "", "A2.1 缺少输出映射：就绪"),
        ("| 输入 | 配置 | config |", "| 输出 | 配置 | config |", "A0 缺少输入映射：配置"),
        ("| 输入 | 配置 | config |", "| 输入 | 临时量 | config |", "A0 多余的输入映射：临时量"),
        ("| 输入 | 配置 | config |", "| 输入 | 输入值 | config |", "A0 输入 输入值 重复映射"),
        ("| 输入 | 配置 | config |", "| 输入 | 配置 | |", "A0 输入 配置 的方案变量和代码变量"),
        ("| 输入 | 配置 | config |", "| 输入 | 配置 | x |", "A0 输入 配置 → x：不匹配（与 输入值"),
        ("| 输出 | 有效性 | `return[1]` |", "| 输出 | 有效性 | return[0] |", "与 长度 → length"),
        ("| 输出 | 长度 | length |", "| 输出 | 长度 | return |", "与 长度 → return"),
        ("../src/实现.py::setup", "../src/./实现.py::update", "A2.1 与 A2 映射到同一函数"),
        ("../src/实现.py::setup", "../src/missing.py::setup", "A2.1"),
        ("../src/实现.py::setup", "../src/实现.py::missing", "A2.1"),
    ],
)
def test_cli_rejects_incomplete_or_conflicting_map(files, original, replacement, diagnostic):
    replace(files["map"], original, replacement)
    result = run_map(files)
    assert result.returncode == 1, result.stdout + result.stderr
    assert diagnostic in result.stdout


def test_cli_rejects_proposal_with_added_input(files):
    replace(files["proposal"], "| 配置 | cfg | | | 给定 |", "| 配置 | cfg | | | 给定 |\n| 新输入 | g | | | 给定 |")
    result = run_map(files)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "A0 缺少输入映射：新输入" in result.stdout


def test_cli_rejects_proposal_with_added_nested_subprocess(files):
    subsection = "#### 5.2.2 Added（A2.2）\n**输入变量表**\n无\n**输出变量表**\n无\n"
    replace(files["proposal"], "## 6.", f"{subsection}\n## 6.")
    result = run_map(files)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "缺少 A2.2 小节" in result.stdout


@pytest.mark.parametrize(
    ("original", "replacement", "diagnostic"),
    [
        ("*, config):", "*, flags):", "A0 输入 配置 → config"),
        ("return length, valid", "return (length,)", "A0 输出 有效性 → return[1]"),
        ('"ready": True', '"started": True', "A2.1 输出 就绪 → ready"),
        ("out[0] = value", "value = out[0]", "A2 输出 更新后缓冲区 → out"),
        ("out[0] = value", "def helper():\n        out[0] = value", "A2 输出 更新后缓冲区 → out"),
    ],
)
def test_cli_detects_python_source_drift(files, original, replacement, diagnostic):
    replace(files["source"], original, replacement)
    result = run_map(files)
    assert result.returncode == 1, result.stdout + result.stderr
    assert diagnostic in result.stdout


def test_cli_accepts_no_input_and_no_output_with_an_empty_mapping_table(files):
    table = (
        "| 变量 | 符号 | CPU对象属性 | GPU张量形状 | 语义 |\n"
        "|---|---|---|---|---|\n| 就绪 | ready | | | 运行状态 |"
    )
    replace(files["proposal"], table, "无")
    replace(files["map"], "| 输出 | 就绪 | ready |", "")
    replace(files["source"], 'result = {"ready": True}\n    return result', "pass")
    result = run_map(files)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == "校验通过\n"
    assert result.stderr == ""


def test_cli_locates_native_definition_and_checks_its_own_symbols(files):
    native = files["source"].with_name("impl.cu")
    native.write_text(
        """// bool setup() { return false; }
bool setup();
bool setup() {
    bool ready = true;
    return ready;
}
bool other() {
    bool unrelated = false;
    return unrelated;
}
""",
        encoding="utf-8",
    )
    replace(files["map"], "../src/实现.py::setup", "../src/impl.cu::setup")
    result = run_map(files)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == "校验通过\n"
    assert result.stderr == ""

    replace(files["map"], "| 输出 | 就绪 | ready |", "| 输出 | 就绪 | unrelated |")
    result = run_map(files)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "A2.1 输出 就绪 → unrelated" in result.stdout

    replace(native, "bool setup() {\n    bool ready = true;\n    return ready;\n}\n", "")
    result = run_map(files)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "函数 setup 应有一个可定位的源码定义，找到 0 个" in result.stdout


@pytest.mark.parametrize(
    ("original", "replacement", "extra"),
    [
        ("*, config):", "*, config, trace=False):", "A0 输入 — → trace"),
        ("return length, valid", "return length, valid, False", "A0 输出 — → return[2]"),
        ('"ready": True', '"ready": True, "token": 42', "A2.1 输出 — → return.token"),
        ("out[0] = value", "out[0] = value\n    return True", "A2 输出 — → return"),
    ],
)
def test_cli_rejects_extra_source_ports(files, original, replacement, extra):
    replace(files["source"], original, replacement)
    result = run_map(files)
    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stdout == f"{extra}：额外源码端口（无有效方案映射）\n"
    assert result.stderr == ""


def test_cli_reports_only_missing_and_extra_ports_in_mixed_mapping(files):
    replace(files["map"], "| 输入 | 配置 | config |\n", "")
    replace(files["source"], "*, config):", "*, trace=False):")
    replace(files["source"], "valid = bool(config)", "valid = bool(x)")
    replace(files["source"], '"ready": True', '"ready": True, "token": 42')
    result = run_map(files)
    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stdout == (
        "A0 缺少输入映射：配置\n"
        "A0 输入 — → trace：额外源码端口（无有效方案映射）\n"
        "A2.1 输出 — → return.token：额外源码端口（无有效方案映射）\n"
    )
    assert result.stderr == ""


def test_cli_whole_return_cannot_hide_multiple_fields(files):
    replace(files["source"], '"ready": True', '"ready": True, "token": 42')
    replace(files["map"], "| 输出 | 就绪 | ready |", "| 输出 | 就绪 | return |")
    result = run_map(files)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "A2.1 输出 就绪 → return：不匹配" in result.stdout
    assert "A2.1 输出 — → return.ready：额外源码端口" in result.stdout
    assert "A2.1 输出 — → return.token：额外源码端口" in result.stdout


def test_cli_unresolved_shape_fails_with_its_specific_reason(files):
    replace(files["source"], 'result = {"ready": True}', "result = unknown()")
    replace(files["map"], "| 输出 | 就绪 | ready |", "| 输出 | 就绪 | return |")
    result = run_map(files)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "A2.1 输出 无法静态确认" in result.stdout
    assert "A2.1 输出 就绪 → return：不匹配" in result.stdout
    assert "A0" not in result.stdout
    assert "A2 输出" not in result.stdout


def test_cli_unresolved_direction_leaves_other_corresponding_ports_silent(files):
    replace(files["source"], "*, config):", "*extra, config):")
    result = run_map(files)
    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stdout == "A0 输入 无法静态确认：Pipeline.run 的 *extra 没有固定调用接口\n"
    assert result.stderr == ""


def test_cli_continues_past_missing_section_unresolved_function_and_bad_row(files):
    replace(files["map"], "| 输入 | 输入值 | `x` |", "| 输入 | 输入值 |")
    replace(files["map"], "| 输入 | 配置 | config |", "| 输入 | 配置 | `range(return.nodes.shape[0])` |")
    replace(files["map"], "::`update`", "::`missing`")
    _, _, section = MAPPING.partition("## A2.1 Setup")
    replace(files["map"], f"## A2.1 Setup{section}", "")
    result = run_map(files)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "A0 输入 输入值 → —：不匹配" in result.stdout
    assert "应有三列" in result.stdout
    assert "A0 输入 配置 → range(return.nodes.shape[0])：不匹配" in result.stdout
    assert "A0 输出" not in result.stdout
    assert "A2 输出 更新后缓冲区 → out：不匹配（函数未定位" in result.stdout
    assert "缺少 A2.1 小节" in result.stdout
    assert "A2.1 缺少输出映射：就绪" in result.stdout


def test_cli_continues_after_malformed_proposal_variable_row(files):
    replace(files["proposal"], "| 输入值 | x | | | 给定 |", "| 输入值 | x |")
    result = run_map(files)
    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stdout == "方案 A0 输入变量表 变量 '输入值' 所在行应有 5 列\n"
    assert result.stderr == ""


def test_cli_rejects_three_column_proposal_inputs(files):
    header = "| 变量 | 符号 | CPU对象属性 | GPU张量形状 | 语义 |"
    replace(files["proposal"], header, "| 变量 | 符号 | 语义 |")
    result = run_map(files)
    assert result.returncode == 1
    assert "方案 A0 输入变量表 表头应为" in result.stdout


def test_cli_expanding_a_declared_input_reports_other_fields(files):
    record = "from dataclasses import dataclass\n\n@dataclass\nclass Config:\n    enabled: bool\n    trace: bool\n\n"
    replace(files["source"], "@unknown.decorator\nclass Pipeline", record + "@unknown.decorator\nclass Pipeline")
    replace(files["source"], "*, config):", "*, config: Config):")
    replace(files["map"], "| 输入 | 配置 | config |", "| 输入 | 配置 | config.enabled |")
    result = run_map(files)
    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stdout == "A0 输入 — → config.trace：额外源码端口（无有效方案映射）\n"
    assert result.stderr == ""


def test_cli_accepts_named_port_from_positional_record_constructor(files):
    source = "from typing import NamedTuple\n\nclass Status(NamedTuple):\n    ready: bool\n\ndef setup():"
    replace(files["source"], "def setup():", source)
    replace(files["source"], 'result = {"ready": True}', "result = Status(True)")
    result = run_map(files)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == "校验通过\n"
    assert result.stderr == ""


@pytest.mark.parametrize(
    ("parameter", "message"),
    [
        ("int extra", "A2.1 输入 — → extra：额外源码端口"),
        ("int *extra", "A2.1 输入 无法静态确认：无法枚举形参"),
    ],
)
def test_cli_native_reports_extra_or_unverified_parameters(files, parameter, message):
    native = files["source"].with_name("impl.cu")
    native.write_text(f"bool setup({parameter}) {{ return true; }}\n", encoding="utf-8")
    replace(files["map"], "../src/实现.py::setup", "../src/impl.cu::setup")
    replace(files["map"], "| 输出 | 就绪 | ready |", "| 输出 | 就绪 | return |")
    result = run_map(files)
    assert result.returncode == 1, result.stdout + result.stderr
    assert message in result.stdout
