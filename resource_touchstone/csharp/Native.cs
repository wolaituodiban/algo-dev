#nullable enable

using System;
using System.Runtime.CompilerServices;
using System.Runtime.InteropServices;
using static System.Runtime.InteropServices.CallingConvention;

namespace Examples.Resources;

internal static partial class Native
{
    private const string Library = "resource_touchstone";

    internal static void Check(int status, bool trace = false)
    {
        if (status == 0) return;
        var message = Marshal.PtrToStringUTF8(trace ? rt_trace_error() : rt_error());
        if (status == 2) throw new PlatformNotSupportedException(message);
        throw new InvalidOperationException(message);
    }

    [DllImport(Library, CallingConvention = Cdecl)]
    private static extern nint rt_error();

    [DllImport(Library, CallingConvention = Cdecl)]
    internal static extern int rt_check_budget(ulong expected, ulong actual);

    [DllImport(Library, CallingConvention = Cdecl)]
    internal static extern int rt_check_compute(ulong[] expected, ulong[] actual);

    [DllImport(Library, CallingConvention = Cdecl)]
    internal static extern int rt_session_open(out nint session);

    [DllImport(Library, CallingConvention = Cdecl)]
    internal static extern void rt_session_close(nint session);

    [LibraryImport(Library, StringMarshalling = StringMarshalling.Utf8)]
    [UnmanagedCallConv(CallConvs = [typeof(CallConvCdecl)])]
    internal static partial int rt_run_native(nint session, int argc, string[] argv, int percent,
                                              ulong reserve, ulong minimum, string allowedError);

    [DllImport(Library, CallingConvention = Cdecl)]
    internal static extern int rt_report_measurement(ulong peak, ulong live, ulong free);

    [DllImport(Library, CallingConvention = Cdecl)]
    internal static extern int rt_report_oom([MarshalAs(UnmanagedType.LPUTF8Str)] string api, int code);

    [DllImport(Library, CallingConvention = Cdecl)]
    internal static extern int rt_report_admission([MarshalAs(UnmanagedType.LPUTF8Str)] string stage,
                                                    ulong requested, ulong available);

    [DllImport(Library, CallingConvention = Cdecl)]
    private static extern nint rt_trace_error();

    [DllImport(Library, CallingConvention = Cdecl)]
    internal static extern int rt_trace_begin(out nint trace);

    [DllImport(Library, CallingConvention = Cdecl)]
    internal static extern int rt_trace_read(nint trace, out ulong current, out ulong peak, out ulong minimum);

    [DllImport(Library, CallingConvention = Cdecl)]
    internal static extern int rt_trace_reset(nint trace);

    [DllImport(Library, CallingConvention = Cdecl)]
    internal static extern int rt_trace_end(nint trace);
}
