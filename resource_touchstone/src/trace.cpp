#include "resource_touchstone.h"

#if defined(RT_WITH_CUPTI)

#include "trace.hpp"

#include <cupti.h>

#include <atomic>
#include <cstdio>
#include <mutex>
#include <string_view>

namespace {
struct Callback {
    CUpti_CallbackDomain domain;
    CUpti_CallbackId id;
    const char* name;
};

constexpr Callback callbacks[] = {
    {CUPTI_CB_DOMAIN_DRIVER_API, CUPTI_DRIVER_TRACE_CBID_cuMemAlloc_v2, "cuMemAlloc_v2"},
    {CUPTI_CB_DOMAIN_DRIVER_API, CUPTI_DRIVER_TRACE_CBID_cuMemFree_v2, "cuMemFree_v2"},
    {CUPTI_CB_DOMAIN_RUNTIME_API, CUPTI_RUNTIME_TRACE_CBID_cudaMalloc_v3020, "cudaMalloc"},
    {CUPTI_CB_DOMAIN_RUNTIME_API, CUPTI_RUNTIME_TRACE_CBID_cudaFree_v3020, "cudaFree"},
};

// Each isolated worker has one subscriber. Its storage outlives even a failed unsubscribe.
// Never hold the event lock while calling CUPTI, which may wait for an outstanding callback.
std::mutex lifecycle, events;
CUpti_SubscriberHandle subscriber = nullptr;
resource_touchstone::DirectBytes bytes;
std::atomic<const char*> fault{nullptr};
thread_local char diagnostic[256];

const char* record(CUpti_CallbackDomain domain, CUpti_CallbackId id, const CUpti_CallbackData& call) {
    if (call.callbackSite != CUPTI_API_EXIT) {
        return nullptr;
    }
    if (!call.functionReturnValue || !call.functionParams) {
        return "missing CUDA callback data";
    }
    const void* params = call.functionParams;
    if (domain == CUPTI_CB_DOMAIN_DRIVER_API) {
        if (*static_cast<const CUresult*>(call.functionReturnValue) != CUDA_SUCCESS) {
            return nullptr;
        }
        if (id == CUPTI_DRIVER_TRACE_CBID_cuMemAlloc_v2) {
            const auto& p = *static_cast<const cuMemAlloc_v2_params*>(params);
            return p.dptr ? bytes.allocate(*p.dptr, p.bytesize) : "missing cuMemAlloc_v2 output";
        }
        if (id == CUPTI_DRIVER_TRACE_CBID_cuMemFree_v2) {
            bytes.free(static_cast<const cuMemFree_v2_params*>(params)->dptr);
            return nullptr;
        }
    } else if (domain == CUPTI_CB_DOMAIN_RUNTIME_API) {
        if (*static_cast<const cudaError_t*>(call.functionReturnValue) != cudaSuccess) {
            return nullptr;
        }
        if (id == CUPTI_RUNTIME_TRACE_CBID_cudaMalloc_v3020) {
            const auto& p = *static_cast<const cudaMalloc_v3020_params*>(params);
            return p.devPtr ? bytes.allocate(reinterpret_cast<uintptr_t>(*p.devPtr), p.size) : "missing cudaMalloc output";
        }
        if (id == CUPTI_RUNTIME_TRACE_CBID_cudaFree_v3020) {
            bytes.free(reinterpret_cast<uintptr_t>(static_cast<const cudaFree_v3020_params*>(params)->devPtr));
            return nullptr;
        }
    }
    return "unexpected CUDA callback";
}

void CUPTIAPI observe(void*, CUpti_CallbackDomain domain, CUpti_CallbackId id, const void* data) noexcept {
    try {
        std::lock_guard lock(events);
        if (!fault.load()) {
            const auto* call = static_cast<const CUpti_CallbackData*>(data);
            if (const char* error = call ? record(domain, id, *call) : "empty CUDA callback") {
                fault = error;
            }
        }
    } catch (...) {
        fault = "incomplete CUDA allocation trace";
    }
}

int fail(const char* reason) noexcept {
    std::snprintf(diagnostic, sizeof(diagnostic), "%s", reason);
    return 1;
}

int cupti_error(const char* operation, CUptiResult code) noexcept {
    std::snprintf(diagnostic, sizeof(diagnostic), "%s failed with CUPTI status %d", operation, static_cast<int>(code));
    return 1;
}

template<class F>
int guarded(F action) noexcept {
    try {
        std::lock_guard lock(lifecycle);
        diagnostic[0] = 0;
        return action();
    } catch (...) {
        return fail("CUDA allocation trace failed");
    }
}

int enable(const Callback& cb) {
    const char* name = nullptr;
    auto result = cuptiGetCallbackName(cb.domain, cb.id, &name);
    if (result != CUPTI_SUCCESS) {
        return cupti_error("cuptiGetCallbackName", result);
    }
    std::string_view actual = name ? name : "";
    if (cb.domain == CUPTI_CB_DOMAIN_RUNTIME_API && actual.size() >= 6 && actual.substr(actual.size() - 6) == "_v3020") {
        actual.remove_suffix(6);
    }
    if (actual != cb.name) {
        return fail("unexpected CUPTI callback name");
    }
    result = cuptiEnableCallback(1, subscriber, cb.domain, cb.id);
    return result == CUPTI_SUCCESS ? 0 : cupti_error("cuptiEnableCallback", result);
}

int close_trace() {
    const auto result = cuptiUnsubscribe(subscriber);
    if (result != CUPTI_SUCCESS) {
        return cupti_error("cuptiUnsubscribe", result);
    }
    subscriber = nullptr;
    std::lock_guard lock(events);
    bytes = {};
    return 0;
}

template<class F>
int access_trace(void* handle, F use) {
    return guarded([&] {
        if (!handle || handle != subscriber) {
            return fail("invalid CUDA trace handle");
        }
        std::lock_guard lock(events);
        if (const char* error = fault.load()) {
            return fail(error);
        }
        use();
        return 0;
    });
}
}  // namespace

