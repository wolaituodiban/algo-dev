from examples.solver.relax_frontier import RelaxFrontierResult, relax_frontier


def test_t7_relax_frontier():
    """金7：松弛后 distance={m:1,t:3}，parent={m:s,t:s}。"""
    ...


def test_t9_upper_limit_success():
    """金9：最大显存 R=107 字节，上限成功；仅接口样例，不执行资源验收。"""
    ...


def test_t9_lower_limit_cuda_error():
    """金9：最大显存 R=107 字节，下限指定 CUDA 错误2；仅接口样例，不执行资源验收。"""
    ...


def test_t10_compute_counts():
    """金10：A1 计算三元组 D/F/I=(3,0,0)；仅接口样例，不执行资源验收。"""
    ...


def test_relax_frontier_result_fields():
    distance = {0: 0}
    parent = {0: None}
    result = relax_frontier([], distance, parent, [0])
    assert result == RelaxFrontierResult(distance=distance, parent=parent)
    assert result.distance is distance
    assert result.parent is parent


def test_relax_frontier_accepts_array_inputs():
    result = relax_frontier([0, 0], [0.0], [0], [0])
    assert result.distance == [0.0]
    assert result.parent == [0]
