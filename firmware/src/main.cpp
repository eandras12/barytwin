// BaryTwin — ESP32-S3 Firmware Entrypoint & RPC Controller (V1.6)
// Composes MotionController (3x TMC2209) + SensorHub (3x HX711, LSM6DSO, MMC5983MA, WS2812B).

#include "firmware_controller.h"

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

    // STOP always takes immediate priority regardless of current state.
    if (req.cmd == CommandType::STOP) {
        motion_.emergency_stop();
        state_ = SystemState::FAULT;
        resp.status = StatusCode::EMERGENCY_STOP;
        resp.state = state_;
        resp.sensors = capture_snapshot();
        resp.message = "steppers_disabled_rehome_required";
        return resp;
    }

    if (state_ == SystemState::FAULT && req.cmd != CommandType::HOME &&
        req.cmd != CommandType::READ_SENSORS && req.cmd != CommandType::SET_LED) {
        resp.status = motion_.is_homed() ? StatusCode::SENSOR_FAULT : StatusCode::NOT_HOMED;
        resp.state = state_;
        resp.sensors = capture_snapshot();
        resp.message = "fault_active_home_required";
        return resp;
    }

    switch (req.cmd) {
        case CommandType::HOME: {
            state_ = SystemState::HOMING;
            const StatusCode st = motion_.home_all();
            state_ = (st == StatusCode::OK) ? SystemState::IDLE : SystemState::FAULT;
            resp.status = st;
            resp.message = (st == StatusCode::OK) ? "homed" : "homing_failed";
            break;
        }

        case CommandType::TARE: {
            state_ = SystemState::TARING;
            sensors_.tare();
            state_ = SystemState::IDLE;
            resp.status = StatusCode::OK;
            resp.message = "tared";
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
                resp.message = "tilt_out_of_range_0_40_deg";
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
                resp.message = "rotate_out_of_range_neg360_360_deg";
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
                resp.message = "z_out_of_range_0_180_mm";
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

        case CommandType::STOP:
            break;
    }

    resp.state = state_;
    resp.sensors = capture_snapshot();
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

bool extract_json_string(std::string_view json, std::string_view key, std::string_view& out) noexcept {
    std::string pattern = "\"";
    pattern.append(key);
    pattern.append("\"");
    const std::size_t kpos = json.find(pattern);
    if (kpos == std::string_view::npos) return false;
    const std::size_t colon = json.find(':', kpos + pattern.size());
    if (colon == std::string_view::npos) return false;
    const std::size_t q1 = json.find('"', colon + 1);
    if (q1 == std::string_view::npos) return false;
    const std::size_t q2 = json.find('"', q1 + 1);
    if (q2 == std::string_view::npos) return false;
    out = json.substr(q1 + 1, q2 - q1 - 1);
    return true;
}

bool extract_json_number(std::string_view json, std::string_view key, double& out) noexcept {
    std::string pattern = "\"";
    pattern.append(key);
    pattern.append("\"");
    const std::size_t kpos = json.find(pattern);
    if (kpos == std::string_view::npos) return false;
    const std::size_t colon = json.find(':', kpos + pattern.size());
    if (colon == std::string_view::npos) return false;
    std::size_t pos = colon + 1;
    while (pos < json.size() && (json[pos] == ' ' || json[pos] == '\t')) ++pos;
    if (pos >= json.size()) return false;
    char numbuf[48];
    std::size_t nlen = 0;
    while (pos + nlen < json.size() && nlen < sizeof(numbuf) - 1) {
        const char c = json[pos + nlen];
        if ((c >= '0' && c <= '9') || c == '-' || c == '+' || c == '.' || c == 'e' || c == 'E') {
            numbuf[nlen++] = c;
        } else {
            break;
        }
    }
    if (nlen == 0) return false;
    numbuf[nlen] = '\0';
    char* endptr = nullptr;
    const double val = std::strtod(numbuf, &endptr);
    if (endptr == numbuf || !std::isfinite(val)) return false;
    out = val;
    return true;
}

bool extract_json_bool(std::string_view json, std::string_view key, bool& out) noexcept {
    std::string pattern = "\"";
    pattern.append(key);
    pattern.append("\"");
    const std::size_t kpos = json.find(pattern);
    if (kpos == std::string_view::npos) return false;
    const std::size_t colon = json.find(':', kpos + pattern.size());
    if (colon == std::string_view::npos) return false;
    std::size_t pos = colon + 1;
    while (pos < json.size() && (json[pos] == ' ' || json[pos] == '\t')) ++pos;
    if (json.substr(pos).starts_with("true")) {
        out = true;
        return true;
    }
    if (json.substr(pos).starts_with("false")) {
        out = false;
        return true;
    }
    return false;
}

}  // namespace