extern "C" int rt_trace_begin(void** handle) {
    return guarded([&] {
        if (!handle || subscriber) {
            return fail("missing output handle or active CUDA trace");
        }
        *handle = nullptr;
        fault = nullptr;
        CUpti_SubscriberHandle next = nullptr;
        auto result = cuptiSubscribe(&next, observe, nullptr);
        if (result != CUPTI_SUCCESS) {
            return cupti_error("cuptiSubscribe", result);
        }
        subscriber = next;
        for (const auto& cb : callbacks) {
            if (enable(cb)) {
                close_trace();
                return 1;
            }
        }
        *handle = subscriber;
        return 0;
    });
}

extern "C" int rt_trace_read(void* handle, uint64_t* current, uint64_t* peak, uint64_t* minimum) {
    if (!current || !peak || !minimum) {
        return fail("missing CUDA trace output");
    }
    return access_trace(handle, [&] {
        *current = bytes.current;
        *peak = bytes.peak;
        *minimum = bytes.minimum;
    });
}

extern "C" int rt_trace_reset(void* handle) {
    return access_trace(handle, [] { bytes.reset_peak(); });
}

extern "C" int rt_trace_end(void* handle) {
    return guarded([&] {
        if (!handle || handle != subscriber) {
            return fail("invalid CUDA trace handle");
        }
        if (close_trace()) {
            return 1;
        }
        if (const char* error = fault.load()) {
            return fail(error);
        }
        return 0;
    });
}

extern "C" const char* rt_trace_error() {
    return diagnostic;
}

#else

extern "C" int rt_trace_begin(void** handle) {
    if (handle) {
        *handle = nullptr;
    }
    return 2;
}

extern "C" int rt_trace_read(void*, uint64_t*, uint64_t*, uint64_t*) { return 2; }
extern "C" int rt_trace_reset(void*) { return 2; }
extern "C" int rt_trace_end(void*) { return 2; }
extern "C" const char* rt_trace_error() { return "CUDA direct allocation tracing requires a CUPTI build"; }

#endif
