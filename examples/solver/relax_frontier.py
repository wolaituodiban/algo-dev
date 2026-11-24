def relax_frontier(graph, distance, parent, frontier):
    """A1 RelaxFrontier 接口样例。

    输入：graph 为 CSR 图，distance、parent 和 frontier 为当前状态。
    输出：松弛后的 distance 和 parent。
    接口占位：未执行松弛，当前原样返回 distance、parent。
    """
    return distance, parent


def relax_frontier_budget(graph, distance, parent, frontier):
    """A1 RelaxFrontier 的显存预算接口样例。

    输入：与 relax_frontier 相同的 graph、distance、parent 和 frontier。
    输出：以字节为单位的整数预算。
    接口占位：返回 0，该值不是实际预算结果。
    """
    return 0
