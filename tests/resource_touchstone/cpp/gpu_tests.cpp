#include "resource_touchstone.hpp"

#include <cuda.h>
#include <cstdio>
#include <filesystem>

namespace {
constexpr uint64_t mib = 1 << 20;

void cuda_check(CUresult code) {
    if (code != CUDA_SUCCESS) throw std::runtime_error("CUDA error " + std::to_string(code));
}

struct Sample { uint64_t live, free; };
struct OutOfMemory { int code; };
struct Admission { uint64_t requested, available; };
bool check_capacity = false;

Sample allocate(uint64_t elements) {
    CUdeviceptr pointer;
    auto bytes = elements * sizeof(uint32_t);
    if (check_capacity) {
        size_t available, total;
        cuda_check(cuMemGetInfo(&available, &total));
        if (bytes > available) throw Admission{bytes, available};
    }
    auto code = cuMemAlloc(&pointer, bytes);
    if (code == CUDA_ERROR_OUT_OF_MEMORY) throw OutOfMemory{code};
    cuda_check(code);
    size_t free, total;
    auto status = cuMemGetInfo(&free, &total);
    cuda_check(cuMemFree(pointer));
    cuda_check(status);
    return {bytes, free};
}

struct Case {
    using Entry = decltype(&allocate);
    using Budget = uint64_t (*)(uint64_t);

    static uint64_t count(bool small) { return small ? mib : 24 * mib; }
    static uint64_t reserve(Budget budget, bool small) { return budget(count(small)); }
    static Sample measure(Entry entry, bool small) { return entry(count(small)); }
    static resource::Counts recount() { return {2, 3, 2 + 3}; }
    static std::vector<std::string> command() {
        return {std::filesystem::canonical("/proc/self/exe").string(), check_capacity ? "admission" : "direct"};
    }
};
}

int main(int argc, char** argv) {
    if (argc < 2) return 1;
    check_capacity = std::string(argv[1]) == "admission";
    resource::ResourceTouchstone<Case> test{
        allocate, [](uint64_t n) { return n * sizeof(uint32_t); }, 4 * mib, 96 * mib,
        check_capacity ? "admission(grid)" : "CUDA错误2", {2, 3, 5}};
    try {
        if (argc == 3) {
            cuda_check(cuInit(0));
            CUdevice device;
            CUcontext context;
            cuda_check(cuDeviceGet(&device, 0));
            cuda_check(cuDevicePrimaryCtxRetain(&context, device));
            cuda_check(cuCtxSetCurrent(context));
            try {
                const int code = test.worker(argv[2]);
                cuda_check(cuDevicePrimaryCtxRelease(device));
                return code;
            } catch (Admission error) {
                cuda_check(cuDevicePrimaryCtxRelease(device));
                return rt_report_admission("grid", error.requested, error.available);
            } catch (OutOfMemory error) {
                cuda_check(cuDevicePrimaryCtxRelease(device));
                return rt_report_oom("cuMemAlloc", error.code);
            }
        }
        test.assert_minimum_budget();
        test.assert_maximum_budget();
        test.assert_compute();
        test.assert_minimum();
        test.assert_upper();
        test.assert_lower();
        std::puts("C++ minimum, upper and lower checks passed");
        return 0;
    } catch (const resource::Unavailable& error) {
        std::fprintf(stderr, "%s\n", error.what());
        return 77;
    } catch (const std::exception& error) {
        std::fprintf(stderr, "%s\n", error.what());
        return 1;
    }
}
