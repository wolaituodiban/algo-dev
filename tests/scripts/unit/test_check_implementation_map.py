from pathlib import Path
import re
import subprocess
import sys

import pytest


SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "check_implementation_map.py"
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
| 结果 | out | | | 计算结果 |

#### 5.2.1 Setup（A2.1）

**输入变量表**

无

**输出变量表**

| 变量 | 符号 | CPU对象属性 | GPU张量形状 | 语义 |
|---|---|---|---|---|
| 就绪 | ready | | | 运行状态 |

## 6. 正确性
### 6.0 Run（A0）
- **金1**
- **金2**

```text
- **金99**
```

### 6.2 Update（A2）
- **金3**
  - **输入**：沿用金1的输入。

#### 6.2.1 Setup（A2.1）
"""

MAPPING = """# 示例方案实现映射

方案：`../design/方案.md`

## A0 Run

函数：`../src/实现.py::Pipeline.run`
dataclass：`../src/实现.py::RunResult`

| 方向 | 方案变量 | 形参 / dataclass属性名称 |
|---|---|---|
| 输入 | 输入值 | `x` |
| 输入 | 配置 | config |
| 输出 | 长度 | length |
| 输出 | 有效性 | valid |

| 试金石 | 单元测试 |
|---|---|
| 金1 | `../tests/test_pipeline.py::test_run` |
| 金2 | `../tests/test_pipeline.py::TestPipeline::test_boundary` |

## A2

函数：`../src/实现.py`::`update`
dataclass：`../src/实现.py::UpdateResult`

| 方向 | 方案变量 | 形参 / dataclass属性名称 |
|---|---|---|
| 输入 | 缓冲区 | out |
| 输入 | 新值 | value |
| 输出 | 结果 | result |

| 试金石 | 单元测试 |
|---|---|
| 金3 | `../tests/test_pipeline.py::test_update` |

## A2.1 Setup

函数：../src/实现.py::setup
dataclass：../src/实现.py::SetupResult

| 方向 | 方案变量 | 形参 / dataclass属性名称 |
|---|---|---|
| 输出 | 就绪 | ready |
"""

SOURCE = """raise RuntimeError('Source must never be executed by the checker')

from dataclasses import dataclass
from typeguard import typechecked

@dataclass
class Config:
    enabled: bool
    trace: bool

@dataclass
class RunResult:
    length: int
    valid: bool

@dataclass
class UpdateResult:
    result: list[int]

@dataclass
class SetupResult:
    ready: bool

@unknown.decorator
class Pipeline:
    @unknown.decorator
    @typechecked
    async def run(self, x: int, /, *, config: Config) -> RunResult:
        length = x + 1
        valid = bool(config.enabled)
        return RunResult(length, valid)

@typechecked
def update(out: list[int], value: int) -> UpdateResult:
    out[0] = value
    return UpdateResult(out)

@typechecked
def setup() -> SetupResult:
    ready = True
    return SetupResult(ready)
"""

TEST_SOURCE = """raise RuntimeError('Tests must never be imported by the checker')

def test_run(): pass
def test_update(): pass
class TestPipeline:
    async def test_boundary(self): pass
def helper():
    def test_nested(): pass
"""


@pytest.fixture
def files(tmp_path):
    paths = {}
    for role, relative, text in (
        ("map", "map/映射.md", MAPPING),
        ("proposal", "design/方案.md", PROPOSAL),
        ("source", "src/实现.py", SOURCE),
        ("tests", "tests/test_pipeline.py", TEST_SOURCE),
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


def make_native_setup(files):
    original = (
        "函数：../src/实现.py::setup\n"
        "dataclass：../src/实现.py::SetupResult\n\n"
        "| 方向 | 方案变量 | 形参 / dataclass属性名称 |"
    )
    native = "函数：../src/impl.cu::setup\n\n| 方向 | 方案变量 | 代码变量 |"
    replace(files["map"], original, native)
    replace(files["map"], "| 输出 | 就绪 | ready |", "| 输出 | 就绪 | return |")


def test_cli_resolves_paths_relative_to_map_and_includes_nested_sections(files):
    result = run_map(files)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == "校验通过\n"
    assert result.stderr == ""


def test_cli_reports_all_overlong_lines_in_mapping_and_proposal(files):
    map_row = "| 输入 | 输入值 | `x` |"
    proposal_row = "| 输入值 | x | | | 给定 |"
    replace(files["map"], map_row, map_row + " " * 300)
    replace(files["proposal"], proposal_row, proposal_row + " " * 300)
    result = run_map(files)
    assert result.returncode == 1
    diagnostics = [line for line in result.stdout.splitlines() if "LINE_LENGTH" in line]
    assert len(diagnostics) == 2
    assert any("映射.md" in line for line in diagnostics)
    assert any("方案.md" in line for line in diagnostics)
    for role in ("map", "proposal"):
        lines = files[role].read_text(encoding="utf-8").splitlines()
        expected = [number for number, line in enumerate(lines, 1) if len(line.encode("utf-8")) > 256]
        assert len(expected) == 1
        assert f"line {expected[0]}:" in result.stdout


def test_cli_preserves_line_diagnostics_when_proposal_structure_is_invalid(files):
    replace(files["proposal"], "## 5. 工程化逻辑", "## 4. 工程化逻辑")
    for row in ("| 输入值 | x | | | 给定 |", "| 长度 | length | | | 计算结果 |"):
        replace(files["proposal"], row, row + " " * 300)
    result = run_map(files)
    assert result.returncode == 1
    assert "应有一个第五章" in result.stdout
    diagnostics = [line for line in result.stdout.splitlines() if "LINE_LENGTH" in line]
    assert len(diagnostics) == 2


def test_cli_checks_each_touchstone_under_its_own_algorithm(files):
    replace(files["map"], "| 金3 |", "| 金1 |")
    result = run_map(files)
    assert result.returncode == 1
    assert "A2 金3 缺少单元测试映射" in result.stdout
    assert "A2 金1" in result.stdout and "该子过程的方案中无此试金石" in result.stdout
    assert len(result.stdout.splitlines()) == 2


def test_cli_rejects_several_entries_for_an_ordinary_touchstone(files):
    row = "| 金1 | `../tests/test_pipeline.py::test_run` |"
    replace(files["tests"], "def test_run(): pass", "def test_run(): pass\ndef test_part(): pass")
    replace(files["map"], row, row + "\n| 金1 | `../tests/test_pipeline.py::test_part` |")
    result = run_map(files)
    assert result.returncode == 1
    assert result.stdout == "A0 金1 应对应一个测试入口，登记了 2 个\n"


def test_cli_rejects_the_same_entry_for_different_touchstones(files):
    replace(files["map"], "../tests/test_pipeline.py::test_update", "../tests/./test_pipeline.py::test_run")
    result = run_map(files)
    assert result.returncode == 1
    assert "A2 金3" in result.stdout and "测试入口已登记给 金1" in result.stdout


@pytest.fixture
def memory_cases(files):
    resource_block = """6.05 资源峰值。按缓冲区容量计。
