#ifndef TWINFORGE_PROTOCOL_CONTRACT_H
#define TWINFORGE_PROTOCOL_CONTRACT_H

#include <array>
#include <cstddef>
#include <cstdint>
#include <string_view>

namespace twinforge::contract {

// ============================================================================
// Protocol & Transport Constants (USB-CDC NDJSON RPC, Z-up SI / Explicit Units)
// ============================================================================
inline constexpr std::string_view kProtocolVersion = "1.6.0-vs1";
inline constexpr uint32_t kNominalBaudRate = 921600;
inline constexpr char kFrameDelimiter = '\n';
inline constexpr std::size_t kMaxFrameBytes = 1024;
inline constexpr uint32_t kCommandTimeoutMs = 5000;

// Mechanical & physical safety bounds (matching SPEC.md V1.6)
inline constexpr float kMinTiltDeg = 0.0f;
inline constexpr float kMaxTiltDeg = 40.0f;
inline constexpr float kMinRotateDeg = -360.0f;
inline constexpr float kMaxRotateDeg = 360.0f;
inline constexpr float kMinZMm = 0.0f;
// CAD: cap underside 247.5 mm, carriage top at HOME 88 + 26 mm.
// Reserve 13.5 mm rather than running to the nominal 133.5 mm contact point.
inline constexpr float kMaxZMm = 120.0f;
inline constexpr float kMinTiltParkZMm = 100.0f;
inline constexpr std::size_t kLoadCellCount = 3;
inline constexpr float kSensorRadiusM = 0.095f;
inline constexpr float kGravityMps2 = 9.80665f;

// ============================================================================
// Safe ESP32-S3-DevKitC-1 (8MB Octal PSRAM) GPIO Pinout
// ============================================================================
// Avoided pins:
//   - Strapping pins:        GPIO 0, 3, 45, 46
//   - Native USB D-/D+:      GPIO 19, 20
//   - Octal PSRAM / Flash:   GPIO 26..37
//
// Hardware caveats (MED-01):
//   - GPIO 38 (kPinStepperZStep) may share the onboard WS2812 RGB LED on
//     ESP32-S3-DevKitC-1 v1.1 boards. Verify/open the RGB LED jumper before
//     wiring Stepper 3, or relocate Z-rail STEP/DIR to GPIO 41/42 in V2 PCB.
//   - HX711 modules must be powered at 3.3V (or level-shifted) to protect
//     ESP32-S3 GPIO 12..15 inputs.
struct Pinout {
    // I2C Bus 0: Table 6-axis IMU (LSM6DSO / MPU6050)
    static constexpr uint8_t kI2c0ImuSda = 8;
    static constexpr uint8_t kI2c0ImuScl = 9;

    // I2C Bus 1: Z-rail 18-bit Magnetometer (MMC5983MA)
    static constexpr uint8_t kI2c1MagSda = 10;
    static constexpr uint8_t kI2c1MagScl = 11;

    // 3x HX711 24-bit Load Cell ADCs (synchronized common SCK)
    static constexpr uint8_t kHx711Sck = 12;
    static constexpr uint8_t kHx711Dout1 = 13;
    static constexpr uint8_t kHx711Dout2 = 14;
    static constexpr uint8_t kHx711Dout3 = 15;

    // Stepper 1 (TMC2209): Turntable 360 deg rotation (bidirectional, no slip ring)
    static constexpr uint8_t kStepperRotateStep = 16;
    static constexpr uint8_t kStepperRotateDir = 17;

    // Stepper 2 (TMC2209): Table 0..40 deg 3:1 GT2 belt tilt (20T:60T)
    static constexpr uint8_t kStepperTiltStep = 18;
    static constexpr uint8_t kStepperTiltDir = 21;

    // Stepper 3 (TMC2209): Z-rail linear magnetometer scanner
    // CAVEAT: See MED-01 note above regarding GPIO 38 RGB LED on DevKitC-1 v1.1.
    static constexpr uint8_t kStepperZStep = 38;
    static constexpr uint8_t kStepperZDir = 39;

