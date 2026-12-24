#pragma once

#include <cstdint>
#include <unordered_map>

namespace resource_touchstone {

/// Live synchronous allocations on the worker's single visible device.
class DirectBytes {
    std::unordered_map<std::uint64_t, std::uint64_t> live;

public:
    std::uint64_t current = 0;
    std::uint64_t peak = 0;
    std::uint64_t minimum = 0;

    // The runtime and driver may report the same address before either reports a free.
    [[nodiscard]] const char* allocate(std::uint64_t pointer, std::uint64_t size) {
        const auto [block, inserted] = live.emplace(pointer, size);
        if (!inserted) {
            return block->second == size ? nullptr : "nested CUDA allocation reported a different size";
        }
        if (size > UINT64_MAX - current) {
            live.erase(block);
            return "CUDA live byte count overflow";
        }
        current += size;
        if (peak < current) {
            peak = current;
        }
        return nullptr;
    }

    void free(std::uint64_t pointer) {
        const auto block = live.find(pointer);
        if (block != live.end()) {
            current -= block->second;
            live.erase(block);
            if (minimum > current) {
                minimum = current;
            }
        }
    }

    void reset_peak() {
        minimum = peak = current;
    }
};

}  // namespace resource_touchstone
