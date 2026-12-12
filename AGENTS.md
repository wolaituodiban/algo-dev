# AGENTS.md

1. 本仓库各文件的规则、定义及约束统一按 [SKILL.md「技能产出物」](SKILL.md#技能产出物) 组织。文件名、锚点、编号和链接可重复用作定位。
2. **惜字如金**：在不损失准确性与必要信息的前提下，用最短表达；禁止复述、铺陈和空话。
3. **uv 环境**：Python 版本由 `.python-version` 固定，依赖在 `pyproject.toml` 声明；用 `uv sync` 同步 `.venv/`，用 `uv run` 执行命令；依赖变更须更新并提交 `uv.lock`，禁止提交 `.venv/`。
4. **Lean 环境**：版本由 `lean-toolchain` 固定，依赖由 `lakefile.toml` 和 `lake-manifest.json` 固定；工具链与产物分别放在 `.elan/`、`.lake/`，禁止提交。准备与验收运行 `bash scripts/setup_environment.sh`。