    // Common active-low TMC2209 ENABLE pin
    static constexpr uint8_t kStepperEnable = 40;

    // Mechanical Home Endstops (active-low with internal pull-up)
    static constexpr uint8_t kEndstopTiltHome = 4;
    static constexpr uint8_t kEndstopZHome = 5;

    // Cross-polarized WS2812B LED Ring data pin
    static constexpr uint8_t kLedRingData = 6;
};

inline constexpr std::array<uint8_t, 18> kAllAssignedPins = {
    Pinout::kI2c0ImuSda,
    Pinout::kI2c0ImuScl,
    Pinout::kI2c1MagSda,
    Pinout::kI2c1MagScl,
    Pinout::kHx711Sck,
    Pinout::kHx711Dout1,
    Pinout::kHx711Dout2,
    Pinout::kHx711Dout3,
    Pinout::kStepperRotateStep,
    Pinout::kStepperRotateDir,
    Pinout::kStepperTiltStep,
    Pinout::kStepperTiltDir,
    Pinout::kStepperZStep,
    Pinout::kStepperZDir,
    Pinout::kStepperEnable,
    Pinout::kEndstopTiltHome,
    Pinout::kEndstopZHome,
    Pinout::kLedRingData,
};

// ============================================================================
// Compile-Time ESP32-S3 Pin Safety Guards
// ============================================================================
constexpr bool is_strapping_pin(uint8_t pin) noexcept {
    return pin == 0 || pin == 3 || pin == 45 || pin == 46;
}

constexpr bool is_native_usb_pin(uint8_t pin) noexcept {
    return pin == 19 || pin == 20;
}

constexpr bool is_octal_psram_or_flash_pin(uint8_t pin) noexcept {
    return pin >= 26 && pin <= 37;
}

constexpr bool is_valid_esp32s3_gpio(uint8_t pin) noexcept {
    // ESP32-S3 has no physical GPIO 22..25.
    return pin <= 48 && !(pin >= 22 && pin <= 25);
}

constexpr bool is_safe_esp32s3_pin(uint8_t pin) noexcept {
    return is_valid_esp32s3_gpio(pin) &&
           !is_strapping_pin(pin) &&
           !is_native_usb_pin(pin) &&
           !is_octal_psram_or_flash_pin(pin);
}

constexpr bool all_pins_safe() noexcept {
    for (uint8_t pin : kAllAssignedPins) {
        if (!is_safe_esp32s3_pin(pin)) {
            return false;
        }
    }
    return true;
}

constexpr bool all_pins_unique() noexcept {
    for (std::size_t i = 0; i < kAllAssignedPins.size(); ++i) {
        for (std::size_t j = i + 1; j < kAllAssignedPins.size(); ++j) {
            if (kAllAssignedPins[i] == kAllAssignedPins[j]) {
                return false;
            }
        }
    }
    return true;
}

static_assert(all_pins_safe(),
              "ESP32-S3 pinout violation: pin uses strapping [0,3,45,46], "
              "native USB [19,20], Octal PSRAM/Flash [26..37], or out-of-range GPIO.");
static_assert(all_pins_unique(),
              "ESP32-S3 pinout violation: duplicate GPIO assignment detected.");

// ============================================================================
// Firmware State Machine & USB-CDC JSON RPC Contract
// ============================================================================
enum class SystemState : uint8_t {
    IDLE = 0,
    HOMING,
    TARING,
    SCANNING,
    FAULT,
};

constexpr std::string_view to_string(SystemState state) noexcept {
    switch (state) {
        case SystemState::IDLE:     return "IDLE";
        case SystemState::HOMING:   return "HOMING";
        case SystemState::TARING:   return "TARING";
        case SystemState::SCANNING: return "SCANNING";
        case SystemState::FAULT:    return "FAULT";
    }
    return "FAULT";
}

enum class CommandType : uint8_t {
    HOME = 0,
    TARE,
    MOVE_TILT,
    MOVE_ROTATE,
    MOVE_Z,
    READ_SENSORS,
    SET_LED,
    STOP,
};

constexpr std::string_view to_string(CommandType cmd) noexcept {
    switch (cmd) {
        case CommandType::HOME:         return "HOME";
        case CommandType::TARE:         return "TARE";
        case CommandType::MOVE_TILT:    return "MOVE_TILT";
        case CommandType::MOVE_ROTATE:  return "MOVE_ROTATE";
        case CommandType::MOVE_Z:       return "MOVE_Z";
        case CommandType::READ_SENSORS: return "READ_SENSORS";
        case CommandType::SET_LED:      return "SET_LED";
        case CommandType::STOP:         return "STOP";
    }
    return "STOP";
}

enum class StatusCode : uint8_t {
    OK = 0,
    INVALID_COMMAND,
    OUT_OF_RANGE,
    NOT_HOMED,
    ENDSTOP_TRIGGERED,
    SENSOR_FAULT,
    BUSY,
    EMERGENCY_STOP,
};

constexpr std::string_view to_string(StatusCode code) noexcept {
    switch (code) {
        case StatusCode::OK:                return "OK";
        case StatusCode::INVALID_COMMAND:   return "INVALID_COMMAND";
        case StatusCode::OUT_OF_RANGE:      return "OUT_OF_RANGE";
        case StatusCode::NOT_HOMED:         return "NOT_HOMED";
        case StatusCode::ENDSTOP_TRIGGERED: return "ENDSTOP_TRIGGERED";
        case StatusCode::SENSOR_FAULT:      return "SENSOR_FAULT";
        case StatusCode::BUSY:              return "BUSY";
        case StatusCode::EMERGENCY_STOP:    return "EMERGENCY_STOP";
    }
    return "SENSOR_FAULT";
}

// Inbound JSON RPC command payload (deserialized from NDJSON line)
// Example: {"seq":1,"cmd":"MOVE_TILT","target_deg":15.0,"speed_deg_per_s":5.0}
struct RpcRequest {
    uint32_t seq_id = 0;
    CommandType cmd = CommandType::READ_SENSORS;
    float target_deg = 0.0f;       // Used by MOVE_TILT (0..40) and MOVE_ROTATE (-360..360)
    float target_mm = 0.0f;        // Used by MOVE_Z (0..120)
    float speed_deg_per_s = 10.0f; // Optional angular velocity limit
    float speed_mm_per_s = 20.0f;  // Optional Z-rail linear velocity limit
    int16_t led_brightness = 0;    // Used by SET_LED (valid 0..255; outside -> OUT_OF_RANGE)
    bool led_cross_pol = true;     // Cross-polarization illumination mode
};

// Synchronized sensor snapshot (Z-up right-handed frame, explicit units)
struct SensorSnapshot {
    float tilt_deg = 0.0f;                           // LSM6DSO IMU pitch angle [deg]
    float rotation_deg = 0.0f;                       // Turntable angle phi [deg]
    float z_mm = 0.0f;                               // Z-rail carriage height [mm]
    std::array<float, kLoadCellCount> load_cells_g = {0.0f, 0.0f, 0.0f}; // 3x HX711 [g]
    std::array<float, 3> mag_uT = {0.0f, 0.0f, 0.0f};                    // MMC5983MA [uT]
    std::array<float, 3> accel_mps2 = {0.0f, 0.0f, kGravityMps2};        // LSM6DSO [m/s^2]
    bool endstop_tilt_home = false;
    bool endstop_z_home = false;
    uint64_t timestamp_ms = 0;
};

// Outbound JSON RPC response payload (serialized to NDJSON line)
struct RpcResponse {
    uint32_t seq_id = 0;
    StatusCode status = StatusCode::OK;
    SystemState state = SystemState::IDLE;
    SensorSnapshot sensors{};
    std::string_view message = "ok";
};

}  // namespace twinforge::contract

#endif  // TWINFORGE_PROTOCOL_CONTRACT_H
