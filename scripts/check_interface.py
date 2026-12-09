"""Check interface documents, real CLI help, and proposal algorithm references."""

import argparse
from dataclasses import dataclass
from pathlib import Path
import re
import shlex
import subprocess
import sys

if __package__:
    from .check_proposal import (
        chapters,
        document_line_length_errors,
        parse_code_fence,
        proposal_kind,
        relative_path,
        skip_blank_lines,
        split_document,
        split_sections,
        table_cells,
        valid_preamble,
    )
else:
    from check_proposal import (
        chapters,
        document_line_length_errors,
        parse_code_fence,
        proposal_kind,
        relative_path,
        skip_blank_lines,
        split_document,
        split_sections,
        table_cells,
        valid_preamble,
    )


REQUIRED_CHAPTERS = (
    "1. 接口",
    "2. 输入",
    "3. 输出文件",
    "4. 最小输入输出示例",
    "5. 标准流与退出码",
)
PARAMETER_HEADER = ["参数", "必填", "含义"]
STREAM_HEADER = ["来源", "事件", "流", "格式", "内容", "频率"]
STREAM_NAMES = {"stdin", "stdout", "stderr", "—"}
HELP_OPTIONS = {"-h", "--help"}
PYTHON_EXECUTABLES = {"python", "python3", "python.exe", "python3.exe"}
OPTION = re.compile(r"--?[A-Za-z_][\w-]*")
ALGORITHM = re.compile(r"^A(\d+(?:\.\d+)*)[ \t]+(\S.*)$")
DECLARATION = re.compile(
    r"^\s*Algorithm\s+(A\d+(?:\.\d+)*)\s*[:：]\s*([^\s(]+)",
    re.MULTILINE,
)
HELP_TIMEOUT = 10


@dataclass(frozen=True)
class Table:
    """Represent one parsed Markdown table.

    方案锚点：§1.4。
    输入：表头、数据行及源文本行号；输出：结构化表格；主要逻辑：只承载解析结果。
    """

    rows: list[tuple[int, list[str]]]
    end: int


def diagnostic(path: Path, line: int, code: str, message: str) -> str:
    """Format one stdout diagnostic.

    方案锚点：§1.4。
    输入：文档路径、行号、违规码和说明；输出：违规字符串；主要逻辑：统一拼接定位信息。
    """

    return f"{code} {path}: line {line}: {message}"


def chapter_errors(path: Path, ordered: list) -> list[str]:
    """Check the fixed five-chapter whitelist.

    方案锚点：§1.4。
    输入：路径和二级章节列表；输出：违规列表；主要逻辑：分别核对缺失、额外、重复及顺序。
    """

    errors = []
    titles = [section.title for section in ordered]
    for title in REQUIRED_CHAPTERS:
        if title not in titles:
            errors.append(f"MISSING {path}: {title}")
    for section in ordered:
        if section.title not in REQUIRED_CHAPTERS:
            errors.append(f"EXTRA {path}: line {section.line}: {section.title}")
    for title in set(titles):
        if titles.count(title) > 1:
            errors.append(f"EXTRA {path}: duplicate chapter: {title}")
    if titles != list(REQUIRED_CHAPTERS):
        errors.append(f"ORDER {path}: chapter order does not match the whitelist")
    return errors


def parse_table(
    lines: list[str],
    position: int,
    heading_line: int,
    header: list[str],
    prefix: str,
    path: Path,
) -> tuple[Table, list[str]]:
    """Parse a table at one exact position.

    方案锚点：§1.4。
    输入：章内行、位置、表头和违规前缀；输出：表格与违规；主要逻辑：核对表头、分隔行及数据列数。
    """

    errors = []
    start = position
    actual = table_cells(lines[position]) if position < len(lines) else None
    if actual != header:
        errors.append(diagnostic(path, heading_line + position, f"{prefix}_HEADER", "unexpected table header"))
    if actual != header:
        return Table([], position), errors
    separator = table_cells(lines[position + 1]) if position + 1 < len(lines) else None
    valid_separator = (
        separator is not None
        and len(separator) == len(header)
        and all(re.fullmatch(r":?-{3,}:?", cell) for cell in separator)
    )
    if not valid_separator:
        errors.append(diagnostic(
            path,
            heading_line + position + 1,
            f"{prefix}_SEPARATOR",
            "invalid table separator",
        ))
    position += 2
    rows = []
    while position < len(lines):
        cells = table_cells(lines[position])
        if cells is None:
            break
        rows.append((heading_line + position, cells))
        position += 1
    if not rows:
        errors.append(diagnostic(path, heading_line + start, f"{prefix}_TABLE", "missing data rows"))
    return Table(rows, position), errors