| 操作（来源行） | 存活字段列表 | 额外开销 | 行内峰值 |
|---|---|---|---|
| 分配（A0-L1） | $x$ | `R` | `R` |

- **金4**
  - **杀伤**：少算一个字节。
  - **期望**：R=58字节
  - **输入**：A0
- **金5**
  - **杀伤**：遗漏峰值分配。
  - **期望**：R=77594653字节；error={CUDA错误2}
  - **输入**：A0
- **金6**
  - **杀伤**：漏算一次加法。
  - **期望**：(3,0,4)
  - **输入**：A0

"""
    replace(files["proposal"], "### 6.2 Update", resource_block + "### 6.2 Update")
    tests = files["tests"]
    cases = tests.with_name("resource_cases.py")
    copied = tests.with_name("resource_touchstone.py")
    copied.write_bytes((SCRIPT.parents[1] / "resource_touchstone/python/resource_touchstone.py").read_bytes())
    cases.write_text("""from tests.resource_touchstone import ResourceTouchstone
from src.实现 import Pipeline, budget


def minimum_inputs(): return (1,)
def maximum_inputs(): return (2,)
def compute_counts(): return (3, 0, 4)
""", encoding="utf-8")
    target = "dataclass：`../src/实现.py::RunResult`"
    replace(
        files["map"], target,
        target + "\n预算函数：`../src/实现.py::budget`\n资源适配：../tests/resource_cases.py",
    )
    with files["source"].open("a", encoding="utf-8") as stream:
        stream.write("\ndef budget(x, /, *, config):\n    return 58\n")
    return {**files, "cases": cases, "helper": copied}


def test_generate_all_cases_and_replace_stale_file(memory_cases):
    output = memory_cases["cases"].with_name("test_resource_cases_generated.py")
    original = memory_cases["cases"].read_bytes()
    assert run_map(memory_cases).stdout == "校验通过\n"
    content = output.read_text(encoding="utf-8")
    assert "entry=cases.Pipeline.run," in content
    assert "budget=cases.budget," in content
    assert "minimum=(cases.minimum_inputs, 58)" in content
    assert "maximum=(cases.maximum_inputs, 77594653, ('CUDA错误2',))" in content
    assert "compute=(cases.compute_counts, (3, 0, 4))" in content
    assert [line.strip() for line in content.splitlines() if line.startswith("    RESOURCE.")] == [
        "RESOURCE.assert_minimum_budget()", "RESOURCE.assert_minimum()",
        "RESOURCE.assert_maximum_budget()", "RESOURCE.assert_upper()", "RESOURCE.assert_lower()",
        "RESOURCE.assert_compute()",
    ]
    assert content.count("def test_t") == 3
    output.write_text("tampered", encoding="utf-8")
    assert run_map(memory_cases).returncode == 0
    assert output.read_text(encoding="utf-8") == content
    replace(memory_cases["proposal"], "R=58字节", "R=59字节")
    assert run_map(memory_cases).returncode == 0
    assert output.read_text(encoding="utf-8") == content.replace("inputs, 58", "inputs, 59")
    assert memory_cases["cases"].read_bytes() == original


@pytest.mark.parametrize("role,before,after,diagnostic", [
    ("map", "资源适配：../tests/resource_cases.py\n", "", "缺少资源适配"),
    ("map", "资源适配：", "资源适配：../tests/resource_cases.py\n资源适配：", "唯一登记"),
    ("map", "资源适配：", "试金石对象：", "映射格式之外"),
    ("cases", "Pipeline, budget", "Other, budget", "entry 与登记"),
    ("cases", "Pipeline, budget", "Pipeline, other", "budget 与登记"),
    ("cases", "import ResourceTouchstone", "import Other", "公共 ResourceTouchstone"),
    ("cases", "def minimum_inputs()", "def minimum_inputs(size)", "须无参"),
    ("cases", "def maximum_inputs()", "def target_inputs()", "无法定位"),
    ("cases", "def compute_counts()", "def compute_counts(*args)", "须无参"),
    ("proposal", "77594653", "0", "最大显存须为正"),
    ("proposal", "CUDA错误2", "CUDA错误2|other", "错误白名单"),
])
def test_resource_adapter_must_match(memory_cases, role, before, after, diagnostic):
    replace(memory_cases[role], before, after)
    result = run_map(memory_cases)
    assert result.returncode == 1
    assert diagnostic in result.stdout
    assert not memory_cases["cases"].with_name("test_resource_cases_generated.py").exists()


def test_error_after_resource_binding_preserves_output(memory_cases):
    output = memory_cases["cases"].with_name("test_resource_cases_generated.py")
    output.write_bytes(b"unchanged")
    replace(memory_cases["map"], "test_update", "absent")
    assert run_map(memory_cases).returncode == 1
    assert output.read_bytes() == b"unchanged"


def test_generation_never_overwrites_an_ordinary_test(memory_cases):
    output = memory_cases["cases"].with_name("test_resource_cases_generated.py")
    original = memory_cases["tests"].read_bytes()
    output.write_bytes(original)
    replace(memory_cases["map"], "test_pipeline.py::test_run", output.name + "::test_run")
    result = run_map(memory_cases)
    assert result.returncode == 1 and "生成文件与输入" in result.stdout
    assert output.read_bytes() == original


def test_changing_only_helper_line_endings_fails(memory_cases):
    helper = memory_cases["helper"]
    original = helper.read_bytes()
    helper.write_bytes(original.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n") if b"\r\n" not in original
                       else original.replace(b"\r\n", b"\n"))
    assert "字节不同" in run_map(memory_cases).stdout


@pytest.mark.parametrize("number", (4, 5, 6))
def test_cli_rejects_explicit_resource_entries(memory_cases, number):
    replace(memory_cases["map"], "\n\n## A2\n", f"\n| 金{number} | ../tests/test_pipeline.py::test_run |\n\n## A2\n")
    result = run_map(memory_cases)
    assert result.returncode == 1
    assert f"A0 金{number} 资源测试自动生成" in result.stdout


@pytest.mark.parametrize(("old", "new", "error"), [
    ("预算函数：`../src/实现.py::budget`\n", "", "金5 缺少预算函数入口"),
    ("::budget`", "::absent`", "无法静态确认输入接口"),
    ("::budget`", "::Pipeline.run`", "预算函数须独立"),
    ("::budget`", "::budget`\n预算函数：`../src/实现.py::budget`", "预算函数 重复登记"),
])
def test_cli_rejects_incomplete_or_ambiguous_memory_bindings(memory_cases, old, new, error):
    replace(memory_cases["map"], old, new)
    result = run_map(memory_cases)
    assert result.returncode == 1
    assert error in result.stdout and "校验通过" not in result.stdout


@pytest.mark.parametrize(("signature", "error"), [
    ("x, /", "缺少 A 过程输入映射：配置 → config"),
    ("x, /, *, config, device=None", "多余输入：device"),
    ("x, /, *, setting", "缺少 A 过程输入映射：配置 → config"),
    ("x, /, *, config=None", "调用签名不一致"),
    ("x, *, config", "调用签名不一致"),
    ("x, /, *args, config", "输入无法静态确认"),
])
def test_cli_checks_budget_against_the_existing_input_mapping(memory_cases, signature, error):
    replace(memory_cases["source"], "def budget(x, /, *, config)", f"def budget({signature})")
    result = run_map(memory_cases)
    assert result.returncode == 1
    assert "A0 预算函数" in result.stdout and error in result.stdout


def test_cli_checks_nested_budget_fields_without_a_second_variable_table(memory_cases):
    replace(memory_cases["source"], "    enabled: bool\n    trace: bool", "    width: int")
    replace(memory_cases["source"], "budget(x, /, *, config)", "budget(x, /, *, config: Config)")
    replace(memory_cases["map"], "| 输入 | 配置 | config |", "| 输入 | 配置 | config.width |")
    assert run_map(memory_cases).stdout == "校验通过\n"
    other = "@dataclass\nclass Other:\n    height: int\n\ndef budget(x, /, *, config: Other)"
    replace(memory_cases["source"], "def budget(x, /, *, config: Config)", other)
    result = run_map(memory_cases)
    assert result.returncode == 1
    assert "缺少 A 过程输入映射：配置 → config.width" in result.stdout
    assert "多余输入：config.height" in result.stdout


def test_cli_compares_positional_order_even_when_both_input_sets_match(memory_cases):
    replace(memory_cases["source"], "run(self, x: int, /, *, config: Config)",
            "run(self, x: int, config: Config)")
    replace(memory_cases["source"], "budget(x, /, *, config)", "budget(config, x)")
    result = run_map(memory_cases)
    assert result.returncode == 1
    assert "调用签名不一致" in result.stdout


def test_cli_resolves_defaults_in_each_implementations_own_module(memory_cases):
    budget = memory_cases["source"].with_name("budget.py")
    replace(memory_cases["cases"], "Pipeline, budget", "Pipeline\nfrom src.budget import budget")
    budget.write_text("LIMIT = 4\ndef budget(x, /, *, config=LIMIT): return 8\n", encoding="utf-8")
    replace(memory_cases["map"], "实现.py::budget", "budget.py::budget")
    replace(memory_cases["source"], "@unknown.decorator\nclass Pipeline", "LIMIT = 4\n@unknown.decorator\nclass Pipeline")
    replace(memory_cases["source"], "run(self, x: int, /, *, config: Config)",
            "run(self, x: int, /, *, config: Config=LIMIT)")
    assert run_map(memory_cases).stdout == "校验通过\n"
    replace(budget, "LIMIT = 4", "LIMIT = 9")
    result = run_map(memory_cases)
    assert result.returncode == 1
    assert "调用签名不一致" in result.stdout


def test_cli_rejects_fixture_in_budget_slot(memory_cases):
    replace(memory_cases["source"], "def budget(", "import pytest\n@pytest.fixture\ndef budget(")
    result = run_map(memory_cases)
    assert result.returncode == 1
    assert "budget 是 pytest fixture，不能登记为预算函数" in result.stdout


def test_native_budget_with_matching_signature_requires_the_constructor_to_use_its_binding(memory_cases):
    budget = memory_cases["source"].with_name("budget.cpp")
    budget.write_text("int budget(int x, int config) { return 8; }\n", encoding="utf-8")
    replace(memory_cases["map"], "实现.py::budget", "budget.cpp::budget")
    replace(memory_cases["source"], "run(self, x: int, /, *, config: Config)",
            "run(self, x: int, config: Config)")
    assert "资源适配须同为" in run_map(memory_cases).stdout


def test_cli_rejects_budget_without_memory_touchstones(files):
    target = "函数：`../src/实现.py::Pipeline.run`"
    replace(files["map"], target, target + "\n预算函数：`../src/实现.py::setup`")
    result = run_map(files)
    assert result.returncode == 1
    assert "本 A 过程没有显存资源峰值试金石" in result.stdout


def test_cli_accepts_distinct_test_entries_using_a_shared_fixture(files):
    setup = "import pytest\n@pytest.fixture(scope='module')\ndef network(): return (1, 2)\n"
    replace(files["tests"], "def test_run():", setup + "def test_run(network):")
    replace(files["tests"], "def test_update():", "def test_update(network):")
    result = run_map(files)
    assert result.returncode == 0
    assert result.stdout == "校验通过\n"


@pytest.mark.parametrize(("imports", "decorator"), [
    ("import pytest", "pytest.fixture"),
    ("import pytest as pt", "pt.fixture(scope='module')"),
    ("from pytest import fixture as shared", "shared"),
])
def test_cli_rejects_fixture_registered_as_a_test(files, imports, decorator):
    replace(files["tests"], "def test_run():", f"{imports}\n@{decorator}\ndef test_run():")
    result = run_map(files)
    assert result.returncode == 1
    assert "test_run 是 pytest fixture，不能登记为测试入口" in result.stdout


def test_cli_rejects_duplicate_pair_after_normalizing_file_and_method(files):
    row = "| 金2 | `../tests/test_pipeline.py::TestPipeline::test_boundary` |"
    duplicate = row.replace("../tests/", "../tests/./").replace("TestPipeline::", "TestPipeline.")
    replace(files["map"], row, f"{row}\n{duplicate}")
    result = run_map(files)
    assert result.returncode == 1
    assert "金2 重复映射同一单元测试" in result.stdout


@pytest.mark.parametrize("target", [
    "../tests/missing.py::test_run",
    "../tests/test_pipeline.py::test_unknown",
    "../tests/test_pipeline.py::TestOther::test_boundary",
    "../tests/test_pipeline.py::helper",
    "../tests/test_pipeline.py::helper::test_nested",
])
def test_cli_checks_the_qualified_test_definition_without_importing_it(files, target):
    replace(files["map"], "../tests/test_pipeline.py::test_run", target)
    result = run_map(files)
    assert result.returncode == 1
    assert "A0 金1" in result.stdout and "无法静态确认单元测试" in result.stdout
    assert len(result.stdout.splitlines()) == 1
    assert result.stderr == ""


def test_cli_discovers_new_touchstone_in_nested_proposal_section(files):
    replace(files["proposal"], "#### 6.2.1 Setup（A2.1）", "#### 6.2.1 Setup（A2.1）\n- **金4**")
    result = run_map(files)
    assert result.returncode == 1
    assert result.stdout == "A2.1 金4 缺少单元测试映射\n"


def test_cli_rejects_test_table_before_variable_table(files):
    before, _, after = MAPPING.partition("## A2\n")
    header, variables, tests = before.rstrip().rsplit("\n\n", 2)
    files["map"].write_text(f"{header}\n\n{tests}\n\n{variables}\n\n## A2\n{after}", encoding="utf-8")
    result = run_map(files)
    assert result.returncode == 1
    assert "A0 缺少表头" in result.stdout


def test_cli_rejects_tables_merged_in_markdown(files):
    replace(files["map"], "valid |\n\n| 试金石", "valid |\n| 试金石")
    result = run_map(files)
    assert result.returncode == 1
    assert "两张映射表之间应有空行" in result.stdout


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
        ("| 输出 | 有效性 | valid |", "| 输出 | 有效性 | length |", "与 长度 → length"),
        ("| 输出 | 长度 | length |", "| 输出 | 长度 | absent |", "RunResult 未声明字段 absent"),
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
        ("x: int, /", "input_value: int, /", "A0 输入 输入值 → x：不匹配"),
        ("    valid: bool\n", "", "A0 输出 有效性 → valid"),
        ("config: Config", "config", "Pipeline.run 的 config 缺少参数注解"),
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
    replace(files["source"], "class SetupResult:\n    ready: bool", "class SetupResult:\n    pass")
    replace(files["source"], "return SetupResult(ready)", "return SetupResult()")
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
    make_native_setup(files)
    result = run_map(files)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == "校验通过\n"
    assert result.stderr == ""

    replace(files["map"], "| 输出 | 就绪 | return |", "| 输出 | 就绪 | unrelated |")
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
        ("*, config: Config)", "*, config: Config, trace: bool=False)",
         "A0 输入 — → trace：额外源码端口（无有效方案映射）"),
        ("    valid: bool\n", "    valid: bool\n    token: int\n", "A0 RunResult.token 未映射"),
        ("    ready: bool\n", "    ready: bool\n    token: int\n", "A2.1 SetupResult.token 未映射"),
        ("    result: list[int]\n", "    result: list[int]\n    changed: bool\n", "A2 UpdateResult.changed 未映射"),
    ],
)
def test_cli_rejects_extra_source_ports(files, original, replacement, extra):
    replace(files["source"], original, replacement)
    result = run_map(files)
    assert result.returncode == 1, result.stdout + result.stderr
    assert extra in result.stdout.splitlines()
    assert result.stderr == ""


def test_cli_reports_only_missing_and_extra_ports_in_mixed_mapping(files):
    replace(files["map"], "| 输入 | 配置 | config |\n", "")
    replace(files["source"], "*, config: Config)", "*, config: Config, trace: bool=False)")
    result = run_map(files)
    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stdout == (
        "A0 缺少输入映射：配置\n"
        "A0 输入 — → config：额外源码端口（无有效方案映射）\n"
        "A0 输入 — → trace：额外源码端口（无有效方案映射）\n"
    )
    assert result.stderr == ""


def test_cli_does_not_inspect_python_return_expressions(files):
    replace(files["source"], "return RunResult(length, valid)", "return make_result()")
    result = run_map(files)
    assert (result.returncode, result.stdout, result.stderr) == (0, "校验通过\n", "")


def test_cli_requires_python_dataclass_registration(files):
    replace(files["map"], "dataclass：`../src/实现.py::RunResult`\n", "")
    result = run_map(files)
    assert result.returncode == 1
    assert "A0 缺少 dataclass：相对源码路径::限定类名" in result.stdout
    assert result.stderr == ""


def test_cli_requires_python_field_header(files):
    replace(files["map"], "形参 / dataclass属性名称", "代码变量")
    result = run_map(files)
    assert result.returncode == 1
    assert "A0 映射表表头应为 方向 | 方案变量 | 形参 / dataclass属性名称" in result.stdout


def test_cli_checks_result_class_identity_even_when_fields_match(files):
    original = "class RunResult:\n    length: int\n    valid: bool"
    replacement = (
        "class RunResult:\n    length: int\n    valid: bool\n\n"
        "@dataclass\nclass OtherResult:\n    length: int\n    valid: bool"
    )
    replace(files["source"], original, replacement)
    replace(files["source"], "-> RunResult:", "-> OtherResult:")
    result = run_map(files)
    assert result.returncode == 1
    assert "A0" in result.stdout and "dataclass" in result.stdout
    assert result.stderr == ""


def test_cli_requires_typeguard_on_python_entry(files):
    replace(files["source"], "    @typechecked\n    async def run", "    async def run")
    result = run_map(files)
    assert result.returncode == 1
    assert "A0" in result.stdout and "typeguard" in result.stdout.lower()


def test_cli_accepts_typeguard_module_alias(files):
    source = files["source"].read_text(encoding="utf-8")
    source = source.replace("from typeguard import typechecked", "import typeguard as tg")
    source = source.replace("@typechecked", "@tg.typechecked")
    files["source"].write_text(source, encoding="utf-8")
    result = run_map(files)
    assert (result.returncode, result.stdout, result.stderr) == (0, "校验通过\n", "")


def test_cli_rejects_nested_python_output_selector(files):
    replace(files["map"], "| 输出 | 就绪 | ready |", "| 输出 | 就绪 | result.ready |")
    result = run_map(files)
    assert result.returncode == 1
    assert "A2.1 输出 就绪 → result.ready：不匹配" in result.stdout
    assert "顶层裸字段名" in result.stdout


def test_cli_names_the_registered_class_for_an_unmapped_field(files):
    replace(files["map"], "| 输出 | 就绪 | ready |", "| 输出 | 就绪 | internal |")
    result = run_map(files)
    assert result.returncode == 1
    assert "SetupResult 未声明字段 internal" in result.stdout
    assert "A2.1 SetupResult.ready 未映射" in result.stdout


def test_cli_unresolved_direction_leaves_other_corresponding_ports_silent(files):
    replace(files["source"], "*, config: Config)", "*extra: object, config: Config)")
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
    assert "A2 输出 结果 → result：不匹配（函数未定位" in result.stdout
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
    replace(files["map"], "| 输入 | 配置 | config |", "| 输入 | 配置 | config.enabled |")
    result = run_map(files)
    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stdout == "A0 输入 — → config.trace：额外源码端口（无有效方案映射）\n"
    assert result.stderr == ""


def test_cli_does_not_resolve_output_from_constructor_expression(files):
    replace(files["source"], "return SetupResult(ready)", "return Status(ready)")
    result = run_map(files)
    assert (result.returncode, result.stdout, result.stderr) == (0, "校验通过\n", "")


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
    make_native_setup(files)
    result = run_map(files)
    assert result.returncode == 1, result.stdout + result.stderr
    assert message in result.stdout


@pytest.fixture
def cpp(memory_cases):
    files = memory_cases
    source = files["source"].with_name("pipeline.cpp")
    tests = files["tests"].with_name("pipeline_tests.cpp")
    header = source.with_suffix(".hpp")
    header.write_text("""namespace demo {
using Number = long;
Number run(Number& x, const Number& config);
long budget(const Number& x, const Number& config);
Number other(Number& x, const Number& config);
long wrong(const Number& x, const Number& config);
}
""", encoding="utf-8")
    source.write_text("""#include "pipeline.hpp"
