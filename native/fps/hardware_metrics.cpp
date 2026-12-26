// System counters, GPU engines and disk sensors adapted from MIT-licensed FluxTop (8c32300).
#include "hardware_sensors.hpp"
#include "fluxtop/windows.hpp"

#include <winternl.h>
#include <d3dkmthk.h>
#include <dxgi.h>
#include <pdh.h>
#include <pdhmsg.h>
#include <winioctl.h>
#include <wrl/client.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cwchar>
#include <limits>
#include <map>
#include <tuple>
#include <vector>

namespace {
using Microsoft::WRL::ComPtr;

enum Metric : std::uint32_t {
    cpu_load, cpu_temperature, gpu_load, gpu_temperature, memory_load,
    memory_temperature, disk_load, disk_temperature, board_temperature,
};
constexpr auto system_device = std::numeric_limits<std::uint32_t>::max();
constexpr auto unknown = std::numeric_limits<double>::quiet_NaN();

struct Reading {
    Metric metric;
    std::uint32_t device;
    double value;
};
static_assert(sizeof(Reading) == 16);

constexpr bool selected(std::uint32_t mask, Metric metric) {
    return (mask & (1u << metric)) != 0;
}

bool valid_counter(const PDH_FMT_COUNTERVALUE& value) {
    return (value.CStatus == PDH_CSTATUS_NEW_DATA || value.CStatus == PDH_CSTATUS_VALID_DATA)
        && std::isfinite(value.doubleValue) && value.doubleValue >= 0;
}

class Counters {
public:
    ~Counters() { reset(); }

    void configure(std::uint32_t mask) {
        if (mask == mask_) return;
        mask_ = mask;
        reset();
        if (!mask || PdhOpenQueryW(nullptr, 0, &query_) != ERROR_SUCCESS) return;
        if (selected(mask, cpu_load))
            cpu_ = add(L"\\Processor Information(_Total)\\% Processor Time");
        if (selected(mask, gpu_load))
            gpu_ = add(L"\\GPU Engine(*)\\Utilization Percentage");
        if (selected(mask, disk_load))
            disks_ = add(L"\\PhysicalDisk(*)\\% Idle Time");
        PdhCollectQueryData(query_); // Rate counters need a baseline before the first sample.
    }

    bool collect() const { return query_ && PdhCollectQueryData(query_) == ERROR_SUCCESS; }

    double cpu() const {
        PDH_FMT_COUNTERVALUE value{};
        if (!cpu_ || PdhGetFormattedCounterValue(cpu_, PDH_FMT_DOUBLE, nullptr, &value) != ERROR_SUCCESS
                || !valid_counter(value)) return unknown;
        return std::min(value.doubleValue, 100.0);
    }

    template<class Visitor>
    void each_gpu(Visitor visit) { each(gpu_, visit); }

    template<class Visitor>
    void each_disk(Visitor visit) { each(disks_, visit); }

private:
    void reset() {
        if (query_) PdhCloseQuery(query_);
        query_ = cpu_ = gpu_ = disks_ = nullptr;
    }

    PDH_HCOUNTER add(const wchar_t* path) const {
        PDH_HCOUNTER counter{};
        if (PdhAddEnglishCounterW(query_, path, 0, &counter) != ERROR_SUCCESS) return nullptr;
        return counter;
    }

    template<class Visitor>
    void each(PDH_HCOUNTER counter, Visitor visit) {
        if (!counter) return;
        for (int retry = 0; retry < 3; ++retry) {
            DWORD bytes = static_cast<DWORD>(buffer_.size() * sizeof(std::max_align_t));
            DWORD count{};
            auto* items = reinterpret_cast<PDH_FMT_COUNTERVALUE_ITEM_W*>(buffer_.data());
            const auto status = PdhGetFormattedCounterArrayW(
                counter, PDH_FMT_DOUBLE | PDH_FMT_NOCAP100, &bytes, &count, items);
            if (status == PDH_MORE_DATA && bytes && bytes <= 16u * 1024 * 1024) {
                const auto alignment = sizeof(std::max_align_t);
                buffer_.resize((bytes + alignment - 1) / alignment);
                continue;
            }
            if (status != ERROR_SUCCESS || count > bytes / sizeof(*items)) return;
            for (DWORD i = 0; i < count; ++i)
                if (items[i].szName && valid_counter(items[i].FmtValue))
                    visit(items[i].szName, items[i].FmtValue.doubleValue);
            return;
        }
    }