def parse_parameter_table(
    lines: list[str], position: int, heading_line: int, path: Path,
) -> tuple[Table, dict[str, bool], list[str]]:
    """Parse the chapter-one parameter table.

    方案锚点：§1.4。
    输入：接口章行和表格位置；输出：表格、参数必填映射及违规；主要逻辑：核对三列及必填取值。
    """

    table, errors = parse_table(lines, position, heading_line, PARAMETER_HEADER, "PARAMETER", path)
    parameters = {}
    for line, cells in table.rows:
        if len(cells) != 3 or any(not cell for cell in cells):
            errors.append(diagnostic(path, line, "PARAMETER_ROW", "expected three nonempty cells"))
            continue
        name, required, _ = cells
        if name.startswith("`") and name.endswith("`") and name.count("`") == 2:
            name = name[1:-1].strip()
        if not name or "`" in name:
            errors.append(diagnostic(path, line, "PARAMETER_ROW", "invalid parameter name"))
            continue
        if required not in {"是", "否"}:
            errors.append(diagnostic(path, line, "PARAMETER_REQUIRED", "required must be 是 or 否"))
            continue
        if name in parameters:
            errors.append(diagnostic(path, line, "PARAMETER_ROW", f"duplicate parameter: {name}"))
            continue
        parameters[name] = required == "是"
    return table, parameters, errors


def parse_interface_chapter(
    segment: str, heading_line: int, path: Path,
) -> tuple[str, dict[str, bool], list[str]]:
    """Parse the sole CLI fence and parameter table.

    方案锚点：§1.4。
    输入：第一章文本、标题行号和路径；输出：命令、参数表及违规；主要逻辑：拒绝其他内容块。
    """

    lines = segment.splitlines()
    position = skip_blank_lines(lines, 1)
    fence = parse_code_fence(lines, position, "text")
    if fence is None:
        return "", {}, [diagnostic(path, heading_line + position, "INTERFACE_CONTENT", "missing text CLI fence")]
    body, position = fence
    command = "\n".join(body).strip()
    position = skip_blank_lines(lines, position)
    table, parameters, errors = parse_parameter_table(lines, position, heading_line, path)
    position = skip_blank_lines(lines, table.end)
    if position != len(lines):
        errors.append(diagnostic(
            path,
            heading_line + position,
            "INTERFACE_CONTENT",
            "only one text CLI fence and one parameter table are allowed",
        ))
    return command, parameters, errors


def command_tokens(command: str, path: Path, line: int) -> tuple[list[str], list[str]]:
    """Tokenize one documented command without a shell.

    方案锚点：§1.4。
    输入：围栏命令、路径和行号；输出：参数向量及违规；主要逻辑：合并续行并拒绝多条命令。
    """

    continued = re.sub(r"(?:\\|`|\^)\r?\n[ \t]*", " ", command.strip())
    if "\n" in continued or "\r" in continued:
        return [], [diagnostic(path, line, "CLI_COMMAND", "expected exactly one command")]
    try:
        tokens = shlex.split(continued, posix=True)
    except ValueError as error:
        return [], [diagnostic(path, line, "CLI_COMMAND", str(error))]
    controls = {";", "&&", "||", "|", ">", ">>", "<"}
    if not tokens or any(token in controls for token in tokens):
        return [], [diagnostic(path, line, "CLI_COMMAND", "expected one command without shell operators")]
    return tokens, []


def business_option_start(tokens: list[str]) -> int:
    """Skip only the Python module invocation prefix.

    方案锚点：§1.4。
    输入：命令向量；输出：业务选项搜索起点；主要逻辑：跳过 Python 的 -m 及模块名。
    """

    executable = Path(tokens[0]).name.lower()
    if executable in PYTHON_EXECUTABLES and len(tokens) > 2 and tokens[1] == "-m":
        return 3
    return 0


def documented_options(command: str) -> dict[str, bool]:
    """Read option presence and requiredness from the command.

    方案锚点：§1.4。
    输入：单个命令文本；输出：选项必填映射；主要逻辑：按方括号层级解释命令参数。
    """

    continued = re.sub(r"(?:\\|`|\^)\r?\n[ \t]*", " ", command.strip())
    try:
        tokens = shlex.split(continued, posix=True)
    except ValueError:
        return {}
    result = {}
    depth = 0
    for token in tokens[business_option_start(tokens):]:
        leading = len(token) - len(token.lstrip("["))
        depth += leading
        match = OPTION.match(token.lstrip("["))
        if match is not None:
            name = match.group()
            if name not in HELP_OPTIONS:
                result[name] = depth == 0
        depth -= token.count("]")
        depth = max(depth, 0)
    return result