namespace demo {
Number run(Number& x, const Number& config) { x += config; return x; }
long budget(const Number& x, const Number& config) { return x + config; }
}
namespace other { long run(long x) { return x; } }
""", encoding="utf-8")
    for name in ("resource_touchstone.hpp", "resource_touchstone.h"):
        tests.with_name(name).write_bytes((SCRIPT.parents[1] / "resource_touchstone/include" / name).read_bytes())
    tests.write_text("""#include "../src/pipeline.hpp"
#include "resource_touchstone.hpp"
struct DemoCase {
    using Entry = decltype(&demo::run);
    using Budget = decltype(&demo::budget);
    static uint64_t reserve(Budget, bool);
    static std::vector<std::string> command();
    static resource::Counts recount();
};
using ResourceTouchstone = resource::ResourceTouchstone<DemoCase>;
#include "pipeline_tests.resources.inc"
""", encoding="utf-8")
    mapping = files["map"]
    text = mapping.read_text(encoding="utf-8")
    replace(mapping, text[text.index("函数："):text.index("|---|")], """函数：../src/pipeline.cpp::demo::run
预算函数：../src/pipeline.cpp::demo::budget
资源适配：../tests/pipeline_tests.cpp

| 方向 | 方案变量 | 代码变量 |
""")
    replace(mapping, "| 长度 | length |", "| 长度 | x |")
    replace(mapping, "| 有效性 | valid |", "| 有效性 | return |")
    return {**files, "cpp": source, "header": header, "cases": tests}


def test_cpp_binds_distinct_declarations_and_definitions_without_linking(cpp):
    result = run_map(cpp)
    assert (result.returncode, result.stdout, result.stderr) == (0, "校验通过\n", "")


def test_cpp_generated_include_tracks_proposal(cpp):
    output = cpp["cases"].with_suffix(".resources.inc")
    output.write_bytes(b"not C++")
    assert run_map(cpp).returncode == 0
    text = output.read_text(encoding="utf-8")
    assert "demo::run, demo::budget," in text and "77594653ULL" in text
    assert "void test_t4_minimum_memory()" in text
    assert text.index("assert_maximum_budget") < text.index("assert_upper") < text.index("assert_lower")
    assert text.count("RESOURCE.assert_") == 6


def test_cpp_rejects_an_inline_copy_of_the_generated_tests(cpp):
    assert run_map(cpp).returncode == 0
    generated = cpp["cases"].with_suffix(".resources.inc")
    replace(cpp["cases"], '#include "pipeline_tests.resources.inc"', generated.read_text(encoding="utf-8"))
    generated.unlink()
    assert "须包含生成文件" in run_map(cpp).stdout
    assert not generated.exists()


def test_cpp_rejects_local_substitute_even_with_the_public_header_included(cpp):
    replace(cpp["cases"], "using ResourceTouchstone = resource::ResourceTouchstone<DemoCase>;", """
