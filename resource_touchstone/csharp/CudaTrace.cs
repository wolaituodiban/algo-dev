#nullable enable

using System;

namespace Examples.Resources;

/// <summary>在工作进程建立 CUDA 上下文后开始跟踪。报告函数的返回值即进程退出码。</summary>
public sealed class CudaTrace : IDisposable
{
    private nint handle;

    public CudaTrace() => Native.Check(Native.rt_trace_begin(out handle), trace: true);

    public (ulong Live, ulong Peak, ulong Minimum) Read()
    {
        ObjectDisposedException.ThrowIf(handle == 0, this);
        Native.Check(Native.rt_trace_read(handle, out var live, out var peak, out var minimum), trace: true);
        return (live, peak, minimum);
    }

    public void Reset()
    {
        ObjectDisposedException.ThrowIf(handle == 0, this);
        Native.Check(Native.rt_trace_reset(handle), trace: true);
    }

    public int ReportMeasurement(ulong freeBytes)
    {
        var (live, peak, _) = Read();
        return Native.rt_report_measurement(peak, live, freeBytes);
    }

    public static int ReportOom(string api, int code) => Native.rt_report_oom(api, code);

    public void Dispose()
    {
        if (handle == 0) return;
        int status = Native.rt_trace_end(handle);
        handle = 0;
        Native.Check(status, trace: true);
    }
}
