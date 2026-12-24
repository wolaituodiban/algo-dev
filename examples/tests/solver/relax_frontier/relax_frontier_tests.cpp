#include "../../../../resource_touchstone/include/resource_touchstone.hpp"
#include "../../../solver/relax_frontier.hpp"

#include <array>
#include <filesystem>
#include <iostream>
#include <limits>
#include <numeric>
#include <stdexcept>
#include <string>

using sssp::Distances;
using sssp::Graph;
using sssp::Indices;
constexpr auto infinity = std::numeric_limits<double>::infinity();

struct Input {
    Graph graph;
    Distances distance;
    Indices parent;
    Indices frontier;
};

Input minimum_input() {
    return {{{0, 0, 0}, {}, {}}, {0, infinity}, {-1, -1}, {0}};
}

Input gold7_input() {
    return {{{0, 3, 3, 3}, {0, 1, 2}, {0, 1, 3}}, {0, infinity, infinity}, {-1, -1, -1}, {0}};
}

// 金9 取金5 第二轮的状态。活跃叶子没有出边，但各自持有一个邻接槽。
Input maximum_input() {
    constexpr int leaves = 1 << 21;
    Input in{{Indices(leaves + 2, leaves), Indices(leaves), Distances(leaves, 1)},
             Distances(leaves + 1, 1), Indices(leaves + 1, 0), Indices(leaves)};
    in.graph.offsets.front() = 0;
    std::iota(in.graph.columns.begin(), in.graph.columns.end(), 1);
    in.distance.front() = 0;
    in.parent.front() = -1;
    in.frontier = in.graph.columns;
    return in;
}

void require(bool condition, const char* message) {
    if (!condition) {
        throw std::runtime_error(message);
    }
}

void check_gold7(const Input& in, const Indices& next) {
    require(in.distance == Distances{0, 1, 3}, "incorrect distances");
    require(in.parent == Indices{-1, 0, 0}, "incorrect parents or changed equal-distance record");
    require(next == Indices{1, 2}, "incorrect next frontier");
}

void test_t7_relax_frontier() {
    auto in = gold7_input();
    const auto next = sssp::relax_frontier(in.graph, in.distance, in.parent, in.frontier);
    check_gold7(in, next);
}

struct FrontierCase {
    using Entry = decltype(&sssp::relax_frontier);
    using Budget = decltype(&sssp::relax_frontier_budget);
    static inline std::string program;

    static std::array<std::string, 2> command() { return {program, "--resource-worker"}; }

    static uint64_t reserve(Budget budget, bool small) {
        const auto in = small ? minimum_input() : maximum_input();
        return budget(in.graph, in.distance, in.parent, in.frontier);
    }

    static sssp::WorkspaceSample measure(Entry entry, bool small) {
        auto in = small ? minimum_input() : maximum_input();
        sssp::WorkspaceSample sample;
        sssp::sample_workspace(&sample);
        const auto next = entry(in.graph, in.distance, in.parent, in.frontier);
        sssp::sample_workspace(nullptr);
        require(next.empty() && in.distance[0] == 0 && in.parent[0] == -1, "invalid source or next frontier");
        for (std::size_t v = 1; v < in.distance.size(); ++v) {
            require(in.distance[v] == (small ? infinity : 1) && in.parent[v] == (small ? -1 : 0),
                    "changed a vertex without relaxation");
        }
        return sample;
    }

    static resource::Counts recount() {
        const auto in = gold7_input();
        resource::Counts actual{};
        for (int u : in.frontier) {
            actual[0] += in.graph.offsets[u + 1] - in.graph.offsets[u];  // 每条活动边一次 FP64 加法
        }
        return actual;
    }
};

const resource::ResourceTouchstone<FrontierCase> RESOURCE{
    sssp::relax_frontier, sssp::relax_frontier_budget, 58, 77594653, "CUDA错误2", {3, 0, 0}};

void test_t8_minimum_memory() {
    RESOURCE.assert_minimum_budget();
    RESOURCE.assert_minimum();
}