struct ResourceTouchstone {
    DemoCase::Entry entry;
    DemoCase::Budget budget;
    uint64_t minimum, maximum;
    const char* error;
    resource::Counts counts;
    void assert_minimum_budget() const {}
    void assert_minimum() const {}
    void assert_maximum_budget() const {}
    void assert_upper() const {}
    void assert_lower() const {}
    void assert_compute() const {}
};""")
    result = run_map(cpp)
    assert result.returncode == 1
    assert "须来自公共头文件" in result.stdout


def test_cpp_rejects_empty_assertions_in_copied_helper(cpp):
    header = cpp["cases"].with_name("resource_touchstone.hpp")
    altered, count = re.subn(rb"(void assert_\w+\(\) const )\{[^{}]+\}", rb"\1{}", header.read_bytes())
    assert count == 6
    header.write_bytes(altered)
    result = run_map(cpp)
    assert result.returncode == 1
    assert "resource_touchstone.hpp" in result.stdout and "字节不同" in result.stdout


def test_cpp_rejects_changed_c_header(cpp):
    header = cpp["cases"].with_name("resource_touchstone.h")
    header.write_bytes(header.read_bytes() + b"\n")
    result = run_map(cpp)
    assert result.returncode == 1
    assert "resource_touchstone.h" in result.stdout and "字节不同" in result.stdout


def test_cpp_rejects_local_assertion_specialization(cpp):
    replace(cpp["cases"], '#include "pipeline_tests.resources.inc"', """
