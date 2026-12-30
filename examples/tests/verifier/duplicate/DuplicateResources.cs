using System;
using System.Collections.Generic;
using Examples.Resources;
using Examples.Verifier;

internal static class DuplicateResources
{
    public static int Main(string[] args) => args is ["--resource-worker", var phase]
        ? DuplicateResourcesFixture.Worker(phase)
        : Xunit.Runner.InProc.SystemConsole.ConsoleRunner.Run(args).GetAwaiter().GetResult();

    public static string[] Command() =>
        System.IO.Path.GetFileNameWithoutExtension(Environment.ProcessPath) == "dotnet"
            ? [Environment.ProcessPath!, typeof(DuplicateResources).Assembly.Location, "--resource-worker"]
            : [Environment.ProcessPath!, "--resource-worker"];

    private static (int[] Path, int Vertices) Input(bool small)
    {
        if (small) return ([0], 1);
        var path = new int[1 << 24];
        for (int i = 0; i < path.Length; i++) path[i] = i % 33;
        return (path, 33);
    }

    public static ulong MinimumBudget(Func<int[], int, ulong> budget) => Reserve(budget, true);
    public static ulong MaximumBudget(Func<int[], int, ulong> budget) => Reserve(budget, false);

    private static ulong Reserve(Func<int[], int, ulong> budget, bool small)
    {
        var input = Input(small);
        return budget(input.Path, input.Vertices);
    }

    public static (ulong, ulong, ulong) Recount()
    {
        ulong indices = 0, probes = 0, repeats = 0;
        var seen = new HashSet<int>();
        foreach (int vertex in new[] { 0, 31, 32, 0 })
        {
            indices += 3;
            probes += 2;
            if (!seen.Add(vertex)) repeats++;
        }
        return (0, 0, indices + probes + repeats);
    }

    public static int Measure(string phase, Func<int[], int, bool> entry)
    {
        bool small = phase switch
        {
            "minimum" => true,
            "upper" or "lower" => false,
            _ => throw new ArgumentException(nameof(phase))
        };
        var input = Input(small);
        if (!Duplicate.Prepare()) throw new PlatformNotSupportedException("CUDA unavailable");
        using var trace = new CudaTrace();
        trace.Reset();
        int status = 1;
        Duplicate.Sample = (_, free) => status = trace.ReportMeasurement(free);
        try
        {
            if (entry(input.Path, input.Vertices) == small) throw new InvalidOperationException("Incorrect duplicate flag");
            return status;
        }
        catch (Duplicate.AllocationFailure) { return CudaTrace.ReportOom("cudaMalloc", 2); }
        finally { Duplicate.Sample = null; }
    }
}
