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

    int allocate() const {
        void *context = nullptr, *pool = nullptr, *stream = nullptr;
        call("cuDevicePrimaryCtxRetain", &context, device);
        call("cuCtxSetCurrent", context);
        call("cuDeviceGetDefaultMemPool", &pool, device);
        constexpr int reserved_high = 6;  // CU_MEMPOOL_ATTR_RESERVED_MEM_HIGH
        std::uint64_t peak = 0;
        call("cuMemPoolSetAttribute", pool, reserved_high, &peak);
        unsigned long long pointer = 0;
        const int code = invoke("cuMemAllocAsync", &pointer, rt::probe_bytes, stream);
        // 只有本次分配的 CUDA_ERROR_OUT_OF_MEMORY 才能证明下限生效。
        if (code != 2) {
            check("cuMemAllocAsync", code);
            call("cuMemFreeAsync", pointer, stream);
            call("cuCtxSynchronize");
            call("cuMemPoolGetAttribute", pool, reserved_high, &peak);
        }
        call("cuDevicePrimaryCtxRelease_v2", device);
        if (code == 2) {
            std::puts("cuMemAllocAsync 2");
            return 3;
        }
        std::printf("%llu\n", static_cast<unsigned long long>(peak));
        return 0;
    }
};
}  // namespace

int main(int argc, char** argv) {
    try {
        std::string_view option = argc == 2 ? argv[1] : "";
        if (option == "--allocate") return Driver().allocate();
        if (option != "--discover") throw std::invalid_argument("expected --discover or --allocate");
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
