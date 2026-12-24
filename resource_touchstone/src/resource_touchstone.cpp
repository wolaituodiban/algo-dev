#include "resource_touchstone.h"
#include "mps.hpp"

#include <algorithm>
#include <cstdio>
#include <limits>
#include <memory>
#include <optional>
#include <sstream>
#include <string>
#include <vector>

namespace {
constexpr uint64_t mib = 1 << 20;
thread_local char diagnostic[2048];

void require(bool ok, const std::string& message) {
    if (!ok) throw std::runtime_error(message);
}

template<class F>
int checked(F function) noexcept {
    try {
        function();
        return 0;
    } catch (const rt::Unavailable& e) {
        std::snprintf(diagnostic, sizeof diagnostic, "%s", e.what());
        return 2;
    } catch (const std::exception& e) {
        std::snprintf(diagnostic, sizeof diagnostic, "%s", e.what());
    } catch (...) {
        std::snprintf(diagnostic, sizeof diagnostic, "unknown resource error");
    }
    return 1;
}

uint64_t add(uint64_t a, uint64_t b) {
    require(a <= UINT64_MAX - b, "byte count overflow");
    return a + b;
}

uint64_t overhead(uint64_t cap, uint64_t peak, uint64_t live, uint64_t free_bytes) {
    require(peak == live, "workspace sample does not match the measured peak");
    require(live <= cap && free_bytes <= cap - live, "invalid free memory at live workspace peak");
    return cap - live - free_bytes;
}

uint64_t round_up(uint64_t bytes) {
    return add(bytes, mib - 1) / mib * mib;
}

const char* phase(int percent) {
    switch (percent) {
        case 100: return "minimum";
        case 105: return "upper";
        case 95: return "lower";
        default: throw std::invalid_argument("invalid trial percentage");
    }
}

uint64_t limit(uint64_t headroom, uint64_t reserve, int percent) {
    phase(percent);
    require(percent == 100 || reserve, "maximum reserve must be positive");
    const auto total = add(headroom, reserve);
    // Ceil to bytes before rounding to MiB. Keep the lower limit strictly below H + R.
    if (percent == 95) {
        const auto lower = std::min(round_up(total - reserve / 20) / mib, (total - 1) / mib);
        require(lower > 0, "no positive MiB lower limit below headroom plus reserve");
        return lower;
    }
    const auto extra = percent == 105 ? reserve / 20 + (reserve % 20 != 0) : 0;
    return round_up(add(total, extra)) / mib;
}

void check(int percent, uint64_t expected, const rt_result& result) {
    phase(percent);
    require(!result.timed_out, "child timed out");
    require(result.exit_code >= 0, "child has no normal process exit");
    const bool input = percent == 95 && result.calls == 0 && result.input_oom;
    require(result.calls == 1 || input, "child must report exactly one entry dispatch");
    if (percent == 95) {
        require(result.exit_code == 3 && result.status == RT_ALLOCATION_ERROR,
                "expected a child allocation error (exit 3)");
        require(result.has_error && result.matches_error, "allocation error did not match documented errors");
    } else {
        require(!result.exit_code && result.status == RT_SUCCESS && !result.has_error,
                "expected successful entry completion (exit 0)");
        require(result.has_peak && result.peak == expected, "expected measured peak " + std::to_string(expected)
                + " integer bytes, got " + (result.has_peak ? std::to_string(result.peak) : "no measurement"));
    }
}

bool allocator(const std::string& api) {
    return api == "cudaMalloc" || api == "cuMemAlloc";
}

uint64_t validate(const rt_process& child, int percent, uint64_t expected, uint64_t cap, const char* rule) {
    require(child.out && child.err && rule && cap && cap <= UINT64_MAX / mib, "invalid worker record");
    rt_result result{};
    result.exit_code = child.exit_code;
    result.timed_out = child.timed_out;
    result.calls = 1;
    std::istringstream frame(child.out);
    std::string kind;
    frame >> kind;
    uint64_t headroom = 0;
    if (kind == "measured") {
        uint64_t live, free_bytes;
        if (frame >> result.peak >> live >> free_bytes) {
            const std::string canonical = "measured " + std::to_string(result.peak) + " " + std::to_string(live)
                                        + " " + std::to_string(free_bytes) + "\n";
            require(!*child.err && canonical == child.out, "unexpected worker diagnostics or extra output");
            result.status = RT_SUCCESS;
            result.has_peak = 1;
            headroom = overhead(cap * mib, result.peak, live, free_bytes);
        }
    } else if (allocator(kind) && kind + " 2\n" == child.out && kind + " (2) out of memory\n" == child.err) {
        result.status = RT_ALLOCATION_ERROR;
        result.has_error = 1;
        result.matches_error = std::string(rule) == "CUDA错误2";
    }
    check(percent, expected, result);
    return headroom;
}

using Command = std::vector<std::string>;
Command command(int argc, const char* const* argv) {
    require(argc > 0 && argv, "missing worker command");
    for (int i = 0; i < argc; ++i) require(argv[i], "null worker argument");
    return Command(argv, argv + argc);
}

struct Session {
    rt::MpsSession mps;
    std::string uuid = mps.uuid();
    rt::ProcessResult child{};
    std::optional<uint64_t> headroom;
    Command worker;
    uint64_t minimum{};

