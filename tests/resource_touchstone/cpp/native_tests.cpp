#include "resource_touchstone.h"

#include <cstdio>
#include <cstdlib>
#include <string>

namespace {
void expect(bool ok, int line) {
    if (!ok) {
        std::fprintf(stderr, "unexpected native worker verdict on line %d, last diagnostic %s\n", line, rt_error());
        std::exit(1);
    }
}
#define CHECK(expr) expect((expr), __LINE__)

constexpr uint64_t mib = 1 << 20;
int dispatches;

int observe(int calibration, uint64_t cap, rt_observation* out) {
    ++dispatches;
    const auto size = (calibration ? 4 : 96) * mib;
    CHECK(cap == (calibration ? 1024 : 221));
    out->calls = out->has_peak = out->at_peak = 1;
    out->status = RT_SUCCESS;
    out->peak = out->live = size;
    out->free_bytes = cap * mib - size - 120 * mib;
    return 0;
}

void frozen_case() {
    void* plan = nullptr;
    CHECK(rt_plan_open(&plan) == 0);
    auto run = [&](uint64_t small, uint64_t large, const char* rule) {
        return rt_run_observed(plan, "device", 105, large, small, rule, 0, observe);
    };
    CHECK(run(4*mib, 96*mib, "cuMemAlloc(2)") == 0 && dispatches == 2);
    CHECK(run(4*mib, 97*mib, "cuMemAlloc(2)") == 1);
    CHECK(run(3*mib, 96*mib, "cuMemAlloc(2)") == 1);
    CHECK(run(4*mib, 96*mib, "cuMemAlloc(2)|cudaMalloc(2)") == 1);
    CHECK(dispatches == 2);
    CHECK(run(4*mib, 96*mib, "cuMemAlloc(2)") == 0 && dispatches == 3);
    rt_plan_close(plan);
}

bool accepts(rt_process child, const char* rule, int percent = 95, uint64_t expected = 1024) {
    uint64_t overhead;
    return rt_validate_native(&child, percent, expected, 1, rule, &overhead) == 0;
}
}

int main() {
    frozen_case();
    const char* legacy = "CUDA错误2";
    const char* rule = "cudaMallocAsync(2)|admission(grid_1)|admission(pack)";
    for (std::string api : {"cudaMalloc", "cuMemAlloc", "cudaMallocAsync", "cuMemAllocAsync"}) {
        auto out = api + " 2\n", err = api + " (2) out of memory\n";
        rt_process oom{3, 0, out.c_str(), err.c_str()};
        CHECK(accepts(oom, (api + "(2)").c_str()));
        CHECK(accepts(oom, legacy) == (api.find("Async") == std::string::npos));
        CHECK(accepts(oom, rule) == (api == "cudaMallocAsync"));
        CHECK(!accepts(oom, (api + "(2)|other(2)").c_str()));
        CHECK(!accepts(oom, (api + "(2)|").c_str()));
        CHECK(!accepts(oom, (api + "(3)").c_str()));
        CHECK(!accepts({3, 0, out.c_str(), (err + "second failure\n").c_str()}, (api + "(2)").c_str()));
        CHECK(!accepts({3, 0, (api + " 3\n").c_str(), err.c_str()}, (api + "(2)").c_str()));
    }
    const char* out = "admission grid_1 1024 512\n";
    const char* err = "grid_1 requested 1024 bytes, available 512 bytes\n";
    const rt_process rejection{3, 0, out, err};
    CHECK(accepts(rejection, rule));
    CHECK(!accepts(rejection, legacy));
    CHECK(!accepts(rejection, "admission(grid)"));
    CHECK(!accepts(rejection, "admission(grid_1)|admission(*)"));
    CHECK(!accepts(rejection, "admission(grid_1)|cudaLaunchKernel(2)"));
    CHECK(!accepts(rejection, rule, 100));
    CHECK(!accepts(rejection, rule, 105));
    CHECK(accepts(rejection, rule, 95, 1023));
    CHECK(!accepts(rejection, rule, 95, 0));
    CHECK(!accepts({3, 1, out, err}, rule));
    CHECK(!accepts({-1, 0, out, err}, rule));
    CHECK(!accepts({1, 0, out, err}, rule));
    CHECK(!accepts({3, 0, out, ""}, rule));
    CHECK(!accepts({3, 0, out, "grid_1 requested 1024 bytes, available 511 bytes\n"}, rule));
    CHECK(!accepts({3, 0, "admission grid_1 1024 0512\n", err}, rule));
    CHECK(!accepts({3, 0, "admission grid_1 1024 512\ncudaMalloc 2\n", err}, rule));
    CHECK(!accepts({3, 0, "admission grid_1 18446744073709551616 1\n", err}, rule));
    CHECK(!accepts({3, 0, "admission pack 42 42\n", "pack requested 42 bytes, available 42 bytes\n"}, rule));
    CHECK(!accepts({3, 0, "admission pack 1 2\n", "pack requested 1 bytes, available 2 bytes\n"}, rule));
    CHECK(!accepts({3, 0, "admission pack 1048578 1048577\n",
                    "pack requested 1048578 bytes, available 1048577 bytes\n"}, rule, 95, 1048578));
    CHECK(rt_report_admission("grid|pack", 2, 1) == 1);
    CHECK(rt_report_admission("grid", 1, 1) == 1);
    CHECK(rt_report_oom("cudaMallocAsync", 1) == 1);
    CHECK(rt_report_oom("cudaLaunchKernel", 2) == 1);
    CHECK(rt_report_oom("cudaMallocAsync", 2) == 3);
    CHECK(rt_report_admission("pack", 2, 1) == 3);
    const rt_process success{0, 0, "measured 1024 1024 1043456\n", ""};
    uint64_t overhead = 0;
    CHECK(!rt_validate_native(&success, 105, 1024, 1, rule, &overhead) && overhead == 4096);
    CHECK(!accepts(success, rule));
    CHECK(!accepts(success, rule, 100, 1023));
    return 0;
}
