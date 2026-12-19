using Examples.Solver;
using Xunit;

namespace Examples.Tests.Solver
{
    public class ReconstructPathTests
    {
        [Fact]
        public void T11ParentChain()
        {
            int?[] parent = { 2, 0, null };

            int[] path = ReconstructPath.ReconstructPathImpl(parent, 1);

            Assert.Equal(new[] { 2, 0, 1 }, path);
        }

        [Fact]
        public void T12SingleVertex()
        {
            int?[] parent = { null };

            int[] path = ReconstructPath.ReconstructPathImpl(parent, 0);

            Assert.Equal(new[] { 0 }, path);
        }
    }
}
