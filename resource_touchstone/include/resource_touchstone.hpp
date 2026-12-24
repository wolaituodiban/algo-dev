#pragma once
#include "resource_touchstone.h"

#include <array>
#include <memory>
#include <mutex>
#include <optional>
#include <stdexcept>
#include <string>
#include <vector>

namespace resource {

using Counts = std::array<uint64_t, 3>;

struct Unavailable : std::runtime_error {
    using std::runtime_error::runtime_error;
};

inline void check(int status, bool trace = false) {
    if (status == 0) return;
    const char* detail = trace ? rt_trace_error() : rt_error();
    if (status == 2) throw Unavailable(detail);
    throw std::runtime_error(detail);
}

class CudaTrace {
    void* handle = nullptr;
public:
    CudaTrace() { check(rt_trace_begin(&handle), true); }
    CudaTrace(const CudaTrace&) = delete;
    CudaTrace& operator=(const CudaTrace&) = delete;
    ~CudaTrace() { if (handle) rt_trace_end(handle); }

    uint64_t finish() {
        uint64_t current, peak, minimum;
        check(rt_trace_read(handle, &current, &peak, &minimum), true);
        auto status = rt_trace_end(handle);
        handle = nullptr;
        check(status, true);
        return peak;
    }
};

// Case supplies the entry and budget signatures, input adaptation, independent recount and worker command.
template<class Case>
struct ResourceTouchstone {
    typename Case::Entry entry;
    typename Case::Budget budget;
    uint64_t minimum, maximum;
    const char* error;
    Counts counts;

    void assert_minimum_budget() const { reserve(true); }
    void assert_maximum_budget() const { reserve(false); }
    void assert_minimum() const { trial(100); }
    void assert_upper() const { trial(105); }
    void assert_lower() const { trial(95); }
    void assert_compute() const { check(rt_check_compute(counts.data(), Case::recount().data())); }

    int worker(const std::string& phase) const {
        if (phase != "minimum" && phase != "upper" && phase != "lower") {
            throw std::invalid_argument("invalid worker phase");
        }
        CudaTrace trace;
        const auto sample = Case::measure(entry, phase == "minimum");
        return rt_report_measurement(trace.finish(), sample.live, sample.free);
    }

    struct State {
        std::mutex mutex;
        std::optional<uint64_t> small, large;
        std::unique_ptr<void, decltype(&rt_session_close)> session{nullptr, rt_session_close};
    };
    mutable State state{};

private:
    uint64_t reserve(bool small) const {
        std::lock_guard lock(state.mutex);
        auto& actual = small ? state.small : state.large;
        if (!actual) actual = Case::reserve(budget, small);
        check(rt_check_budget(small ? minimum : maximum, *actual));
        return *actual;
    }

    void trial(int percent) const {
        const auto bytes = reserve(percent == 100);
        std::lock_guard lock(state.mutex);
        if (!state.session) {
            void* handle = nullptr;
            check(rt_session_open(&handle));
            state.session.reset(handle);
        }
        const auto args = Case::command();
        std::vector<const char*> argv;
        for (const auto& arg : args) argv.push_back(arg.c_str());
        check(rt_run_native(state.session.get(), static_cast<int>(argv.size()), argv.data(),
                            percent, bytes, minimum, error));
    }
};
}  // namespace resource
