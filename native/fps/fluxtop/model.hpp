#pragma once
#include <cstdint>
#include <optional>
#include <vector>

namespace fluxtop {
struct Process {
    std::uint32_t pid{};
    std::optional<std::uint64_t> creation_time;
    std::optional<double> presented_fps;
    bool has_baseline{};
};
struct FpsFocus {
    std::uintptr_t window{};
    std::uint32_t pid{};
    std::uint64_t epoch{};
};
}