template<> void resource::ResourceTouchstone<DemoCase>::assert_compute() const {}
#include "pipeline_tests.resources.inc"\n""")
    result = run_map(cpp)
    assert result.returncode == 1
    assert "assert_compute 须来自公共头文件" in result.stdout


def test_cpp_requires_the_same_source_declaration_even_with_the_same_qualified_name(cpp):
    cpp["cases"].with_name("copy.hpp").write_bytes(cpp["header"].read_bytes())
    replace(cpp["cases"], "../src/pipeline.hpp", "copy.hpp")
    assert "entry 与登记的源码入口不符" in run_map(cpp).stdout


@pytest.mark.parametrize("role,before,after,diagnostic", [
    ("map", "cpp::demo::run", "cpp::missing::run", "找到 0 个"),
    ("cpp", "namespace demo {", "namespace demo { long run() { return 0; }", "找到 2 个"),
    ("map", "| 长度 | x |", "| 长度 | config |", "输出 长度 → config"),
    ("map", "| 有效性 | return |", "| 有效性 | return.missing |", "输出 有效性 → return.missing"),
    ("cpp", "const Number& config) { return", "const Number& config = 1) { return", "调用签名不一致"),
    ("cases", '#include "pipeline_tests.resources.inc"', '', '唯一直接构造'),
    ("cases", 'using ResourceTouchstone =', 'using Other =', '解析失败'),
])
def test_cpp_resource_registration_and_body_are_checked(cpp, role, before, after, diagnostic):
    replace(cpp[role], before, after)
    result = run_map(cpp)
    assert result.returncode == 1
    assert diagnostic in result.stdout


