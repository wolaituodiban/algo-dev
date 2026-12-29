#nullable enable

using System;
using System.Runtime.InteropServices;
using Examples.Resources;

internal static class ResourceTouchstoneTests
{
    private const ulong MiB = 1 << 20;
    private const string Worker = "--resource-worker";
    private const string Admission = "--resource-admission";

    private static ulong Bytes(ulong elements) => checked(elements * sizeof(uint));

    private static ResourceTouchstone Create(ulong minimum = 4 * MiB, ulong maximum = 96 * MiB, ulong count = 5,
                                             bool admission = false) =>
        new([Environment.ProcessPath!, typeof(ResourceTouchstoneTests).Assembly.Location, admission ? Admission : Worker],
            minimum: (() => Bytes(MiB), minimum),
            maximum: (() => Bytes(24 * MiB), maximum, admission ? "admission(grid)" : "CUDA错误2"),
            compute: (() => (2, 3, 2 + 3), (2, 3, count)));

    private static void ExpectMismatch(Action assertion)
    {
        try { assertion(); }
        catch (InvalidOperationException error) when (!string.IsNullOrWhiteSpace(error.Message)) { return; }
        throw new Exception($"Unexpected success: {assertion.Method.Name}");
    }

    public static int Main(string[] args)
    {
        if (args is [Worker or Admission, var phase])
        {
            try { return Measure(phase, args[0] == Admission); }
            catch (Exception error)
            {
                Console.Error.WriteLine(error);
                return 1;
            }
        }
        if (args is not ([] or ["--cuda"])) return 1;

        using var test = Create();
        test.AssertMinimumBudget();
        test.AssertMaximumBudget();
        test.AssertCompute();
        using var wrong = Create(minimum: 4 * MiB + 1, maximum: 96 * MiB + (1UL << 32), count: 5 + (1UL << 32));
        ExpectMismatch(wrong.AssertMinimumBudget);
        ExpectMismatch(wrong.AssertMaximumBudget);
        ExpectMismatch(wrong.AssertCompute);
        Console.WriteLine("C# budget and compute checks passed");
        if (args.Length == 0) return 0;

        try
        {
            test.AssertMinimum();
            test.AssertUpper();
            test.AssertLower();
            test.Dispose();
            using var admission = Create(admission: true);
            admission.AssertUpper();
            admission.AssertLower();
        }
        catch (PlatformNotSupportedException error)
        {
            Console.Error.WriteLine(error.Message);
            return 77;
        }
        Console.WriteLine("C# minimum, upper, lower and admission checks passed");
        return 0;
    }

    private static int Measure(string phase, bool admission)
    {
        var elements = phase switch
        {
            "minimum" => MiB,
            "upper" or "lower" => 24 * MiB,
            _ => throw new ArgumentException(nameof(phase))
        };
        Check(cuInit(0));
        Check(cuDeviceGet(out var device, 0));
        Check(cuDevicePrimaryCtxRetain(out var context, device));
        try
        {
            Check(cuCtxSetCurrent(context));
            using var trace = new CudaTrace();
            trace.Reset();
            var bytes = checked((nuint)Bytes(elements));
            if (admission)
            {
                Check(cuMemGetInfo_v2(out var available, out _));
                if (bytes > available) return CudaTrace.ReportAdmission("grid", bytes, available);
            }
            int code = cuMemAlloc_v2(out var pointer, bytes);
            if (code == 2) return CudaTrace.ReportOom("cuMemAlloc", code);
            Check(code);
            try
            {
                Check(cuMemGetInfo_v2(out var free, out _));
                return trace.ReportMeasurement(free);
            }
            finally { Check(cuMemFree_v2(pointer)); }
        }
        finally { Check(cuDevicePrimaryCtxRelease_v2(device)); }
    }

    private static void Check(int code)
    {
        if (code != 0) throw new InvalidOperationException($"CUDA error {code}");
    }

    private const string Cuda = "libcuda.so.1";

    [DllImport(Cuda)] private static extern int cuInit(uint flags);
    [DllImport(Cuda)] private static extern int cuDeviceGet(out int device, int ordinal);
    [DllImport(Cuda)] private static extern int cuDevicePrimaryCtxRetain(out nint context, int device);
    [DllImport(Cuda)] private static extern int cuCtxSetCurrent(nint context);
    [DllImport(Cuda)] private static extern int cuDevicePrimaryCtxRelease_v2(int device);
    [DllImport(Cuda)] private static extern int cuMemAlloc_v2(out ulong pointer, nuint bytes);
    [DllImport(Cuda)] private static extern int cuMemGetInfo_v2(out nuint free, out nuint total);
    [DllImport(Cuda)] private static extern int cuMemFree_v2(ulong pointer);
}
