#nullable enable

using System;
using Counts = (ulong D, ulong F, ulong I);

namespace Examples.Resources;

/// <summary>每个实例按需打开一个 MPS 会话，子进程命令的末尾由原生库追加试验阶段。</summary>
public sealed class ResourceTouchstone : IDisposable
{
    private readonly string[] worker;
    private readonly (Lazy<ulong> Budget, ulong Bytes) minimum, maximum;
    private readonly string allowedError;
    private readonly (Func<Counts> Recount, Counts Expected) compute;
    private readonly System.Threading.Lock gate = new();
    private nint session;
    private bool disposed;

    public ResourceTouchstone(string[] worker, (Func<ulong> Budget, ulong Bytes) minimum,
        (Func<ulong> Budget, ulong Bytes, string AllowedError) maximum, (Func<Counts> Recount, Counts Expected) compute)
    {
        ArgumentNullException.ThrowIfNull(worker);
        if (worker.Length == 0 || Array.Exists(worker, arg => arg is null || arg.Contains('\0')))
            throw new ArgumentException("Invalid worker command", nameof(worker));
        ArgumentOutOfRangeException.ThrowIfZero(maximum.Bytes);
        ArgumentException.ThrowIfNullOrEmpty(maximum.AllowedError);
        if (maximum.AllowedError.Contains('\0')) throw new ArgumentException("NUL in error rule", nameof(maximum));
        ArgumentNullException.ThrowIfNull(compute.Recount);
        this.worker = [.. worker];
        this.minimum = (new(minimum.Budget), minimum.Bytes);
        this.maximum = (new(maximum.Budget), maximum.Bytes);
        allowedError = maximum.AllowedError;
        this.compute = compute;
    }

    public void AssertMinimumBudget() => Reserve(minimum);
    public void AssertMaximumBudget() => Reserve(maximum);
    public void AssertMinimum() => Trial(100);
    public void AssertUpper() => Trial(105);
    public void AssertLower() => Trial(95);

    public void AssertCompute()
    {
        ObjectDisposedException.ThrowIf(disposed, this);
        var expected = compute.Expected;
        var actual = compute.Recount();
        Native.Check(Native.rt_check_compute([expected.D, expected.F, expected.I], [actual.D, actual.F, actual.I]));
    }

    private ulong Reserve((Lazy<ulong> Budget, ulong Bytes) sample)
    {
        ObjectDisposedException.ThrowIf(disposed, this);
        var actual = sample.Budget.Value;
        Native.Check(Native.rt_check_budget(sample.Bytes, actual));
        return actual;
    }

    private void Trial(int percent)
    {
        var reserve = Reserve(percent == 100 ? minimum : maximum);
        lock (gate)
        {
            ObjectDisposedException.ThrowIf(disposed, this);
            if (session == 0)
            {
                Native.Check(Native.rt_session_open(out var handle));
                session = handle;
            }
            Native.Check(Native.rt_run_native(session, worker.Length, worker, percent, reserve, minimum.Bytes,
                                              allowedError));
        }
    }

    public void Dispose()
    {
        lock (gate)
        {
            if (session != 0) Native.rt_session_close(session);
            session = 0;
            disposed = true;
        }
    }
}