bool parse_request_ndjson(std::string_view line, contract::RpcRequest& out) noexcept {
    if (line.empty() || line.size() > contract::kMaxFrameBytes) {
        return false;
    }
    out = contract::RpcRequest{};
    double seq_val = 0.0;
    if (extract_json_number(line, "seq", seq_val) && seq_val >= 0.0) {
        out.seq_id = (seq_val >= static_cast<double>(UINT32_MAX))
                         ? UINT32_MAX
                         : static_cast<uint32_t>(seq_val);
    }
    std::string_view cmd_sv{};
    if (!extract_json_string(line, "cmd", cmd_sv)) {
        return false;
    }
    using contract::CommandType;
    if (cmd_sv == "HOME") {
        out.cmd = CommandType::HOME;
    } else if (cmd_sv == "TARE") {
        out.cmd = CommandType::TARE;
    } else if (cmd_sv == "MOVE_TILT") {
        out.cmd = CommandType::MOVE_TILT;
    } else if (cmd_sv == "MOVE_ROTATE") {
        out.cmd = CommandType::MOVE_ROTATE;
    } else if (cmd_sv == "MOVE_Z") {
        out.cmd = CommandType::MOVE_Z;
    } else if (cmd_sv == "READ_SENSORS") {
        out.cmd = CommandType::READ_SENSORS;
    } else if (cmd_sv == "SET_LED") {
        out.cmd = CommandType::SET_LED;
    } else if (cmd_sv == "STOP") {
        out.cmd = CommandType::STOP;
    } else {
        return false;
    }

    double num = 0.0;
    if (extract_json_number(line, "target_deg", num)) {
        out.target_deg = static_cast<float>(num);
    }
    if (extract_json_number(line, "target_mm", num)) {
        out.target_mm = static_cast<float>(num);
    }
    if (extract_json_number(line, "speed_deg_per_s", num)) {
        out.speed_deg_per_s = static_cast<float>(num);
    }
    if (extract_json_number(line, "speed_mm_per_s", num)) {
        out.speed_mm_per_s = static_cast<float>(num);
    }
    if (extract_json_number(line, "led_brightness", num) ||
        extract_json_number(line, "brightness", num)) {
        if (num < -32768.0) {
            out.led_brightness = -1;
        } else if (num > 32767.0) {
            out.led_brightness = 256;
        } else {
            out.led_brightness = static_cast<int16_t>(std::lround(num));
        }
    }
    bool bval = true;
    if (extract_json_bool(line, "led_cross_pol", bval) ||
        extract_json_bool(line, "cross_pol", bval)) {
        out.led_cross_pol = bval;
    }
    return true;
}

std::string handle_ndjson_line(FirmwareController& controller, std::string_view line) {
    contract::RpcRequest req{};
    contract::RpcResponse resp{};
    if (parse_request_ndjson(line, req)) {
        resp = controller.dispatch_rpc(req);
    } else {
        double seq_val = 0.0;
        if (extract_json_number(line, "seq", seq_val) && seq_val >= 0.0) {
            resp.seq_id = (seq_val >= static_cast<double>(UINT32_MAX))
                              ? UINT32_MAX
                              : static_cast<uint32_t>(seq_val);
        }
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
char g_rx_buf[twinforge::contract::kMaxFrameBytes];
std::size_t g_rx_len = 0;
bool g_rx_overflow = false;
#endif
}  // namespace

void setup() {
    g_controller.init();
#ifdef ARDUINO
    Serial.begin(twinforge::contract::kNominalBaudRate);
#endif
}

void loop() {
#ifdef ARDUINO
    // Bounded NDJSON line reader with true overflow latch (discards oversized frames until '\n')
    while (Serial.available() > 0) {
        const int ch = Serial.read();
        if (ch < 0 || ch == '\r') continue;
        if (ch == twinforge::contract::kFrameDelimiter) {
            if (g_rx_overflow) {
                g_rx_overflow = false;
                g_rx_len = 0;
                const auto err_out = twinforge::firmware::handle_ndjson_line(g_controller, "");
                Serial.print(err_out.c_str());
            } else if (g_rx_len > 0) {
                const auto out = twinforge::firmware::handle_ndjson_line(
                    g_controller, std::string_view(g_rx_buf, g_rx_len));
                Serial.print(out.c_str());
                g_rx_len = 0;
            }
        } else if (g_rx_overflow) {
            // Discard remaining bytes of oversized frame until newline
        } else if (g_rx_len < sizeof(g_rx_buf) - 1u) {
            g_rx_buf[g_rx_len++] = static_cast<char>(ch);
        } else {
            g_rx_overflow = true;
            g_rx_len = 0;
        }
    }
#else
    (void)g_controller;
#endif
}

#endif  // TWINFORGE_HOST_TEST
