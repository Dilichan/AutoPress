#pragma once
#include <string>

namespace fluxtop::diagnostics {
enum class Level { info, warning };
// A missing measurement is sufficient for the UI. Do not log foreground identities.
inline void write(Level, const char*, const std::string&) noexcept {}
}