@pytest.mark.parametrize("before,after,diagnostic", [
    ("run(Number& x", "run(Number x", "输出 长度 → x"),
    ("run(Number& x, const Number& config)", "run(Number& x, Number& config)", "输出 — → config"),
    ("long budget(", "double budget(", "只返回整数字节数"),
    ("budget(const Number& x", "budget(Number& x", "不得写回形参"),
    ("budget(const Number& x", "budget(const int& x", "调用签名不一致"),
    ("budget(const Number& x, const Number& config)", "budget(const Number& config, const Number& x)",
     "调用签名不一致"),
])
def test_cpp_checks_read_write_and_budget_types(cpp, before, after, diagnostic):
    for role in ("header", "cpp"):
        replace(cpp[role], before, after)
    result = run_map(cpp)
    assert result.returncode == 1
    assert diagnostic in result.stdout


def test_cpp_write_only_reference_and_named_result_fields(tmp_path):
    from scripts._internal.implementation.check import inspect_source

    path = tmp_path / "outputs.cpp"
    path.write_text("""struct Pair { int first, second; };
Pair update(const int& size, int& out) { out = size; return {size, out}; }
void reset(int& out) { out = 0; }
""", encoding="utf-8")
    sources = {}
    update = inspect_source(path, "update", {"输出": {("return", "first")}}, sources)
    assert update.ports == {"输入": {("size",)}, "输出": {("out",), ("return", "first"), ("return", "second")}}
    reset = inspect_source(path, "reset", {}, sources)
    assert reset.ports == {"输入": set(), "输出": {("out",)}}


