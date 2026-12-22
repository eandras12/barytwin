// BaryTwin — Native C++20 Host Unit Tests for ESP32-S3 Firmware (Spiral 4)
// Compile & run:
//   clang++ -std=c++20 -Wall -Wextra -Werror -DTWINFORGE_HOST_TEST -Ifirmware/include \
//     firmware/src/motion.cpp firmware/src/sensors.cpp firmware/src/main.cpp \
//     firmware/test/test_firmware_host.cpp -o /tmp/twinforge_fw_test && /tmp/twinforge_fw_test

#include <cmath>
#include <cstdint>
#include <iostream>
#include <limits>
#include <string>

#include "firmware_controller.h"
#include "motion.h"
#include "protocol_contract.h"
#include "sensors.h"

namespace {

using namespace twinforge::contract;
using namespace twinforge::motion;
using namespace twinforge::sensors;
using namespace twinforge::firmware;

// ============================================================================
// Compile-Time ESP32-S3 GPIO Pin-Safety Assertions
// ============================================================================
static_assert(all_pins_safe(), "Assigned pins must avoid strapping/USB/PSRAM.");
static_assert(all_pins_unique(), "Assigned pins must be unique.");
static_assert(!is_safe_esp32s3_pin(0), "GPIO 0 is a strapping pin.");
static_assert(!is_safe_esp32s3_pin(3), "GPIO 3 is a strapping pin.");
static_assert(!is_safe_esp32s3_pin(19), "GPIO 19 is native USB D-.");
static_assert(!is_safe_esp32s3_pin(20), "GPIO 20 is native USB D+.");
static_assert(!is_safe_esp32s3_pin(26), "GPIO 26 is Octal Flash/PSRAM.");
static_assert(!is_safe_esp32s3_pin(37), "GPIO 37 is Octal Flash/PSRAM.");
static_assert(!is_safe_esp32s3_pin(45), "GPIO 45 is a strapping pin.");
static_assert(!is_safe_esp32s3_pin(46), "GPIO 46 is a strapping pin.");
static_assert(is_safe_esp32s3_pin(Pinout::kStepperEnable), "GPIO 40 must be safe.");
static_assert(is_safe_esp32s3_pin(Pinout::kHx711Sck), "GPIO 12 must be safe.");

int g_tests_run = 0;
int g_tests_failed = 0;

void expect_true(bool cond, const char* msg) {
    ++g_tests_run;
    if (!cond) {
        ++g_tests_failed;
        std::cerr << "[FAIL] " << msg << '\n';
    }
}

void expect_near(float actual, float expected, float tol, const char* msg) {
    ++g_tests_run;
    if (!std::isfinite(actual) || std::fabs(actual - expected) > tol) {
        ++g_tests_failed;
        std::cerr << "[FAIL] " << msg << " (actual=" << actual
                  << ", expected=" << expected << ", tol=" << tol << ")\n";
    }
}

void test_trapezoid_profiles() {
    // 1. Trapezoidal profile: 10000 steps, v_max=2000 sps, a=4000 sps^2
    // d_accel = 2000^2 / (2*4000) = 500 steps -> accel=500, cruise=9000, decel=500
    // duration = 10000/2000 + 2000/4000 = 5.5 s
    const auto trap = plan_trapezoid_profile(10000, 2000.0f, 4000.0f);
    expect_true(trap.total_steps == 10000, "trapezoid total_steps == 10000");
    expect_true(trap.direction == 1, "trapezoid direction == +1");
    expect_true(trap.accel_steps == 500, "trapezoid accel_steps == 500");
    expect_true(trap.cruise_steps == 9000, "trapezoid cruise_steps == 9000");
    expect_true(trap.decel_steps == 500, "trapezoid decel_steps == 500");
    expect_true(trap.accel_steps + trap.cruise_steps + trap.decel_steps == trap.total_steps,
                "trapezoid step sum matches total");
    expect_near(trap.peak_rate_sps, 2000.0f, 1e-3f, "trapezoid peak_rate_sps == 2000");
    expect_near(trap.estimated_duration_s, 5.5f, 1e-3f, "trapezoid duration == 5.5s");

    // 2. Triangular profile: 401 steps (odd), v_max=2000 sps, a=4000 sps^2
    // 2 * d_accel = 1000 > 401 -> triangular, cruise=0, v_peak = sqrt(4000*401)
    const auto tri = plan_trapezoid_profile(401, 2000.0f, 4000.0f);
    expect_true(tri.total_steps == 401, "triangular total_steps == 401");
    expect_true(tri.cruise_steps == 0, "triangular cruise_steps == 0");
    expect_true(tri.accel_steps == 200, "triangular accel_steps == 200");
    expect_true(tri.decel_steps == 201, "triangular decel_steps == 201");
    expect_true(tri.accel_steps + tri.cruise_steps + tri.decel_steps == tri.total_steps,
                "triangular step sum matches total");
    expect_true(tri.peak_rate_sps < 2000.0f && tri.peak_rate_sps > 1200.0f,
                "triangular peak_rate_sps < v_max");
    expect_near(tri.peak_rate_sps, std::sqrt(4000.0f * 401.0f), 1e-2f,
                "triangular peak_rate_sps == sqrt(a * d)");
    expect_true(tri.estimated_duration_s > 0.0f, "triangular duration > 0");

    // 3. Zero-step profile
    const auto zero = plan_trapezoid_profile(0, 2000.0f, 4000.0f);
    expect_true(zero.total_steps == 0, "zero-step total_steps == 0");
    expect_true(zero.direction == 0, "zero-step direction == 0");
    expect_near(zero.peak_rate_sps, 0.0f, 1e-6f, "zero-step peak_rate_sps == 0");
    expect_near(zero.estimated_duration_s, 0.0f, 1e-6f, "zero-step duration == 0");

    // 4. Negative-step profile
    const auto neg = plan_trapezoid_profile(-2500, 1000.0f, 2000.0f);
    expect_true(neg.total_steps == 2500, "negative-step total_steps == 2500");
    expect_true(neg.direction == -1, "negative-step direction == -1");
    expect_true(neg.accel_steps + neg.cruise_steps + neg.decel_steps == neg.total_steps,
                "negative-step sum matches total");
    expect_near(neg.peak_rate_sps, 1000.0f, 1e-3f, "negative-step peak_rate_sps == 1000");

    // 5. Non-positive speed/accel guard
    const auto invalid = plan_trapezoid_profile(100, 0.0f, -10.0f);
    expect_true(invalid.total_steps == 0, "invalid speed/accel yields 0-step profile");
}

void test_motion_controller() {
    MotionController mc{};
    mc.init_gpio();
    expect_true(!mc.is_homed(), "not homed after init_gpio");
    expect_true(!mc.steppers_enabled(), "steppers disabled after glitch-free init_gpio");

    // Moves before HOME must return NOT_HOMED
    expect_true(mc.move_tilt_deg(15.0f) == StatusCode::NOT_HOMED,
                "move_tilt_deg before HOME returns NOT_HOMED");
    expect_true(mc.move_rotate_deg(90.0f) == StatusCode::NOT_HOMED,
                "move_rotate_deg before HOME returns NOT_HOMED");
    expect_true(mc.move_z_mm(50.0f) == StatusCode::NOT_HOMED,
                "move_z_mm before HOME returns NOT_HOMED");

    // Home all axes
    expect_true(mc.home_all() == StatusCode::OK, "home_all succeeds");
    expect_true(mc.is_homed(), "is_homed true after home_all");
    expect_true(mc.steppers_enabled(), "steppers enabled after home_all");
    expect_true(mc.endstop_tilt_home(), "tilt endstop asserted at 0 deg");
    expect_true(mc.endstop_z_home(), "z endstop asserted at 0 mm");

    // Out-of-range bounds enforcement
    expect_true(mc.move_tilt_deg(45.0f) == StatusCode::OUT_OF_RANGE,
                "tilt 45 deg -> OUT_OF_RANGE");
    expect_true(mc.move_tilt_deg(-1.0f) == StatusCode::OUT_OF_RANGE,
                "tilt -1 deg -> OUT_OF_RANGE");
    expect_true(mc.move_rotate_deg(400.0f) == StatusCode::OUT_OF_RANGE,
                "rotate 400 deg -> OUT_OF_RANGE");
    expect_true(mc.move_rotate_deg(-400.0f) == StatusCode::OUT_OF_RANGE,
                "rotate -400 deg -> OUT_OF_RANGE");
    expect_true(mc.move_z_mm(200.0f) == StatusCode::OUT_OF_RANGE,
                "z 200 mm -> OUT_OF_RANGE");
    expect_true(mc.move_z_mm(-5.0f) == StatusCode::OUT_OF_RANGE,
                "z -5 mm -> OUT_OF_RANGE");
    expect_true(mc.move_tilt_deg(std::numeric_limits<float>::quiet_NaN()) == StatusCode::OUT_OF_RANGE,
                "NaN tilt -> OUT_OF_RANGE");

    // CAD travel and interlock: Z must be high before tilting.
    expect_true(mc.move_z_mm(120.01f) == StatusCode::OUT_OF_RANGE, "Z exceeds CAD envelope");
    expect_true(mc.move_z_mm(120.0f) == StatusCode::OK, "Z at upper bound");
    expect_true(mc.move_z_mm(99.9f) == StatusCode::OK, "Z lowered while level");
    expect_true(mc.move_tilt_deg(1) == StatusCode::OUT_OF_RANGE, "cannot tilt below park");
    expect_true(mc.move_z_mm(100.0f) == StatusCode::OK, "Z at minimum park");
    expect_true(mc.move_tilt_deg(40) == StatusCode::OK && mc.tilt_deg() <= 40.0f,
                "step rounding never exceeds tilt limit");
    expect_true(mc.move_z_mm(99.99f) == StatusCode::OUT_OF_RANGE && mc.z_mm() == 100.0f,
                "cannot lower Z while tilted");
    expect_true(mc.move_tilt_deg(0.0f) == StatusCode::OK, "return to level");
    expect_true(mc.move_z_mm(1, 0) == StatusCode::OUT_OF_RANGE, "reject zero speed");
    expect_true(mc.move_rotate_deg(20, -1) == StatusCode::OUT_OF_RANGE, "reject negative speed");
    expect_true(mc.move_tilt_deg(20, NAN) == StatusCode::OUT_OF_RANGE, "reject NaN speed");
    // Valid moves after HOME
    expect_true(mc.move_tilt_deg(15.0f, 10.0f) == StatusCode::OK, "tilt 15 deg OK");
    expect_near(mc.tilt_deg(), 15.0f, 1e-4f, "tilt_deg updated to 15.0");
    expect_true(!mc.endstop_tilt_home(), "tilt endstop cleared at 15 deg");
    const auto expected_tilt_steps = static_cast<int32_t>(std::lround(15.0f * kStepsPerDegTilt));
    expect_true(mc.last_profile().total_steps == expected_tilt_steps,
                "tilt step count matches 15 deg * kStepsPerDegTilt");
    expect_true(mc.last_profile().estimated_duration_s > 0.0f,
                "tilt duration > 0");

    expect_true(mc.move_rotate_deg(-90.0f, 30.0f) == StatusCode::OK, "rotate -90 deg OK");
    expect_near(mc.rotation_deg(), -90.0f, 1e-4f, "rotation_deg updated to -90.0");
    expect_true(mc.last_profile().direction == -1, "rotate -90 deg uses negative direction");

    expect_true(mc.move_tilt_deg(0) == StatusCode::OK && mc.move_z_mm(0) == StatusCode::OK,
                "level before lowering Z");
    expect_true(mc.move_z_mm(45.0f, 20.0f) == StatusCode::OK, "z 45 mm OK");
    expect_near(mc.z_mm(), 45.0f, 1e-4f, "z_mm updated to 45.0");
    expect_true(mc.last_profile().total_steps == 18000, "z 45 mm == 18000 steps");
    expect_true(!mc.endstop_z_home(), "z endstop cleared at 45 mm");

    // Emergency stop disables coils and clears is_homed
    mc.emergency_stop();
    expect_true(!mc.steppers_enabled(), "emergency_stop disables steppers");
    expect_true(!mc.is_homed(), "emergency_stop clears is_homed");
    expect_true(mc.move_tilt_deg(10.0f) == StatusCode::NOT_HOMED,
                "move after emergency_stop returns NOT_HOMED");
}

void test_sensor_hub() {
    SensorHub hub{};
    hub.init();

    // 1. HX711 tare + gram scaling
    hub.set_calibration({400.0f, 420.0f, 500.0f});
    hub.set_simulated_hx711_raw({100000, -50000, 25000});
    hub.tare(4);
    expect_true(hub.is_tared(), "SensorHub is_tared true after tare()");

    const auto zero_g = hub.read_load_cells_g();
    expect_near(zero_g[0], 0.0f, 1e-4f, "HX711 ch0 == 0g right after tare");
    expect_near(zero_g[1], 0.0f, 1e-4f, "HX711 ch1 == 0g right after tare");
    expect_near(zero_g[2], 0.0f, 1e-4f, "HX711 ch2 == 0g right after tare");

    // Place 100g on ch0, 50g on ch1, 80g on ch2
    hub.set_simulated_hx711_raw({
        100000 + 40000,  // +100.0 g
        -50000 + 21000,  // +50.0 g
        25000 + 40000,   // +80.0 g
    });
    const auto loaded_g = hub.read_load_cells_g();
    expect_near(loaded_g[0], 100.0f, 1e-3f, "HX711 ch0 == 100.0g");
    expect_near(loaded_g[1], 50.0f, 1e-3f, "HX711 ch1 == 50.0g");
    expect_near(loaded_g[2], 80.0f, 1e-3f, "HX711 ch2 == 80.0g");
    expect_near(raw_to_grams(1000, 500, 0.0f), 0.0f, 1e-6f,
                "raw_to_grams zero scale returns 0 safely");

    // 2. LSM6DSO accel_to_tilt_deg
    constexpr float kDegToRad = 0.017453292519943295f;
    expect_near(accel_to_tilt_deg(0.0f, 0.0f, kGravityMps2), 0.0f, 1e-3f,
                "accel_to_tilt_deg(0, 0, g) == 0 deg");
    expect_near(accel_to_tilt_deg(kGravityMps2 * std::sin(22.5f * kDegToRad),
                                  0.0f,
                                  kGravityMps2 * std::cos(22.5f * kDegToRad)),
                22.5f, 1e-2f, "accel_to_tilt_deg(22.5 deg) == 22.5 deg");
    expect_near(accel_to_tilt_deg(kGravityMps2 * std::sin(40.0f * kDegToRad),
                                  0.0f,
                                  kGravityMps2 * std::cos(40.0f * kDegToRad)),
                40.0f, 1e-2f, "accel_to_tilt_deg(40.0 deg) == 40.0 deg");
    expect_near(accel_to_tilt_deg(0.0f, 0.0f, 0.0f), 0.0f, 1e-6f,
                "accel_to_tilt_deg(0,0,0) safe");

    // 3. MMC5983MA SET/RESET degaussing: 100% cancellation of huge constant bridge offset
    // True field: Bx = +25.0 uT, By = -10.0 uT, Bz = +48.5 uT
    // B_counts = B_uT * 163.84
    const int32_t bx_counts = static_cast<int32_t>(std::lround(25.0f * kMmc5983CountsPerUt));
    const int32_t by_counts = static_cast<int32_t>(std::lround(-10.0f * kMmc5983CountsPerUt));
    const int32_t bz_counts = static_cast<int32_t>(std::lround(48.5f * kMmc5983CountsPerUt));

    // Inject massive bridge offset + thermal drift (131072 null + 27500 drift = 158572)
    constexpr int32_t kHugeOffsetX = 158572;
    constexpr int32_t kHugeOffsetY = 98412;
    constexpr int32_t kHugeOffsetZ = 171234;

    const std::array<int32_t, 3> set_counts = {
        kHugeOffsetX + bx_counts,
        kHugeOffsetY + by_counts,
        kHugeOffsetZ + bz_counts,
    };
    const std::array<int32_t, 3> reset_counts = {
        kHugeOffsetX - bx_counts,
        kHugeOffsetY - by_counts,
        kHugeOffsetZ - bz_counts,
    };

    hub.set_simulated_mag_set_reset(set_counts, reset_counts);
    const auto mag = hub.read_mag_uT();
    expect_near(mag[0], 25.0f, 0.01f, "MMC5983MA SET/RESET Bx == +25.0 uT (offset canceled)");
    expect_near(mag[1], -10.0f, 0.01f, "MMC5983MA SET/RESET By == -10.0 uT (offset canceled)");
    expect_near(mag[2], 48.5f, 0.01f, "MMC5983MA SET/RESET Bz == +48.5 uT (offset canceled)");

    // Also verify identical SET/RESET with arbitrary offset yields 0.0 uT
    expect_near(compute_mmc5983ma_set_reset_uT(195000, 195000), 0.0f, 1e-6f,
                "MMC5983MA pure bridge offset cancels to 0.0 uT");

    // 4. WS2812B LED ring control
    hub.set_led(180, true);
    expect_true(hub.led_brightness() == 180, "LED brightness == 180");
    expect_true(hub.led_cross_pol(), "LED cross_pol == true");
    hub.set_led(0, false);
    expect_true(hub.led_brightness() == 0, "LED brightness == 0");
    expect_true(!hub.led_cross_pol(), "LED cross_pol == false");
}

void test_firmware_controller_rpc_and_ndjson() {
    FirmwareController fw{};
    fw.init();

    // 1. HOME
    RpcRequest req{};
    req.seq_id = 1;
    req.cmd = CommandType::HOME;
    auto resp = fw.dispatch_rpc(req);
    expect_true(resp.seq_id == 1 && resp.status == StatusCode::OK && resp.state == SystemState::IDLE,
                "RPC HOME -> OK / IDLE");

    // 2. TARE
    fw.sensors().set_simulated_hx711_raw({50000, 50000, 50000});
    req.seq_id = 2;
    req.cmd = CommandType::TARE;
    resp = fw.dispatch_rpc(req);
    expect_true(resp.status == StatusCode::OK, "RPC TARE -> OK");
    expect_near(resp.sensors.load_cells_g[0], 0.0f, 1e-4f, "RPC TARE zeroes load cell 0");

    // 3. SET_LED
    req.seq_id = 3;
    req.cmd = CommandType::SET_LED;
    req.led_brightness = 220;
    req.led_cross_pol = true;
    resp = fw.dispatch_rpc(req);
    expect_true(resp.status == StatusCode::OK, "RPC SET_LED -> OK");
    expect_true(fw.sensors().led_brightness() == 220 && fw.sensors().led_cross_pol(),
                "RPC SET_LED updates SensorHub LED state");

    expect_true(fw.motion().move_z_mm(106.9f) == StatusCode::OK, "park before tilt");
    // 4. MOVE_TILT (20 deg -> exact quantized step position 533 / 26.666667 = 19.9875 deg, <= 0.5 step)
    req.seq_id = 4;
    req.cmd = CommandType::MOVE_TILT;
    req.target_deg = 20.0f;
    req.speed_deg_per_s = 10.0f;
    resp = fw.dispatch_rpc(req);
    expect_true(resp.status == StatusCode::OK, "RPC MOVE_TILT 20 deg -> OK");
    expect_near(resp.sensors.tilt_deg, 20.0f, 0.02f,
                "RPC MOVE_TILT updates snapshot tilt_deg within 0.5 microstep");

    // 5. MOVE_ROTATE (120 deg -> exact quantized step position 1067 / 8.888889 = 120.0375 deg, <= 0.5 step)
    req.seq_id = 5;
    req.cmd = CommandType::MOVE_ROTATE;
    req.target_deg = 120.0f;
    req.speed_deg_per_s = 30.0f;
    resp = fw.dispatch_rpc(req);
    expect_true(resp.status == StatusCode::OK, "RPC MOVE_ROTATE 120 deg -> OK");
    expect_near(resp.sensors.rotation_deg, 120.0f, 0.06f,
                "RPC MOVE_ROTATE updates snapshot rotation_deg within 0.5 microstep");

    // 6. MOVE_Z
    req.seq_id = 6;
    req.cmd = CommandType::MOVE_Z;
    req.target_mm = 110.0f;
    resp = fw.dispatch_rpc(req);
    expect_true(resp.status == StatusCode::OK, "RPC MOVE_Z 110 mm -> OK");
    expect_near(resp.sensors.z_mm, 110.0f, 1e-4f, "RPC MOVE_Z updates snapshot z_mm");

    // 7. READ_SENSORS + NDJSON serialization
    req.seq_id = 7;
    req.cmd = CommandType::READ_SENSORS;
    resp = fw.dispatch_rpc(req);
    expect_true(resp.status == StatusCode::OK, "RPC READ_SENSORS -> OK");
    const std::string ndjson = format_response_ndjson(resp);
    expect_true(!ndjson.empty() && ndjson.back() == '\n', "NDJSON ends with newline");
    expect_true(ndjson.size() <= kMaxFrameBytes, "NDJSON fits within kMaxFrameBytes");
    expect_true(ndjson.find("\"seq\":7") != std::string::npos, "NDJSON contains seq:7");
    expect_true(ndjson.find("\"status\":\"OK\"") != std::string::npos, "NDJSON contains status:OK");
    expect_true(ndjson.find("\"state\":\"IDLE\"") != std::string::npos, "NDJSON contains state:IDLE");
    expect_true(ndjson.find("\"tilt_deg\":19.988") != std::string::npos,
                "NDJSON contains quantized tilt_deg:19.988");
    expect_true(ndjson.find("\"load_cells_g\":[") != std::string::npos,
                "NDJSON contains load_cells_g");
    expect_true(ndjson.find("\"mag_uT\":[") != std::string::npos, "NDJSON contains mag_uT");
    expect_true(ndjson.find("\"message\":\"sensors_ok\"") != std::string::npos,
                "NDJSON contains message:sensors_ok");

    // 8. STOP
    req.seq_id = 8;
    req.cmd = CommandType::STOP;
    resp = fw.dispatch_rpc(req);
    expect_true(resp.status == StatusCode::EMERGENCY_STOP, "RPC STOP -> EMERGENCY_STOP");
    expect_true(!fw.motion().is_homed(), "RPC STOP clears is_homed");
    expect_true(!fw.motion().steppers_enabled(), "RPC STOP disables steppers");

    // Verify subsequent MOVE_TILT requires re-homing
    req.seq_id = 9;
    req.cmd = CommandType::MOVE_TILT;
    req.target_deg = 10.0f;
    resp = fw.dispatch_rpc(req);
    expect_true(resp.status == StatusCode::NOT_HOMED,
                "RPC MOVE_TILT after STOP -> NOT_HOMED");

    expect_true(fw.sensors().led_brightness() == 0, "STOP disables LEDs");
    req.cmd = CommandType::SET_LED;
    expect_true(fw.dispatch_rpc(req).status == StatusCode::NOT_HOMED, "FAULT blocks LED activation");
    req.led_brightness = 0;
    expect_true(fw.dispatch_rpc(req).status == StatusCode::OK, "FAULT accepts LED off");
    req.cmd = CommandType::TARE;
    expect_true(fw.dispatch_rpc(req).status == StatusCode::NOT_HOMED, "FAULT blocks TARE");
    req.cmd = CommandType::HOME;
    expect_true(fw.dispatch_rpc(req).status == StatusCode::OK, "explicit HOME recovers from STOP");

    // 9. NDJSON request parser round-trip (matches serial_bridge.py wire format)
    RpcRequest parsed{};
    expect_true(
        parse_request_ndjson("{\"seq\":42,\"cmd\":\"MOVE_TILT\",\"target_deg\":24.5,\"speed_deg_per_s\":12.0}", parsed),
        "parse_request_ndjson parses MOVE_TILT");
    expect_true(parsed.seq_id == 42 && parsed.cmd == CommandType::MOVE_TILT,
                "parse_request_ndjson seq & cmd match");
    expect_near(parsed.target_deg, 24.5f, 1e-4f, "parse_request_ndjson target_deg matches");
    expect_true(
        parse_request_ndjson("{\"seq\":43,\"cmd\":\"SET_LED\",\"brightness\":180,\"cross_pol\":false}", parsed),
        "parse_request_ndjson parses SET_LED");
    expect_true(parsed.led_brightness == 180 && !parsed.led_cross_pol,
                "parse_request_ndjson brightness & cross_pol match");
    expect_true(!parse_request_ndjson("{\"seq\":44,\"cmd\":\"UNKNOWN_CMD\"}", parsed),
                "parse_request_ndjson rejects unknown command");

    // 10. Hardening regression tests (Bug #1, #2, #3, #4, #5)
    // Exact Python SerialHardwareBridge wire format for SET_LED (led_brightness / led_cross_pol)
    const std::string led_wire =
        handle_ndjson_line(fw, "{\"seq\":45,\"cmd\":\"SET_LED\",\"led_brightness\":220,\"led_cross_pol\":true}");
    expect_true(led_wire.find("\"seq\":45") != std::string::npos,
                "handle_ndjson_line preserves seq=45 on SET_LED");
    expect_true(led_wire.find("\"status\":\"OK\"") != std::string::npos,
                "handle_ndjson_line accepts Python SerialHardwareBridge SET_LED wire keys");
    expect_true(fw.sensors().led_brightness() == 220 && fw.sensors().led_cross_pol(),
                "SET_LED led_brightness=220 and led_cross_pol=true applied");

    // Invalid command via handle_ndjson_line returns StatusCode::INVALID_COMMAND and preserves seq
    const std::string bad_wire = handle_ndjson_line(fw, "{\"seq\":46,\"cmd\":\"BOGUS\"}");
    expect_true(bad_wire.find("\"seq\":46") != std::string::npos,
                "handle_ndjson_line preserves seq=46 on invalid command");
    expect_true(bad_wire.find("\"status\":\"INVALID_COMMAND\"") != std::string::npos,
                "handle_ndjson_line returns INVALID_COMMAND (not INVALID_CMD)");

    // SET_LED out-of-range brightness (300 / -5) returns OUT_OF_RANGE matching serial_bridge.py
    const std::string led_oob_hi =
        handle_ndjson_line(fw, "{\"seq\":47,\"cmd\":\"SET_LED\",\"led_brightness\":300,\"led_cross_pol\":true}");
    expect_true(led_oob_hi.find("\"status\":\"OUT_OF_RANGE\"") != std::string::npos,
                "SET_LED brightness=300 returns OUT_OF_RANGE");
    const std::string led_oob_lo =
        handle_ndjson_line(fw, "{\"seq\":48,\"cmd\":\"SET_LED\",\"led_brightness\":-5,\"led_cross_pol\":true}");
    expect_true(led_oob_lo.find("\"status\":\"OUT_OF_RANGE\"") != std::string::npos,
                "SET_LED brightness=-5 returns OUT_OF_RANGE");

    // WS2812B GRB pixel encoder sanity
    const auto grb_cp = encode_ws2812b_grb(200, true);
    const auto grb_warm = encode_ws2812b_grb(200, false);
    expect_true(grb_cp[0] == 200 && grb_cp[1] == 200 && grb_cp[2] == 200,
                "WS2812B cross-pol neutral white GRB == (200,200,200)");
    expect_true(grb_warm[2] < grb_cp[2], "WS2812B warm preview reduces blue channel");

    // LSM6DSO init register constants match datasheet (SparkFun default 0x6B, alt 0x6A, CTRL1_XL=0x10 -> 0x40)
    expect_true(kLsm6dsoI2cAddrSparkFun == 0x6B && kLsm6dsoI2cAddrAlt == 0x6A,
                "LSM6DSO I2C addresses include SparkFun Qwiic 0x6B and alt 0x6A");
    expect_true(fw.sensors().lsm6dso_i2c_addr() == 0x6B,
                "SensorHub defaults to SparkFun Qwiic LSM6DSO address 0x6B");
    expect_true(kLsm6dsoRegCtrl1Xl == 0x10 && kLsm6dsoCtrl1Xl104Hz2g == 0x40,
                "LSM6DSO CTRL1_XL wake-up register constants valid");
    expect_true(kLsm6dsoRegCtrl3C == 0x12 && kLsm6dsoCtrl3CBduIfInc == 0x44,
                "LSM6DSO CTRL3_C BDU+IF_INC constants valid");
    expect_true(kLedRingPixelCount == 32, "WS2812B pixel buffer covers 16/24-LED rings and 30-LED strip");
    expect_near(kStepsPerDegRotate, 3200.0f / 360.0f, 1e-4f, "1:1 direct-drive turntable steps/deg");
    expect_near(kStepsPerDegTilt, 3200.0f * 3.0f / 360.0f, 1e-4f, "3:1 GT2 20T:60T tilt steps/deg");

    // MotionController speed ceiling clamp (prevents stepper stall on excessive speed)
    MotionController mc_cap{};
    mc_cap.init_gpio();
    expect_true(mc_cap.home_all() == StatusCode::OK, "mc_cap home_all OK");
    expect_true(mc_cap.move_z_mm(106.9f) == StatusCode::OK, "park before tilt cap test");
    expect_true(mc_cap.move_tilt_deg(10.0f, 9999.0f) == StatusCode::OK, "excessive tilt speed clamped safely");
    expect_true(mc_cap.last_profile().peak_rate_sps <= kMaxTiltSpeedDegPerS * kStepsPerDegTilt + 1.0f,
                "tilt peak_rate_sps respects kMaxTiltSpeedDegPerS cap");

    // 11. Pass #5 & #7 regression tests: cold-start homing rates, ramped Z-homing time, zero step drift, live endstop API, IMU unpacking
    const float tilt_home_deg_s = (500000.0f / static_cast<float>(kHomingTiltHalfPeriodUs)) / kStepsPerDegTilt;
    const float z_home_start_mm_s = (500000.0f / static_cast<float>(kHomingZStartHalfPeriodUs)) / kStepsPerMmZ;
    const float z_home_run_mm_s = (500000.0f / static_cast<float>(kHomingZRunHalfPeriodUs)) / kStepsPerMmZ;
    expect_true(tilt_home_deg_s <= kMaxTiltSpeedDegPerS && tilt_home_deg_s >= 5.0f,
                "cold-start tilt homing speed is safe (<= kMaxTiltSpeedDegPerS)");
    expect_true(z_home_start_mm_s <= 3.0f && z_home_start_mm_s >= 1.0f,
                "cold-start Z homing initial speed is gentle (1..3 mm/s)");
    expect_true(z_home_run_mm_s <= kMaxZSpeedMmPerS && z_home_run_mm_s >= 8.0f,
                "ramped Z homing cruise speed clears 120mm within HOME timeout");
    expect_true(compute_z_homing_half_period_us(0) == kHomingZStartHalfPeriodUs,
                "Z homing ramp starts at kHomingZStartHalfPeriodUs");
    expect_true(compute_z_homing_half_period_us(kHomingZRampSteps) == kHomingZRunHalfPeriodUs,
                "Z homing ramp reaches kHomingZRunHalfPeriodUs");
    // Total pulse time for full Z travel at the CAD limit
    double total_z_home_s = 0.0;
    for (int32_t st = 0; st < kMaxZHomingSteps; ++st) {
        total_z_home_s += 2.0 * static_cast<double>(compute_z_homing_half_period_us(st)) * 1e-6;
    }
    expect_true(total_z_home_s < 20.0, "full 120 mm ramped Z-homing pulse time < 20 s");
    expect_true(kMaxTiltHomingSteps == 1066 && kMaxZHomingSteps == 48000,
                "per-axis homing step ceilings prevent multi-minute belt grinding");

    // Zero cumulative step rounding drift across 72 x 5 deg incremental rotations (exact 3200 steps!)
    MotionController mc_drift{};
    mc_drift.init_gpio();
    expect_true(mc_drift.home_all() == StatusCode::OK, "mc_drift home_all OK");
    for (int k = 1; k <= 72; ++k) {
        expect_true(mc_drift.move_rotate_deg(static_cast<float>(k * 5)) == StatusCode::OK,
                    "incremental 5 deg rotate OK");
    }
    expect_true(mc_drift.total_steps_executed() == 3200,
                "72 x 5 deg incremental rotations execute EXACTLY 3200 steps (zero drift!)");
    expect_near(mc_drift.rotation_deg(), 360.0f, 1e-4f,
                "72 x 5 deg incremental rotations land at exact 360.0 deg");

    // MOVE_Z speed_mm_per_s parsing and strict unsigned sequence range
    RpcRequest z_speed_req{};
    expect_true(
        parse_request_ndjson("{\"seq\":4294967295,\"cmd\":\"MOVE_Z\",\"target_mm\":50.0,\"speed_mm_per_s\":12.5}", z_speed_req),
        "parse_request_ndjson parses MOVE_Z with speed_mm_per_s and huge seq");
    expect_true(z_speed_req.seq_id == UINT32_MAX, "maximum uint32 seq_id preserved");
    expect_near(z_speed_req.speed_mm_per_s, 12.5f, 1e-4f, "parse_request_ndjson extracts speed_mm_per_s");

    expect_true(!mc_cap.read_endstop_tilt_home() && !mc_cap.read_endstop_z_home(),
                "read_endstop_* reflects tilt=10deg (false) and z=106.9mm (false)");

    // LSM6DSO little-endian +1g on Z: 16393 = 0x4009 -> {0,0, 0,0, 0x09, 0x40}
    const uint8_t lsm_1g[6] = {0x00, 0x00, 0x00, 0x00, 0x09, 0x40};
    const auto a_lsm = unpack_lsm6dso_accel_mps2(lsm_1g);
    expect_near(a_lsm[2], kGravityMps2, 0.02f, "unpack_lsm6dso_accel_mps2 decodes +1g Z (little-endian)");
    // MPU6050 big-endian +1g on Z: 16384 = 0x4000 -> {0,0, 0,0, 0x40, 0x00}
    const uint8_t mpu_1g[6] = {0x00, 0x00, 0x00, 0x00, 0x40, 0x00};
    const auto a_mpu = unpack_mpu6050_accel_mps2(mpu_1g);
    expect_near(a_mpu[2], kGravityMps2, 0.01f, "unpack_mpu6050_accel_mps2 decodes +1g Z (big-endian)");
    // MPU6050 30 deg tilt check: ax = +0.5g (8192 = 0x2000), az = +0.866g (14189 = 0x376D)
    const uint8_t mpu_30[6] = {0x20, 0x00, 0x00, 0x00, 0x37, 0x6D};
    const auto a_mpu30 = unpack_mpu6050_accel_mps2(mpu_30);
    expect_near(accel_to_tilt_deg(a_mpu30[0], a_mpu30[1], a_mpu30[2]), 30.0f, 0.1f,
                "MPU6050 unpacked accel yields exact 30.0 deg tilt");
}

void test_invalid_commands_are_inert() {
    FirmwareController fw;
    fw.init();
    auto& motion = fw.motion();
    expect_true(motion.home_all() == StatusCode::OK && motion.move_z_mm(110) == StatusCode::OK,
                "prepare parser negative controls");
    const auto steps = motion.total_steps_executed();
    for (const auto* line : {
        R"({"seq":1,"cmd":"MOVE_Z"})",
        R"({"seq":1,"cmd":"MOVE_Z","target_mm":null})",
        R"({"seq":1,"cmd":"MOVE_Z","target_deg":5})",
        R"({"seq":1,"cmd":"MOVE_Z","target_mm":1,"target_mm":8})",
        R"({"seq":1,"cmd":"MOVE_Z","target_mm":1"speed_mm_per_s":2})",
        R"({"seq":1,"cmd":"MOVE_Z","target_mm":1e-1000})",
        R"({"seq":1,"cmd":"MOVE_Z","target_mm":1e900})",
        R"({"seq":1,"cmd":"MOVE_Z","target_mm":01})",
        R"({"seq":1,"cmd":"MOVE_Z","target_mm":1.})",
        R"({"seq":1,"cmd":"MOVE_Z","target_mm":+2})",
        R"({"seq":1,"cmd":"MOVE_Z","target_mm":1e})",
        R"({"seq":1,"cmd":"MOVE_TILT","target_deg":"15"})",
        R"({"seq":1,"cmd":"MOVE_ROTATE","target_deg":12abc})",
        R"({"seq":1,"cmd":"MOVE_ROTATE","target_deg":12,"speed_deg_per_s":"10"})",
        R"({"seq":1,"cmd":"SET_LED","brightness":12,"led_brightness":13})",
        R"({"seq":1,"cmd":"SET_LED","brightness":12,"cross_pol":trueish})",
        R"({"seq":1,"cmd":"SET_LED","brightness":0.4})",
        R"({"seq":1,"cmd":"SET_LED"})",
        R"({"seq":-1,"cmd":"HOME"})",
        R"({"seq":1.5,"cmd":"HOME"})",
        R"({"seq":4294967296,"cmd":"HOME"})",
        R"({"seq":1,"seq":1,"cmd":"HOME"})",
        R"({"cmd":"HOME"})",
        R"({"seq":1,"cmd":"HOME",})",
        R"({"seq":1,"cmd":"HOME")",
        R"({"seq":1,"cmd":"HOME"}{})",
        R"({"seq":1,"cmd":"HOME","cmd":"READ_SENSORS"})",
        R"({"seq":1,"nested":{"cmd":"HOME"}})",
        R"({"seq":1,"cmd":"HOME","target_deg":10})",
        "bad{\"seq\":1,\"cmd\":\"HOME\"}",
        "{\"seq\":1,\"cmd\":\"HO\rME\"}",
    }) {
        expect_true(handle_ndjson_line(fw, line).find("\"status\":\"INVALID_COMMAND\"") !=
                        std::string::npos, line);
    }
    expect_true(motion.total_steps_executed() == steps && motion.z_mm() == 110 &&
                    fw.sensors().led_brightness() == 0, "invalid requests have no side effects");
    RpcRequest req;
    const std::string frame = "  { \"cmd\": \"MOVE_Z\", \"target_mm\": 2.5e+1, \"seq\": 9 }\r\n";
    expect_true(parse_request_ndjson(frame, req) && req.seq_id == 9 && req.target_mm == 25,
                "field order, exponent, whitespace and CRLF accepted");
    expect_true(!parse_request_ndjson(std::string(kMaxFrameBytes, ' ') + frame, req),
                "oversized commands dropped");
}

void test_sensor_faults() {
    FirmwareController fw;
    fw.init();
    RpcRequest req;
    req.cmd = CommandType::HOME;
    constexpr float g = kGravityMps2;
    fw.sensors().set_simulated_accel_mps2({0, 0.8f*g, 0.6f*g});
    const auto rolled = fw.dispatch_rpc(req);
    expect_true(rolled.status == StatusCode::SENSOR_FAULT &&
                    rolled.message == "home_sensor_preflight_failed" &&
                    rolled.state == SystemState::FAULT && !fw.motion().is_homed() &&
                    !fw.motion().steppers_enabled(), "unit gravity with excessive roll blocks HOME");
    for (float sign : {-1.0f, 1.0f}) {
        fw.sensors().set_simulated_accel_mps2({0, sign * 0.035f*g, g});
        expect_true(fw.dispatch_rpc(req).status == StatusCode::SENSOR_FAULT,
                    "roll just above 2 degrees rejected");
        fw.sensors().set_simulated_accel_mps2({0, sign * 0.0348f*g, g});
        expect_true(fw.dispatch_rpc(req).status == StatusCode::OK,
                    "roll just below 2 degrees accepted");
    }
    fw.sensors().set_simulated_accel_mps2({0, 0, g});
    expect_true(fw.dispatch_rpc(req).status == StatusCode::OK, "home for sensor tests");
    req.cmd = CommandType::TARE;
    fw.sensors().set_simulated_hx711_raw({123, 123, 123});
    expect_true(fw.dispatch_rpc(req).status == StatusCode::OK, "initial tare works");
    fw.sensors().set_simulated_hx711_raw({45, 8388607, 45});
    auto resp = fw.dispatch_rpc(req);
    expect_true(resp.status == StatusCode::SENSOR_FAULT && !fw.sensors().is_tared() &&
                    fw.sensors().tare_offsets()[0] == 123, "saturated tare rejected atomically");
    expect_true(resp.state == SystemState::FAULT && !fw.motion().is_homed() &&
                    !fw.motion().steppers_enabled(), "sensor fault latches and disables steppers");
    fw.sensors().set_simulated_hx711_raw({0, 0, 0});
    req.cmd = CommandType::READ_SENSORS;
    fw.sensors().set_simulated_accel_mps2({0, 0, 0});
    expect_true(fw.dispatch_rpc(req).status == StatusCode::SENSOR_FAULT, "zero IMU rejected");
    fw.sensors().set_simulated_accel_mps2({NAN, 0, 9.8f});
    expect_true(fw.dispatch_rpc(req).status == StatusCode::SENSOR_FAULT, "NaN IMU rejected");
    fw.sensors().set_simulated_accel_mps2({0, 0, 9.8f});
    fw.sensors().set_simulated_mag_set_reset({0, 500, 300}, {250, 400, 300});
    expect_true(fw.dispatch_rpc(req).status == StatusCode::SENSOR_FAULT, "magnetic saturation rejected");
}

bool g_host_abort_flag = false;
bool host_abort_predicate() noexcept { return g_host_abort_flag; }

void test_mid_move_usb_stop_abort() {
    FirmwareController fw{};
    fw.init();
    fw.motion().set_abort_check(&host_abort_predicate);
    g_host_abort_flag = false;

    RpcRequest req{};
    req.seq_id = 1;
    req.cmd = CommandType::HOME;
    expect_true(fw.dispatch_rpc(req).status == StatusCode::OK, "home before mid-move abort");

    req.seq_id = 2;
    req.cmd = CommandType::SET_LED;
    req.led_brightness = 200;
    req.led_cross_pol = true;
    expect_true(fw.dispatch_rpc(req).status == StatusCode::OK, "led on before mid-move abort");

    g_host_abort_flag = true;
    req.seq_id = 3;
    req.cmd = CommandType::MOVE_Z;
    req.target_mm = 110.0f;
    const auto resp = fw.dispatch_rpc(req);
    expect_true(resp.status == StatusCode::EMERGENCY_STOP,
                "mid-move abort returns EMERGENCY_STOP");
    expect_true(resp.state == SystemState::FAULT, "mid-move abort enters FAULT");
    expect_true(!fw.motion().steppers_enabled(), "mid-move abort disables steppers");
    expect_true(!fw.motion().is_homed(), "mid-move abort clears is_homed");
    expect_true(fw.sensors().led_brightness() == 0, "mid-move abort turns off LED");
    expect_near(fw.motion().z_mm(), 0.0f, 1e-4f, "mid-move abort does not claim target reached");

    // Also verify HOME itself honors abort_check
    req.seq_id = 4;
    req.cmd = CommandType::HOME;
    const auto home_abort = fw.dispatch_rpc(req);
    expect_true(home_abort.status == StatusCode::EMERGENCY_STOP &&
                    home_abort.state == SystemState::FAULT &&
                    !fw.motion().is_homed(),
                "mid-homing abort returns EMERGENCY_STOP and stays unhomed");

    g_host_abort_flag = false;
    fw.motion().set_abort_check(nullptr);
}

}  // namespace

int main() {
    test_trapezoid_profiles();
    test_motion_controller();
    test_sensor_hub();
    test_firmware_controller_rpc_and_ndjson();
    test_invalid_commands_are_inert();
    test_sensor_faults();
    test_mid_move_usb_stop_abort();

    std::cout << "BaryTwin ESP32-S3 Firmware Host Tests: "
              << (g_tests_run - g_tests_failed) << "/" << g_tests_run << " passed";
    if (g_tests_failed > 0) {
        std::cout << " (" << g_tests_failed << " FAILED)\n";
        return 1;
    }
    std::cout << " — ALL PASS\n";
    return 0;
}
