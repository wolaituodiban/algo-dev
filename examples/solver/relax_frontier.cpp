#include "relax_frontier.hpp"

#include <algorithm>
#include <cassert>
#include <cmath>
#include <limits>
#include <stdexcept>

#if SSSP_CUDA
#include "relax_frontier_cuda.hpp"
#include <memory>
#include <string>
#endif

namespace sssp {
namespace {

static_assert(sizeof(double) == 8 && sizeof(int) == 4 && sizeof(float) == 4);
constexpr int nil = -1;  // §5.0 无父节点
constexpr auto index_limit = std::numeric_limits<int>::max();
thread_local std::uint64_t peak = 0;
thread_local WorkspaceSample* sample = nullptr;
thread_local int error_code = 0;
thread_local bool allocation_failed = false;

/// §5.1 核验 A1 的 CSR 边槽、距离及顶点索引，返回顶点数。
int validate(const Graph& graph, const Distances& distance, const Indices& parent, const Indices& frontier) {
    const auto n = distance.size();
    const auto edges = graph.columns.size();
    if (!n || n > index_limit || edges > index_limit || parent.size() != n || frontier.size() > n ||
        graph.offsets.size() != n + 1 || graph.weights.size() != edges || graph.offsets.front() != 0 ||
        graph.offsets.back() != static_cast<int>(edges) || !std::is_sorted(graph.offsets.begin(), graph.offsets.end())) {
        throw std::invalid_argument("inconsistent CSR or vertex buffer dimensions");
    }
    const auto vertices = static_cast<int>(n);
    for (std::size_t i = 0; i < edges; ++i) {
        if (graph.columns[i] < 0 || graph.columns[i] >= vertices ||
            !std::isfinite(graph.weights[i]) || graph.weights[i] < 0) {
            throw std::invalid_argument("invalid edge target or weight");
        }
    }
    for (int v = 0; v < vertices; ++v) {
        if (!(distance[v] >= 0) || parent[v] < nil || parent[v] >= vertices) {
            throw std::invalid_argument("invalid distance or parent");
        }
    }
    std::vector<unsigned char> seen(n);
    for (int u : frontier) {
        if (u < 0 || u >= vertices || seen[u]) {
            throw std::invalid_argument("frontier must contain distinct vertex indices");
        }
        seen[u] = 1;
    }
    return vertices;
}

#ifndef NDEBUG
/// §6.11 对照轮初状态核验写回记录与升序前沿一一对应。
void verify(const Distances& before, const Indices& previous, const Distances& distance,
            const Indices& parent, const Indices& next) {
    auto it = next.begin();
    for (std::size_t v = 0; v < before.size(); ++v) {
        assert(distance[v] >= 0 && distance[v] <= before[v]);
        if (distance[v] < before[v]) {
            assert(parent[v] >= 0 && static_cast<std::size_t>(parent[v]) < before.size());
            assert(it != next.end() && *it == static_cast<int>(v));
            ++it;
        } else {
            assert(parent[v] == previous[v]);
        }
    }
    assert(it == next.end());
}
#endif

/// A1 按输入顺序在工作副本上串行提交，返回压实结果。§6.01 的精确性不成立时停止。
Indices host_round(const Graph& graph, Distances& distance, Indices& parent, const Indices& frontier) {
    std::vector<unsigned char> mark(distance.size());
    Indices next;
    next.reserve(distance.size());
    for (int u : frontier) {
        for (int edge = graph.offsets[u]; edge < graph.offsets[u + 1]; ++edge) {
            const int v = graph.columns[edge];
            const double source = distance[u];
            const double weight = graph.weights[edge];
            const double candidate = source + weight;
            // 两项非负，和减去较大项可精确计算，余数须等于较小项。
            if (std::isfinite(source) && candidate - std::max(source, weight) != std::min(source, weight)) {
                throw std::range_error("A1 candidate cannot be represented exactly in FP64");
            }
            const double old = distance[v];
            if (candidate < old) {
                distance[v] = candidate;
                parent[v] = u;
                mark[v] = 1;
            }
            assert(distance[v] == std::min(candidate, old));
        }
    }
    for (int v = 0; v < static_cast<int>(mark.size()); ++v) {
        if (mark[v]) {
            next.push_back(v);
        }
    }
    return next;
}

#if SSSP_CUDA

/// §6.01 先核验权重无损，再用公共二进制单位给本轮所有可能的有限候选留足有效位。
bool device_exact(const Graph& graph, const Distances& distance, const Indices& frontier) {
    double largest = 0;
    for (double weight : graph.weights) {
        if (weight > std::numeric_limits<float>::max() || static_cast<double>(static_cast<float>(weight)) != weight) {
            return false;
        }
        largest = std::max(largest, weight);
    }
    if (!largest || frontier.empty()) {
        return true;
    }
    // 有限源只会降距。若有无限源，它可能在本轮读取到沿其他活动行传播的有限值。
    int growth = 1;
    for (int u : frontier) {
        if (std::isfinite(distance[u])) {
            largest = std::max(largest, distance[u]);
        } else {
            growth = std::ilogb(static_cast<double>(frontier.size())) + 1;
        }
    }
    const int exponent = std::ilogb(largest) + 1 + growth;
    if (exponent > std::numeric_limits<double>::max_exponent) {
        return false;
    }
    const double unit = std::ldexp(1.0, exponent - std::numeric_limits<double>::digits);
    for (int u : frontier) {
        if (std::isfinite(distance[u]) && std::fmod(distance[u], unit) != 0) {
            return false;
        }
    }
    for (double weight : graph.weights) {
        if (std::fmod(weight, unit) != 0) {
            return false;
        }
    }
    return true;
}

/// A1 保留失败阶段和原始 CUDA 错误码。
void check(cudaError_t status, const char* stage) {
    if (status != cudaSuccess) {
        error_code = static_cast<int>(status);
        throw std::runtime_error(std::string(stage) + " (" + std::to_string(error_code) + ") " +
                                 cudaGetErrorString(status));
    }
}

/// A1 将非空输入完整传至对应设备视图。
template<class T>
void upload(T* destination, const std::vector<T>& source) {
    if (!source.empty()) {
        check(cudaMemcpy(destination, source.data(), source.size() * sizeof(T), cudaMemcpyHostToDevice), "upload");
    }
}

/// A1 在松弛和压实完成后收回给定数量的结果槽。
template<class T>
void download(T* destination, const T* source, std::size_t count) {
    if (count) {
        check(cudaMemcpy(destination, source, count * sizeof(T), cudaMemcpyDeviceToHost), "download");
    }
}

/// §6.15 单次 cudaMalloc，按元素对齐从大到小排列，mark 位于末尾，无填充及额外全局工作区。
/// A1 的 distance 和 parent 在成功返回时写回，返回 nextF 有效前缀。
Indices device_round(const Graph& graph, Distances& distance, Indices& parent, const Indices& frontier) {
    const auto n = distance.size();
    const auto edges = graph.columns.size();
    const auto active = frontier.size();
    const std::vector<float> weights(graph.weights.begin(), graph.weights.end());
    const auto bytes = n * sizeof(double) + (graph.offsets.size() + edges + 3 * n + active) * sizeof(int)
                     + edges * sizeof(float) + n * sizeof(unsigned char);
    check(device::prepare(static_cast<int>(n), static_cast<int>(active)), "load kernels");
    void* address = nullptr;
    const auto status = cudaMalloc(&address, bytes);
    allocation_failed = status != cudaSuccess;
    check(status, "cudaMalloc");
    std::unique_ptr<void, decltype(&cudaFree)> storage(address, &cudaFree);
    peak = bytes;

    device::Frontier view{};
    view.distance = static_cast<double*>(address);
    view.offsets = reinterpret_cast<int*>(view.distance + n);
    view.columns = view.offsets + graph.offsets.size();
    view.weights = reinterpret_cast<float*>(view.columns + edges);
    view.parent = reinterpret_cast<int*>(view.weights + edges);
    view.current = view.parent + n;
    view.next = view.current + n;
    view.neighbors = view.next + n;
    view.mark = reinterpret_cast<unsigned char*>(view.neighbors + active);
    view.vertices = static_cast<int>(n);
    view.active = static_cast<int>(active);
    assert(view.mark + n == static_cast<unsigned char*>(address) + bytes);

    upload(view.offsets, graph.offsets);
    upload(view.columns, graph.columns);
    upload(view.weights, weights);
    upload(view.distance, distance);
    upload(view.parent, parent);
    upload(view.current, frontier);
    check(cudaMemset(view.next, 0, n * sizeof(int)), "clear locks");
    check(cudaMemset(view.mark, 0, n), "clear marks");
    check(device::launch(view), "launch");

    int count;
    download(&count, view.current + n - 1, 1);
    if (count < 0 || count > view.vertices) {
        throw std::runtime_error("invalid compacted frontier length");
    }
    Indices next(count);
    download(next.data(), view.next, next.size());
    download(distance.data(), view.distance, n);
    download(parent.data(), view.parent, n);
    if (sample && bytes > sample->live) {
        std::size_t free, total;
        check(cudaMemGetInfo(&free, &total), "cudaMemGetInfo");
        *sample = {bytes, free};
    }
    check(cudaFree(storage.release()), "cudaFree");
    return next;
}

#endif

enum class Backend { automatic, host, cuda };

/// A1 统一校验和调度，只提交整轮成功的距离与父指针。设备执行异常直接传播。
Indices run(Backend backend, const Graph& graph, Distances& distance, Indices& parent, const Indices& frontier) {
    peak = 0;
    error_code = 0;
    allocation_failed = false;
    validate(graph, distance, parent, frontier);
    Distances updated = distance;
    Indices parents = parent;
    Indices next;
#if SSSP_CUDA
    if (backend != Backend::host && cuda_available() && device_exact(graph, distance, frontier)) {
        next = device_round(graph, updated, parents, frontier);
    } else
#endif
    {
        if (backend == Backend::cuda) {
            throw std::runtime_error("A1 requires an available CUDA device and lossless input");
        }
        next = host_round(graph, updated, parents, frontier);
    }
#ifndef NDEBUG
    verify(distance, parent, updated, parents, next);
#endif
    distance.swap(updated);
    parent.swap(parents);
    return next;
}

}  // namespace

Indices relax_frontier(const Graph& graph, Distances& distance, Indices& parent, const Indices& frontier) {
    return run(Backend::automatic, graph, distance, parent, frontier);
}

Indices relax_frontier_cpu(const Graph& graph, Distances& distance, Indices& parent, const Indices& frontier) {
    return run(Backend::host, graph, distance, parent, frontier);
}

Indices relax_frontier_cuda(const Graph& graph, Distances& distance, Indices& parent, const Indices& frontier) {
    return run(Backend::cuda, graph, distance, parent, frontier);
}

std::uint64_t frontier_reserve(std::size_t slots, std::size_t vertices, std::size_t active) {
    if (vertices > index_limit || active > vertices || slots > 3ULL * index_limit + 1) {
        throw std::invalid_argument("invalid A1 workspace shape");
    }
    const auto inputs = 4ULL * slots + (8ULL + 4 + 4) * vertices;
    const auto following = (1ULL + 4) * vertices;
    return inputs + following + 4ULL * active;
}

std::uint64_t relax_frontier_budget(
    const Graph& graph, const Distances& distance, const Indices& parent, const Indices& frontier) {
    const auto n = validate(graph, distance, parent, frontier);
    return frontier_reserve(graph.offsets.size() + graph.columns.size() + graph.weights.size(), n, frontier.size());
}

bool cuda_available() {
#if SSSP_CUDA
    int count = 0;
    const auto status = cudaGetDeviceCount(&count);
    if (status == cudaErrorNoDevice || status == cudaErrorInsufficientDriver) {
        error_code = static_cast<int>(status);
        return false;
    }
    check(status, "cudaGetDeviceCount");
    return count != 0;
#else
    return false;
#endif
}

std::uint64_t device_peak_bytes() {
    return peak;
}

void sample_workspace(WorkspaceSample* target) noexcept {
    sample = target;
}

int last_cuda_error() {
    return error_code;
}

bool last_cuda_allocation_failed() {
    return allocation_failed;
}

}  // namespace sssp
