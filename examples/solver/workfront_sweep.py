def workfront_sweep(graph, source, target) -> list[int] | None:
    """A0 WorkfrontSweep 接口样例。

    输入：graph 为 CSR 图，source 和 target 为起终点。
    输出：最短路径或不可达状态。
    接口占位：未实现方案计算，当前返回 None。
    """
    return None


def workfront_sweep_budget(graph, source, target):
    """A0 WorkfrontSweep 的显存预算接口样例。

    输入：与 workfront_sweep 相同的 graph、source 和 target。
    输出：以字节为单位的整数预算。
    接口占位：返回 0，该值不是实际预算结果。
    """
    return 0
