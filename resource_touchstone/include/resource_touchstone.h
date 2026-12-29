#pragma once
#include <stdint.h>

#ifdef _WIN32
#ifdef RT_BUILD
#define RT_API __declspec(dllexport)
#else
#define RT_API __declspec(dllimport)
#endif
#else
#define RT_API __attribute__((visibility("default")))
#endif

#ifdef __cplusplus
extern "C" {
#endif

/* Status 0 = pass, 1 = failure, 2 = backend unavailable. Errors belong to the calling thread. */
RT_API const char* rt_error(void);
RT_API int rt_check_budget(uint64_t expected, uint64_t actual);
RT_API int rt_check_compute(const uint64_t expected[3], const uint64_t actual[3]);
RT_API int rt_live_headroom(uint64_t cap, uint64_t peak, uint64_t live, uint64_t free_bytes, uint64_t* out);
RT_API int rt_round_headroom(uint64_t sample, uint64_t* out);
RT_API int rt_cap_mib(uint64_t headroom, uint64_t reserve, int percent, uint64_t* out);
RT_API int rt_observed_peak(uint64_t raw, uint64_t pool, uint64_t start, uint64_t end,
                            uint64_t floor, uint64_t scan, uint64_t* out);

RT_API int rt_trace_begin(void** handle);
RT_API int rt_trace_read(void* handle, uint64_t* current, uint64_t* peak, uint64_t* minimum);
RT_API int rt_trace_reset(void* handle);
RT_API int rt_trace_end(void* handle);
RT_API const char* rt_trace_error(void);

RT_API int rt_session_open(void** session);
RT_API void rt_session_close(void* session);
RT_API const char* rt_session_uuid(void* session);
/* Output strings remain valid until the next run on this session or its destruction. */
typedef struct {
    int exit_code, timed_out;
    const char *out, *err;
} rt_process;
RT_API int rt_spawn(void* session, int argc, const char* const* argv, uint64_t cap_mib, rt_process* result);

/* Binding-specific adapters provide observations, never a verdict. Strings must
   remain valid until the next callback or the end of rt_run_observed.
   Reuse one plan per case. Budgets and error rules are fixed across devices.
   Live and free bytes come from the same instant. Set at_peak for a workspace snapshot. */
enum rt_status { RT_OPERATION_ERROR, RT_SUCCESS, RT_ALLOCATION_ERROR };
enum rt_input { RT_STAGED_INPUT = 1, RT_DIRECT_INPUT = 2 };
typedef struct {
    const char *type, *stage, *diagnostic;
    int code, causes;  /* -1 means no CUDA code. */
    uint64_t requested, available;  /* Capacity check operands, otherwise both zero. */
} rt_exception;
typedef struct {
    int exit_code, status, calls, timed_out, has_peak, at_peak;
    uint64_t peak, live, free_bytes, runtime_pool;
    rt_exception error;
} rt_observation;
typedef int (*rt_observe)(int calibration, uint64_t cap_mib, rt_observation* out);
RT_API int rt_plan_open(void** plan);
RT_API void rt_plan_close(void* plan);
RT_API int rt_run_observed(void* plan, const char* uuid, int percent, uint64_t reserve,
                           uint64_t minimum, const char* allowed_error, int inputs, rt_observe observe);

/* A structured worker emits one final JSON frame. The binding decodes its fields. */
RT_API int rt_frame(const rt_process* child, uint64_t* start, uint64_t* length);
RT_API int rt_correlate(const rt_process* child, rt_observation* record, const char* message,
                        const char* scan, const char* allocator, const char* reported);
RT_API int rt_match_error(const char* rule, const rt_exception* error);
RT_API int rt_is_allocation(const char* stage, int code);
enum rt_warp_site { RT_NO_WARP_OOM, RT_WARP_OTHER, RT_WARP_DIRECT, RT_WARP_ASYNC };
RT_API int rt_warp_site(const char* diagnostic);

/* One worker command per session. The controller appends minimum, upper or lower.
   A lower-limit rule lists exact alternatives separated by '|', e.g. cudaMallocAsync(2)|admission(grid).
   Explicit rules preload CUDA modules for all trials. The legacy CUDA错误2 rule preserves default
   module loading and accepts only cudaMalloc and cuMemAlloc. Keep the rule fixed after calibration. */
RT_API int rt_run_native(void* session, int argc, const char* const* argv, int percent,
                         uint64_t reserve, uint64_t minimum, const char* allowed_error);
RT_API int rt_validate_native(const rt_process* child, int percent, uint64_t expected, uint64_t cap_mib,
                              const char* allowed_error, uint64_t* overhead);
/* Worker functions return the process exit code. */
RT_API int rt_report_measurement(uint64_t peak, uint64_t live, uint64_t free_bytes);
RT_API int rt_report_oom(const char* api, int code);
RT_API int rt_report_exception(const rt_exception* error);
/* Admission names identify checks, not CUDA APIs. Pass the two operands of the failed capacity check. */
RT_API int rt_report_admission(const char* stage, uint64_t requested, uint64_t available);

#ifdef __cplusplus
}
#endif
