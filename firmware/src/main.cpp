// BaryTwin — ESP32-S3 Firmware Entrypoint & RPC Controller (V1.6)
// Composes MotionController (3x TMC2209) + SensorHub (3x HX711, LSM6DSO, MMC5983MA, WS2812B).

#include "firmware_controller.h"

#include <algorithm>
#include <cerrno>
#include <cfloat>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <string_view>

#ifdef ARDUINO
#include <Arduino.h>
#endif

namespace twinforge::firmware {

namespace {

uint64_t current_timestamp_ms(uint64_t& fallback_ms) noexcept {
#ifdef ARDUINO
    (void)fallback_ms;
    return static_cast<uint64_t>(millis());
#else
    fallback_ms += 10u;
    return fallback_ms;
#endif
}

float finite_or_zero(float v) noexcept {
    return std::isfinite(v) ? v : 0.0f;
}

}  // namespace

void FirmwareController::init() noexcept {
    motion_.init_gpio();
    sensors_.init();
    state_ = contract::SystemState::IDLE;
}

contract::SensorSnapshot FirmwareController::capture_snapshot() noexcept {
    auto snap = sensors_.sample_all(
        motion_.tilt_deg(),
        motion_.rotation_deg(),
        motion_.z_mm(),
        motion_.read_endstop_tilt_home(),
        motion_.read_endstop_z_home(),
        current_timestamp_ms(monotonic_ms_));
#ifdef ARDUINO
    // Single synchronized I2C IMU read: derive tilt_deg directly from snap.accel_mps2
    snap.tilt_deg = sensors::accel_to_tilt_deg(
        snap.accel_mps2[0], snap.accel_mps2[1], snap.accel_mps2[2]);
#endif
    return snap;
}

contract::RpcResponse FirmwareController::dispatch_rpc(
    const contract::RpcRequest& req) noexcept {
    using contract::CommandType;
    using contract::StatusCode;
    using contract::SystemState;

    contract::RpcResponse resp{};
    resp.seq_id = req.seq_id;

    // STOP is accepted in any state once dispatched. USB I/O is synchronous.
    if (req.cmd == CommandType::STOP) {
        motion_.emergency_stop();
        sensors_.set_led(0, false);
        state_ = SystemState::FAULT;
        resp.status = StatusCode::EMERGENCY_STOP;
        resp.state = state_;
        resp.sensors = capture_snapshot();
        resp.message = "steppers_disabled_rehome_required";
        return resp;
    }

    if (state_ == SystemState::FAULT && req.cmd != CommandType::HOME &&
        req.cmd != CommandType::READ_SENSORS &&
        !(req.cmd == CommandType::SET_LED && req.led_brightness == 0)) {
        resp.status = motion_.is_homed() ? StatusCode::SENSOR_FAULT : StatusCode::NOT_HOMED;
        resp.state = state_;
        resp.sensors = capture_snapshot();
        resp.message = "fault_active_home_required";
        return resp;
    }

    switch (req.cmd) {
        case CommandType::HOME: {
            state_ = SystemState::HOMING;
            // Bound the switch search using the independent pitch reading.
            // A stuck-low tilt switch must not authorize lowering Z while tilted.
            const auto before = capture_snapshot();
            constexpr float tolerance_deg = 2.0f;
            if (!sensors_.sample_ok() || before.tilt_deg < -tolerance_deg ||
                before.tilt_deg > contract::kMaxTiltDeg + tolerance_deg ||
                (before.endstop_tilt_home && before.tilt_deg > tolerance_deg)) {
                resp.status = StatusCode::SENSOR_FAULT;
                resp.message = "home_sensor_preflight_failed";
                break;
            }
            const auto search_steps = static_cast<int32_t>(
                (before.tilt_deg + tolerance_deg) * motion::kStepsPerDegTilt);
            const StatusCode st = motion_.home_all(search_steps);
            state_ = (st == StatusCode::OK) ? SystemState::IDLE : SystemState::FAULT;
            resp.status = st;
            resp.message = (st == StatusCode::OK) ? "homed" : "homing_failed";
            break;
        }

        case CommandType::TARE: {
            state_ = SystemState::TARING;
            sensors_.tare();
            state_ = SystemState::IDLE;
            resp.status = sensors_.is_tared() ? StatusCode::OK : StatusCode::SENSOR_FAULT;
            resp.message = sensors_.is_tared() ? "tared" : "tare_failed";
            break;
        }

        case CommandType::MOVE_TILT: {
            state_ = SystemState::SCANNING;
            const StatusCode st = motion_.move_tilt_deg(req.target_deg, req.speed_deg_per_s);
            state_ = SystemState::IDLE;
            resp.status = st;
            if (st == StatusCode::OK) {
                resp.message = "moved_tilt";
            } else if (st == StatusCode::NOT_HOMED) {
                resp.message = "home_required";
            } else {
                resp.message = "tilt_range_speed_or_z_park_violation";
            }
            break;
        }

        case CommandType::MOVE_ROTATE: {
            state_ = SystemState::SCANNING;
            const StatusCode st = motion_.move_rotate_deg(req.target_deg, req.speed_deg_per_s);
            state_ = SystemState::IDLE;
            resp.status = st;
            if (st == StatusCode::OK) {
                resp.message = "moved_rotate";
            } else if (st == StatusCode::NOT_HOMED) {
                resp.message = "home_required";
            } else {
                resp.message = "rotate_range_or_speed_violation";
            }
            break;
        }

        case CommandType::MOVE_Z: {
            state_ = SystemState::SCANNING;
            const StatusCode st = motion_.move_z_mm(req.target_mm, req.speed_mm_per_s);
            state_ = SystemState::IDLE;
            resp.status = st;
            if (st == StatusCode::OK) {
                resp.message = "moved_z";
            } else if (st == StatusCode::NOT_HOMED) {
                resp.message = "home_required";
            } else {
                resp.message = "z_range_speed_or_tilt_violation";
            }
            break;
        }

        case CommandType::READ_SENSORS: {
            resp.status = StatusCode::OK;
            resp.message = "sensors_ok";
            break;
        }

        case CommandType::SET_LED: {
            if (req.led_brightness < 0 || req.led_brightness > 255) {
                resp.status = StatusCode::OUT_OF_RANGE;
                resp.message = "led_brightness_out_of_range_0_255";
            } else {
                sensors_.set_led(static_cast<uint8_t>(req.led_brightness), req.led_cross_pol);
                resp.status = StatusCode::OK;
                resp.message = "led_updated";
            }
            break;
        }

        default:
            resp.status = StatusCode::INVALID_COMMAND;
            resp.message = "unknown_command";
            break;
    }

    // Disable outputs before any potentially blocking sensor read on a known fault.
    const auto trip_fault = [&]() {
        if (resp.status == StatusCode::ENDSTOP_TRIGGERED) {
            resp.message = "endstop_fault";
        } else if (resp.status == StatusCode::EMERGENCY_STOP) {
            resp.message = "aborted_by_usb_stop";
        }
        motion_.emergency_stop();
        sensors_.set_led(0, false);
        state_ = SystemState::FAULT;
    };
    if (resp.status == StatusCode::ENDSTOP_TRIGGERED ||
        resp.status == StatusCode::SENSOR_FAULT ||
        resp.status == StatusCode::EMERGENCY_STOP) {
        trip_fault();
    }
    resp.sensors = capture_snapshot();
    if (resp.status == StatusCode::OK && !sensors_.sample_ok()) {
        resp.status = StatusCode::SENSOR_FAULT;
        resp.message = "invalid_sensor_sample";
        trip_fault();
    }
    resp.state = state_;
    return resp;
}

std::string format_response_ndjson(const contract::RpcResponse& resp) {
    const auto status_sv = contract::to_string(resp.status);
    const auto state_sv = contract::to_string(resp.state);
    const auto& s = resp.sensors;

    char buf[contract::kMaxFrameBytes];
    const int n = std::snprintf(
        buf,
        sizeof(buf),
        "{\"seq\":%u,\"status\":\"%.*s\",\"state\":\"%.*s\","
        "\"sensors\":{\"tilt_deg\":%.3f,\"rotation_deg\":%.3f,\"z_mm\":%.3f,"
        "\"load_cells_g\":[%.3f,%.3f,%.3f],"
        "\"mag_uT\":[%.3f,%.3f,%.3f],"
        "\"accel_mps2\":[%.3f,%.3f,%.3f],"
        "\"endstop_tilt_home\":%s,\"endstop_z_home\":%s,"
        "\"timestamp_ms\":%llu},"
        "\"message\":\"%.*s\"}\n",
        static_cast<unsigned int>(resp.seq_id),
        static_cast<int>(status_sv.size()),
        status_sv.data(),
        static_cast<int>(state_sv.size()),
        state_sv.data(),
        static_cast<double>(finite_or_zero(s.tilt_deg)),
        static_cast<double>(finite_or_zero(s.rotation_deg)),
        static_cast<double>(finite_or_zero(s.z_mm)),
        static_cast<double>(finite_or_zero(s.load_cells_g[0])),
        static_cast<double>(finite_or_zero(s.load_cells_g[1])),
        static_cast<double>(finite_or_zero(s.load_cells_g[2])),
        static_cast<double>(finite_or_zero(s.mag_uT[0])),
        static_cast<double>(finite_or_zero(s.mag_uT[1])),
        static_cast<double>(finite_or_zero(s.mag_uT[2])),
        static_cast<double>(finite_or_zero(s.accel_mps2[0])),
        static_cast<double>(finite_or_zero(s.accel_mps2[1])),
        static_cast<double>(finite_or_zero(s.accel_mps2[2])),
        s.endstop_tilt_home ? "true" : "false",
        s.endstop_z_home ? "true" : "false",
        static_cast<unsigned long long>(s.timestamp_ms),
        static_cast<int>(resp.message.size()),
        resp.message.data());

    if (n <= 0 || static_cast<std::size_t>(n) >= sizeof(buf)) {
        return "{\"seq\":0,\"status\":\"SENSOR_FAULT\",\"state\":\"FAULT\",\"sensors\":{},\"message\":\"format_error\"}\n";
    }
    return std::string(buf, static_cast<std::size_t>(n));
}

namespace {

// Restricted, flat NDJSON protocol: no recursion, dynamic allocation or substring
// searches. Only the exact ASCII names in the contract are accepted.
struct Cursor {
    std::string_view input;

