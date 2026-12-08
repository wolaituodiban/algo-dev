from pathlib import Path
import shlex
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_interface.py"
EXAMPLES = [
    ROOT / "examples" / "docs" / "shortest-path-verifier-interface.md",
    ROOT / "examples" / "docs" / "shortest-path-solver-interface.md",
]
VALID_CLI = '''import argparse

parser = argparse.ArgumentParser()
subparsers = parser.add_subparsers(dest="command", required=True)
verify = subparsers.add_parser("verify")
verify.add_argument("--input", required=True)
verify.add_argument("--verbose", action="store_true")
args = parser.parse_args()
'''
VALID_PROPOSAL = """# 示例验证器方案

## 5. 工程化逻辑

```text
Algorithm A0: EvaluatePath()
Algorithm A1: HasDuplicatePrefix()
```

## 6. 此处故意不满足完整方案结构

仍然只允许接口检查器读取第五章声明。
"""
VALID_DOCUMENT = """# 《示例》验证器接口文档

## 1. 接口

```text
python __SCRIPT__ verify --input <输入文件> [--verbose]
```

|参数|必填|含义|
|---|---|---|
|`--input`|是|输入文件|
|`--verbose`|否|启用详细信息|

## 2. 输入

输入。

## 3. 输出文件

result.json（JSON）记录目标值与逐约束结果。

## 4. 最小输入输出示例

示例。

## 5. 标准流与退出码

《验证器方案》：proposal.md

|来源|事件|流|格式|内容|频率|
|---|---|---|---|---|---|
|CLI|全部调用|stdin|无|—|0 条|
|CLI|结束|stdout|无|—|0 条|
|A0 EvaluatePath|全部调用|—|无|—|0 条|
|A1 HasDuplicatePrefix|全部调用|—|无|—|0 条|
"""


def run_cli(*paths, cwd=ROOT):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *(str(path) for path in paths)],
        cwd=cwd,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )


def prepare_case(tmp_path, document=VALID_DOCUMENT, cli=VALID_CLI, proposal=VALID_PROPOSAL):
    cli_path = tmp_path / "command.py"
    cli_path.write_text(cli, encoding="utf-8")
    (tmp_path / "proposal.md").write_text(proposal, encoding="utf-8")
    path = tmp_path / "interface.md"
    command = shlex.quote(cli_path.as_posix())
    path.write_text(document.replace("__SCRIPT__", command), encoding="utf-8", newline="\n")
    return path


def run_check(tmp_path, document=VALID_DOCUMENT, cli=VALID_CLI, proposal=VALID_PROPOSAL):
    path = prepare_case(tmp_path, document, cli, proposal)
    return run_cli(path)