def run_cli_help(tokens: list[str]) -> tuple[str, list[str]]:
    """Execute the documented CLI with help inserted.

    方案锚点：§1.4。
    输入：已解析命令向量；输出：帮助文本及错误；主要逻辑：同解释器、无 shell、限时执行。
    """

    search_start = business_option_start(tokens)
    executable = Path(tokens[0]).name.lower()
    if executable in PYTHON_EXECUTABLES:
        tokens = [sys.executable, *tokens[1:]]
    first_option = next(
        (
            index
            for index in range(search_start, len(tokens))
            if OPTION.match(tokens[index].lstrip("["))
        ),
        len(tokens),
    )
    arguments = [*tokens[:first_option], "--help"]
    try:
        result = subprocess.run(
            arguments,
            cwd=Path.cwd(),
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=HELP_TIMEOUT,
            check=False,
            shell=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return "", [f"CLI_HELP: cannot execute {' '.join(arguments)}: {error}"]
    if result.returncode != 0:
        return "", [f"CLI_HELP: help exited {result.returncode}: {result.stderr.strip()}"]
    return result.stdout + "\n" + result.stderr, []


def help_sections(lines: list[str]) -> dict[str, list[str]]:
    """Group argparse help entries by section.

    方案锚点：§1.4。
    输入：帮助文本行；输出：选项及位置参数分区；主要逻辑：只保留标准 argparse 分区。
    """

    result = {"options": [], "positional": []}
    current = None
    for line in lines:
        stripped = line.strip()
        if stripped in {"options:", "optional arguments:"}:
            current = "options"
            continue
        if stripped == "positional arguments:":
            current = "positional"
            continue
        if line and not line[0].isspace():
            current = None
        if current is not None:
            result[current].append(line)
    return result


def option_declarations(lines: list[str]) -> set[str]:
    """Extract option strings from standard help entries.

    方案锚点：§1.4。
    输入：options 分区行；输出：实际选项集合；主要逻辑：解析缩进声明并忽略帮助正文。
    """

    result = set()
    for line in lines:
        if not line.startswith("  ") or line.startswith("   "):
            continue
        declaration = re.split(r" {2,}", line.strip(), maxsplit=1)[0]
        result.update(OPTION.findall(declaration))
    return result


def positional_declarations(lines: list[str]) -> set[str]:
    """Extract positional names from standard help entries.

    方案锚点：§1.4。
    输入：positional arguments 分区行；输出：位置参数名集合；主要逻辑：排除子命令选择器。
    """

    result = set()
    for line in lines:
        if not line.startswith("  ") or line.startswith("   "):
            continue
        name = line.strip().split(maxsplit=1)[0]
        if not name.startswith("{"):
            result.add(name)
    return result


def usage_required(usage: str, name: str) -> bool | None:
    """Locate a name in usage and determine bracket nesting.

    方案锚点：§1.4。
    输入：usage 文本和参数名；输出：必填布尔值或不可解析标记；主要逻辑：检查方括号与互斥组。
    """

    pattern = re.compile(rf"(?<![\w-]){re.escape(name)}(?=$|[\s=\],|)])")
    matches = list(pattern.finditer(usage))
    if len(matches) != 1:
        return None
    start = matches[0].start()
    if usage.count("[", 0, start) != usage.count("]", 0, start):
        return False
    left = usage.rfind("(", 0, start)
    right = usage.find(")", start)
    if left >= 0 and right >= 0 and "|" in usage[left:right]:
        return False
    return True


def parse_help(text: str) -> tuple[dict[str, bool], list[str]]:
    """Parse argparse-compatible usage and option sections.

    方案锚点：§1.4。
    输入：真实帮助文本；输出：实际参数必填映射及错误；主要逻辑：双向枚举并标出不可靠解析。
    """

    lines = text.splitlines()
    usage_start = next((index for index, line in enumerate(lines) if line.startswith("usage:")), None)
    if usage_start is None:
        return {}, ["CLI_HELP: missing usage"]
    usage_lines = [lines[usage_start].removeprefix("usage:").strip()]
    position = usage_start + 1
    while position < len(lines) and lines[position].strip():
        usage_lines.append(lines[position].strip())
        position += 1
    usage = " ".join(usage_lines)
    sections = help_sections(lines)
    options = option_declarations(sections["options"])
    if not options & HELP_OPTIONS:
        return {}, ["CLI_HELP: missing standard options section or automatic help"]
    options -= HELP_OPTIONS
    positionals = positional_declarations(sections["positional"])
    parameters = {}
    errors = []
    for name in sorted(options | positionals):
        required = usage_required(usage, name)
        if required is None:
            errors.append(f"CLI_HELP: cannot reliably parse requiredness of {name} from usage")
        else:
            parameters[name] = required
    return parameters, errors


def compare_parameters(
    path: Path,
    line: int,
    documented: dict[str, bool],
    command: dict[str, bool],
    actual: dict[str, bool],
) -> list[str]:
    """Compare table, command, and actual CLI interfaces.

    方案锚点：§1.4。
    输入：三份参数必填映射；输出：违规列表；主要逻辑：核对集合及必填性双向一致。
    """

    errors = []
    if set(documented) != set(command):
        missing = sorted(set(documented) ^ set(command))
        errors.append(diagnostic(path, line, "CLI_COMMAND", f"command/table parameter mismatch: {missing}"))
    if set(documented) != set(actual):
        missing = sorted(set(documented) ^ set(actual))
        errors.append(diagnostic(path, line, "CLI_PARAMETERS", f"help/table parameter mismatch: {missing}"))
    for name in sorted(set(documented) & set(command)):
        if documented[name] != command[name]:
            errors.append(diagnostic(path, line, "CLI_REQUIRED", f"command requiredness mismatch: {name}"))
    for name in sorted(set(documented) & set(actual)):
        if documented[name] != actual[name]:
            errors.append(diagnostic(path, line, "CLI_REQUIRED", f"help requiredness mismatch: {name}"))
    return errors


def check_cli(
    path: Path, line: int, command: str, documented: dict[str, bool],
) -> list[str]:
    """Execute and compare the real command help.

    方案锚点：§1.4。
    输入：路径、命令行、命令文本和参数表；输出：违规列表；主要逻辑：解析命令、帮助并执行三方比较。
    """

    tokens, errors = command_tokens(command, path, line)
    if errors:
        return errors
    help_text, errors = run_cli_help(tokens)
    if errors:
        return [diagnostic(path, line, "CLI_HELP", error.removeprefix("CLI_HELP: ")) for error in errors]
    actual, errors = parse_help(help_text)
    if errors:
        return [diagnostic(path, line, "CLI_HELP", error.removeprefix("CLI_HELP: ")) for error in errors]
    return compare_parameters(path, line, documented, documented_options(command), actual)


def proposal_algorithms(path: Path) -> dict[str, str]:
    """Read only chapter-five Algorithm A declarations.

    方案锚点：§1.4。
    输入：方案路径；输出：A 编号到名称的映射；主要逻辑：定位第五章 text 围栏，不检查其他章节。
    """

    text = path.read_text(encoding="utf-8")
    ordered = chapters(split_sections(text))
    engineering = [section for section in ordered if section.title == "5. 工程化逻辑"]
    if len(engineering) != 1:
        raise ValueError("expected exactly one chapter 5. 工程化逻辑")
    chapter = engineering[0]
    index = ordered.index(chapter)
    end = ordered[index + 1].line if index + 1 < len(ordered) else len(text.splitlines()) + 1
    lines = text.splitlines()[chapter.line - 1:end - 1]
    declarations = {}
    position = 0
    while position < len(lines):
        fence = parse_code_fence(lines, position, "text")
        if fence is None:
            position += 1
            continue
        body, position = fence
        for algorithm, name in DECLARATION.findall("\n".join(body)):
            if algorithm in declarations and declarations[algorithm] != name:
                raise ValueError(f"conflicting declarations for {algorithm}")
            declarations[algorithm] = name
    return declarations


def check_algorithm_sources(
    path: Path, rows: list[tuple[int, list[str]]], declared: dict[str, str],
) -> list[str]:
    """Compare standard-stream A sources with the proposal.

    方案锚点：§1.4。
    输入：标准流行和方案声明；输出：违规列表；主要逻辑：核对未知、错名及漏列。
    """

    errors = []
    seen = set()
    for line, cells in rows:
        if len(cells) != 6:
            continue
        source = cells[0]
        if source == "CLI":
            continue
        match = ALGORITHM.fullmatch(source)
        if match is None:
            errors.append(diagnostic(path, line, "ALGORITHM", f"invalid source: {source}"))
            continue
        algorithm = f"A{match.group(1)}"
        name = match.group(2)
        seen.add(algorithm)
        if algorithm not in declared:
            errors.append(diagnostic(path, line, "ALGORITHM_UNKNOWN", algorithm))
        elif declared[algorithm] != name:
            errors.append(diagnostic(
                path,
                line,
                "ALGORITHM_NAME",
                f"expected {algorithm} {declared[algorithm]}",
            ))
    for algorithm in sorted(set(declared) - seen):
        errors.append(diagnostic(path, 0, "ALGORITHM_MISSING", f"{algorithm} {declared[algorithm]}"))
    return errors


def check_streams(
    path: Path, segment: str, heading_line: int, kind: str,
) -> list[str]:
    """Check chapter five and its referenced proposal.

    方案锚点：§1.4。
    输入：第五章文本、文档类型和路径；输出：违规列表；主要逻辑：解析引用、六列表及 A 过程。
    """

    lines = segment.splitlines()
    position = skip_blank_lines(lines, 1)
    reference = lines[position] if position < len(lines) else ""
    label = "验证器方案" if kind == "verifier" else "求解器方案"
    match = re.fullmatch(rf"《{label}》：(.+)", reference)
    declared: dict[str, str] | None = None
    errors = []
    if match is None:
        errors.append(diagnostic(path, heading_line + position, "PROPOSAL_REFERENCE", "invalid proposal reference"))
    elif not relative_path(match.group(1)):
        errors.append(diagnostic(path, heading_line + position, "PROPOSAL_PATH", "expected a relative path"))
    else:
        proposal = path.parent / match.group(1)
        try:
            declared = proposal_algorithms(proposal)
        except (OSError, UnicodeError, ValueError) as error:
            errors.append(diagnostic(path, heading_line + position, "PROPOSAL_PATH", str(error)))
    position = skip_blank_lines(lines, position + 1)
    table, table_errors = parse_table(lines, position, heading_line, STREAM_HEADER, "STREAM", path)
    errors.extend(table_errors)
    position = skip_blank_lines(lines, table.end)
    if position != len(lines):
        errors.append(diagnostic(
            path,
            heading_line + position,
            "STREAM_CONTENT",
            "only one proposal reference and one standard-stream table are allowed",
        ))
    seen_records = set()
    for line, cells in table.rows:
        if len(cells) != 6:
            errors.append(diagnostic(path, line, "STREAM_ROW", "expected six cells"))
            continue
        if cells[2] not in STREAM_NAMES:
            errors.append(diagnostic(path, line, "STREAM_NAME", f"invalid stream: {cells[2]}"))
        if any(not cell for cell in cells):
            errors.append(diagnostic(path, line, "STREAM_ROW", "expected six nonempty cells"))
            continue
        record = tuple(cells)
        if record in seen_records:
            errors.append(diagnostic(path, line, "STREAM_DUPLICATE", "duplicate standard-stream record"))
        seen_records.add(record)
        if cells[0] != "CLI" and ALGORITHM.fullmatch(cells[0]) is None:
            errors.append(diagnostic(path, line, "STREAM_ROW", "expected CLI or A编号 名称"))
    if declared is not None:
        errors.extend(check_algorithm_sources(path, table.rows, declared))
    return errors


def check_file(path: Path) -> int:
    """Check one complete interface document.

    方案锚点：§1.4、§8。
    输入：接口文档路径；输出：进程状态码；主要逻辑：逐章独立完成结构、真实 CLI 与方案核对。
    """

    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        print(f"ERROR {path}: {error}")
        return 2
    root = split_sections(text)
    ordered = chapters(root)
    errors = document_line_length_errors(path, text)
    errors.extend(chapter_errors(path, ordered))
    segments = split_document(text, ordered)
    if not segments or not valid_preamble(segments[0]):
        errors.append(f"PREAMBLE {path}: only the document title is allowed before chapter 1")
        kind = None
    else:
        kind = proposal_kind(segments[0])
        if kind is None:
            errors.append(f"TITLE {path}: title must contain exactly one of 验证器 or 求解器")
    for section, segment in zip(ordered, segments[1:]):
        if section.title == REQUIRED_CHAPTERS[0]:
            command, parameters, interface_errors = parse_interface_chapter(segment, section.line, path)
            errors.extend(interface_errors)
            if command:
                errors.extend(check_cli(path, section.line + 1, command, parameters))
        elif section.title == REQUIRED_CHAPTERS[4] and kind is not None:
            errors.extend(check_streams(path, segment, section.line, kind))
    for error in errors:
        print(error)
    if errors:
        return 1
    print(f"OK {path}")
    return 0


def main() -> int:
    """Run the multi-document interface checker.

    方案锚点：§1.4。
    输入：一个或多个接口路径；输出：合并退出码；主要逻辑：逐份检查并取最大状态码。
    """

    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("documents", nargs="+", type=Path)
    args = parser.parse_args()
    status = 0
    for path in args.documents:
        status = max(status, check_file(path))
    return status


if __name__ == "__main__":
    sys.exit(main())
