using System;
using System.Collections.Generic;
using System.Linq;
using Examples.Verifier;
using Xunit;

namespace Examples.Tests.Verifier;

public class DuplicateTests
{
    [Fact]
    public void T14LastVertex() => Assert.True(Duplicate.HasDuplicate([0, 1, 0], 2));

    [Fact]
    public void T15DistinctWords() => Assert.False(Duplicate.HasDuplicate([0, 31, 32], 33));

    [Fact]
    public void BitAndBlockBoundaries()
    {
        foreach (int count in new[] { 1, 31, 32, 33, 255, 256, 257, 1025 })
        {
            var path = Enumerable.Range(0, count).ToArray();
            Assert.False(Duplicate.HasDuplicate(path, count));
            Assert.True(Duplicate.HasDuplicate([.. path, count - 1], count));
        }
    }

    [Fact]
    public void InvalidVertexCannotIndexBitmap()
    {
        Assert.Throws<ArgumentException>(() => Duplicate.HasDuplicate([], 1));
        Assert.Throws<ArgumentOutOfRangeException>(() => Duplicate.HasDuplicate([-1], 2));
        Assert.Throws<ArgumentOutOfRangeException>(() => Duplicate.HasDuplicate([2], 2));
    }

    [Fact]
    public void DeviceAgreesWithIndependentSet()
    {
        Assert.SkipUnless(Duplicate.Prepare(), "CUDA unavailable");
        var random = new Random(42);
        var path = Enumerable.Range(0, 4097).ToArray();
        random.Shuffle(path);
        foreach (int[] input in new[] { path, [.. path, 31], new int[4097] })
        {
            ulong live = 0;
            Duplicate.Sample = (bytes, _) => live = bytes;
            try
            {
                bool repeated = new HashSet<int>(input).Count != input.Length;
                Assert.Equal(repeated, Duplicate.HasDuplicate(input, path.Length));
                Assert.Equal(Duplicate.Budget(input, path.Length), live);
            }
            finally { Duplicate.Sample = null; }
        }
    }
}