def test_valid_synthetic_document_passes(tmp_path):
    result = run_check(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.startswith("OK ")
    assert result.stderr == ""


@pytest.mark.parametrize("example", EXAMPLES)
def test_bundled_examples_pass(example):
    result = run_cli(example)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == f"OK {example}\n"


def test_cli_checks_multiple_documents_and_combines_status(tmp_path):
    valid = prepare_case(tmp_path)
    invalid = tmp_path / "invalid.md"
    invalid.write_text(VALID_DOCUMENT + "\n## 6. 额外章节\n", encoding="utf-8")
    result = run_cli(valid, invalid)
    assert result.returncode == 1
    assert f"OK {valid}" in result.stdout
    assert "EXTRA" in result.stdout


def test_cli_reports_read_errors(tmp_path):
    result = run_cli(tmp_path / "missing.md")
    assert result.returncode == 2
    assert "ERROR" in result.stdout


def test_all_overlong_lines_are_reported(tmp_path):
    document = VALID_DOCUMENT.replace("输入。", "输入。" + " " * 300, 1)
    document = document.replace("逐约束结果。", "逐约束结果。" + " " * 300, 1)
    result = run_check(tmp_path, document)
    assert result.returncode == 1
    diagnostics = [line for line in result.stdout.splitlines() if "LINE_LENGTH" in line]
    assert len(diagnostics) == 2


@pytest.mark.parametrize(("suffix", "expected"), [("a", 0), ("ab", 1)])
def test_line_length_boundary_uses_utf8_bytes(suffix, expected, tmp_path):
    document = VALID_DOCUMENT.replace("输入。", "甲" * 85 + suffix, 1)
    result = run_check(tmp_path, document)
    assert result.returncode == expected, result.stdout
    assert ("LINE_LENGTH" in result.stdout) == (expected == 1)


def test_crlf_is_not_counted_toward_line_length(tmp_path):
    document = VALID_DOCUMENT.replace("输入。", "甲" * 85 + "a", 1)
    path = prepare_case(tmp_path, document)
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    result = run_cli(path)
    assert result.returncode == 0, result.stdout


@pytest.mark.parametrize("preamble", [
    "说明。\n# 《示例》验证器接口文档",
    "# 《示例》验证器接口文档\n\n说明。",
    "# 《示例》验证器接口文档\n# 另一个标题",
    "",
])
def test_preamble_contains_exactly_one_title(preamble, tmp_path):
    document = preamble + VALID_DOCUMENT.split("\n", 1)[1]
    result = run_check(tmp_path, document)
    assert result.returncode == 1
    assert "PREAMBLE" in result.stdout


def test_title_determines_exactly_one_interface_kind(tmp_path):
    document = VALID_DOCUMENT.replace("验证器接口文档", "验证器与求解器接口文档", 1)
    result = run_check(tmp_path, document)
    assert result.returncode == 1
    assert "TITLE" in result.stdout


@pytest.mark.parametrize(("original", "replacement", "code"), [
    ("## 1. 接口", "## 1. 命令", "MISSING"),
    ("## 3. 输出文件", "### 3. 输出文件", "MISSING"),
    ("## 3. 输出文件", "## 3. 输出", "EXTRA"),
    ("## 4. 最小输入输出示例", "## 3. 输出文件", "EXTRA"),
    ("## 4. 最小输入输出示例", "## 6. 额外章节", "EXTRA"),
])
def test_chapter_whitelist_is_closed(original, replacement, code, tmp_path):
    document = VALID_DOCUMENT.replace(original, replacement, 1)
    result = run_check(tmp_path, document)
    assert result.returncode == 1
    assert code in result.stdout


def test_missing_chapter_does_not_hide_locatable_interface_errors(tmp_path):
    document = VALID_DOCUMENT.replace("```text", "```python", 1)
    document = document[:document.index("## 5. 标准流与退出码")]
    result = run_check(tmp_path, document)
    assert result.returncode == 1
    for code in ("MISSING", "ORDER", "INTERFACE_CONTENT"):
        assert code in result.stdout


def test_reordered_chapters_still_check_cli_and_algorithms(tmp_path):
    document = VALID_DOCUMENT.replace(" [--verbose]", "", 1)
    document = document.replace("A0 EvaluatePath", "A9 EvaluatePath", 1)
    document = document.replace("## 3. 输出文件", "## 临时", 1)
    document = document.replace("## 4. 最小输入输出示例", "## 3. 输出文件", 1)
    document = document.replace("## 临时", "## 4. 最小输入输出示例", 1)
    result = run_check(tmp_path, document)
    assert result.returncode == 1
    for code in ("ORDER", "CLI_COMMAND", "ALGORITHM_UNKNOWN"):
        assert code in result.stdout


def test_extra_chapter_does_not_hide_locatable_content_errors(tmp_path):
    document = VALID_DOCUMENT.replace("```text", "```python", 1)
    document = document.replace("A0 EvaluatePath", "A9 EvaluatePath", 1)
    document = document.replace(
        "## 2. 输入", "## 6. 额外章节\n\n额外。\n\n## 2. 输入", 1,
    )
    result = run_check(tmp_path, document)
    assert result.returncode == 1
    for code in ("EXTRA", "INTERFACE_CONTENT", "ALGORITHM_UNKNOWN"):
        assert code in result.stdout


def test_duplicate_chapters_are_checked_in_their_own_segments(tmp_path):
    fifth = VALID_DOCUMENT[VALID_DOCUMENT.index("## 5. 标准流与退出码"):]
    duplicate_fifth = fifth.replace("A0 EvaluatePath", "A9 EvaluatePath", 1)
    document = VALID_DOCUMENT + "\n## 1. 接口\n\n重复章散文。\n\n" + duplicate_fifth
    result = run_check(tmp_path, document)
    assert result.returncode == 1
    for code in ("EXTRA", "INTERFACE_CONTENT", "ALGORITHM_UNKNOWN"):
        assert code in result.stdout


def test_chapter_order_is_fixed(tmp_path):
    document = VALID_DOCUMENT.replace("## 3. 输出文件", "## 临时", 1)
    document = document.replace("## 4. 最小输入输出示例", "## 3. 输出文件", 1)
    document = document.replace("## 临时", "## 4. 最小输入输出示例", 1)
    result = run_check(tmp_path, document)
    assert result.returncode == 1
    assert "ORDER" in result.stdout


@pytest.mark.parametrize("inner_fence", ["```", "````text"])
def test_fenced_heading_is_not_a_chapter(inner_fence, tmp_path):
    block = f"````text\n{inner_fence}\n## 6. 虚假章节\n{inner_fence}\n````"
    document = VALID_DOCUMENT.replace("输入。", "输入。\n\n" + block, 1)
    result = run_check(tmp_path, document)
    assert result.returncode == 0, result.stdout


@pytest.mark.parametrize("addition", [
    "表前说明。",
    "### 额外小节",
    "- 额外列表",
])
def test_interface_rejects_prose_and_extra_blocks(addition, tmp_path):
    document = VALID_DOCUMENT.replace("```text", addition + "\n\n```text", 1)
    result = run_check(tmp_path, document)
    assert result.returncode == 1
    assert "INTERFACE_CONTENT" in result.stdout


def test_interface_rejects_second_cli_fence(tmp_path):
    document = VALID_DOCUMENT.replace(
        "\n|参数|", "\n```text\npython other.py\n```\n\n|参数|", 1,
    )
    result = run_check(tmp_path, document)
    assert result.returncode == 1
    assert "INTERFACE_CONTENT" in result.stdout


def test_interface_rejects_second_parameter_table(tmp_path):
    document = VALID_DOCUMENT.replace(
        "\n## 2. 输入", "\n|参数|必填|含义|\n|---|---|---|\n|`--x`|否|额外|\n\n## 2. 输入", 1,
    )
    result = run_check(tmp_path, document)
    assert result.returncode == 1
    assert "INTERFACE_CONTENT" in result.stdout


@pytest.mark.parametrize(("original", "replacement", "code"), [
    ("|参数|必填|含义|", "|名称|必填|含义|", "PARAMETER_HEADER"),
    ("|参数|必填|含义|", "|参数|必填|", "PARAMETER_HEADER"),
    ("|---|---|---|", "|---|---|", "PARAMETER_SEPARATOR"),
    ("|`--verbose`|否|启用详细信息|", "| |否|空参数|", "PARAMETER_ROW"),
    ("|`--verbose`|否|启用详细信息|", "|`--verbose`|也许|启用详细信息|", "PARAMETER_REQUIRED"),
])
def test_parameter_table_schema_is_exact(original, replacement, code, tmp_path):
    document = VALID_DOCUMENT.replace(original, replacement, 1)
    result = run_check(tmp_path, document)
    assert result.returncode == 1
    assert code in result.stdout


def test_parameter_table_requires_data_rows(tmp_path):
    document = VALID_DOCUMENT.replace(
        "|`--input`|是|输入文件|\n|`--verbose`|否|启用详细信息|\n", "", 1,
    )
    result = run_check(tmp_path, document)
    assert result.returncode == 1
    assert "PARAMETER_TABLE" in result.stdout


def test_document_command_and_parameter_table_are_bidirectional(tmp_path):
    document = VALID_DOCUMENT.replace(" [--verbose]", "", 1)
    result = run_check(tmp_path, document)
    assert result.returncode == 1
    assert "CLI_COMMAND" in result.stdout


def test_document_command_requiredness_matches_table(tmp_path):
    document = VALID_DOCUMENT.replace("[--verbose]", "--verbose", 1)
    result = run_check(tmp_path, document)
    assert result.returncode == 1
    assert "CLI_REQUIRED" in result.stdout


@pytest.mark.parametrize("row", [
    "",
    "|`--extra`|否|文档多余参数|\n",
])
def test_document_table_missing_and_extra_options(row, tmp_path):
    document = VALID_DOCUMENT.replace("|`--verbose`|否|启用详细信息|\n", row, 1)
    result = run_check(tmp_path, document)
    assert result.returncode == 1
    assert "CLI_PARAMETERS" in result.stdout


def test_document_requiredness_flip_is_rejected(tmp_path):
    document = VALID_DOCUMENT.replace("|`--verbose`|否|", "|`--verbose`|是|", 1)
    result = run_check(tmp_path, document)
    assert result.returncode == 1
    assert "CLI_REQUIRED" in result.stdout


def test_actual_cli_missing_option_is_rejected(tmp_path):
    cli = VALID_CLI.replace('verify.add_argument("--verbose", action="store_true")\n', "")
    result = run_check(tmp_path, cli=cli)
    assert result.returncode == 1
    assert "CLI_PARAMETERS" in result.stdout


def test_actual_cli_extra_option_is_rejected(tmp_path):
    cli = VALID_CLI.replace(
        'verify.add_argument("--verbose", action="store_true")',
        'verify.add_argument("--verbose", action="store_true")\n'
        'verify.add_argument("--extra", action="store_true")',
    )
    result = run_check(tmp_path, cli=cli)
    assert result.returncode == 1
    assert "CLI_PARAMETERS" in result.stdout


def test_actual_cli_requiredness_flip_is_rejected(tmp_path):
    cli = VALID_CLI.replace("required=True", "required=False")
    result = run_check(tmp_path, cli=cli)
    assert result.returncode == 1
    assert "CLI_REQUIRED" in result.stdout


def test_python_module_command_passes_help_to_subcommand(tmp_path):
    document = VALID_DOCUMENT.replace("python __SCRIPT__", "python -m command", 1)
    path = prepare_case(tmp_path, document)
    result = run_cli(path, cwd=tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == f"OK {path}\n"


def test_help_execution_failure_is_rejected(tmp_path):
    result = run_check(tmp_path, cli="import sys\nsys.exit(3)\n")
    assert result.returncode == 1
    assert "CLI_HELP" in result.stdout


def test_unparseable_help_is_not_silently_accepted(tmp_path):
    result = run_check(tmp_path, cli='print("usage: unclear")\n')
    assert result.returncode == 1
    assert "CLI_HELP" in result.stdout


@pytest.mark.parametrize("continuation", ["\\", "`", "^"])
def test_cli_command_allows_common_line_continuations(continuation, tmp_path):
    document = VALID_DOCUMENT.replace(
        "verify --input <输入文件> [--verbose]",
        f"verify {continuation}\n  --input <输入文件> {continuation}\n  [--verbose]",
        1,
    )
    result = run_check(tmp_path, document)
    assert result.returncode == 0, result.stdout


def test_cli_fence_rejects_multiple_commands(tmp_path):
    document = VALID_DOCUMENT.replace(" [--verbose]", "\npython other.py --help", 1)
    result = run_check(tmp_path, document)
    assert result.returncode == 1
    assert "CLI_COMMAND" in result.stdout


@pytest.mark.parametrize("addition", [
    "额外正文。\n",
    "### 额外小节\n",
])
def test_streams_chapter_rejects_extra_content(addition, tmp_path):
    document = VALID_DOCUMENT.replace("《验证器方案》", addition + "《验证器方案》", 1)
    result = run_check(tmp_path, document)
    assert result.returncode == 1
    assert "STREAM_CONTENT" in result.stdout


def test_streams_reference_type_matches_document(tmp_path):
    document = VALID_DOCUMENT.replace("《验证器方案》", "《求解器方案》", 1)
    result = run_check(tmp_path, document)
    assert result.returncode == 1
    assert "PROPOSAL_REFERENCE" in result.stdout


def test_streams_reference_must_be_relative(tmp_path):
    absolute = (tmp_path / "proposal.md").as_posix()
    document = VALID_DOCUMENT.replace("proposal.md", absolute, 1)
    result = run_check(tmp_path, document)
    assert result.returncode == 1
    assert "PROPOSAL_PATH" in result.stdout


def test_streams_reference_file_must_exist(tmp_path):
    document = VALID_DOCUMENT.replace("proposal.md", "missing.md", 1)
    result = run_check(tmp_path, document)
    assert result.returncode == 1
    assert "PROPOSAL_PATH" in result.stdout


@pytest.mark.parametrize(("original", "replacement", "code"), [
    ("|来源|事件|流|格式|内容|频率|", "|来源|事件|流|格式|内容|", "STREAM_HEADER"),
    ("|---|---|---|---|---|---|", "|---|---|---|---|---|", "STREAM_SEPARATOR"),
    ("|A1 HasDuplicatePrefix|全部调用|—|无|—|0 条|", "|A1|全部调用|—|无|—|0 条|", "STREAM_ROW"),
])
def test_stream_table_schema_is_exact(original, replacement, code, tmp_path):
    document = VALID_DOCUMENT.replace(original, replacement, 1)
    result = run_check(tmp_path, document)
    assert result.returncode == 1
    assert code in result.stdout


def test_stream_table_rejects_completely_empty_table(tmp_path):
    start = VALID_DOCUMENT.index("|CLI|全部调用|")
    document = VALID_DOCUMENT[:start]
    result = run_check(tmp_path, document)
    assert result.returncode == 1
    assert "STREAM_TABLE" in result.stdout


@pytest.mark.parametrize("source", ["P0 EvaluatePath", "A9 Unknown", "A0 WrongName"])
def test_stream_algorithm_sources_are_checked(source, tmp_path):
    document = VALID_DOCUMENT.replace("A0 EvaluatePath", source, 1)
    result = run_check(tmp_path, document)
    assert result.returncode == 1
    assert "ALGORITHM" in result.stdout


def test_unknown_algorithm_is_rejected_when_proposal_has_no_declarations(tmp_path):
    proposal = """# 空方案

## 5. 工程化逻辑

```text
没有算法声明。
"""
    result = run_check(tmp_path, proposal=proposal)
    assert result.returncode == 1
    assert "ALGORITHM_UNKNOWN" in result.stdout


@pytest.mark.parametrize("record", [
    "|A0 EvaluatePath|开始|stdout|<状态>|状态文本|1 条|",
    "|A0 EvaluatePath|完成|stderr|<状态>|状态文本|1 条|",
    "|A0 EvaluatePath|完成|stdout|status=<状态>|状态文本|1 条|",
    "|A0 EvaluatePath|完成|stdout|<状态>|状态编号|1 条|",
    "|A0 EvaluatePath|完成|stdout|<状态>|状态文本|每轮1条|",
], ids=["event", "stream", "format", "content", "frequency"])
def test_same_algorithm_allows_distinct_stream_records(record, tmp_path):
    document = VALID_DOCUMENT.replace(
        "|A0 EvaluatePath|全部调用|—|无|—|0 条|",
        "|A0 EvaluatePath|完成|stdout|<状态>|状态文本|1 条|",
        1,
    )
    result = run_check(tmp_path, document + record + "\n")
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.startswith("OK ")


@pytest.mark.parametrize("source", ["A0 EvaluatePath", "CLI"])
@pytest.mark.parametrize("padded", [False, True])
def test_duplicate_stream_record_is_rejected(source, padded, tmp_path):
    record = next(line for line in VALID_DOCUMENT.splitlines() if line.startswith(f"|{source}|"))
    if padded:
        record = "| " + " | ".join(record.strip("|").split("|")) + " |"
    document = VALID_DOCUMENT + record + "\n"
    result = run_check(tmp_path, document)
    assert result.returncode == 1
    diagnostics = result.stdout.splitlines()
    assert len(diagnostics) == 1
    assert diagnostics[0].startswith("STREAM_DUPLICATE ")


def test_every_declared_algorithm_must_be_listed(tmp_path):
    document = VALID_DOCUMENT.replace(
        "|A1 HasDuplicatePrefix|全部调用|—|无|—|0 条|\n", "", 1,
    )
    result = run_check(tmp_path, document)
    assert result.returncode == 1
    assert "ALGORITHM_MISSING" in result.stdout


@pytest.mark.parametrize("stream", ["STDOUT", "output", "", "stdin stdout"])
def test_stream_names_are_closed(stream, tmp_path):
    document = VALID_DOCUMENT.replace("|CLI|全部调用|stdin|", f"|CLI|全部调用|{stream}|", 1)
    result = run_check(tmp_path, document)
    assert result.returncode == 1
    assert "STREAM_NAME" in result.stdout
