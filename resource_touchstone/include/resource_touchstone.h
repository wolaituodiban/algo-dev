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

enum rt_status { RT_OPERATION_ERROR, RT_SUCCESS, RT_ALLOCATION_ERROR };
typedef struct {
    int exit_code, status, calls, timed_out;
    int has_peak, has_error, matches_error, input_oom;
    uint64_t peak;
} rt_result;
RT_API int rt_check_result(int percent, uint64_t expected, const rt_result* result);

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

/* One worker command per session. The controller appends minimum, upper or lower. */
RT_API int rt_run_native(void* session, int argc, const char* const* argv, int percent,
                         uint64_t reserve, uint64_t minimum, const char* allowed_error);
RT_API int rt_validate_native(const rt_process* child, int percent, uint64_t expected, uint64_t cap_mib,
                              const char* allowed_error, uint64_t* overhead);
/* Worker functions return the process exit code. */
RT_API int rt_report_measurement(uint64_t peak, uint64_t live, uint64_t free_bytes);
RT_API int rt_report_oom(const char* api, int code);

#ifdef __cplusplus
}
#endif