void test_t9_maximum_memory() {
    RESOURCE.assert_maximum_budget();
    RESOURCE.assert_upper();
    RESOURCE.assert_lower();
}

void test_t10_compute_counts() {
    RESOURCE.assert_compute();
}

void test_host_edges() {
    auto in = gold7_input();
    in.graph.weights[2] = 16777217.0;  // 不可无损写入 FP32
    auto next = sssp::relax_frontier(in.graph, in.distance, in.parent, in.frontier);
    require(in.distance[2] == 16777217.0 && next == Indices{1, 2}, "silently rounded an edge weight");
    in.distance[0] = 9007199254740992.0;
    const auto before = in.distance;
    try {
        sssp::relax_frontier_cpu(in.graph, in.distance, in.parent, in.frontier);
        throw std::runtime_error("accepted an inexact candidate");
    } catch (const std::range_error&) {
        require(in.distance == before, "wrote back a failed round");
    }
}

void compare(Input in) {
    auto host = in;
    const auto expected = sssp::relax_frontier_cpu(host.graph, host.distance, host.parent, host.frontier);
    const auto actual = sssp::relax_frontier_cuda(in.graph, in.distance, in.parent, in.frontier);
    require(actual == expected && in.distance == host.distance && in.parent == host.parent, "CPU/CUDA mismatch");
    require(sssp::device_peak_bytes() != 0, "device round did not execute");
}

void test_cuda_equivalence() {
    compare(minimum_input());
    compare(gold7_input());
    auto empty = gold7_input();
    empty.frontier.clear();
    compare(empty);
    compare({{{0, 1, 2, 2}, {2, 2}, {4, 1}}, {0, 1, infinity}, {-1, 0, -1}, {0, 1}});
    // 多块同时写同一顶点。距离最小者唯一，父指针必须与其配对。
    Input competition{{{0}, {}, {}}, Distances(514, 0), Indices(514, -1), {}};
    competition.distance.back() = infinity;
    for (int u = 0; u < 513; ++u) {
        competition.graph.offsets.push_back(u + 1);
        competition.graph.columns.push_back(513);
        competition.graph.weights.push_back(513 - u);
        competition.frontier.push_back(u);
    }
    competition.graph.offsets.push_back(513);
    compare(competition);
    for (int n : {257, 65537}) {
        Input in{{Indices(n + 1, n - 1), {}, {}}, Distances(n, infinity), Indices(n, -1), {0}};
        in.graph.offsets[0] = 0;
        in.distance[0] = 0;
        for (int v = n - 1; v > 0; --v) {
            in.graph.columns.push_back(v);
            in.graph.weights.push_back(v);
        }
        compare(in);
    }
}

int main(int argc, char** argv) {
    try {
        require(argc == 2 || argc == 3, "expected a test name and optional phase");
        FrontierCase::program = std::filesystem::absolute(argv[0]).string();
        const std::string name = argv[1];
        if (name == "test_t7_relax_frontier") {
            test_t7_relax_frontier();
        } else if (name == "test_t10_compute_counts") {
            test_t10_compute_counts();
        } else if (name == "test_host_edges") {
            test_host_edges();
        } else if (name == "test_cuda_equivalence") {
            if (!sssp::cuda_available()) {
                return 77;
            }
            test_cuda_equivalence();
        } else if (name == "--resource-worker" && argc == 3) {
            return RESOURCE.worker(argv[2]);
        } else if (name == "test_t8_minimum_memory") {
            test_t8_minimum_memory();
        } else if (name == "test_t9_maximum_memory") {
            test_t9_maximum_memory();
        } else {
            throw std::invalid_argument("unknown test");
        }
        return 0;
    } catch (const resource::Unavailable& error) {
        std::cerr << error.what() << '\n';
        return 77;
    } catch (const std::exception& error) {
        if (sssp::last_cuda_allocation_failed() && sssp::last_cuda_error() == 2) {
            return rt_report_oom("cudaMalloc", 2);
        }
        std::cerr << error.what() << '\n';
        return 1;
    }
}
