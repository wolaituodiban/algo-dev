// A2 整路径查重。由 C# 管理工作区和错误归因，设备只写位图和重复标记。
#include <cuda_runtime.h>

#ifdef _WIN32
#define API extern "C" __declspec(dllexport)
#else
#define API extern "C"
#endif

namespace {
constexpr unsigned threads = 256;

__global__ void mark(const unsigned* path, unsigned n, unsigned* bitmap, unsigned* result) {
    const unsigned i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n) return;
    const unsigned v = path[i];
    const unsigned mask = 1u << (v & 31);
    const unsigned old = atomicOr(bitmap + (v >> 5), mask);
    if (old & mask) atomicOr(result, 1u);
}
}

API int prepare() {
    cudaFuncAttributes attributes;
    return cudaFuncGetAttributes(&attributes, mark);
}

API int allocate(void** ptr, size_t bytes) { return cudaMalloc(ptr, bytes); }

API int release(void* ptr) { return cudaFree(ptr); }

API int scan(unsigned* buffer, const int* path, unsigned n, unsigned words, int* result, size_t* free_bytes) {
    unsigned* bitmap = buffer + n;
    unsigned* flag = bitmap + words;
    auto rc = cudaMemcpy(buffer, path, n * sizeof(int), cudaMemcpyHostToDevice);
    if (rc != cudaSuccess) return rc;
    rc = cudaMemset(bitmap, 0, (words + 1) * sizeof(unsigned));
    if (rc != cudaSuccess) return rc;
    mark<<<(n + threads - 1) / threads, threads>>>(buffer, n, bitmap, flag);
    rc = cudaGetLastError();
    if (rc != cudaSuccess) return rc;
    rc = cudaMemcpy(result, flag, sizeof(int), cudaMemcpyDeviceToHost);
    if (rc != cudaSuccess) return rc;
    size_t total;
    return cudaMemGetInfo(free_bytes, &total);
}