    bool take(char c) noexcept {
        if (input.empty() || input.front() != c) return false;
        input.remove_prefix(1);
        return true;
    }

    void spaces() noexcept {
        while (take(' ') || take('\t')) {}
    }

    bool identifier(std::string_view& token) noexcept {
        if (!take('"')) return false;
        const auto end = input.find('"');
        if (end == std::string_view::npos) return false;
        token = input.substr(0, end);
        input.remove_prefix(end + 1);
        return true;
    }

    bool digits() noexcept {
        const auto len = input.size();
        while (!input.empty() && input.front() >= '0' && input.front() <= '9') {
            input.remove_prefix(1);
        }
        return input.size() != len;
    }

    bool number(double& value, bool integer) noexcept {
        const auto start = input;
        take('-');
        if (!take('0') && !digits()) return false;
        if (!integer) {
            if (take('.') && !digits()) return false;
            if (take('e') || take('E')) {
                if (!take('+')) take('-');
                if (!digits()) return false;
            }
        }
        const auto size = start.size() - input.size();
        char buffer[48]{};
        if (size >= sizeof(buffer)) return false;
        std::memcpy(buffer, start.data(), size);
        errno = 0;
        char* end = nullptr;
        value = std::strtod(buffer, &end);
        return end == buffer + size && errno != ERANGE && std::isfinite(value) &&
               std::fabs(value) <= FLT_MAX && (value == 0 || std::fabs(value) >= FLT_MIN);
    }
};

}  // namespace

bool parse_request_ndjson(std::string_view line, contract::RpcRequest& out) noexcept {
    using contract::CommandType;
    out = {};
    if (!line.empty() && line.back() == '\n') line.remove_suffix(1);
    if (line.size() >= contract::kMaxFrameBytes) return false;
    if (!line.empty() && line.back() == '\r') line.remove_suffix(1);

    Cursor c{line};
    c.spaces();
    if (!c.take('{')) return false;
    enum Field : unsigned {
        Seq = 1, Cmd = 2, Degrees = 4, Millimeters = 8, AngularSpeed = 16,
        LinearSpeed = 32, Brightness = 64, CrossPol = 128
    };
    unsigned seen = 0;
    std::string_view command;
    do {
        c.spaces();
        std::string_view key;
        if (!c.identifier(key)) return false;
        c.spaces();
        if (!c.take(':')) return false;
        c.spaces();
        Field field;
        if (key == "seq") field = Seq;
        else if (key == "cmd") field = Cmd;
        else if (key == "target_deg") field = Degrees;
        else if (key == "target_mm") field = Millimeters;
        else if (key == "speed_deg_per_s") field = AngularSpeed;
        else if (key == "speed_mm_per_s") field = LinearSpeed;
        else if (key == "led_brightness" || key == "brightness") field = Brightness;
        else if (key == "led_cross_pol" || key == "cross_pol") field = CrossPol;
        else return false;
        if (seen & field) return false;
        seen |= field;

        if (field == Cmd) {
            if (!c.identifier(command)) return false;
        } else if (field == CrossPol) {
            if (c.input.substr(0, 4) == "true") out.led_cross_pol = true;
            else if (c.input.substr(0, 5) == "false") out.led_cross_pol = false;
            else return false;
            c.input.remove_prefix(out.led_cross_pol ? 4 : 5);
        } else {
            double n;
            if (!c.number(n, field == Seq || field == Brightness)) return false;
            if (field == Seq) {
                if (n < 0 || n > UINT32_MAX) return false;
                out.seq_id = static_cast<uint32_t>(n);
            } else if (field == Brightness) {
                out.led_brightness = static_cast<int16_t>(std::clamp(n, -1.0, 256.0));
            } else if (field == Degrees) out.target_deg = static_cast<float>(n);
            else if (field == Millimeters) out.target_mm = static_cast<float>(n);
            else if (field == AngularSpeed) out.speed_deg_per_s = static_cast<float>(n);
            else if (field == LinearSpeed) out.speed_mm_per_s = static_cast<float>(n);
        }
        c.spaces();
    } while (c.take(','));
    if (!c.take('}')) return false;
    c.spaces();
    if (!c.input.empty() || (seen & (Seq | Cmd)) != (Seq | Cmd)) return false;

    const unsigned args = seen & ~(Seq | Cmd);
    for (CommandType cmd : {CommandType::HOME, CommandType::TARE, CommandType::MOVE_TILT,
                            CommandType::MOVE_ROTATE, CommandType::MOVE_Z, CommandType::STOP,
                            CommandType::READ_SENSORS, CommandType::SET_LED}) {
        if (command != contract::to_string(cmd)) continue;
        out.cmd = cmd;
        switch (cmd) {
            case CommandType::MOVE_TILT:
            case CommandType::MOVE_ROTATE:
                return args == Degrees || args == (Degrees | AngularSpeed);
            case CommandType::MOVE_Z:
                return args == Millimeters || args == (Millimeters | LinearSpeed);
            case CommandType::SET_LED:
                return args == Brightness || args == (Brightness | CrossPol);
            default:
                return args == 0;
        }
    }
    return false;
}

std::string handle_ndjson_line(FirmwareController& controller, std::string_view line) {
    contract::RpcRequest req{};
    contract::RpcResponse resp{};
    if (parse_request_ndjson(line, req)) {
        resp = controller.dispatch_rpc(req);
    } else {
        resp.seq_id = req.seq_id;
        resp.status = contract::StatusCode::INVALID_COMMAND;
        resp.state = controller.state();
        resp.message = "invalid_ndjson_request";
    }
    return format_response_ndjson(resp);
}

}  // namespace twinforge::firmware

