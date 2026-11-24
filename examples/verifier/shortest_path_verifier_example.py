def has_duplicate_prefix(path, index):
    """A1 HasDuplicatePrefix。按顺序扫描整数顶点序列中 index 之前的位置，返回是否出现当前顶点。"""
    duplicate = False
    vertex = path[index]
    for previous in range(index):
        if path[previous] == vertex:
            duplicate = True
            return duplicate
    return duplicate


def evaluate_path(graph: dict[int, set[int]], weights, path):
    """A0 EvaluatePath。顺序累加边权并检查前缀重复，返回长度、C1 判定和无候选标记。

    graph 按顶点存储出邻点集合。weights 将有向边映射到非负米值。
    path 是整数顶点序列。无候选时长度为 None。
    """
    no_candidate = not path
    if no_candidate:
        return None, False, no_candidate

    length = 0
    duplicate = False
    last_index = len(path) - 1
    for index in range(last_index):
        start, end = path[index], path[index + 1]
        if end not in graph.get(start, ()):
            raise ValueError(f"图中不存在有向边 ({start}, {end})")
        length += weights[start, end]
        duplicate = duplicate or has_duplicate_prefix(path, index)
    if path[last_index] not in graph:
        raise ValueError(f"图中不存在顶点 {path[last_index]}")
    duplicate = duplicate or has_duplicate_prefix(path, last_index)
    return length, not duplicate, no_candidate
