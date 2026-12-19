// TwinForge 3D — ESP32-S3 Firmware Entrypoint Stub (V1.6 Contract)
// Spiral 1 provides the state-machine skeleton and JSON RPC dispatch contract.
// Physical motor stepping and I2C/HX711 driver loops are implemented in V1.2+.

#include "protocol_contract.h"

#ifdef ARDUINO
#include <Arduino.h>
#else
// Minimal host-side shims to allow C++20 syntax verification without ESP-IDF/Arduino SDK
#include <cstdint>
#define INPUT 0x01
#define INPUT_PULLUP 0x05
#define OUTPUT 0x03
#define HIGH 0x1
#define LOW 0x0
inline void pinMode(uint8_t, uint8_t) {}
inline void digitalWrite(uint8_t, uint8_t) {}
inline uint64_t millis() { return 0; }
#endif

namespace {

using namespace twinforge::contract;

struct ControllerContext {
    SystemState state = SystemState::IDLE;
    bool is_homed = false;
    bool is_tared = false;
    SensorSnapshot telemetry{};
};

ControllerContext g_ctx{};

void disable_steppers_safe() {
    // TMC2209 ENABLE is active-low: HIGH disables motor coils immediately.
    digitalWrite(Pinout::kStepperEnable, HIGH);
}

void enable_steppers() {
    digitalWrite(Pinout::kStepperEnable, LOW);
}

void configure_gpio() {
    pinMode(Pinout::kStepperRotateStep, OUTPUT);
    pinMode(Pinout::kStepperRotateDir, OUTPUT);
    pinMode(Pinout::kStepperTiltStep, OUTPUT);
    pinMode(Pinout::kStepperTiltDir, OUTPUT);
    pinMode(Pinout::kStepperZStep, OUTPUT);
    pinMode(Pinout::kStepperZDir, OUTPUT);
    // Drive ENABLE HIGH (inactive) BEFORE configuring as OUTPUT to prevent boot glitch.
    disable_steppers_safe();
    pinMode(Pinout::kStepperEnable, OUTPUT);

    pinMode(Pinout::kEndstopTiltHome, INPUT_PULLUP);
    pinMode(Pinout::kEndstopZHome, INPUT_PULLUP);
    pinMode(Pinout::kHx711Sck, OUTPUT);
    pinMode(Pinout::kHx711Dout1, INPUT);
    pinMode(Pinout::kHx711Dout2, INPUT);
    pinMode(Pinout::kHx711Dout3, INPUT);
    pinMode(Pinout::kLedRingData, OUTPUT);
}

RpcResponse dispatch_rpc(const RpcRequest& req) {
    RpcResponse resp{};
    resp.seq_id = req.seq_id;
    resp.sensors = g_ctx.telemetry;
    resp.sensors.timestamp_ms = millis();

    // STOP always takes immediate priority regardless of current state.
    if (req.cmd == CommandType::STOP) {
        disable_steppers_safe();
        g_ctx.is_homed = false;
        g_ctx.state = SystemState::IDLE;
        resp.status = StatusCode::EMERGENCY_STOP;
        resp.state = g_ctx.state;
        resp.message = "steppers_disabled_rehome_required";
        return resp;
    }

    if (g_ctx.state == SystemState::FAULT) {
        resp.status = StatusCode::SENSOR_FAULT;
        resp.state = g_ctx.state;
        resp.message = "fault_active_send_stop_to_reset";
        return resp;
    }

    switch (req.cmd) {
        case CommandType::HOME:
            // V1.2: Drive tilt and Z-rail toward kEndstopTiltHome / kEndstopZHome.
            g_ctx.state = SystemState::HOMING;
            enable_steppers();
            g_ctx.telemetry.tilt_deg = 0.0f;
            g_ctx.telemetry.rotation_deg = 0.0f;
            g_ctx.telemetry.z_mm = 0.0f;
            g_ctx.is_homed = true;
            g_ctx.state = SystemState::IDLE;
            resp.message = "homed_stub";
            break;

        case CommandType::TARE:
            // V1.2: Sample 3x HX711 + MMC5983MA empty-table baseline across angles.
            g_ctx.state = SystemState::TARING;
            g_ctx.telemetry.load_cells_g = {0.0f, 0.0f, 0.0f};
            g_ctx.is_tared = true;
            g_ctx.state = SystemState::IDLE;
            resp.message = "tared_stub";
            break;

        case CommandType::MOVE_TILT:
            if (!g_ctx.is_homed) {
                resp.status = StatusCode::NOT_HOMED;
                resp.message = "home_required";
                break;
            }
            if (req.target_deg < kMinTiltDeg || req.target_deg > kMaxTiltDeg) {
                resp.status = StatusCode::OUT_OF_RANGE;
                resp.message = "tilt_out_of_range_0_40_deg";
                break;
            }
            // V1.2: Execute TMC2209 worm-gear step profile and verify with LSM6DSO IMU.
            g_ctx.state = SystemState::SCANNING;
            g_ctx.telemetry.tilt_deg = req.target_deg;
            g_ctx.state = SystemState::IDLE;
            resp.message = "tilt_moved_stub";
            break;

        case CommandType::MOVE_ROTATE:
            if (!g_ctx.is_homed) {
                resp.status = StatusCode::NOT_HOMED;
                resp.message = "home_required";
                break;
            }
            if (req.target_deg < kMinRotateDeg || req.target_deg > kMaxRotateDeg) {
                resp.status = StatusCode::OUT_OF_RANGE;
                resp.message = "rotate_out_of_range";
                break;
            }
            // V1.2: Execute bidirectional turntable rotation (no slip ring).
            g_ctx.state = SystemState::SCANNING;
            g_ctx.telemetry.rotation_deg = req.target_deg;
            g_ctx.state = SystemState::IDLE;
            resp.message = "rotate_moved_stub";
            break;

        case CommandType::MOVE_Z:
            if (!g_ctx.is_homed) {
                resp.status = StatusCode::NOT_HOMED;
                resp.message = "home_required";
                break;
            }
            if (req.target_mm < kMinZMm || req.target_mm > kMaxZMm) {
                resp.status = StatusCode::OUT_OF_RANGE;
                resp.message = "z_out_of_range_0_180_mm";
                break;
            }
            // V1.2: Drive T8 leadscrew Z-rail carriage for cylindrical magnetic scan.
            g_ctx.state = SystemState::SCANNING;
            g_ctx.telemetry.z_mm = req.target_mm;
            g_ctx.state = SystemState::IDLE;
            resp.message = "z_moved_stub";
            break;

        case CommandType::READ_SENSORS:
            // V1.2: Synchronized read of 3x HX711, LSM6DSO (I2C0), MMC5983MA (I2C1).
            resp.message = "sensors_read_stub";
            break;

        case CommandType::SET_LED:
            // V1.2: Update WS2812B cross-polarized ring brightness on kLedRingData.
            resp.message = "led_updated_stub";
            break;

        case CommandType::STOP:
            break;
    }

    resp.state = g_ctx.state;
    resp.sensors = g_ctx.telemetry;
    resp.sensors.timestamp_ms = millis();
    return resp;
}

}  // namespace

void setup() {
    configure_gpio();
#ifdef ARDUINO
    Serial.begin(twinforge::contract::kNominalBaudRate);
    // V1.2: Initialize Wire (I2C0: 8/9), Wire1 (I2C1: 10/11), 3x HX711, FastLED.
#endif
    g_ctx.state = twinforge::contract::SystemState::IDLE;
}

void loop() {
    // V1.2: Read newline-delimited JSON lines from USB-CDC Serial, parse via
    // ArduinoJson into RpcRequest, invoke dispatch_rpc(), and write JSON response.
    (void)dispatch_rpc;
}
