# 《最短路径》求解器接口文档示例

## 1. 接口

```text
python examples/interface_cli_example.py solve --graph <图文件> --output <候选文件> [--progress]
```

|参数|必填|含义|
|---|---|---|
|`--graph`|是|读取给定图的 UTF-8 JSON 文件路径|
|`--output`|是|候选文件路径|
|`--progress`|否|启用逐轮进度，默认关闭|

## 2. 输入

|图文件字段|含义|
|---|---|
|`vertex_count`|顶点数，整数，范围为 1 至 100000。顶点编号从 0 至 `vertex_count - 1`。|
|`edges`|有向边数组，至多 1000000 项。每项为 `[起点编号, 终点编号, 长度]`，长度为有限非负数，单位为米。同一有序顶点对只出现一次。|
|`source`、`target`|起点、终点的顶点编号，允许相等。|

## 3. 输出文件

`--output` 指定候选文件，格式为 UTF-8 JSON。

|候选文件字段|含义|
|---|---|
|`path`|最短简单路径的顶点编号数组，从起点到终点。同长时可返回任意一条。起终点相同则返回单个顶点，不可达则返回空数组。|

## 4. 最小输入输出示例

```text
python examples/interface_cli_example.py solve --graph graph.json --output path.json
```

`graph.json`

```json
{"vertex_count":4,"edges":[[0,1,1],[1,3,1],[0,2,2],[2,3,2]],"source":0,"target":3}
```

`path.json`

```json
{"path":[0,1,3]}
```

## 5. 标准流与退出码

《求解器方案》：sssp-workfront-sweep-proposal.md

|来源|事件|流|格式|内容|频率|
|---|---|---|---|---|---|
|CLI|全部调用|stdin|无|—|0 条|
|CLI|全部调用|stdout|无|—|0 条|
|CLI|写出候选文件（退出码 0）|—|无|—|0 条|
|CLI|参数或图文件无效（退出码 2）|stderr|`输入错误 <原因>`，一行|`<原因>` 为单行 JSON 字符串。|每次失败 1 条|
|CLI|求解失败或候选文件写入失败（退出码 1）|stderr|`求解失败 <原因>`，一行|`<原因>` 为单行 JSON 字符串。|每次失败 1 条|
|A0 WorkfrontSweep|启用进度且完成一轮前沿松弛，含重定向|stderr|`已完成轮次 <done>/<total>`，一行|`<done>` 为已完成轮数，从 1 起。`<total>` 为总轮数，未知时固定为 `?`。|每轮 1 条，立即刷新|
|A1 RelaxFrontier|全部调用|—|无|—|0 条|
|A2 ReconstructPathImpl|全部调用|—|无|—|0 条|