def test_cpp_does_not_guess_pointer_directions(tmp_path):
    from scripts._internal.implementation.check import inspect_source

    path = tmp_path / "opaque.cpp"
    path.write_text("int* pick(int* x) { return x; }", encoding="utf-8")
    interface = inspect_source(path, "pick", {}, {})
    assert interface.unresolved["输入"] and interface.unresolved["输出"]


@pytest.fixture
def csharp_tests(files):
    tests = files["tests"].with_name("PipelineTests.cs")
    tests.write_text("""using Xunit;
namespace Demo;
public class PipelineTests {
    [Fact] public void Check() => Assert.True(true);
}
""", encoding="utf-8")
    replace(files["map"], "../tests/test_pipeline.py::test_run", "../tests/PipelineTests.cs::PipelineTests::Check")
    return tests


@pytest.fixture
def csharp(files, csharp_tests):
    source = files["source"].with_name("Pipeline.cs")
    source.write_text("""using System;
using System.Collections.Generic;
namespace Demo;
class Other { public void Run() {} }
class Pipeline {
    // int Run(int fake) => fake;
    const string Text = "void Run() {}";
    public static (int length, bool valid) Run(
        int x, in Dictionary<string, int[]> config) => (x, true);
    public void Update(ref int result, int value) { result += value; }
}
""", encoding="utf-8")
    mapping = files["map"]
    replace(mapping, "实现.py::Pipeline.run", "Pipeline.cs::Demo.Pipeline.Run")
    replace(mapping, "实现.py`::`update", "Pipeline.cs::Pipeline.Update")
    for result in ("Run", "Update"):
        replace(mapping, f"dataclass：`../src/实现.py::{result}Result`\n", "")
        replace(mapping, "形参 / dataclass属性名称", "代码变量")
    replace(mapping, "| 长度 | length |", "| 长度 | return.length |")
    replace(mapping, "| 有效性 | valid |", "| 有效性 | return.valid |")
    replace(mapping, "| 缓冲区 | out |", "| 缓冲区 | result |")
    return source


def test_csharp_directions_and_test_location(files, csharp):
    assert run_map(files).stdout == "校验通过\n"
    replace(csharp, "ref int result, int value", "out int result, int value")
    replace(csharp, "result += value", "result = value")
    replace(files["map"], "PipelineTests::Check", "Other::Check")
    result = run_map(files)
    assert result.returncode == 1
    assert "A2 输入 缓冲区 → result" in result.stdout
    assert "A2 输出" not in result.stdout
    assert "函数 Other.Check 应有一个可定位的源码定义，找到 0 个" in result.stdout


@pytest.mark.parametrize("entry", [
    "[global::Xunit.FactAttribute] public void Check() {}",
    "[Theory, InlineData(1)] public void Check(int n) {}",
    "[method: N.Test] public void Check() {}",
    "[N.TestCase(1)] public void Check(int n) {}",
    "[N.TestCaseSource(nameof(Data))] public void Check(int n) {}",
    "[Case] public void Check() {}",
    "[Example] public void Check() {}",
    "[M.DataTestMethod, M.DataRow(1)] public void Check(int n) {}",
])
def test_csharp_recognizes_test_attributes_and_aliases(files, csharp_tests, entry):
    from scripts._internal.implementation.check import check_map

    replace(csharp_tests, "namespace Demo;", """using N = NUnit.Framework;
using M = Microsoft.VisualStudio.TestTools.UnitTesting;
using Case = global::Microsoft.VisualStudio.TestTools.UnitTesting.TestMethodAttribute;
using ExampleAttribute = Xunit.FactAttribute;
namespace Demo;
[M.TestClass]""")
    replace(csharp_tests, "[Fact] public void Check() => Assert.True(true);", entry)
    assert check_map(files["map"]) == []


@pytest.mark.parametrize(("entry", "error"), [
    ("private void Check() {}", "缺少可识别"),
    ("public void Check() => throw new System.Exception();", "缺少可识别"),
    ('/* [Fact] */ public void Check() { var text = "[Test]"; }', "缺少可识别"),
    ("[Other.Fact] public void Check() {}", "缺少可识别"),
    ("[return: Fact] public int Check() => 0;", "缺少可识别"),
    ("[SetUp, Test] public void Check() {}", "初始化或清理"),
    ("[TestCleanup] public void Check() {}", "初始化或清理"),
    ("[TestMethod] public void Check() {}", "缺少 [TestClass]"),
    ("[Fact] private void Check() {}", "访问级别"),
    ("[Fact] public void Check(int n) {}", "不能有形参"),
    ("[Test] public void Check() {} public void Check(int n) {}", "找到 2 个"),
    ("public void Helper() { [Fact] void Check() {} }", "找到 0 个"),
])
def test_csharp_rejects_non_test_entries(files, csharp_tests, entry, error):
    from scripts._internal.implementation.check import check_map

    replace(csharp_tests, "[Fact] public void Check() => Assert.True(true);", entry)
    errors = check_map(files["map"])
    assert len(errors) == 1 and "A0 金1" in errors[0] and error in errors[0]


