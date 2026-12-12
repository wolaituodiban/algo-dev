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

|图文件字段|含义|
|---|---|
|`vertex_count`|顶点数，整数，范围为 1 至 100000。顶点编号从 0 至 `vertex_count - 1`。|
|`edges`|有向边数组，至多 1000000 项。每项为 `[起点编号, 终点编号, 长度]`，长度为有限非负数，单位为米。|
|`source`、`target`|起点、终点的顶点编号，允许相等。|
|`non_edge_weights`|必填数组。每项为 `[起点编号, 终点编号, 权重]`，权重为有限数，单位为米，允许负值。|

为表示[问题式(4)](shortest-path-formalization.md#21-给定)，每个有序顶点对在两表中合计恰好出现一次。
缺少自环时，`(v,v)` 也要列入 `non_edge_weights`。非边权重参与长度计算，不产生邻接关系。

候选文件的 `path` 字段是按行走顺序排列的图内顶点编号数组，允许为空。
约束是否成立由验证结果给出。

## 3. 输出文件

`--output` 指定验证结果文件，格式为 UTF-8 JSON。

|验证结果文件字段|含义|
|---|---|
|`length_m`|[问题式(8)](shortest-path-formalization.md#23-辅助定义)的值，单位为米。|
|`constraints.C1`、`constraints.C2`|[问题约束](shortest-path-formalization.md#24-约束)各自的布尔判定。|
|`no_candidate`|`path` 为空数组时为 `true`，否则为 `false`。|

## 4. 最小输入输出示例

`graph.json`

```json
{"vertex_count":2,"source":0,"target":1,"edges":[[0,1,2]],
 "non_edge_weights":[[0,0,1],[1,0,7],[1,1,3]]}
```

`path.json`

```json
{"path":[0,1]}
```

```text
python examples/interface_cli_example.py verify --graph graph.json --candidate path.json --output verdict.json
```

`verdict.json`

```json
{"length_m":2,"constraints":{"C1":true,"C2":true},"no_candidate":false}
```

## 5. 标准流与退出码

《验证器方案》：shortest-path-verifier-proposal.md

|来源|事件|流|格式|内容|频率|
|---|---|---|---|---|---|
|CLI|全部调用|stdin|无|—|0 条|
|CLI|全部调用|stdout|无|—|0 条|
|CLI|写出验证结果文件，含约束不满足或无候选（退出码 0）|—|无|—|0 条|
|CLI|参数或输入文件不符合第 1、2 章（退出码 2）|stderr|`验证输入错误 <原因>`，一行|`<原因>` 为单行 JSON 字符串。|每次失败 1 条|
|CLI|验证失败或结果文件写入失败（退出码 1）|stderr|`验证运行失败 <原因>`，一行|`<原因>` 为单行 JSON 字符串。|每次失败 1 条|
|A0 EvaluatePath|全部调用|—|无|—|0 条|
|A1 HasDuplicatePrefix|全部调用|—|无|—|0 条|