    rt_process run(const Command& args, uint64_t cap) {
        require(cap && cap <= std::numeric_limits<unsigned>::max(), "invalid cap in MiB");
        child = mps.run(args, static_cast<unsigned>(cap), 45000);
        require(child.out.find('\0') == std::string::npos && child.err.find('\0') == std::string::npos,
                "null byte in worker output");
        return {child.exit_code, child.timed_out, child.out.c_str(), child.err.c_str()};
    }

    uint64_t trial(Command args, int percent, uint64_t expected, uint64_t cap, const char* rule) {
        args.emplace_back(phase(percent));
        const auto record = run(args, cap);
        std::fprintf(stderr, "%s at %llu MiB (exit %d): %s%s", args.back().c_str(),
                     static_cast<unsigned long long>(cap), record.exit_code, record.out, record.err);
        return validate(record, percent, expected, cap, rule);
    }
};

Session& session(void* value) {
    require(value, "missing MPS session");
    return *static_cast<Session*>(value);
}
}  // namespace

const char* rt_error() { return diagnostic; }

int rt_check_budget(uint64_t expected, uint64_t actual) {
    return checked([&] {
        require(actual == expected, "expected budget " + std::to_string(expected)
                + " integer bytes, got " + std::to_string(actual));
    });
}

int rt_check_compute(const uint64_t* expected, const uint64_t* actual) {
    return checked([&] {
        require(expected && actual, "missing compute counts");
        auto counts = [](const uint64_t* p) {
            return "(" + std::to_string(p[0]) + "," + std::to_string(p[1]) + "," + std::to_string(p[2]) + ")";
        };
        require(std::equal(expected, expected + 3, actual), "expected (D,F,I) " + counts(expected)
                + ", got " + counts(actual));
    });
}

int rt_live_headroom(uint64_t cap, uint64_t peak, uint64_t live, uint64_t free_bytes, uint64_t* out) {
    return checked([&] {
        require(out, "missing output");
        require(live, "workspace sample does not match the measured peak");
        *out = overhead(cap, peak, live, free_bytes);
    });
}

int rt_round_headroom(uint64_t sample, uint64_t* out) {
    return checked([&] {
        require(out, "missing output");
        *out = round_up(sample);
    });
}

int rt_cap_mib(uint64_t headroom, uint64_t reserve, int percent, uint64_t* out) {
    return checked([&] {
        require(out, "missing output");
        *out = limit(headroom, reserve, percent);
    });
}

int rt_observed_peak(uint64_t raw, uint64_t pool, uint64_t start, uint64_t end,
                     uint64_t floor, uint64_t scan, uint64_t* out) {
    return checked([&] {
        require(out, "missing output");
        const auto peak = add(raw, pool);
        require(peak == std::max({start, end, add(pool, floor), raw, scan}),
                "simultaneous reserve of CUDA pool and nonpool allocations cannot be established");
        *out = peak;
    });
}

int rt_check_result(int percent, uint64_t expected, const rt_result* result) {
    return checked([&] {
        require(result, "missing result");
        check(percent, expected, *result);
    });
}

int rt_session_open(void** out) {
    return checked([&] {
        require(out, "missing session output");
        *out = nullptr;
        *out = new Session();
    });
}

void rt_session_close(void* handle) { delete static_cast<Session*>(handle); }

const char* rt_session_uuid(void* handle) {
    return handle ? static_cast<Session*>(handle)->uuid.c_str() : nullptr;
}

int rt_spawn(void* handle, int argc, const char* const* argv, uint64_t cap, rt_process* out) {
    return checked([&] {
        require(out, "missing process output");
        *out = session(handle).run(command(argc, argv), cap);
    });
}

int rt_validate_native(const rt_process* child, int percent, uint64_t expected, uint64_t cap,
                       const char* rule, uint64_t* out) {
    return checked([&] {
        require(child && out, "missing process evidence");
        *out = validate(*child, percent, expected, cap, rule);
    });
}

int rt_run_native(void* handle, int argc, const char* const* argv, int percent,
                  uint64_t reserve, uint64_t minimum, const char* rule) {
    return checked([&] {
        auto& state = session(handle);
        auto args = command(argc, argv);
        phase(percent);
        require(rule && *rule && (percent == 100 ? reserve == minimum : reserve > 0), "invalid resource case");
        if (percent == 95) require(std::string(rule) == "CUDA错误2", "unsupported native allocation error");
        if (!state.headroom) {
            const auto sample = state.trial(args, 100, minimum, 1024, rule);
            state.worker = args;
            state.minimum = minimum;
            state.headroom = round_up(sample);
            std::fprintf(stderr, "%s headroom=%llu bytes, minimum=%llu bytes\n", state.uuid.c_str(),
                         static_cast<unsigned long long>(*state.headroom), static_cast<unsigned long long>(minimum));
        }
        require(args == state.worker && minimum == state.minimum, "worker or minimum changed after calibration");
        state.trial(args, percent, reserve, limit(*state.headroom, reserve, percent), rule);
    });
}

int rt_report_measurement(uint64_t peak, uint64_t live, uint64_t free_bytes) {
    std::printf("measured %llu %llu %llu\n", static_cast<unsigned long long>(peak),
                static_cast<unsigned long long>(live), static_cast<unsigned long long>(free_bytes));
    return 0;
}

int rt_report_oom(const char* api, int code) {
    if (!api || code != 2) return 1;
    if (checked([&] { require(allocator(api), "unexpected allocation API"); })) return 1;
    std::printf("%s 2\n", api);
    std::fprintf(stderr, "%s (2) out of memory\n", api);
    return 3;
}
