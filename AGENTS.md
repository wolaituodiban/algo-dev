# AGENTS.md

1. 本文件规范 `algo-dev` 自身的开发与维护。目标算法项目的开发流程见 `SKILL.md`，项目特有要求见该项目的 `AGENTS.md`。
2. **惜字如金**。用最少的文字准确、完整、无歧义地表达必要信息。先写前提，再写依赖它的内容。
   同一职责下，同一信息在正文、表格、公式和伪代码中只写一次，跨文档复用须引用原文位置。文件名、锚点、编号和链接可重复用作定位。
3. **uv 环境**：Python 版本由 `.python-version` 固定，依赖在 `pyproject.toml` 声明；用 `uv sync` 同步 `.venv/`，用 `uv run` 执行命令；依赖变更须更新并提交 `uv.lock`，禁止提交 `.venv/`。
4. **Lean 环境**。版本由 `lean-toolchain` 固定，依赖由 `lakefile.toml` 和 `lake-manifest.json` 固定。工具链与产物分别放在 `.elan/`、`.lake/`，禁止提交。
5. **C# 环境**。技能按 `global.json` 复用本机同版 SDK，缺少时安装到 `.dotnet/`。目标项目自行选择 SDK。
   公共构建配置放在 `Directory.Build.props`，包版本放在 `Directory.Packages.props`。依赖变更须用 NuGet 更新并提交对应项目的 `packages.lock.json`。
   禁止提交 `.dotnet/`、`.nuget/`、`.cache/` 和 `tmp/`。

环境准备与验收运行 `bash scripts/setup_environment.sh`。

## 目录职责

各级 `AGENTS.md` 按需设置，只定义直接子目录的职责及其相互依赖。

- `references/` 规定各阶段的产出物与验收要求。
- `resource_touchstone/` 提供资源试金石帮助库，独立于 `scripts/` 和 `examples/`。
- `scripts/` 提供技能命令行接口及其实现。检查器可读取 `resource_touchstone/`，不依赖 `examples/` 和 `tests/`。环境准备脚本可按需构建示例和测试。
- `examples/` 提供符合技能规范的完整示例项目，可使用资源试金石帮助库，不依赖技能脚本的内部实现。
- `tests/` 验证技能自身，可用示例项目作为集成测试样本。
