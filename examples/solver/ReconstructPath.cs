#nullable enable

using System;
using System.Collections.Generic;
using System.Text.Json;

namespace Examples.Solver
{
    /// <summary>最短路径求解器的 C# 样例。</summary>
    public static class ReconstructPath
    {
        /// <summary>从标准输入读取父指针数组，按参数指定的终点输出 JSON 路径。</summary>
        public static void Main(string[] args)
        {
            var parent = JsonSerializer.Deserialize<int?[]>(Console.In.ReadToEnd()) ?? throw new JsonException();
            Console.WriteLine(JsonSerializer.Serialize(ReconstructPathImpl(parent, int.Parse(args[0]))));
        }

        /// <summary>
        /// 求解器方案 §5.2 的算法 A2。沿父链回溯，逐个将顶点插入路径开头。
        /// </summary>
        /// <param name="parent">
        /// 父指针数组。非空值为有效顶点下标，null 表示链首。
        /// 终点的父链无环。
        /// </param>
        /// <param name="target">终点，在 0 到 parent.Length - 1 之间。</param>
        /// <returns>从链首到终点的顶点数组，包含两端。</returns>
        public static int[] ReconstructPathImpl(int?[] parent, int target)
        {
            var path = new LinkedList<int>();
            path.AddFirst(target);

            int vertex = target;
            while (parent[vertex] is int predecessor)
            {
                vertex = predecessor;
                path.AddFirst(vertex);
            }

            var result = new int[path.Count];
            path.CopyTo(result, 0);
            return result;
        }
    }
}
