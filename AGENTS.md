# AGENTS.md

1. **跨文件单源**：同一规则、定义或约束只能在一个权威文件中完整定义。其他文件需要使用时，只能链接或引用，不得复制、缩写或改写。文件名、锚点、编号和链接不算内容重叠。
2. **文件内单点**：同一规则在同一文件中只能定义一次。后文的总结、清单或表格需要提及时，只能引用该定义位置，不能重复展开规则正文。
3. **惜字如金**：在不损失准确性与必要信息的前提下，用最短表达；禁止复述、铺陈和空话。
4. **uv 环境**：Python 版本由 `.python-version` 固定，依赖在 `pyproject.toml` 声明；用 `uv sync` 同步 `.venv/`，用 `uv run` 执行命令；依赖变更须更新并提交 `uv.lock`，禁止提交 `.venv/`。
5. **Lean 环境**：版本由 `lean-toolchain` 固定，依赖由 `lakefile.toml` 和 `lake-manifest.json` 固定；工具链与产物分别放在 `.elan/`、`.lake/`，禁止提交。准备与验收运行 `uv run python scripts/setup_environment.py`。