#ifndef TWINFORGE_HOST_TEST

namespace {
twinforge::firmware::FirmwareController g_controller{};
#ifdef ARDUINO
using namespace twinforge::contract;

struct Frame {
    RpcRequest request{};
    bool valid = false;
    bool busy = false;
};

char g_rx_buf[kMaxFrameBytes];
std::size_t g_rx_len = 0;
bool g_rx_overflow = false;
bool g_rx_busy = false;
int g_busy_bytes = 0;

// Save rejection metadata only. Serial.print() and sensor reads must never
// run inside the pulse loop. STOP has its own slot even with 16 pending errors.
struct Rejection {
    uint32_t seq;
    bool valid;
};
constexpr std::size_t kMaxRejections = 16;
std::array<Rejection, kMaxRejections + 1> g_rejected{};  // +1 for fail-closed overload
std::size_t g_rejected_count = 0;
bool g_pending_stop_ready = false;
uint32_t g_pending_stop_seq = 0;
SensorSnapshot g_last_snapshot{};

// Both paths share a single bounded decoder. Fragments that started during
// motion cannot become executable commands just because their LF arrives late.
bool read_frame(Frame& frame, bool moving) noexcept {
    for (int available = Serial.available(); available > 0; --available) {
        const int ch = Serial.read();
        if (ch < 0) break;
        const bool busy = moving || g_busy_bytes > 0;
        if (g_busy_bytes > 0) --g_busy_bytes;
        if (ch == kFrameDelimiter) {
            if (!g_rx_overflow && g_rx_len == 0) continue;
            frame = {};
            frame.valid = !g_rx_overflow && twinforge::firmware::parse_request_ndjson(
                std::string_view(g_rx_buf, g_rx_len), frame.request);
            frame.busy = g_rx_busy;
            g_rx_overflow = false;
            g_rx_busy = false;
            g_rx_len = 0;
            return true;
        }
        g_rx_busy |= busy;
        if (g_rx_len < sizeof(g_rx_buf) - 1u) {
            g_rx_buf[g_rx_len++] = static_cast<char>(ch);
        } else {
            g_rx_overflow = true;
        }
    }
    return false;
}

bool check_serial_stop_pending() noexcept {
    Frame frame;
    while (read_frame(frame, true)) {
        if (frame.valid && frame.request.cmd == CommandType::STOP) {
            g_pending_stop_seq = frame.request.seq_id;
            g_pending_stop_ready = true;
            return true;
        }
        g_rejected[g_rejected_count++] = {frame.request.seq_id, frame.valid};
        if (g_rejected_count > kMaxRejections) return true;
    }
    return false;
}

void send_reply(const RpcResponse& response) {
    Serial.print(twinforge::firmware::format_response_ndjson(response).c_str());
}

void reject_frame(Rejection rejection) {
    RpcResponse response{};
    response.seq_id = rejection.seq;
    response.state = g_controller.state();
    response.sensors = g_last_snapshot;
    response.status = rejection.valid ? StatusCode::BUSY : StatusCode::INVALID_COMMAND;
    response.message = rejection.valid ? "rejected_during_motion" : "invalid_ndjson_request";
    send_reply(response);
}

void handle_frame(const Frame& frame) {
    const auto cmd = frame.request.cmd;
    if (!frame.valid || (frame.busy && cmd != CommandType::STOP)) {
        reject_frame({frame.request.seq_id, frame.valid});
        return;
    }
    auto response = g_controller.dispatch_rpc(frame.request);
    g_last_snapshot = response.sensors;
    if (cmd == CommandType::HOME || cmd == CommandType::MOVE_TILT ||
        cmd == CommandType::MOVE_ROTATE || cmd == CommandType::MOVE_Z) {
        g_busy_bytes = Serial.available();
    }
    if (g_rejected_count > kMaxRejections) response.message = "motion_rx_overload";
    send_reply(response);
    if (g_pending_stop_ready) {
        // The interrupted motion already disabled the outputs and took a
        // post-fault snapshot. Acknowledge STOP before any queued rejections.
        g_pending_stop_ready = false;
        response.seq_id = g_pending_stop_seq;
        response.message = "steppers_disabled_rehome_required";
        send_reply(response);
    }
    if (response.status == StatusCode::EMERGENCY_STOP) {
        // RX may progress during either blocking write. Quarantine every byte
        // visible through the STOP acknowledgement, including partial HOME.
        g_busy_bytes = Serial.available();
    }
    for (std::size_t i = 0; i < g_rejected_count; ++i) reject_frame(g_rejected[i]);
    g_rejected_count = 0;
}
#endif
}  // namespace

void setup() {
    g_controller.init();
#ifdef ARDUINO
    g_controller.motion().set_abort_check(&check_serial_stop_pending);
    Serial.begin(twinforge::contract::kNominalBaudRate);
#endif
}

void loop() {
#ifdef ARDUINO
    Frame frame;
    while (read_frame(frame, false)) handle_frame(frame);
#else
    (void)g_controller;
#endif
}

#endif  // TWINFORGE_HOST_TEST
