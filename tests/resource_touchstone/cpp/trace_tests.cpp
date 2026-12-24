#include "trace.hpp"

#include <cstdio>
#include <string_view>

using resource_touchstone::DirectBytes;

namespace {
bool live_pointers() {
    DirectBytes bytes;
    if (bytes.allocate(16, 1024) || bytes.allocate(16, 1024) || bytes.allocate(32, 256)) {
        return false;
    }
    if (bytes.current != 1280 || bytes.peak != 1280 || bytes.minimum != 0) {
        return false;
    }
    bytes.free(16);
    bytes.free(16);
    bytes.free(64);
    if (bytes.current != 256 || bytes.peak != 1280) {
        return false;
    }
    bytes.reset_peak();
    if (bytes.allocate(16, 32) || bytes.minimum != 256 || bytes.current != 288 || bytes.peak != 288) {
        return false;
    }
    const char* error = bytes.allocate(16, 64);
    if (!error || std::string_view(error).find("different size") == std::string_view::npos) {
        return false;
    }
    bytes.free(32);
    return bytes.minimum == 32 && bytes.current == 32 && bytes.peak == 288;
}

bool full_width() {
    DirectBytes bytes;
    constexpr auto high = UINT64_C(1) << 48;
    if (bytes.allocate(high + 1, UINT64_MAX) || !bytes.allocate(1, 1)) {
        return false;
    }
    bytes.free(1);
    if (bytes.current != UINT64_MAX) {
        return false;
    }
    bytes.free(high + 1);
    return bytes.current == 0 && bytes.peak == UINT64_MAX;
}
}  // namespace

int main() {
    if (!live_pointers()) {
        std::fputs("CUDA direct allocation lifetime or extrema mismatch\n", stderr);
        return 1;
    }
    if (!full_width()) {
        std::fputs("CUDA pointer truncation or byte count overflow\n", stderr);
        return 1;
    }
    return 0;
}
