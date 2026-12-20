#include "sensors.h"

#include <algorithm>
#include <cmath>
#include <cstdint>

#ifdef ARDUINO
#include <Arduino.h>
#include <Wire.h>
#else
namespace {
constexpr uint8_t kGpioInput = 0x01;
constexpr uint8_t kGpioOutput = 0x03;
constexpr uint8_t kGpioLow = 0x0;

inline void pinMode(uint8_t, uint8_t) noexcept {}
inline void digitalWrite(uint8_t, uint8_t) noexcept {}
}  // namespace
#endif

namespace twinforge::sensors {

namespace {

#ifdef ARDUINO
constexpr uint8_t kPinModeOutput = OUTPUT;
constexpr uint8_t kPinModeInput = INPUT;
constexpr uint8_t kLevelHigh = HIGH;
constexpr uint8_t kLevelLow = LOW;
#else
constexpr uint8_t kPinModeOutput = kGpioOutput;
constexpr uint8_t kPinModeInput = kGpioInput;
constexpr uint8_t kLevelLow = kGpioLow;
#endif

constexpr float kRadToDeg = 57.29577951308232f;

}  // namespace

float raw_to_grams(int32_t raw_counts,
                   int32_t tare_offset,
                   float counts_per_gram) noexcept {
    if (!std::isfinite(counts_per_gram) || std::fabs(counts_per_gram) < 1e-6f) {
        return 0.0f;
    }
    const double delta = static_cast<double>(raw_counts) - static_cast<double>(tare_offset);
    return static_cast<float>(delta / static_cast<double>(counts_per_gram));
}

float accel_to_tilt_deg(float ax_mps2,
                        float ay_mps2,
                        float az_mps2) noexcept {
    if (!std::isfinite(ax_mps2) || !std::isfinite(ay_mps2) || !std::isfinite(az_mps2)) {
        return 0.0f;
    }
    const float denom = std::hypot(ay_mps2, az_mps2);
    if (denom < 1e-6f && std::fabs(ax_mps2) < 1e-6f) {
        return 0.0f;
    }
    const float angle_deg = std::atan2(ax_mps2, denom) * kRadToDeg;
    return std::clamp(angle_deg, -90.0f, 90.0f);
}

float compute_mmc5983ma_set_reset_uT(int32_t set_counts,
                                     int32_t reset_counts) noexcept {
    // B_counts = 0.5 * (B_set - B_reset) cancels bridge offset + null field.
    const double diff = static_cast<double>(set_counts) - static_cast<double>(reset_counts);
    const double b_counts = 0.5 * diff;
    return static_cast<float>(b_counts / static_cast<double>(kMmc5983CountsPerUt));
}

std::array<float, 3> compute_mmc5983ma_set_reset_uT(
    const std::array<int32_t, 3>& set_counts,
    const std::array<int32_t, 3>& reset_counts) noexcept {
    return {
        compute_mmc5983ma_set_reset_uT(set_counts[0], reset_counts[0]),
        compute_mmc5983ma_set_reset_uT(set_counts[1], reset_counts[1]),
        compute_mmc5983ma_set_reset_uT(set_counts[2], reset_counts[2]),
    };
}

void SensorHub::init() noexcept {
    using contract::Pinout;

    // 3x HX711 synchronized pins (common SCK idle LOW)
    pinMode(Pinout::kHx711Sck, kPinModeOutput);
    digitalWrite(Pinout::kHx711Sck, kLevelLow);
    pinMode(Pinout::kHx711Dout1, kPinModeInput);
    pinMode(Pinout::kHx711Dout2, kPinModeInput);
    pinMode(Pinout::kHx711Dout3, kPinModeInput);

    // WS2812B LED ring data pin
    pinMode(Pinout::kLedRingData, kPinModeOutput);
    digitalWrite(Pinout::kLedRingData, kLevelLow);

#ifdef ARDUINO
    // Dual independent I2C buses: Bus 0 = LSM6DSO IMU, Bus 1 = MMC5983MA Mag
    Wire.begin(Pinout::kI2c0ImuSda, Pinout::kI2c0ImuScl, 400000);
    Wire1.begin(Pinout::kI2c1MagSda, Pinout::kI2c1MagScl, 400000);
#endif
}

std::array<int32_t, contract::kLoadCellCount> SensorHub::read_hx711_raw_sync() noexcept {
#ifdef ARDUINO
    using contract::Pinout;
    // Wait for all 3 HX711 channels to assert DOUT LOW (data ready), bounded timeout.
    uint32_t wait_us = 0;
    constexpr uint32_t kMaxWaitUs = 200000;
    while ((digitalRead(Pinout::kHx711Dout1) == kLevelHigh ||
            digitalRead(Pinout::kHx711Dout2) == kLevelHigh ||
            digitalRead(Pinout::kHx711Dout3) == kLevelHigh) &&
           wait_us < kMaxWaitUs) {
        delayMicroseconds(100);
        wait_us += 100;
    }

    if (wait_us >= kMaxWaitUs) {
        // Channel failed to assert data-ready within 200 ms: return tare baseline instead of garbage
        return tare_offsets_;
    }

    std::array<uint32_t, contract::kLoadCellCount> raw = {0u, 0u, 0u};
    for (int bit = 0; bit < 24; ++bit) {
        noInterrupts();
        digitalWrite(Pinout::kHx711Sck, kLevelHigh);
        delayMicroseconds(1);
        raw[0] = (raw[0] << 1) | static_cast<uint32_t>(digitalRead(Pinout::kHx711Dout1) == kLevelHigh);
        raw[1] = (raw[1] << 1) | static_cast<uint32_t>(digitalRead(Pinout::kHx711Dout2) == kLevelHigh);
        raw[2] = (raw[2] << 1) | static_cast<uint32_t>(digitalRead(Pinout::kHx711Dout3) == kLevelHigh);
        digitalWrite(Pinout::kHx711Sck, kLevelLow);
        interrupts();
        delayMicroseconds(1);
    }

    // 25th pulse selects Channel A, Gain 128 for next conversion.
    digitalWrite(Pinout::kHx711Sck, kLevelHigh);
    delayMicroseconds(1);
    digitalWrite(Pinout::kHx711Sck, kLevelLow);
    delayMicroseconds(1);

    std::array<int32_t, contract::kLoadCellCount> signed_counts{};
    for (std::size_t i = 0; i < contract::kLoadCellCount; ++i) {
        // Sign-extend 24-bit two's complement to 32-bit int32_t
        if ((raw[i] & 0x00800000u) != 0u) {
            raw[i] |= 0xFF000000u;
        }
        signed_counts[i] = static_cast<int32_t>(raw[i]);
    }
    return signed_counts;
#else
    return sim_hx711_raw_;
#endif
}

void SensorHub::set_calibration(
    const std::array<float, contract::kLoadCellCount>& counts_per_gram) noexcept {
    for (std::size_t i = 0; i < contract::kLoadCellCount; ++i) {
        if (std::isfinite(counts_per_gram[i]) && std::fabs(counts_per_gram[i]) >= 1e-6f) {
            counts_per_gram_[i] = counts_per_gram[i];
        }
    }
}

void SensorHub::tare(std::size_t samples) noexcept {
    const std::size_t n = std::max<std::size_t>(1u, samples);
    std::array<int64_t, contract::kLoadCellCount> sums = {0, 0, 0};
    for (std::size_t s = 0; s < n; ++s) {
        const auto reading = read_hx711_raw_sync();
        for (std::size_t i = 0; i < contract::kLoadCellCount; ++i) {
            sums[i] += static_cast<int64_t>(reading[i]);
        }
    }
    for (std::size_t i = 0; i < contract::kLoadCellCount; ++i) {
        tare_offsets_[i] = static_cast<int32_t>(sums[i] / static_cast<int64_t>(n));
    }
    is_tared_ = true;
}

std::array<float, contract::kLoadCellCount> SensorHub::read_load_cells_g() noexcept {
    const auto raw = read_hx711_raw_sync();
    std::array<float, contract::kLoadCellCount> grams{};
    for (std::size_t i = 0; i < contract::kLoadCellCount; ++i) {
        grams[i] = raw_to_grams(raw[i], tare_offsets_[i], counts_per_gram_[i]);
    }
    return grams;
}

std::array<float, 3> SensorHub::read_accel_mps2() noexcept {
#ifdef ARDUINO
    // LSM6DSO I2C0 (0x6A): read 6 bytes starting at OUTX_L_A (0x28), +/-2g (0.061 mg/LSB)
    constexpr uint8_t kLsm6dsoAddr = 0x6A;
    constexpr uint8_t kOutXL = 0x28;
    constexpr float kLsbToMps2 = 0.000061f * 9.80665f;
    Wire.beginTransmission(kLsm6dsoAddr);
    Wire.write(kOutXL);
    if (Wire.endTransmission(false) == 0 && Wire.requestFrom(kLsm6dsoAddr, static_cast<uint8_t>(6)) == 6) {
        auto read_i16 = []() -> int16_t {
            const uint8_t lo = static_cast<uint8_t>(Wire.read());
            const uint8_t hi = static_cast<uint8_t>(Wire.read());
            return static_cast<int16_t>((static_cast<uint16_t>(hi) << 8) | lo);
        };
        const int16_t ax = read_i16();
        const int16_t ay = read_i16();
        const int16_t az = read_i16();
        return {ax * kLsbToMps2, ay * kLsbToMps2, az * kLsbToMps2};
    }
#endif
    return sim_accel_mps2_;
}

float SensorHub::read_imu_tilt_deg() noexcept {
    const auto a = read_accel_mps2();
    return accel_to_tilt_deg(a[0], a[1], a[2]);
}

std::array<float, 3> SensorHub::read_mag_uT() noexcept {
#ifdef ARDUINO
    // MMC5983MA I2C1 (0x30): SET -> TM_M -> read 18-bit XYZ -> RESET -> TM_M -> read 18-bit XYZ
    constexpr uint8_t kMmcAddr = 0x30;
    constexpr uint8_t kRegCtrl0 = 0x09;
    auto measure_phase = [&](uint8_t set_reset_cmd, std::array<int32_t, 3>& out_counts) -> bool {
        Wire1.beginTransmission(kMmcAddr);
        Wire1.write(kRegCtrl0);
        Wire1.write(set_reset_cmd);  // SET=0x08 or RESET=0x10
        if (Wire1.endTransmission() != 0) return false;
        delayMicroseconds(500);
        Wire1.beginTransmission(kMmcAddr);
        Wire1.write(kRegCtrl0);
        Wire1.write(static_cast<uint8_t>(0x01));  // TM_M trigger
        if (Wire1.endTransmission() != 0) return false;
        delayMicroseconds(9000);
        Wire1.beginTransmission(kMmcAddr);
        Wire1.write(static_cast<uint8_t>(0x00));
        if (Wire1.endTransmission(false) != 0 ||
            Wire1.requestFrom(kMmcAddr, static_cast<uint8_t>(7)) != 7) {
            return false;
        }
        uint8_t b[7];
        for (int i = 0; i < 7; ++i) b[i] = static_cast<uint8_t>(Wire1.read());
        const uint32_t x18 = (static_cast<uint32_t>(b[0]) << 10) | (static_cast<uint32_t>(b[1]) << 2) | ((b[6] >> 6) & 0x03u);
        const uint32_t y18 = (static_cast<uint32_t>(b[2]) << 10) | (static_cast<uint32_t>(b[3]) << 2) | ((b[6] >> 4) & 0x03u);
        const uint32_t z18 = (static_cast<uint32_t>(b[4]) << 10) | (static_cast<uint32_t>(b[5]) << 2) | ((b[6] >> 2) & 0x03u);
        out_counts = {
            static_cast<int32_t>(x18) - 131072,
            static_cast<int32_t>(y18) - 131072,
            static_cast<int32_t>(z18) - 131072,
        };
        return true;
    };
    std::array<int32_t, 3> set_c{};
    std::array<int32_t, 3> rst_c{};
    if (measure_phase(0x08u, set_c) && measure_phase(0x10u, rst_c)) {
        return compute_mmc5983ma_set_reset_uT(set_c, rst_c);
    }
#endif
    return compute_mmc5983ma_set_reset_uT(sim_mag_set_counts_, sim_mag_reset_counts_);
}

void SensorHub::set_led(uint8_t brightness, bool cross_pol) noexcept {
    led_brightness_ = brightness;
    led_cross_pol_ = cross_pol;
#ifdef ARDUINO
    // FastLED / WS2812B channel update on Pinout::kLedRingData
    digitalWrite(contract::Pinout::kLedRingData, brightness > 0 ? kLevelHigh : kLevelLow);
#endif
}

contract::SensorSnapshot SensorHub::sample_all(float tilt_deg,
                                               float rotation_deg,
                                               float z_mm,
                                               bool endstop_tilt_home,
                                               bool endstop_z_home,
                                               uint64_t timestamp_ms) noexcept {
    contract::SensorSnapshot snap{};
    snap.tilt_deg = tilt_deg;
    snap.rotation_deg = rotation_deg;
    snap.z_mm = z_mm;
    snap.load_cells_g = read_load_cells_g();
    snap.mag_uT = read_mag_uT();
    snap.accel_mps2 = read_accel_mps2();
    snap.endstop_tilt_home = endstop_tilt_home;
    snap.endstop_z_home = endstop_z_home;
    snap.timestamp_ms = timestamp_ms;
    return snap;
}

void SensorHub::set_simulated_hx711_raw(
    const std::array<int32_t, contract::kLoadCellCount>& raw) noexcept {
    sim_hx711_raw_ = raw;
}

void SensorHub::set_simulated_accel_mps2(const std::array<float, 3>& accel_mps2) noexcept {
    sim_accel_mps2_ = accel_mps2;
}

void SensorHub::set_simulated_mag_set_reset(
    const std::array<int32_t, 3>& set_counts,
    const std::array<int32_t, 3>& reset_counts) noexcept {
    sim_mag_set_counts_ = set_counts;
    sim_mag_reset_counts_ = reset_counts;
}

}  // namespace twinforge::sensors
