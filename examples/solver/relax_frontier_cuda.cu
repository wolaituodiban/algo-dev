#include "relax_frontier_cuda.hpp"

#include <cub/block/block_scan.cuh>
#include <cuda/atomic>

namespace sssp::device {
namespace {

constexpr int threads = 256;
using Scan = cub::BlockScan<int, threads>;
using Label = cuda::atomic_ref<double, cuda::thread_scope_device>;

/// A1 每个活动顶点一个线程。锁覆盖目标的旧值判定、成对提交和标记。
__global__ void relax(Frontier view) {
    const int id = blockIdx.x * blockDim.x + threadIdx.x;
    if (id >= view.active) {
        return;
    }
    const int u = view.current[id];
    Label source(view.distance[u]);
    for (int edge = view.offsets[u]; edge < view.offsets[u + 1]; ++edge) {
        view.neighbors[id] = view.columns[edge];
        const int v = view.neighbors[id];
        const double candidate = source.load(cuda::memory_order_acquire) + static_cast<double>(view.weights[edge]);
        cuda::atomic_ref<int, cuda::thread_scope_device> lock(view.next[v]);
        // 在成功分支内释放，避免同一 warp 的等待线程阻塞持锁线程。
        while (true) {
            if (lock.exchange(1, cuda::memory_order_acquire) == 0) {
                Label target(view.distance[v]);
                const double old = target.load(cuda::memory_order_relaxed);
                if (candidate < old) {
                    view.parent[v] = u;
                    target.store(candidate, cuda::memory_order_release);
                    view.mark[v] = 1;
                }
                lock.store(0, cuda::memory_order_release);
                break;
            }
        }
    }
}

/// A1 压实。每块统计局部标记数，写入已消费的 F。
__global__ void count_marks(Frontier view) {
    const int v = blockIdx.x * blockDim.x + threadIdx.x;
    const int count = __syncthreads_count(v < view.vertices && view.mark[v]);
    if (threadIdx.x == 0) {
        view.current[blockIdx.x] = count;
    }
}

/// A1 在 counts 前 size 项就地生成块内含自身前缀和，多块时在其后追加块和。
__global__ void scan_counts(int* counts, int size) {
    __shared__ Scan::TempStorage storage;
    const int i = blockIdx.x * blockDim.x + threadIdx.x;
    const int count = i < size ? counts[i] : 0;
    int prefix, total;
    Scan(storage).InclusiveSum(count, prefix, total);
    if (i < size) {
        counts[i] = prefix;
    }
    if (threadIdx.x == 0 && gridDim.x > 1) {
        counts[size + blockIdx.x] = total;
    }
}

/// A1 将上一层的全局块前缀加到 counts 前 size 项的局部前缀。
__global__ void add_offsets(int* counts, int size) {
    const int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (blockIdx.x > 0 && i < size) {
        counts[i] += counts[size + blockIdx.x - 1];
    }
}

/// A1 由前序块总数和块内排位确定唯一升序位置。末块给出 nextF 的有效长度。
__global__ void compact(Frontier view) {
    __shared__ Scan::TempStorage storage;
    const int v = blockIdx.x * blockDim.x + threadIdx.x;
    const int marked = v < view.vertices && view.mark[v];
    const int base = blockIdx.x ? view.current[blockIdx.x - 1] : 0;
    int rank, total;
    Scan(storage).ExclusiveSum(marked, rank, total);
    if (marked) {
        view.next[base + rank] = v;
    }
    if (blockIdx.x == gridDim.x - 1 && threadIdx.x == 0) {
        view.current[view.vertices - 1] = base + total;
    }
}

/// A1 覆盖正数 size 个槽位所需的块数。
int blocks(int size) {
    return 1 + (size - 1) / threads;
}

/// A1 对 F 中 size 个块计数分层扫描，返回首个发射错误。每层取上层槽数的 1/256 向上取整。
cudaError_t scan(int* counts, int size) {
    const int groups = blocks(size);
    scan_counts<<<groups, threads>>>(counts, size);
    cudaError_t status = cudaGetLastError();
    if (groups == 1 || status != cudaSuccess) {
        return status;
    }
    status = scan(counts + size, groups);
    if (status != cudaSuccess) {
        return status;
    }
    add_offsets<<<groups, threads>>>(counts, size);
    return cudaGetLastError();
}

}  // namespace

cudaError_t prepare(int vertices, int active) {
    cudaFuncAttributes attributes;
    if (active) {
        if (auto status = cudaFuncGetAttributes(&attributes, relax); status != cudaSuccess) {
            return status;
        }
    }
    if (vertices > threads) {
        if (auto status = cudaFuncGetAttributes(&attributes, count_marks); status != cudaSuccess) {
            return status;
        }
        if (auto status = cudaFuncGetAttributes(&attributes, scan_counts); status != cudaSuccess) {
            return status;
        }
        if (vertices > threads * threads) {
            if (auto status = cudaFuncGetAttributes(&attributes, add_offsets); status != cudaSuccess) {
                return status;
            }
        }
    }
    return cudaFuncGetAttributes(&attributes, compact);
}

cudaError_t launch(Frontier view) {
    if (view.active) {
        relax<<<blocks(view.active), threads>>>(view);
        if (auto status = cudaGetLastError(); status != cudaSuccess) {
            return status;
        }
    }
    const int groups = blocks(view.vertices);
    if (groups > 1) {
        count_marks<<<groups, threads>>>(view);
        if (auto status = cudaGetLastError(); status != cudaSuccess) {
            return status;
        }
        if (auto status = scan(view.current, groups); status != cudaSuccess) {
            return status;
        }
    }
    compact<<<groups, threads>>>(view);
    return cudaGetLastError();
}

}  // namespace sssp::device