@pytest.mark.parametrize(("modifiers", "error"), [
    ("internal", None), ("protected internal", "访问级别"), ("public static", "实例方法"),
])
def test_mstest_entry_modifiers(files, csharp_tests, modifiers, error):
    from scripts._internal.implementation.check import check_map

    replace(csharp_tests, "using Xunit;", "using Microsoft.VisualStudio.TestTools.UnitTesting;")
    replace(csharp_tests, "public class", "[TestClass] public class")
    replace(csharp_tests, "[Fact] public void Check() => Assert.True(true);", f"[TestMethod] {modifiers} void Check() {{}}")
    errors = check_map(files["map"])
    if error is None:
        assert errors == []
    else:
        assert len(errors) == 1 and error in errors[0]


def test_csharp_test_requires_owner_and_matching_file(files, csharp, csharp_tests):
    from scripts._internal.implementation.check import check_map

    replace(files["map"], "PipelineTests::Check", "Check")
    assert any("类名和方法名" in error for error in check_map(files["map"]))
    csharp_tests.rename(csharp_tests.with_name("OtherTests.cs"))
    replace(files["map"], "PipelineTests.cs::Check", "OtherTests.cs::PipelineTests::Check")
    assert any("应为 PipelineTests.cs" in error for error in check_map(files["map"]))


def test_csharp_qualified_names_cannot_reuse_the_same_test(files, csharp_tests):
    from scripts._internal.implementation.check import check_map

    replace(files["map"], "../tests/test_pipeline.py::test_update", "../tests/PipelineTests.cs::Demo.PipelineTests.Check")
    assert any("测试入口已登记给 金1" in error for error in check_map(files["map"]))


@pytest.fixture
def cs_resources(memory_cases, csharp):
    cases = csharp.with_name("PipelineCases.cs")
    replace(csharp, "class Pipeline {", """class Pipeline {
    public static ulong Budget(int x, in Dictionary<string, int[]> config) => 0;
""")
    replace(memory_cases["map"], "实现.py::budget", "Pipeline.cs::Demo.Pipeline.Budget")
    replace(memory_cases["map"], "../tests/resource_cases.py", "../src/PipelineCases.cs")
    cases.write_text("""namespace Demo;
public static class PipelineCases {
    public static string[] Command() => [];
    public static ulong MinimumBudget(BudgetFn fn) => fn(1, new());
    public static ulong MaximumBudget(BudgetFn fn) => fn(2, new());
    public static (ulong, ulong, ulong) Recount() => (3, 0, 4);
    public static int Measure(string phase, Entry fn) => 0;
}
""", encoding="utf-8")
    return {**memory_cases, "cs": csharp, "adapter": cases}


def test_csharp_generates_three_resource_tests(cs_resources):
    result = run_map(cs_resources)
    assert result.returncode == 0, result.stdout
    text = cs_resources["adapter"].with_suffix(".g.cs").read_text(encoding="utf-8")
    assert "Cases.Measure(phase, global::Demo.Pipeline.Run)" in text
    assert "Cases.MinimumBudget(global::Demo.Pipeline.Budget), 58UL" in text
    assert "Cases.MaximumBudget(global::Demo.Pipeline.Budget), 77594653UL" in text
    assert '"CUDA错误2"' in text and "(3UL, 0UL, 4UL)" in text
    assert text.count("Xunit.Fact") == 3
    assert text.index("AssertMaximumBudget") < text.index("AssertUpper") < text.index("AssertLower")


@pytest.mark.parametrize("role,before,after,diagnostic", [
    ("adapter", "Recount()", "Recount(int x)", "Recount 须为"),
    ("adapter", "static int Measure", "int Measure", "Measure 须为"),
    ("adapter", "public static int Measure", "private static int Measure", "Measure 须为"),
    ("cs", "ulong Budget", "double Budget", "预算返回 ulong"),
    ("cs", "Budget(int x", "Budget(ref int x", "不得写回形参"),
    ("cs", "Budget(int x", "Budget(long x", "输入类型"),
])
def test_csharp_rejects_invalid_resources(cs_resources, role, before, after, diagnostic):
    replace(cs_resources[role], before, after)
    assert diagnostic in run_map(cs_resources).stdout
    assert not cs_resources["adapter"].with_suffix(".g.cs").exists()


def test_csharp_rejects_overloads_and_missing_ports(files, csharp):
    replace(csharp, "int length", "int size")
    replace(csharp, "int x,", "int x, int extra,")
    result = run_map(files)
    assert "A0 输出 长度 → return.length" in result.stdout
    assert "A0 输出 — → return.size" in result.stdout
    assert "A0 输入 — → extra" in result.stdout
    replace(csharp, "class Pipeline {", "class Pipeline { void Run() {}")
    assert "函数 Demo.Pipeline.Run 应有一个可定位的源码定义，找到 2 个" in run_map(files).stdout


def test_csharp_same_line_methods_and_budget_signature(csharp):
    from scripts._internal.implementation.check import input_signature, inspect_source

    text = """class Solver {
    public int Size(int x, int y = 2) => x + y; public void Reset() {}
}"""
    csharp.write_text(text, encoding="utf-8")
    sources = {}
    size = inspect_source(csharp, "Solver.Size", {}, sources)
    reset = inspect_source(csharp, "Solver.Reset", {}, sources)
    assert size.line == reset.line and size.column != reset.column
    assert size.ports == {"输入": {("x",), ("y",)}, "输出": {("return",)}}
    assert reset.ports == {"输入": set(), "输出": set()}
    assert input_signature(csharp, "Solver.Size", text, size.ports["输入"], native_call=True) == [
        ("仅位置", "x", None), ("仅位置", "y", "2"),
    ]
