# AGENTS.md

- `common/` 提供检查器共用的命令行处理、路径定位、Markdown 解析和符号规范化功能。
- `environment/` 准备工具链与依赖，构建原生库。
- `lean/` 编译 Lean 声明、导出形式化内容并审计证明。
- `formalization/` 检查问题形式化文档的结构，依据 Lean 声明更新公式。
- `proposal/` 检查算法方案的结构及其证明与问题契约的一致性。
- `interface/` 核对接口文档、命令行帮助和方案中的算法引用。
- `implementation/` 对照方案和源码检查实现映射、接口与试金石。
