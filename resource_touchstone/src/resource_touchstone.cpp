#include "resource_touchstone.h"
#include "mps.hpp"

#include <algorithm>
#include <cstdio>
#include <limits>
#include <memory>
#include <map>
#include <sstream>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace {
constexpr uint64_t mib = 1 << 20;
constexpr std::string_view legacy_rule = "CUDA错误2";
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

uint64_t overhead(uint64_t cap, uint64_t peak, uint64_t live, uint64_t free_bytes, bool at_peak = true) {
    require(!at_peak || peak == live, "workspace sample does not match the measured peak");
    require(peak <= cap && live <= peak, "invalid live or peak bytes");
    require(free_bytes <= cap - live, "invalid free memory at live workspace peak");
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

using View = std::string_view;

View text(const char* s) { return s ? s : ""; }

View trim(View s) {
    const auto first = s.find_first_not_of(" \r\n\t");
    return first == View::npos ? View{} : s.substr(first, s.find_last_not_of(" \r\n\t") - first + 1);
}

bool cuda_allocator(View api) {
    return api == "cudaMalloc" || api == "cuMemAlloc" || api == "cudaMallocAsync" || api == "cuMemAllocAsync";
}

View api(View stage) { return stage == "cuMemAlloc_v2" ? "cuMemAlloc" : stage; }

std::string oom_detail(View stage) {
    return std::string(api(stage)) + " (2) out of memory\n";
}

bool stage_name(View stage) {
    auto letter = [](char c) { return ('A' <= c && c <= 'Z') || ('a' <= c && c <= 'z'); };
    return !stage.empty() && letter(stage.front()) && std::all_of(stage.begin()+1, stage.end(), [&](char c) {
        return letter(c) || ('0' <= c && c <= '9') || c == '_';
    });
}

constexpr View warp_oom = "Warp CUDA error 2: out of memory";
constexpr View owner = "CUDA input allocation";
constexpr View transfer = "Tensor.to(cuda)";
constexpr View warp_transfer = "Warp输入转移";
constexpr View torch_oom = "torch.OutOfMemoryError";

int warp_site(View line) {
    if (line == warp_oom) return RT_WARP_OTHER;
    constexpr View location = " (in function ";
    if (line.substr(0, warp_oom.size()) != warp_oom ||
        line.substr(warp_oom.size(), location.size()) != location || line.back() != ')') return RT_NO_WARP_OOM;
    line.remove_prefix(warp_oom.size() + location.size());
    line.remove_suffix(1);
    auto comma = line.find(", "), colon = line.rfind(':');
    if (!comma || comma == View::npos || colon == View::npos || colon <= comma + 2 || colon + 1 == line.size() ||
        line.find_first_of("()\r\n") != View::npos ||
        line.find_first_not_of("0123456789", colon + 1) != View::npos) return RT_NO_WARP_OOM;
    const auto fn = line.substr(0, comma);
    if (fn.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_:") != View::npos)
        return RT_NO_WARP_OOM;
    if (fn == "wp_alloc_device_default") return RT_WARP_DIRECT;
    if (fn == "wp_alloc_device_async") return RT_WARP_ASYNC;
    return RT_WARP_OTHER;
}

bool input_stage(View stage) { return stage == owner || stage == transfer || stage == warp_transfer; }

// Workers use this to pick an exit code. The parent independently checks the same facts.
bool allocation_error(const rt_exception& error) {
    if (error.causes) return false;
    const auto stage = text(error.stage), type = text(error.type);
    if (error.requested || error.available)
        return stage_name(stage) && error.requested > error.available && error.code == -1 && !error.diagnostic;
    if (cuda_allocator(api(stage))) return error.code == 2;
    if (type == torch_oom) return error.code == -1;
    if (type == "builtins.MemoryError") return error.code == -1 && !stage.empty() && stage != "observer";
    return error.code == 2 && (stage == "cuMemAllocFromPoolAsync" ||
        (type == "builtins.RuntimeError" && (stage == "Warp分配" || stage == "Warp CUDA" || input_stage(stage))));
}

bool input_failure(int inputs, const rt_exception& error) {
    const auto stage = text(error.stage);
    if (error.causes) return false;
    if (text(error.type) == torch_oom && error.code == -1 && !error.diagnostic)
        return stage == owner || ((inputs & RT_STAGED_INPUT) && stage == transfer);
    return ((stage == owner && (inputs & RT_DIRECT_INPUT)) ||
            (stage == warp_transfer && (inputs & RT_STAGED_INPUT))) &&
           text(error.type) == "builtins.RuntimeError" && error.code == 2 &&
           warp_site(text(error.diagnostic)) == RT_WARP_DIRECT;
}

// Each condition constrains the same exception. Only stages separated by '/' are alternatives.
bool typed_rule(View rule, const rt_exception& error) {
    std::string spec(rule);
    for (auto [token, replacement] : {std::pair<View, char>{"（", '('}, {"）", ')'}, {"，", ','}}) {
        for (auto i = spec.find(token); i != std::string::npos; i = spec.find(token, i + 1))
            spec.replace(i, token.size(), 1, replacement);
    }
    const auto start = spec.find('(');
    const auto name = spec.substr(0, start);
    require(!name.empty() && name.find_first_of("() /,") == std::string::npos &&
            (name.find('.') != std::string::npos || (name.size() >= 5 && name.substr(name.size()-5) == "Error")),
            "unsupported allocation error");
    bool ok = (name.find('.') == std::string::npos ? "builtins." + name : name) == text(error.type);
    if (start == std::string::npos) return ok;
    require(spec.back() == ')' && start + 2 < spec.size() && spec[spec.size()-2] != ',', "invalid error conditions");
    std::istringstream conditions(spec.substr(start + 1, spec.size() - start - 2));
    std::string part;
    while (std::getline(conditions, part, ',')) {
        auto item = trim(part);
        require(!item.empty(), "empty error condition");
        if (item.substr(0, 4) == "CUDA") {
            item = trim(item.substr(4));
            if (item.substr(0, View("错误").size()) == "错误") item = trim(item.substr(View("错误").size()));
            require(!item.empty() && item.find_first_not_of("0123456789") == View::npos, "invalid CUDA error code");
            ok &= item == std::to_string(error.code);
        } else {
            bool found = false;
            for (;;) {
                const auto stop = item.find('/');
                const auto stage = item.substr(0, stop);
                require(!stage.empty(), "empty allocation stage");
                found |= stage == text(error.stage) || (stage == "输入" && input_stage(text(error.stage)));
                if (stop == View::npos) break;
                item.remove_prefix(stop + 1);
            }
            ok &= found;
        }
    }
    return ok;
}

bool matches(View rules, const rt_exception& error) {
    const auto stage = api(text(error.stage));
    bool found = false;
    for (;;) {
        const auto sep = rules.find('|');
        const auto rule = rules.substr(0, sep);
        const auto name = rule.substr(0, rule.find('('));
        const auto args = rule.substr(name.size());
        if (rule == legacy_rule) {
            found |= error.code == 2 && (stage == "cudaMalloc" || stage == "cuMemAlloc");
        } else if (cuda_allocator(name)) {
            require(args == "(2)", "unsupported CUDA allocation error");
            found |= error.code == 2 && stage == name;
        } else if (name == "admission") {
            require(args.size() > 2 && args.back() == ')' && stage_name(args.substr(1, args.size()-2)),
                    "invalid capacity check name");
            found |= error.requested > error.available && text(error.stage) == args.substr(1, args.size()-2);
        } else if (rule == warp_oom) {
            found |= error.code == 2 && warp_site(text(error.diagnostic));
        } else if (rule == "本次设备分配失败并返回 CUDA 错误 2") {
            found |= error.code == 2 && (stage == "Warp分配" || stage == "cuMemAllocAsync" ||
                        stage == "cuMemAllocFromPoolAsync" || stage == "cuMemAlloc");
        } else {
            found |= typed_rule(rule, error);
        }
        if (sep == View::npos) return found;
        rules.remove_prefix(sep + 1);
    }
}

uint64_t check(int percent, uint64_t expected, uint64_t cap, View rules, int inputs,
               const rt_observation& result) {
    phase(percent);
    require(cap && cap <= UINT64_MAX / mib, "invalid cap in MiB");
    require(!result.timed_out, "child timed out");
    require(result.exit_code >= 0, "child has no normal process exit");
    const auto& e = result.error;
    const bool input = percent == 95 && result.calls == 0 && input_failure(inputs, e);
    require(result.calls == 1 || input, "child must report exactly one entry dispatch");
    if (percent == 95) {
        require(expected, "maximum reserve must be positive");
        require(result.exit_code == 3 && result.status == RT_ALLOCATION_ERROR && !result.has_peak,
                "expected a child allocation error (exit 3)");
        // Admission may reserve downstream work that is not live during this entry.
        require(e.available <= cap * mib, "invalid capacity check evidence");
        require(e.stage && allocation_error(e) && matches(rules, e),
                "allocation error did not match documented errors");
        return 0;
    }
    require(!result.exit_code && result.status == RT_SUCCESS && !e.type && !e.stage && !e.diagnostic &&
            !e.causes && !e.requested && !e.available,
            "expected successful entry completion (exit 0)");
    require(result.has_peak && result.peak == expected, "expected measured peak " + std::to_string(expected)
            + " integer bytes, got " + (result.has_peak ? std::to_string(result.peak) : "no measurement"));
    return overhead(cap * mib, result.peak, result.live, result.free_bytes, result.at_peak);
}

std::string admission_frame(const std::string& stage, uint64_t requested, uint64_t available) {
    return "admission " + stage + " " + std::to_string(requested) + " " + std::to_string(available) + "\n";
}

std::string admission_detail(const std::string& stage, uint64_t requested, uint64_t available) {
    return stage + " requested " + std::to_string(requested) + " bytes, available " +
           std::to_string(available) + " bytes\n";
}

std::string failure_detail(const rt_exception& error) {
    if (error.requested)
        return admission_detail(error.stage, error.requested, error.available);
    if (cuda_allocator(api(text(error.stage)))) return oom_detail(error.stage);
    return {};
}

uint64_t validate(const rt_process& child, int percent, uint64_t expected, uint64_t cap, const char* rule) {
    require(child.out && child.err && rule && cap && cap <= UINT64_MAX / mib, "invalid worker record");
    rt_observation result{};
    result.exit_code = child.exit_code;
    result.timed_out = child.timed_out;
    result.calls = 1;
    std::istringstream frame(child.out);
    std::string kind, stage;
    frame >> kind;
    if (kind == "measured") {
        if (frame >> result.peak >> result.live >> result.free_bytes) {
            const auto canonical = "measured " + std::to_string(result.peak) + " " + std::to_string(result.live)
                                 + " " + std::to_string(result.free_bytes) + "\n";
            require(!*child.err && canonical == child.out, "unexpected worker diagnostics or extra output");
            result.status = RT_SUCCESS;
            result.has_peak = result.at_peak = 1;
        }
    } else if (cuda_allocator(kind) && kind + " 2\n" == child.out && oom_detail(kind) == child.err) {
        result.status = RT_ALLOCATION_ERROR;
        result.error.stage = kind.c_str();
        result.error.code = 2;
    } else if (kind == "admission") {
        uint64_t requested, available;
        require(bool(frame >> stage >> requested >> available), "missing capacity check operands");
        require(admission_frame(stage, requested, available) == child.out &&
                admission_detail(stage, requested, available) == child.err,
                "unexpected capacity check diagnostics or extra output");
        result.status = RT_ALLOCATION_ERROR;
        result.error = {nullptr, stage.c_str(), nullptr, -1, 0, requested, available};
    }
    return check(percent, expected, cap, rule, 0, result);
}

struct Sample {
    uint64_t overhead, pool;
};

struct Plan {
    std::map<std::string, Sample> calibrated;
    std::string policy;
    uint64_t minimum{}, maximum{};

    template<class Execute>
    void run(const char* uuid, int percent, uint64_t reserve, uint64_t small, const char* rule, Execute execute) {
        phase(percent);
        require(uuid && *uuid && rule && *rule && (percent == 100 ? reserve == small : reserve > 0),
                "invalid resource case");
        if (calibrated.empty()) {
            matches(rule, {});
            maximum = 0;
            minimum = small;
            policy = rule;
        }
        require(small == minimum && policy == rule, "minimum or error policy changed after calibration");
        if (percent != 100) {
            require(!maximum || maximum == reserve, "maximum budget changed between trials");
            maximum = reserve;
        }
        auto it = calibrated.find(uuid);
        if (it == calibrated.end()) {
            auto sample = execute(true, 100, minimum, 1024);
            sample.overhead = round_up(sample.overhead);
            it = calibrated.emplace(uuid, sample).first;
            std::fprintf(stderr, "%s headroom=%llu bytes, minimum=%llu bytes\n", uuid,
                         static_cast<unsigned long long>(sample.overhead), static_cast<unsigned long long>(minimum));
        }
        const auto cap = limit(it->second.overhead, reserve, percent);
        require(cap && cap <= std::numeric_limits<unsigned>::max(), "invalid cap in MiB");
        const auto measured = execute(false, percent, reserve, cap);
        require(measured.pool == it->second.pool, "runtime pool differs from calibration");
    }
};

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
    Plan plan;
    Command worker;

    rt_process run(const Command& args, uint64_t cap, bool preload = false) {
        require(cap && cap <= std::numeric_limits<unsigned>::max(), "invalid cap in MiB");
        child = mps.run(args, static_cast<unsigned>(cap), 45000, preload);
        require(child.out.find('\0') == std::string::npos && child.err.find('\0') == std::string::npos,
                "null byte in worker output");
        return {child.exit_code, child.timed_out, child.out.c_str(), child.err.c_str()};
    }

    uint64_t trial(Command args, int percent, uint64_t expected, uint64_t cap, const char* rule) {
        args.emplace_back(phase(percent));
        const auto record = run(args, cap, rule != legacy_rule);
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

int rt_match_error(const char* rule, const rt_exception* error) {
    return checked([&] {
        require(rule && error && !error->causes && matches(rule, *error), "allocation error did not match documented errors");
    });
}

int rt_is_allocation(const char* stage, int code) {
    const auto name = api(text(stage));
    return code == 2 && (cuda_allocator(name) || name == "cuMemAllocFromPoolAsync" || name == "Warp分配");
}

int rt_warp_site(const char* diagnostic) { return warp_site(text(diagnostic)); }

int rt_frame(const rt_process* child, uint64_t* start, uint64_t* length) {
    return checked([&] {
        require(child && child->out && child->err && start && length, "missing worker output");
        require(!child->timed_out, "child timed out");
        constexpr View prefix = "CUDA_RESOURCE_RESULT=";
        View output(child->out);
        *length = 0;
        while (!output.empty()) {
            const auto end = output.find('\n');
            auto line = output.substr(0, end);
            if (!trim(line).empty()) {
                require(!*length, "duplicate result or trailing worker output");
                if (line.substr(0, prefix.size()) == prefix) {
                    *start = line.data() - child->out + prefix.size();
                    *length = line.size() - prefix.size();
                    require(*length, "empty worker result");
                }
            }
            if (end == View::npos) break;
            output.remove_prefix(end + 1);
        }
        require(*length, "missing final worker result");
    });
}

int rt_correlate(const rt_process* child, rt_observation* r, const char* message,
                 const char* scan, const char* allocator, const char* reported) {
    return checked([&] {
        require(child && child->err && r && message && !child->timed_out && !r->timed_out &&
                child->exit_code == r->exit_code, "worker result disagrees with its real exit status");
        auto& e = r->error;
        require(!e.diagnostic, "worker cannot corroborate its own diagnostic");
        const auto line = trim(child->err);
        const auto stage = text(e.stage);
        const int markers = int(scan != nullptr) + int(allocator != nullptr) + int(reported != nullptr);
        if (e.requested || e.available || cuda_allocator(api(stage))) {
            require(!markers && r->exit_code == 3 && r->status == RT_ALLOCATION_ERROR &&
                    allocation_error(e) && failure_detail(e) == child->err, "uncorroborated allocation error");
            return;
        }
        if (line.empty() && !markers) {
            require(stage != "Warp分配" && stage != "Warp CUDA" &&
                    !(input_stage(stage) && text(e.type) == "builtins.RuntimeError"),
                    "missing Warp diagnostic");
            return;
        }
        const int site = warp_site(line);
        require(site && markers <= 1, "unconfirmed child diagnostics");
        if (!markers && r->exit_code == 0 && r->status == RT_SUCCESS && !e.type && !e.stage) {
            r->status = RT_ALLOCATION_ERROR;
            e = {nullptr, "Warp CUDA", child->err, 2, 0, 0, 0};
            return;
        }
        require(r->exit_code == 3 && r->status == RT_ALLOCATION_ERROR, "unexpected worker diagnostic");
        if (!markers && text(e.type) == torch_oom) return;
        const bool input = !r->calls && allocator && site == RT_WARP_DIRECT &&
                           (stage == warp_transfer || stage == owner);
        const bool target = r->calls == 1 && stage == (reported ? "Warp CUDA" : "Warp分配");
        const auto raw = reported ? reported : (scan ? scan : allocator);
        require(raw && line == raw && (input || target) && text(e.type) == "builtins.RuntimeError" &&
                e.code == 2 && (reported || site == RT_WARP_ASYNC || (allocator && site == RT_WARP_DIRECT)) &&
                (allocator || line == trim(message)), "unconfirmed child diagnostics");
        e.diagnostic = child->err;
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

void rt_plan_close(void* handle) { delete static_cast<Plan*>(handle); }

int rt_plan_open(void** out) {
    return checked([&] {
        require(out, "missing plan output");
        *out = new Plan;
    });
}

int rt_run_observed(void* handle, const char* uuid, int percent, uint64_t reserve,
                    uint64_t minimum, const char* rule, int inputs, rt_observe observe) {
    return checked([&] {
        require(handle && observe, "missing plan or observation callback");
        static_cast<Plan*>(handle)->run(uuid, percent, reserve, minimum, rule,
            [&](bool calibration, int trial, uint64_t expected, uint64_t cap) {
                rt_observation record{};
                require(!observe(calibration, cap, &record), "worker adapter failed");
                std::fprintf(stderr, "%s at %llu MiB (exit %d): peak=%llu, stage=%s\n",
                             calibration ? "calibration" : phase(trial), static_cast<unsigned long long>(cap),
                             record.exit_code, static_cast<unsigned long long>(record.peak),
                             record.error.stage ? record.error.stage : "-");
                return Sample{check(trial, expected, cap, rule, inputs, record), record.runtime_pool};
            });
    });
}

int rt_run_native(void* handle, int argc, const char* const* argv, int percent,
                  uint64_t reserve, uint64_t minimum, const char* rule) {
    return checked([&] {
        auto& state = session(handle);
        auto args = command(argc, argv);
        if (state.plan.calibrated.empty()) state.worker = args;
        require(state.worker == args, "worker changed after calibration");
        state.plan.run(state.uuid.c_str(), percent, reserve, minimum, rule,
            [&](bool, int trial, uint64_t expected, uint64_t cap) {
                return Sample{state.trial(args, trial, expected, cap, rule), 0};
            });
    });
}

int rt_report_measurement(uint64_t peak, uint64_t live, uint64_t free_bytes) {
    std::printf("measured %llu %llu %llu\n", static_cast<unsigned long long>(peak),
                static_cast<unsigned long long>(live), static_cast<unsigned long long>(free_bytes));
    return 0;
}

int rt_report_exception(const rt_exception* error) {
    if (!error || !allocation_error(*error)) return 2;
    return checked([&] { std::fputs(failure_detail(*error).c_str(), stderr); }) ? 2 : 3;
}

int rt_report_oom(const char* api, int code) {
    const rt_exception error{nullptr, api, nullptr, code, 0, 0, 0};
    if (!cuda_allocator(text(api)) || rt_report_exception(&error) != 3) return 1;
    std::printf("%s 2\n", api);
    return 3;
}

int rt_report_admission(const char* stage, uint64_t requested, uint64_t available) {
    const rt_exception error{nullptr, stage, nullptr, -1, 0, requested, available};
    if (rt_report_exception(&error) != 3) return 1;
    return checked([&] { std::fputs(admission_frame(stage, requested, available).c_str(), stdout); }) ? 1 : 3;
}
