// Adapted from the MIT-licensed FluxTop temperature providers (revision 8c32300).
#include "hardware_sensors.hpp"
#include "fluxtop/windows.hpp"

#include <wbemidl.h>
#include <wrl/client.h>

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <ctime>
#include <string>
#include <string_view>

namespace hardware {
namespace {
using Microsoft::WRL::ComPtr;

std::wstring lower(std::wstring text) {
    for (auto& c : text)
        if (c >= 'A' && c <= 'Z') c += 'a' - 'A';
    return text;
}

bool has(std::wstring_view text, std::wstring_view token) {
    return text.find(token) != std::wstring_view::npos;
}

bool valid_temperature(double value) {
    return std::isfinite(value) && value >= -10 && value <= 125;
}

int cpu_priority(std::wstring_view name, bool amd) {
    if (has(name, L"distance") || has(name, L"tjmax") || has(name, L"limit")) return 0;
    if (has(name, L"cpu package") || name == L"package") return 5;
    if (has(name, L"tctl/tdie")) return 4;
    if (has(name, L"cpu die") || name == L"tdie" || name == L"core (tdie)") return 3;
    if (has(name, L"core average")) return 2;
    if (!amd && name.starts_with(L"core ")) return 1;
    return 0;
}

struct Candidates {
    Temperatures values;
    int cpu_score{};

    void cpu(double value, int score) {
        if (score && (!values.cpu || score > cpu_score
                || (score == cpu_score && value > *values.cpu))) {
            cpu_score = score;
            values.cpu = value;
        }
    }

    static void hottest(std::optional<double>& current, double value) {
        if (!current || value > *current) current = value;
    }
};

struct Bstr {
    BSTR value;
    explicit Bstr(const wchar_t* text) : value(SysAllocString(text)) {}
    ~Bstr() { SysFreeString(value); }
    Bstr(const Bstr&) = delete;
    Bstr& operator=(const Bstr&) = delete;
};

struct Property {
    VARIANT value{};
    Property(IWbemClassObject& sensor, const wchar_t* name) {
        VariantInit(&value);
        sensor.Get(name, 0, &value, nullptr, nullptr);
    }
    ~Property() { VariantClear(&value); }
    Property(const Property&) = delete;
    Property& operator=(const Property&) = delete;

    std::wstring text() const {
        if (value.vt != VT_BSTR || !value.bstrVal) return {};
        return lower(std::wstring(value.bstrVal, SysStringLen(value.bstrVal)));
    }

