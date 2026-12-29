#pragma once

#include <cstddef>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

namespace rt {

inline constexpr std::size_t probe_bytes = 320u << 20;

class Unavailable : public std::runtime_error {
public:
    using std::runtime_error::runtime_error;
};

struct ProcessResult {
    int exit_code;
    bool timed_out;
    std::string out, err;
};

/// 每次试验启动独立客户端，父进程不加载 CUDA 驱动。
class MpsSession {
public:
    MpsSession();
    ~MpsSession();
    MpsSession(const MpsSession&) = delete;
    MpsSession& operator=(const MpsSession&) = delete;
    std::string uuid() const;
    ProcessResult run(const std::vector<std::string>& argv, unsigned cap_mib, int timeout_ms, bool preload = false);

private:
    struct State;
    std::unique_ptr<State> state_;
};

}  // namespace rt
