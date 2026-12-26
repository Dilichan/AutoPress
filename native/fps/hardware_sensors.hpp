#pragma once

#include <optional>

namespace hardware {
struct Temperatures {
    std::optional<double> cpu;
    std::optional<double> memory;
    std::optional<double> board;
};

Temperatures read_optional_temperatures(bool cpu, bool memory, bool board);
}
