#pragma once

#include <cstddef>
#include <cstdint>
#include <vector>

namespace sssp {

using Indices = std::vector<int>;
using Distances = std::vector<double>;

/// §5.0 G，A1 入口校验 CSR 及顶点域。
struct Graph {
    Indices offsets;      ///< 各行首个边槽及末尾哨兵。
    Indices columns;      ///< 按行排列的目标顶点编号。
    Distances weights;    ///< 同序非负边权，单位为米。
};

/// A1 RelaxFrontier。graph 见 §5.0，frontier 为互异的本轮顶点编号。
/// distance 为非负米值或正无穷，parent 为顶点编号或 NIL（-1），均按顶点读写。
/// 只在严格降距时改写记录，返回按编号升序排列的改进顶点。
/// 无设备或无法保证设备运算无损时转宿主，宿主无法精确相加时抛出 range_error。
Indices relax_frontier(const Graph& graph, Distances& distance, Indices& parent, const Indices& frontier);

/// A1 宿主对拍入口，参数与输出同 relax_frontier，按给定前沿顺序展开。
Indices relax_frontier_cpu(const Graph& graph, Distances& distance, Indices& parent, const Indices& frontier);

/// A1 设备对拍入口，参数与输出同 relax_frontier，无法执行 CUDA 时抛出异常。
Indices relax_frontier_cuda(const Graph& graph, Distances& distance, Indices& parent, const Indices& frontier);

/// §6.15 按 A1 同名输入的物理形状返回本轮显存峰值字节数。
std::uint64_t relax_frontier_budget(
    const Graph& graph, const Distances& distance, const Indices& parent, const Indices& frontier);

/// §6.05 与 §6.15 共用，按图槽数、顶点数和本轮有效前沿长度计算字节数。
std::uint64_t frontier_reserve(std::size_t slots, std::size_t vertices, std::size_t active);

/// A1 查询本构建和运行环境是否有可用的 CUDA 设备。
bool cuda_available();

/// §6.15 本线程最近一次 A1 调用成功分配的设备工作区峰值字节数。
std::uint64_t device_peak_bytes();

/// §6.15 同一时刻的工作区申请量和客户端剩余显存，单位为字节。
struct WorkspaceSample {
    std::uint64_t live = 0;
    std::uint64_t free = 0;
};

/// 资源测试在本线程记录最大的存活工作区，传入 nullptr 停止采样。
void sample_workspace(WorkspaceSample* target) noexcept;

/// A1 本线程最近一次执行的 CUDA 错误码，未发生错误时为零。
int last_cuda_error();

/// §6.15 区分工作区 cudaMalloc 失败与其他阶段的同码错误。
bool last_cuda_allocation_failed();

}  // namespace sssp
