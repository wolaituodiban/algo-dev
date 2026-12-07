# 《最短路径》验证器接口文档示例

## 1. 接口

```text
python examples/interface_cli_example.py verify --graph <图文件> --candidate <候选文件> --output <验证结果文件>
```

|参数|必填|含义|
|---|---|---|
|`--graph`|是|读取给定图的 UTF-8 JSON 文件路径|
|`--candidate`|是|读取求解器候选路径的 UTF-8 JSON 文件路径|
|`--output`|是|验证结果文件路径|

## 2. 输入

|文件|字段及含义|
|---|---|
|图文件|使用[求解器接口第 2 章](shortest-path-solver-interface.md#2-输入)的图格式。|
|候选文件|读取[求解器接口第 3 章](shortest-path-solver-interface.md#3-输出文件)的 `path` 数组。空数组表示无候选。|

非空候选须从给定起点到终点，且每个相邻顶点对须有对应有向边。候选中重复出现的顶点由约束 C1 判定。

## 3. 输出文件

`--output` 指定验证结果文件，格式为 UTF-8 JSON。

|验证结果文件字段|含义|
|---|---|
|`length_m`|候选路径经过的各条边长度之和，单位为米。单顶点路径为 0，无候选时为 `null`。|
|`constraints.C1`|非空候选的顶点互不相同时为 `true`。有重复顶点或无候选时为 `false`。|

## 4. 最小输入输出示例

沿用[求解器最小示例](shortest-path-solver-interface.md#4-最小输入输出示例)的 `graph.json` 和 `path.json`。

```text
python examples/interface_cli_example.py verify --graph graph.json --candidate path.json --output verdict.json
```

`verdict.json`

```json
{"length_m":2,"constraints":{"C1":true}}
```

## 5. 标准流与退出码

《验证器方案》：shortest-path-verifier-proposal.md

|来源|事件|流|格式|内容|频率|
|---|---|---|---|---|---|
|CLI|全部调用|stdin|无|—|0 条|
|CLI|全部调用|stdout|无|—|0 条|
|CLI|写出验证结果文件，含 C1 不满足或无候选（退出码 0）|—|无|—|0 条|
|CLI|参数或输入文件不符合第 1、2 章（退出码 2）|stderr|`验证输入错误 <原因>`，一行|`<原因>` 为单行 JSON 字符串。|每次失败 1 条|
|CLI|验证失败或结果文件写入失败（退出码 1）|stderr|`验证运行失败 <原因>`，一行|`<原因>` 为单行 JSON 字符串。|每次失败 1 条|
|A0 EvaluatePath|全部调用|—|无|—|0 条|
|A1 HasDuplicatePrefix|全部调用|—|无|—|0 条|
