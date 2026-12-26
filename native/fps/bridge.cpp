#include "fluxtop/fps_collector.hpp"
#include "fluxtop/windows.hpp"

namespace {
struct Snapshot {
    std::vector<fluxtop::Process> processes;
    unsigned visited{};

    void add(HWND window) {
        DWORD pid{};
        GetWindowThreadProcessId(window, &pid);
        if (!pid || pid == GetCurrentProcessId()) return;
        for (const auto& process : processes) if (process.pid == pid) return;
        fluxtop::Handle process(OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, FALSE, pid));
        FILETIME creation{}, exit{}, kernel{}, user{};
        if (process.valid() && GetProcessTimes(process.get(), &creation, &exit, &kernel, &user))
            processes.push_back({pid, fluxtop::filetime_ticks(creation), {}, true});
    }
};
}

extern "C" __declspec(dllexport) void* autopress_fps_create() noexcept {
    try { return new fluxtop::FpsCollector; } catch (...) { return nullptr; }
}

extern "C" __declspec(dllexport) void autopress_fps_destroy(void* collector) noexcept {
    delete static_cast<fluxtop::FpsCollector*>(collector);
}

extern "C" __declspec(dllexport) double autopress_fps_read(
    void* collector, std::uintptr_t window, std::uint32_t expected_pid, std::uint64_t epoch
) noexcept {
    if (!collector) return -1;
    try {
        auto& fps = *static_cast<fluxtop::FpsCollector*>(collector);
        const auto hwnd = reinterpret_cast<HWND>(window);
        Snapshot snapshot;
        snapshot.processes.reserve(129);
        snapshot.add(hwnd);
        if (snapshot.processes.empty() || snapshot.processes.front().pid != expected_pid) {
            fps.collect(snapshot.processes, {});
            return -1;
        }
        EnumChildWindows(hwnd, [](HWND child, LPARAM argument) -> BOOL {
            auto& snapshot = *reinterpret_cast<Snapshot*>(argument);
            if (++snapshot.visited > 128) return FALSE;
            if (IsWindowVisible(child)) snapshot.add(child);
            return TRUE;
        }, reinterpret_cast<LPARAM>(&snapshot));
        fps.collect(snapshot.processes, {window, expected_pid, epoch});
        return snapshot.processes.front().presented_fps.value_or(-1);
    } catch (...) { return -1; }
}
