#include "relax_frontier.hpp"

#include <algorithm>
#include <cstdio>
#include <stdexcept>

#ifdef _WIN32
#define API extern "C" __declspec(dllexport)
#else
#define API extern "C"
#endif

namespace {
thread_local char diagnostic[512];

/// 保留 CUDA 分配错误码，其他异常按种类交给 Python 适配器。
int failure(const std::exception& error) noexcept {
    std::snprintf(diagnostic, sizeof(diagnostic), "%s", error.what());
    if (dynamic_cast<const std::invalid_argument*>(&error)) {
        return -1;
    }
    if (dynamic_cast<const std::range_error*>(&error)) {
        return -2;
    }
    return sssp::last_cuda_allocation_failed() && sssp::last_cuda_error() == 2 ? -3 : -4;
}
}  // namespace

/// 在调用线程上启停 A0 的跨轮采样。
API void sssp_sample_workspace(sssp::WorkspaceSample* target) noexcept {
    sssp::sample_workspace(target);
}

API const char* sssp_diagnostic() noexcept {
    return diagnostic;
}

/// Python 按已核验的长度提供连续数组。成功时写回两个状态数组和 next 的有效前缀，返回其长度。
API int sssp_relax(int n, int edges, const int* offsets, const int* columns, const double* weights,
                   double* distance, int* parent, int active, const int* frontier, int* next) noexcept {
    try {
        sssp::Graph graph{
            {offsets, offsets + n + 1}, {columns, columns + edges}, {weights, weights + edges}};
        sssp::Distances d(distance, distance + n);
        sssp::Indices p(parent, parent + n);
        const auto result = sssp::relax_frontier(graph, d, p, {frontier, frontier + active});
        std::copy(d.begin(), d.end(), distance);
        std::copy(p.begin(), p.end(), parent);
        std::copy(result.begin(), result.end(), next);
        return static_cast<int>(result.size());
    } catch (const std::exception& error) {
        return failure(error);
    }
}

/// A0 预算只持有各轮形状，无需构造虚拟顶点数据。
API std::int64_t sssp_reserve(std::size_t slots, std::size_t vertices, std::size_t active) noexcept {
    try {
        return static_cast<std::int64_t>(sssp::frontier_reserve(slots, vertices, active));
    } catch (const std::exception& error) {
        return failure(error);
    }
}
