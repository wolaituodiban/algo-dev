#include "mps.hpp"

#ifdef __linux__
#include <algorithm>
#include <cerrno>
#include <cctype>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <dlfcn.h>
#include <fcntl.h>
#include <filesystem>
#include <spawn.h>
#include <sstream>
#include <sys/mman.h>
#include <sys/wait.h>
#include <system_error>
#include <thread>
#include <unistd.h>

namespace rt {
namespace {
namespace fs = std::filesystem;
using Strings = std::vector<std::string>;
using Clock = std::chrono::steady_clock;
using namespace std::chrono_literals;

void check(int code, const char* action) {
    if (code) throw std::system_error(code, std::generic_category(), action);
}

// 匿名文件让两个输出流独立写入，等待进程退出时不会堵塞管道。
struct Stream {
    int fd = memfd_create("resource-touchstone", MFD_CLOEXEC);

    Stream() {
        if (fd < 0) check(errno, "memfd_create");
        if (fd < 3) {
            const int copy = fcntl(fd, F_DUPFD_CLOEXEC, 3);
            const int error = errno;
            close(fd);
            if (copy < 0) check(error, "duplicate stream");
            fd = copy;
        }
    }
    ~Stream() { close(fd); }

    std::string read_all() const {
        std::string result;
        char buffer[8192];
        for (;;) {
            auto n = pread(fd, buffer, sizeof buffer, result.size());
            if (n == 0) return result;
            if (n > 0) result.append(buffer, n);
            else if (errno != EINTR) check(errno, "read child output");
        }
    }
};

std::vector<char*> pointers(const Strings& values) {
    std::vector<char*> result;
    for (const auto& value : values) {
        if (value.find('\0') != std::string::npos) throw std::invalid_argument("NUL in process argument");
        result.push_back(const_cast<char*>(value.c_str()));
    }
    result.push_back(nullptr);
    return result;
}

struct Actions {
    posix_spawn_file_actions_t files;
    Actions() { check(posix_spawn_file_actions_init(&files), "spawn file actions"); }
    ~Actions() { posix_spawn_file_actions_destroy(&files); }
};

struct Attributes {
    posix_spawnattr_t attr;
    Attributes() { check(posix_spawnattr_init(&attr), "spawn attributes"); }
    ~Attributes() { posix_spawnattr_destroy(&attr); }
};

ProcessResult spawn(const Strings& argv, const Strings& environment, int timeout_ms, const std::string& input = {}) {
    if (argv.empty() || !fs::path(argv.front()).is_absolute() || timeout_ms <= 0) {
        throw std::invalid_argument("expected an absolute executable path and positive timeout");
    }
    Stream in, out, err;
    if (!input.empty() && pwrite(in.fd, input.data(), input.size(), 0) != static_cast<ssize_t>(input.size())) {
        throw std::runtime_error("cannot write MPS command");
    }
    Actions actions;
    int index = 0;
    for (int fd : {in.fd, out.fd, err.fd}) {
        check(posix_spawn_file_actions_adddup2(&actions.files, fd, index++), "redirect stream");
    }
#if defined(__GLIBC__) && (__GLIBC__ > 2 || __GLIBC_MINOR__ >= 34)
    check(posix_spawn_file_actions_addclosefrom_np(&actions.files, 3), "isolate file descriptors");
#endif
    Attributes attributes;
    check(posix_spawnattr_setflags(&attributes.attr, POSIX_SPAWN_SETPGROUP), "create process group");
    auto args = pointers(argv), env = pointers(environment);
    pid_t pid;
    check(posix_spawn(&pid, args[0], &actions.files, &attributes.attr, args.data(), env.data()), args[0]);
    const auto deadline = Clock::now() + std::chrono::milliseconds(timeout_ms);
    int status;
    bool expired = false;
    for (;;) {
        const auto child = waitpid(pid, &status, expired ? 0 : WNOHANG);
        if (child == pid) break;
        if (child < 0) {
            if (errno != EINTR) check(errno, "waitpid");
            continue;
        }
        if (Clock::now() >= deadline) {
            if (kill(-pid, SIGKILL) && errno != ESRCH) check(errno, "kill child process group");
            expired = true;
        } else {
            std::this_thread::sleep_for(5ms);
        }
    }
    int code = WIFEXITED(status) ? WEXITSTATUS(status) : -WTERMSIG(status);
    return {code, expired, out.read_all(), err.read_all()};
}

std::string details(const ProcessResult& result) {
    return (result.timed_out ? "timeout" : "exit " + std::to_string(result.exit_code)) + " " + result.out + result.err;
}

std::string find_control() {
    const auto path = std::getenv("PATH");
    std::istringstream paths(path ? path : "/bin:/usr/bin");
    std::string dir;
    while (std::getline(paths, dir, ':')) {
        auto file = fs::path(dir) / "nvidia-cuda-mps-control";
        if (!access(file.c_str(), X_OK) && fs::is_regular_file(file)) return fs::absolute(file).string();
    }
    throw Unavailable("nvidia-cuda-mps-control not found");
}

std::string find_probe() {
    Dl_info info{};
    if (!dladdr(reinterpret_cast<void*>(&find_probe), &info)) throw std::runtime_error("cannot locate MPS probe");
    return (fs::canonical(info.dli_fname).parent_path() / "resource_probe").string();
}
}  // namespace

struct MpsSession::State {
    std::string control = find_control();
    std::string gpu, directory;
    Strings env;
    bool started = false;