    std::vector<std::max_align_t> buffer_;
    PDH_HQUERY query_{};
    PDH_HCOUNTER cpu_{}, gpu_{}, disks_{};
    std::uint32_t mask_{};
};

double ram_percent() {
    MEMORYSTATUSEX status{};
    status.dwLength = sizeof(status);
    if (!GlobalMemoryStatusEx(&status) || !status.ullTotalPhys
            || status.ullAvailPhys > status.ullTotalPhys) return unknown;
    return 100.0 * (status.ullTotalPhys - status.ullAvailPhys) / status.ullTotalPhys;
}

using GpuId = std::pair<std::uint64_t, unsigned>;

std::uint64_t luid_key(LUID luid) {
    return (static_cast<std::uint64_t>(static_cast<std::uint32_t>(luid.HighPart)) << 32)
        | luid.LowPart;
}

std::map<GpuId, double> gpu_usage(Counters& counters) {
    std::map<std::pair<GpuId, unsigned>, double> engines;
    counters.each_gpu([&](std::wstring_view name, double value) {
        const auto offset = name.find(L"_luid_");
        if (offset == std::wstring_view::npos) return;
        unsigned long high{}, low{}, physical{}, engine{};
        if (swscanf_s(name.data() + offset, L"_luid_0x%lx_0x%lx_phys_%lu_eng_%lu",
                &high, &low, &physical, &engine) != 4) return;
        const auto luid = (static_cast<std::uint64_t>(high) << 32) | low;
        engines[{{luid, physical}, engine}] += value;
    });

    std::map<GpuId, double> adapters;
    for (const auto& [key, load] : engines) {
        auto& maximum = adapters[key.first];
        maximum = std::max(maximum, std::min(load, 100.0));
    }
    return adapters;
}

std::vector<std::uint64_t> hardware_adapters() {
    std::vector<std::uint64_t> result;
    ComPtr<IDXGIFactory1> factory;
    if (FAILED(CreateDXGIFactory1(IID_PPV_ARGS(&factory)))) return result;
    for (UINT i = 0; i < 32; ++i) {
        ComPtr<IDXGIAdapter1> adapter;
        if (FAILED(factory->EnumAdapters1(i, &adapter))) break;
        DXGI_ADAPTER_DESC1 descriptor{};
        if (SUCCEEDED(adapter->GetDesc1(&descriptor)) && !(descriptor.Flags & DXGI_ADAPTER_FLAG_SOFTWARE))
            result.push_back(luid_key(descriptor.AdapterLuid));
    }
    return result;
}

std::map<GpuId, double> gpu_temperatures(const std::vector<std::uint64_t>& devices) {
    std::map<GpuId, double> values;
    D3DKMT_ENUMADAPTERS enumeration{};
    if (D3DKMTEnumAdapters(&enumeration) < 0) return values;
    struct Handles {
        D3DKMT_ENUMADAPTERS& enumeration;
        ~Handles() {
            for (ULONG i = 0; i < enumeration.NumAdapters; ++i) {
                D3DKMT_CLOSEADAPTER args{enumeration.Adapters[i].hAdapter};
                D3DKMTCloseAdapter(&args);
            }
        }
    } handles{enumeration};
    for (ULONG i = 0; i < enumeration.NumAdapters; ++i) {
        const auto& adapter = enumeration.Adapters[i];
        const auto luid = luid_key(adapter.AdapterLuid);
        if (std::find(devices.begin(), devices.end(), luid) == devices.end()) continue;
        D3DKMT_PHYSICAL_ADAPTER_COUNT count{};
        D3DKMT_QUERYADAPTERINFO args{adapter.hAdapter, KMTQAITYPE_PHYSICALADAPTERCOUNT,
            &count, sizeof(count)};
        const auto physical_count = D3DKMTQueryAdapterInfo(&args) >= 0 ? count.Count : 1u;
        for (UINT physical = 0; physical < std::min(physical_count, 16u); ++physical) {
            D3DKMT_ADAPTER_PERFDATA data{};
            data.PhysicalAdapterIndex = physical;
            args = {adapter.hAdapter, KMTQAITYPE_ADAPTERPERFDATA, &data, sizeof(data)};
            const bool valid = D3DKMTQueryAdapterInfo(&args) >= 0
                && data.Temperature >= 150 && data.Temperature <= 1150;
            values[{luid, physical}] = valid ? data.Temperature / 10.0 : unknown;
        }
    }
    return values;
}

double read_disk_temperature(unsigned index) {
    const auto path = L"\\\\.\\PhysicalDrive" + std::to_wstring(index);
    fluxtop::Handle disk(CreateFileW(path.c_str(), 0, FILE_SHARE_READ | FILE_SHARE_WRITE,
        nullptr, OPEN_EXISTING, 0, nullptr));
    if (!disk.valid()) return unknown;
    STORAGE_PROPERTY_QUERY query{StorageDeviceTemperatureProperty, PropertyStandardQuery};
    alignas(STORAGE_TEMPERATURE_DATA_DESCRIPTOR) std::array<std::byte, 512> raw{};
    DWORD bytes{};
    constexpr auto offset = offsetof(STORAGE_TEMPERATURE_DATA_DESCRIPTOR, TemperatureInfo);
    if (!DeviceIoControl(disk.get(), IOCTL_STORAGE_QUERY_PROPERTY, &query, sizeof(query),
            raw.data(), static_cast<DWORD>(raw.size()), &bytes, nullptr) || bytes < offset) return unknown;
    const auto* data = reinterpret_cast<const STORAGE_TEMPERATURE_DATA_DESCRIPTOR*>(raw.data());
    if (data->Size < offset || data->Size > bytes
            || data->InfoCount > (data->Size - offset) / sizeof(STORAGE_TEMPERATURE_INFO)) return unknown;
    double fallback = unknown;
    for (WORD i = 0; i < data->InfoCount; ++i) {
        const auto& sensor = data->TemperatureInfo[i];
        if (sensor.Temperature < -10 || sensor.Temperature > 125) continue;
        if (sensor.Index == 0) return sensor.Temperature;
        if (!std::isfinite(fallback)) fallback = sensor.Temperature;
    }
    return fallback;
}

std::map<unsigned, double> disk_temperatures(bool read_temperature) {
    std::array<wchar_t, 32768> devices{};
    std::map<unsigned, double> values;
    if (!QueryDosDeviceW(nullptr, devices.data(), static_cast<DWORD>(devices.size()))) return values;
    constexpr std::wstring_view prefix = L"PhysicalDrive";
    for (const auto* name = devices.data(); *name; name += std::wcslen(name) + 1) {
        if (!std::wstring_view(name).starts_with(prefix)) continue;
        const auto* digits = name + prefix.size();
        wchar_t* end{};
        const auto index = std::wcstoul(digits, &end, 10);
        if (end != digits && !*end && index < 128)
            values[index] = read_temperature ? read_disk_temperature(index) : unknown;
    }
    return values;
}

template<class Map, class Key>
double lookup(const Map& values, const Key& key) {
    const auto found = values.find(key);
    return found == values.end() ? unknown : found->second;
}

class Collector {
public:
    std::size_t read(std::uint32_t mask, Reading* output, std::size_t limit) {
        const auto now = GetTickCount64();
        const auto counter_mask = mask & ((1u << cpu_load) | (1u << gpu_load) | (1u << disk_load));
        counters_.configure(counter_mask);
        const bool collected = counters_.collect();
        if (mask != mask_ || now >= refresh_at_) {
            refresh_devices(mask, now);
        }

        std::size_t size{};
        const auto add = [&](Metric metric, double value, std::uint32_t device = system_device) {
            if (selected(mask, metric) && size < limit) output[size++] = {metric, device, value};
        };
        add(cpu_load, collected && selected(mask, cpu_load) ? counters_.cpu() : unknown);
        add(cpu_temperature, sensors_.cpu.value_or(unknown));
        add(memory_load, selected(mask, memory_load) ? ram_percent() : unknown);
        add(memory_temperature, sensors_.memory.value_or(unknown));
        add(board_temperature, sensors_.board.value_or(unknown));

        if (selected(mask, gpu_load) || selected(mask, gpu_temperature)) {
            const auto usage = collected && selected(mask, gpu_load) ? gpu_usage(counters_)
                : std::map<GpuId, double>{};
            unsigned index{};
            for (const auto luid : adapters_) {
                for (unsigned physical = 0; physical < 16; ++physical) {
                    const GpuId id{luid, physical};
                    if (physical && !usage.contains(id) && !gpu_.contains(id)) continue;
                    add(gpu_load, lookup(usage, id), index);
                    add(gpu_temperature, lookup(gpu_, id), index++);
                }
            }
        }
        if (collected && selected(mask, disk_load)) {
            counters_.each_disk([&](const wchar_t* name, double idle) {
                wchar_t* end{};
                const auto disk = std::wcstoul(name, &end, 10);
                if (end != name && (*end == L' ' || !*end) && disk < 128)
                    disk_load_[disk] = std::clamp(100.0 - idle, 0.0, 100.0);
            });
        }
        for (const auto& [disk, temperature] : disks_) {
            add(disk_load, lookup(disk_load_, disk), disk);
            add(disk_temperature, temperature, disk);
        }
        disk_load_.clear();
        return size;
    }

private:
    void refresh_devices(std::uint32_t mask, ULONGLONG now) {
        mask_ = mask;
        refresh_at_ = now + 5000;
        if (selected(mask, gpu_load) || selected(mask, gpu_temperature)) adapters_ = hardware_adapters();
        if (selected(mask, gpu_temperature)) gpu_ = gpu_temperatures(adapters_);
        else gpu_.clear();
        if (selected(mask, disk_load) || selected(mask, disk_temperature))
            disks_ = disk_temperatures(selected(mask, disk_temperature));
        else disks_.clear();
        const bool cpu = selected(mask, cpu_temperature);
        const bool memory = selected(mask, memory_temperature);
        const bool board = selected(mask, board_temperature);
        sensors_ = cpu || memory || board ? hardware::read_optional_temperatures(cpu, memory, board)
            : hardware::Temperatures{};
    }

    Counters counters_;
    std::uint32_t mask_{};
    ULONGLONG refresh_at_{};
    std::vector<std::uint64_t> adapters_;
    std::map<GpuId, double> gpu_;
    std::map<unsigned, double> disks_, disk_load_;
    hardware::Temperatures sensors_;
};
}

extern "C" __declspec(dllexport) void* autopress_hardware_create() noexcept {
    try { return new Collector; } catch (...) { return nullptr; }
}

extern "C" __declspec(dllexport) void autopress_hardware_destroy(void* collector) noexcept {
    delete static_cast<Collector*>(collector);
}

extern "C" __declspec(dllexport) std::size_t autopress_hardware_read(
    void* collector, std::uint32_t mask, Reading* output, std::size_t limit
) noexcept {
    if (!collector || !output) return 0;
    try { return static_cast<Collector*>(collector)->read(mask, output, limit); }
    catch (...) { return 0; }
}
