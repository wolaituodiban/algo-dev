#nullable enable

using System;
using System.IO;
using System.Runtime.InteropServices;

namespace Examples.Verifier;

/// <summary>A2 的宿主入口、预算与同进程调用。所有测试均走同一个查重入口。</summary>
public static class Duplicate
{
    private const string Library = "duplicate_cuda";

    [DllImport(Library)] private static extern int prepare();
    [DllImport(Library)] private static extern int allocate(out nint ptr, nuint bytes);
    [DllImport(Library)] private static extern int release(nint ptr);
    [DllImport(Library)] private static extern int scan(nint ptr, int[] path, int n, int words,
                                                        out int result, out nuint free);

    [ThreadStatic] public static Action<ulong, ulong>? Sample;

    public sealed class AllocationFailure : Exception { }

    private static void Check(int code)
    {
        if (code != 0) throw new InvalidOperationException($"A2 CUDA error {code}");
    }

    /// <summary>加载内核。无设备时可用宿主参考路径，其他 CUDA 失败保留为错误。</summary>
    public static bool Prepare()
    {
        try
        {
            var code = prepare();
            if (code is 100 or 35) return false;
            Check(code);
            return true;
        }
        catch (DllNotFoundException) when (!File.Exists(Path.Combine(
            Path.GetDirectoryName(typeof(Duplicate).Assembly.Location)!,
            OperatingSystem.IsWindows() ? Library + ".dll" : Library + ".so")))
        {
            return false;
        }
    }

    private static int Words(int vertices) => (int)(((long)vertices + 31) / 32);

    /// <summary>§6.25。路径槽、位图和一个结果字，均为四字节。</summary>
    public static ulong Budget(int[] path, int vertexCount) => Bytes(path.Length, vertexCount);

    private static ulong Bytes(int length, int vertices) =>
        checked(sizeof(uint) * ((ulong)length + (ulong)Words(vertices) + 1));

    /// <summary>A2。每个顶点原子置位，旧位为一时记录重复，回传结果后释放工作区。</summary>
    /// <param name="path">非空路径，顶点已按图枚举编码。</param>
    /// <param name="vertexCount">顶点数，正整数。</param>
    /// <returns>路径是否存在重复顶点。</returns>
    public static bool HasDuplicate(int[] path, int vertexCount)
    {
        if (path.Length == 0 || vertexCount <= 0) throw new ArgumentException("Empty path or graph");
        foreach (int v in path)
            if ((uint)v >= (uint)vertexCount) throw new ArgumentOutOfRangeException(nameof(path));

        int words = Words(vertexCount);
        if (!Prepare()) return Host(path, words);

        nuint bytes = checked((nuint)Budget(path, vertexCount));
        int code = allocate(out var buffer, bytes);
        if (code == 2) throw new AllocationFailure();
        Check(code);
        try
        {
            Check(scan(buffer, path, path.Length, words, out var result, out var free));
            Sample?.Invoke(bytes, free);
            return result != 0;
        }
        finally { Check(release(buffer)); }
    }

    private static bool Host(int[] path, int words)
    {
        var bits = new uint[words];
        bool repeated = false;
        foreach (int v in path)
        {
            uint mask = 1u << (v & 31);
            ref uint word = ref bits[v >> 5];
            repeated |= (word & mask) != 0;
            word |= mask;
        }
        return repeated;
    }

    // Python 以相同的宿主线程调用，供上层用同一 MPS 客户端跟踪 A2 的峰值。
    [UnmanagedCallersOnly]
    public static ulong Reserve(int length, int vertices) => Bytes(length, vertices);

    [UnmanagedCallersOnly]
    public static unsafe int Invoke(int* data, int length, int vertices, ulong* peaks)
    {
        try
        {
            Sample = (bytes, free) => { peaks[0] = bytes; peaks[1] = free; };
            return HasDuplicate(new ReadOnlySpan<int>(data, length).ToArray(), vertices) ? 1 : 0;
        }
        catch (AllocationFailure) { return -2; }
        catch (Exception) { return -1; }
        finally { Sample = null; }
    }
}