    ProcessResult command(const std::string& line) const { return spawn({control}, env, 5000, line + "\n"); }

    ~State() {
        if (started) {
            try {
                const auto quit = command("quit");
                if (quit.exit_code || quit.timed_out) std::fprintf(stderr, "MPS quit failed: %s\n", details(quit).c_str());
            } catch (const std::exception& e) {
                std::fprintf(stderr, "MPS quit failed: %s\n", e.what());
            }
        }
        std::error_code error;
        if (!directory.empty()) fs::remove_all(directory, error);
        if (error) std::fprintf(stderr, "MPS cleanup failed: %s\n", error.message().c_str());
    }
};

MpsSession::MpsSession() : state_(std::make_unique<State>()) {
    auto& s = *state_;
    for (const char* key : {"PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "LC_CTYPE"}) {
        if (auto value = std::getenv(key)) s.env.push_back(std::string(key) + "=" + value);
    }
    s.env.push_back("PYTHONNOUSERSITE=1");
    auto probe = find_probe();
    auto found = spawn({probe, "--discover"}, s.env, 20000);
    if (found.exit_code == 4 && !found.timed_out) throw Unavailable(found.err);
    if (found.exit_code || found.timed_out || found.out.size() != 41 || found.out.back() != '\n' ||
        found.out.compare(0, 4, "GPU-") != 0) {
        throw std::runtime_error("CUDA discovery failed: " + details(found));
    }
    s.gpu = found.out.substr(0, 40);
    auto root = (fs::absolute(fs::temp_directory_path()) / "algo-mps-XXXXXX").string();
    if (!mkdtemp(root.data())) check(errno, "create MPS directory");
    s.directory.swap(root);
    for (std::string name : {"pipe", "log"}) fs::create_directory(s.directory + "/" + name);
    s.env.push_back("CUDA_VISIBLE_DEVICES=" + s.gpu);
    s.env.push_back("CUDA_MPS_PIPE_DIRECTORY=" + s.directory + "/pipe");
    s.env.push_back("CUDA_MPS_LOG_DIRECTORY=" + s.directory + "/log");
    auto daemon = spawn({s.control, "-d"}, s.env, 20000);
    s.started = daemon.exit_code == 0 || daemon.timed_out;
    if (daemon.exit_code || daemon.timed_out) throw std::runtime_error("MPS start failed: " + details(daemon));
    const auto deadline = Clock::now() + 10s;
    while (true) {
        auto result = s.command("get_server_list");
        auto message = result.out + result.err;
        std::transform(message.begin(), message.end(), message.begin(), [](unsigned char c) { return std::tolower(c); });
        if (!result.exit_code && !result.timed_out && message.find("cannot") == std::string::npos &&
            message.find("failed") == std::string::npos) break;
        if (Clock::now() >= deadline) throw std::runtime_error("MPS control unavailable: " + details(result));
        std::this_thread::sleep_for(100ms);
    }
    for (bool pooled : {false, true}) {
        const Strings args{probe, pooled ? "--async" : "--direct"};
        const auto control = spawn(args, s.env, 45000);
        const auto capped = run(args, 256, 45000);
        const auto prefix = (pooled ? "cuMemAllocAsync " : "cuMemAlloc_v2 ") + std::to_string(probe_bytes);
        if (control.exit_code || capped.exit_code != 3 || control.timed_out || capped.timed_out ||
            !control.err.empty() || !capped.err.empty() || control.out != prefix + " 0\n" ||
            capped.out != prefix + " 2\n") {
            throw std::runtime_error("MPS probe " + args.back() + " failed, uncapped: " +
                                     details(control) + ", 256 MiB: " + details(capped));
        }
        std::fprintf(stderr, "MPS %s %s bytes: uncapped=0, 256 MiB=2\n", s.gpu.c_str(), prefix.c_str());
    }
}

std::string MpsSession::uuid() const { return state_->gpu; }

ProcessResult MpsSession::run(const Strings& argv, unsigned cap_mib, int timeout_ms, bool preload) {
    if (!cap_mib) throw std::invalid_argument("expected a positive MPS limit");
    auto env = state_->env;
    // Native calibration and both limits must load the same modules even for empty minimum inputs.
    if (preload) env.push_back("CUDA_MODULE_LOADING=EAGER");
    if (!argv.empty() && fs::path(argv[0]).filename() == "dotnet") {
        env.push_back("DOTNET_ROOT=" + fs::canonical(argv[0]).parent_path().string());
    }
    env.push_back("CUDA_MPS_PINNED_DEVICE_MEM_LIMIT=0=" + std::to_string(cap_mib));
    return spawn(argv, env, timeout_ms);
}

#else
namespace rt {
struct MpsSession::State {};
MpsSession::MpsSession() { throw Unavailable("CUDA MPS requires Linux"); }
std::string MpsSession::uuid() const { throw Unavailable("CUDA MPS requires Linux"); }
ProcessResult MpsSession::run(const std::vector<std::string>&, unsigned, int, bool) {
    throw Unavailable("CUDA MPS requires Linux");
}
#endif

MpsSession::~MpsSession() = default;
}  // namespace rt