    double number() const {
        if (value.vt == VT_R4) return value.fltVal;
        if (value.vt == VT_R8) return value.dblVal;
        if (value.vt == VT_I4) return value.lVal;
        return -1000;
    }
};

void read_wmi(IWbemLocator& locator, const wchar_t* name, Candidates& result,
              bool cpu, bool memory, bool board) {
    const Bstr scope(name), language(L"WQL");
    const Bstr query(L"SELECT Name, Identifier, Value FROM Sensor WHERE SensorType='Temperature'");
    if (!scope.value || !language.value || !query.value) return;
    ComPtr<IWbemServices> services;
    if (FAILED(locator.ConnectServer(scope.value, nullptr, nullptr, nullptr,
            WBEM_FLAG_CONNECT_USE_MAX_WAIT, nullptr, nullptr, &services))) return;
    if (FAILED(CoSetProxyBlanket(services.Get(), RPC_C_AUTHN_WINNT, RPC_C_AUTHZ_NONE, nullptr,
            RPC_C_AUTHN_LEVEL_CALL, RPC_C_IMP_LEVEL_IMPERSONATE, nullptr, EOAC_NONE))) return;
    ComPtr<IEnumWbemClassObject> enumerator;
    if (FAILED(services->ExecQuery(language.value, query.value,
            WBEM_FLAG_FORWARD_ONLY | WBEM_FLAG_RETURN_IMMEDIATELY, nullptr, &enumerator))) return;

    using namespace std::chrono;
    const auto deadline = steady_clock::now() + seconds(1);
    for (int i = 0; i < 256 && steady_clock::now() < deadline; ++i) {
        ULONG count{};
        ComPtr<IWbemClassObject> sensor;
        if (enumerator->Next(100, 1, sensor.GetAddressOf(), &count) != WBEM_S_NO_ERROR || !count) break;
        const auto value = Property(*sensor.Get(), L"Value").number();
        if (!valid_temperature(value)) continue;
        const auto id = Property(*sensor.Get(), L"Identifier").text();
        const auto label = Property(*sensor.Get(), L"Name").text();
        if (cpu && (id.starts_with(L"/intelcpu/") || id.starts_with(L"/amdcpu/")
                || id.starts_with(L"/cpu/"))) {
            result.cpu(value, cpu_priority(label, id.starts_with(L"/amdcpu/")));
        }
        if (memory && (id.starts_with(L"/ram/") || id.starts_with(L"/memory/")))
            Candidates::hottest(result.values.memory, value);
        if (board && (label == L"system" || label == L"motherboard" || label == L"mainboard")
                && (has(id, L"/lpc/") || has(id, L"/superio/")
                    || has(id, L"/mainboard/") || has(id, L"/motherboard/")))
            Candidates::hottest(result.values.board, value);
    }
}

#pragma pack(push, 1)
struct SharedHeader {
    char signature[4];
    std::uint32_t version, revision;
    std::int64_t polled_at;
    std::uint32_t sensor_offset, sensor_stride, sensor_count;
    std::uint32_t reading_offset, reading_stride, reading_count, poll_period;
};
#pragma pack(pop)
static_assert(sizeof(SharedHeader) == 48);

std::wstring sensor_name(const std::byte* bytes) {
    const auto* text = reinterpret_cast<const unsigned char*>(bytes);
    const auto* end = std::find(text, text + 128, 0);
    return lower(std::wstring(text, end));
}

void read_shared(Candidates& result, bool cpu, bool memory, bool board) {
    fluxtop::Handle mapping(OpenFileMappingW(FILE_MAP_READ, FALSE, L"Global\\HWiNFO_SENS_SM2"));
    if (!mapping.valid()) return;
    struct View {
        const std::byte* data;
        ~View() { if (data) UnmapViewOfFile(data); }
    } view{static_cast<const std::byte*>(MapViewOfFile(mapping.get(), FILE_MAP_READ, 0, 0, 0))};
    if (!view.data) return;
    MEMORY_BASIC_INFORMATION info{};
    if (!VirtualQuery(view.data, &info, sizeof(info)) || info.RegionSize < sizeof(SharedHeader)) return;
    SharedHeader header{};
    std::memcpy(&header, view.data, sizeof(header));
    const auto now = std::time(nullptr);
    if (std::memcmp(header.signature, "HWiS", 4) || !header.version || header.version > 2
            || header.polled_at <= 0 || header.polled_at > now || now - header.polled_at > 30) return;

    const auto within = [&](auto offset, auto stride, auto count) {
        return offset >= sizeof(SharedHeader) && offset <= info.RegionSize
            && count <= (info.RegionSize - offset) / stride;
    };
    if (header.sensor_stride < 264 || header.reading_stride < 292
            || !within(header.sensor_offset, header.sensor_stride, header.sensor_count)
            || !within(header.reading_offset, header.reading_stride, header.reading_count)) return;

    for (std::size_t index = 0; index < std::min(header.reading_count, 4096u); ++index) {
        const auto* reading = view.data + header.reading_offset + index * header.reading_stride;
        std::uint32_t type{}, sensor{};
        double value{};
        std::memcpy(&type, reading, 4);
        std::memcpy(&sensor, reading + 4, 4);
        std::memcpy(&value, reading + 284, sizeof(value));
        if (type != 1 || sensor >= header.sensor_count || !valid_temperature(value)) continue;
        const auto* source = view.data + header.sensor_offset
            + static_cast<std::size_t>(sensor) * header.sensor_stride;
        const auto group = sensor_name(source + 8);
        const auto label = sensor_name(reading + 12);
        if (cpu && (has(group, L"cpu") || has(group, L"processor"))
                && !has(group, L"motherboard") && !has(group, L"gpu")) {
            result.cpu(value, cpu_priority(label, has(group, L"amd")
                || has(group, L"ryzen") || has(group, L"epyc")));
        }
        if (memory && (has(group, L"dimm") || group == L"memory"))
            Candidates::hottest(result.values.memory, value);
        if (board && (has(group, L"mainboard") || has(group, L"motherboard")
                || has(group, L"super i/o") || has(group, L"nuvoton"))
                && (label == L"system" || label == L"motherboard" || label == L"mainboard"))
            Candidates::hottest(result.values.board, value);
    }
}
}

Temperatures read_optional_temperatures(bool cpu, bool memory, bool board) {
    Candidates result;
    read_shared(result, cpu, memory, board);
    cpu = cpu && !result.values.cpu;
    memory = memory && !result.values.memory;
    board = board && !result.values.board;
    if (!cpu && !memory && !board) return result.values;

    if (FAILED(CoInitializeEx(nullptr, COINIT_MULTITHREADED))) return result.values;
    struct ComScope { ~ComScope() { CoUninitialize(); } } scope;
    ComPtr<IWbemLocator> locator;
    if (SUCCEEDED(CoCreateInstance(CLSID_WbemLocator, nullptr, CLSCTX_INPROC_SERVER,
            IID_PPV_ARGS(&locator)))) {
        read_wmi(*locator.Get(), L"ROOT\\LibreHardwareMonitor", result, cpu, memory, board);
        if ((cpu && !result.values.cpu) || (memory && !result.values.memory)
                || (board && !result.values.board)) {
            read_wmi(*locator.Get(), L"ROOT\\OpenHardwareMonitor", result,
                cpu && !result.values.cpu, memory && !result.values.memory,
                board && !result.values.board);
        }
    }
    return result.values;
}
}
