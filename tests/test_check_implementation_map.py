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

| 变量 | 符号 | 语义 |
|---|---|---|
| 输入值 | x | 给定 |
| 配置 | cfg | 给定 |

**输出变量表**

| 变量 | 符号 | 语义 |
|---|---|---|
| 长度 | length | 计算结果 |
| 有效性 | valid | 判定结果 |

**中间变量表**

| 变量 | 符号 | 语义 |
|---|---|---|
| 临时量 | t | 不参与映射 |

```text
Algorithm A0: Run(x, cfg)
```

### 5.2 Update（A2）

**输入变量表**

| 变量 | 符号 | 语义说明 |
|---|---|---|
| 缓冲区 | out | 输入 |
| 新值 | x | 输入 |

**输出变量表**

| 变量 | 符号 | 语义说明 |
|---|---|---|
| 更新后缓冲区 | out | 写回 |

#### 5.2.1 Setup（A2.1）

**输入变量表**

无

**输出变量表**

| 变量 | 符号 | 语义说明 |
|---|---|---|
| 就绪 | ready | 运行状态 |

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
    assert "3 个子过程，4 个输入，4 个输出" in result.stdout


@pytest.mark.parametrize(
    ("original", "replacement", "diagnostic"),
    [
        ("## A2.1 Setup", "## A2 Setup", "重复定义 A2 小节"),
        ("## A2.1 Setup", "## A2.2 Setup", "缺少 A2.1 小节"),
        ("## A2.1 Setup", "## A9 Setup", "A9 不在方案第五章中"),
        ("## A2.1 Setup", "### A2.1 Setup", "A2 函数行后应只有一张"),
        ("| 输出 | 就绪 | ready |", "", "A2.1 缺少输出映射：就绪"),
        ("| 输入 | 配置 | config |", "| 输出 | 配置 | config |", "A0 缺少输入映射：配置"),
        ("| 输入 | 配置 | config |", "| 输入 | 临时量 | config |", "A0 多余的输入映射：临时量"),
        ("| 输入 | 配置 | config |", "| 输入 | 输入值 | config |", "A0 输入 输入值 重复映射"),
        ("| 输入 | 配置 | config |", "| 输入 | 配置 | |", "A0 输入 配置 的方案变量和代码变量"),
        ("| 输入 | 配置 | config |", "| 输入 | 配置 | x |", "A0 输入 配置 → x：与 输入值"),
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
    replace(files["proposal"], "| 配置 | cfg | 给定 |", "| 配置 | cfg | 给定 |\n| 新输入 | g | 给定 |")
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
    replace(files["proposal"], "| 变量 | 符号 | 语义说明 |\n|---|---|---|\n| 就绪 | ready | 运行状态 |", "无")
    replace(files["map"], "| 输出 | 就绪 | ready |", "")
    replace(files["source"], 'result = {"ready": True}\n    return result', "pass")
    result = run_map(files)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "3 个输出" in result.stdout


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

    replace(files["map"], "| 输出 | 就绪 | ready |", "| 输出 | 就绪 | unrelated |")
    result = run_map(files)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "A2.1 输出 就绪 → unrelated" in result.stdout

    replace(native, "bool setup() {\n    bool ready = true;\n    return ready;\n}\n", "")
    result = run_map(files)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "函数 setup 应有一个可定位的源码定义，找到 0 个" in result.stdout
