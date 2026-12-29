#include "mps.hpp"

#ifdef __linux__
#include <cstdint>
#include <cstdio>
#include <dlfcn.h>
#include <string_view>

namespace {
// 驱动只在短命子进程加载，构建探针无需 CUDA 工具包。
class Driver {
    void* lib = dlopen("libcuda.so.1", RTLD_NOW | RTLD_LOCAL);

public:
    int device = 0;

    template<class... Args>
    int invoke(const char* name, Args... args) const {
        auto fn = reinterpret_cast<int (*)(Args...)>(dlsym(lib, name));
        if (!fn) throw std::runtime_error(dlerror());
        return fn(args...);
    }

    static void check(const char* name, int code) {
        if (code) throw std::runtime_error(std::string(name) + " returned CUDA error " + std::to_string(code));
    }

    template<class... Args>
    void call(const char* name, Args... args) const {
        check(name, invoke(name, args...));
    }

    Driver() {
        if (!lib) throw rt::Unavailable(dlerror());
        int code = invoke("cuInit", 0u);
        if (code == 100) throw rt::Unavailable("no CUDA device");
        check("cuInit", code);
        call("cuDeviceGet", &device, 0);
    }

    void discover() const {
        unsigned char uuid[16]{};
        call("cuDeviceGetUuid", uuid, device);
        std::printf("GPU-");
        for (int i = 0; i != 16; ++i) {
            if (i == 4 || i == 6 || i == 8 || i == 10) std::putchar('-');
            std::printf("%02x", static_cast<unsigned>(uuid[i]));
        }
        std::putchar('\n');
    }

    int allocate(bool pooled) const {
        void *context = nullptr, *stream = nullptr;
        call("cuDevicePrimaryCtxRetain", &context, device);
        call("cuCtxSetCurrent", context);
        unsigned long long pointer = 0;
        const auto api = pooled ? "cuMemAllocAsync" : "cuMemAlloc_v2";
        const int code = pooled ? invoke(api, &pointer, rt::probe_bytes, stream)
                                : invoke(api, &pointer, rt::probe_bytes);
        // 只接受这次申请本身返回的 CUDA_ERROR_OUT_OF_MEMORY。
        if (code != 2) {
            check(api, code);
            if (!pointer) throw std::runtime_error("null CUDA allocation");
            if (pooled) {
                void* pool = nullptr;
                std::uint64_t peak = 0;
                call("cuDeviceGetDefaultMemPool", &pool, device);
                call("cuMemPoolGetAttribute", pool, 6, &peak);  // CU_MEMPOOL_ATTR_RESERVED_MEM_HIGH
                if (peak != rt::probe_bytes) throw std::runtime_error("unexpected CUDA pool reservation");
                call("cuMemFreeAsync", pointer, stream);
            } else {
                call("cuMemFree_v2", pointer);
            }
            call("cuCtxSynchronize");
        }
        call("cuDevicePrimaryCtxRelease_v2", device);
        std::printf("%s %zu %d\n", api, rt::probe_bytes, code);
        return code == 2 ? 3 : 0;
    }
};
}  // namespace

int main(int argc, char** argv) {
    try {
        std::string_view option = argc == 2 ? argv[1] : "";
        if (option == "--direct" || option == "--async") return Driver().allocate(option == "--async");
        if (option != "--discover") throw std::invalid_argument("expected --discover, --direct or --async");
        Driver().discover();
        return 0;
    } catch (const rt::Unavailable& error) {
        std::fprintf(stderr, "%s\n", error.what());
        return 4;
    } catch (const std::exception& error) {
        std::fprintf(stderr, "%s\n", error.what());
        return 1;
    }
}
#else
int main() { return 4; }
#endif
