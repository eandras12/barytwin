#include "sensors.h"

#include <algorithm>
#include <cmath>
#include <cstdint>

#ifdef ARDUINO
#include <Arduino.h>
#include <Wire.h>
#if __has_include(<FastLED.h>)
#include <FastLED.h>
#define BARYTWIN_USE_FASTLED 1
#else
#define BARYTWIN_USE_FASTLED 0
#endif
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

#ifdef ARDUINO
#if BARYTWIN_USE_FASTLED
CRGB g_led_ring[twinforge::sensors::kLedRingPixelCount];
#elif defined(ESP32) && (!defined(ESP_ARDUINO_VERSION_MAJOR) || (ESP_ARDUINO_VERSION_MAJOR < 3))
rmt_obj_t* g_rmt_led = nullptr;
#endif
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

std::array<float, 3> unpack_lsm6dso_accel_mps2(const uint8_t raw[6]) noexcept {
    constexpr float kLsbToMps2 = 0.000061f * contract::kGravityMps2;
    auto le_i16 = [&](int idx) -> int16_t {
        return static_cast<int16_t>(
            (static_cast<uint16_t>(raw[idx + 1]) << 8) | static_cast<uint16_t>(raw[idx]));
    };
    return {le_i16(0) * kLsbToMps2, le_i16(2) * kLsbToMps2, le_i16(4) * kLsbToMps2};
}

std::array<float, 3> unpack_mpu6050_accel_mps2(const uint8_t raw[6]) noexcept {
    constexpr float kLsbToMps2 = contract::kGravityMps2 / 16384.0f;
    auto be_i16 = [&](int idx) -> int16_t {
        return static_cast<int16_t>(
            (static_cast<uint16_t>(raw[idx]) << 8) | static_cast<uint16_t>(raw[idx + 1]));
    };
    return {be_i16(0) * kLsbToMps2, be_i16(2) * kLsbToMps2, be_i16(4) * kLsbToMps2};
}

std::array<uint8_t, 3> encode_ws2812b_grb(uint8_t brightness, bool cross_pol) noexcept {
    // Cross-polarized illumination uses neutral cool-white for balanced RGB photogrammetry;
    // non-cross-pol preview mode uses slightly warmer white at identical luminance ceiling.
    const uint8_t g = brightness;
    const uint8_t r = brightness;
    const uint8_t b = cross_pol ? brightness : static_cast<uint8_t>((static_cast<uint16_t>(brightness) * 204u) / 255u);
    return {g, r, b};
}

void SensorHub::init() noexcept {
    using contract::Pinout;

    is_tared_ = false;
    tare_offsets_ = {};
    last_hx711_ok_ = last_imu_ok_ = last_mag_ok_ = false;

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
    // Dual independent I2C buses at noise-immune 100 kHz with 50 ms recovery timeout
    // (protects 35-45 cm moving jumper cables next to 12 V NEMA17 stepper leads from EMI NACKs/lockups)
    Wire.begin(Pinout::kI2c0ImuSda, Pinout::kI2c0ImuScl, 100000);
    Wire.setTimeOut(50);
    Wire1.begin(Pinout::kI2c1MagSda, Pinout::kI2c1MagScl, 100000);
    Wire1.setTimeOut(50);

    // Auto-detect IMU on I2C0: SparkFun/generic LSM6DSO (0x6B/0x6A) or budget MPU6050 (0x68/0x69)
    auto read_reg8 = [](uint8_t addr, uint8_t reg, uint8_t& val) -> bool {
        Wire.beginTransmission(addr);
        Wire.write(reg);
        if (Wire.endTransmission(false) != 0 || Wire.requestFrom(addr, static_cast<uint8_t>(1)) != 1) {
            return false;
        }
        val = static_cast<uint8_t>(Wire.read());
        return true;
    };
    imu_configured_ = true;
    uint8_t who = 0;
    if (read_reg8(kLsm6dsoI2cAddrSparkFun, kLsm6dsoRegWhoAmI, who) && who == kLsm6dsoWhoAmIVal) {
        imu_chip_ = ImuChipType::LSM6DSO;
        lsm6dso_addr_ = kLsm6dsoI2cAddrSparkFun;
    } else if (read_reg8(kLsm6dsoI2cAddrAlt, kLsm6dsoRegWhoAmI, who) && who == kLsm6dsoWhoAmIVal) {
        imu_chip_ = ImuChipType::LSM6DSO;
        lsm6dso_addr_ = kLsm6dsoI2cAddrAlt;
    } else if (read_reg8(kMpu6050I2cAddrPrimary, kMpu6050RegWhoAmI, who) &&
               (who == kMpu6050WhoAmIVal || who == 0x70 || who == 0x71)) {
        imu_chip_ = ImuChipType::MPU6050;
        lsm6dso_addr_ = kMpu6050I2cAddrPrimary;
    } else if (read_reg8(kMpu6050I2cAddrAlt, kMpu6050RegWhoAmI, who) &&
               (who == kMpu6050WhoAmIVal || who == 0x70 || who == 0x71)) {
        imu_chip_ = ImuChipType::MPU6050;
        lsm6dso_addr_ = kMpu6050I2cAddrAlt;
    } else {
        imu_configured_ = false;
    }

    if (imu_configured_ && imu_chip_ == ImuChipType::LSM6DSO) {
        // Wake LSM6DSO accelerometer from power-down (BDU=1, IF_INC=1, ODR=104Hz, +/-2g)
        Wire.beginTransmission(lsm6dso_addr_);
        Wire.write(kLsm6dsoRegCtrl3C);
        Wire.write(kLsm6dsoCtrl3CBduIfInc);
        if (Wire.endTransmission() != 0) imu_configured_ = false;

        Wire.beginTransmission(lsm6dso_addr_);
        Wire.write(kLsm6dsoRegCtrl1Xl);
        Wire.write(kLsm6dsoCtrl1Xl104Hz2g);
        if (Wire.endTransmission() != 0) imu_configured_ = false;
    } else if (imu_configured_) {
        // Wake MPU6050 from sleep mode (PWR_MGMT_1 = 0x00, default +/-2g accel)
        Wire.beginTransmission(lsm6dso_addr_);
        Wire.write(kMpu6050RegPwrMgmt1);
        Wire.write(static_cast<uint8_t>(0x00));
        if (Wire.endTransmission() != 0) imu_configured_ = false;
    }

#if BARYTWIN_USE_FASTLED
    FastLED.addLeds<WS2812B, Pinout::kLedRingData, GRB>(g_led_ring, kLedRingPixelCount);
    FastLED.clear(true);
#elif defined(ESP32) && defined(ESP_ARDUINO_VERSION_MAJOR) && (ESP_ARDUINO_VERSION_MAJOR >= 3)
    // ESP32 Arduino Core 3.x hardware RMT peripheral (10 MHz tick = 100 ns)
    rmtInit(Pinout::kLedRingData, RMT_TX_MODE, RMT_MEM_NUM_BLOCKS_1, 10000000);
#elif defined(ESP32)
    // ESP32 Arduino Core 2.x (e.g., PlatformIO espressif32 @ 6.9.0) hardware RMT API
    g_rmt_led = rmtInit(Pinout::kLedRingData, RMT_TX_MODE, RMT_MEM_64);
    if (g_rmt_led != nullptr) {
        rmtSetTick(g_rmt_led, 100.0f);
    }
#endif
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
        // Channel failed to assert data-ready within 200 ms: flag fault & return tare baseline safely
        last_hx711_ok_ = false;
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

    // 25th pulse selects Channel A, Gain 128 for next conversion (interrupt-guarded <60 us).
    noInterrupts();
    digitalWrite(Pinout::kHx711Sck, kLevelHigh);
    delayMicroseconds(1);
    digitalWrite(Pinout::kHx711Sck, kLevelLow);
    interrupts();
    delayMicroseconds(1);

    // A stuck-low DOUT also looks ready before clocking. Confirm all
    // converters released DOUT after the gain pulse.
    if (!digitalRead(Pinout::kHx711Dout1) || !digitalRead(Pinout::kHx711Dout2) ||
        !digitalRead(Pinout::kHx711Dout3)) {
        last_hx711_ok_ = false;
        return {};
    }
    std::array<int32_t, contract::kLoadCellCount> signed_counts{};
    for (std::size_t i = 0; i < contract::kLoadCellCount; ++i) {
        // Sign-extend 24-bit two's complement to 32-bit int32_t
        if ((raw[i] & 0x00800000u) != 0u) {
            raw[i] |= 0xFF000000u;
        }
        signed_counts[i] = static_cast<int32_t>(raw[i]);
    }
#else
    const auto signed_counts = sim_hx711_raw_;
#endif
    last_hx711_ok_ = std::all_of(signed_counts.begin(), signed_counts.end(),
        [](int32_t v) { return v > -8388608 && v < 8388607; });
    return signed_counts;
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
    is_tared_ = false;
    if (samples == 0) return;
    const auto n = samples;
    std::array<int64_t, contract::kLoadCellCount> sums = {0, 0, 0};
    for (std::size_t s = 0; s < n; ++s) {
        const auto reading = read_hx711_raw_sync();
        if (!last_hx711_ok_) return;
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
    last_imu_ok_ = false;
    if (!imu_configured_) return {};
    // Read 6 accel bytes from auto-detected IMU (LSM6DSO 0x28 LE or MPU6050 0x3B BE)
    const uint8_t reg = (imu_chip_ == ImuChipType::LSM6DSO)
                            ? static_cast<uint8_t>(0x28)
                            : kMpu6050RegAccelXoutH;
    Wire.beginTransmission(lsm6dso_addr_);
    Wire.write(reg);
    if (Wire.endTransmission(false) == 0 && Wire.requestFrom(lsm6dso_addr_, static_cast<uint8_t>(6)) == 6) {
        uint8_t raw[6];
        for (auto& byte : raw) {
            const int value = Wire.read();
            if (value < 0) return {};
            byte = static_cast<uint8_t>(value);
        }
        last_imu_ok_ = true;
        return (imu_chip_ == ImuChipType::LSM6DSO)
                   ? unpack_lsm6dso_accel_mps2(raw)
                   : unpack_mpu6050_accel_mps2(raw);
    }
    return {};
#else
    last_imu_ok_ = true;
    return sim_accel_mps2_;
#endif
}

float SensorHub::read_imu_tilt_deg() noexcept {
    const auto a = read_accel_mps2();
    return accel_to_tilt_deg(a[0], a[1], a[2]);
}

std::array<float, 3> SensorHub::read_mag_uT() noexcept {
#ifdef ARDUINO
    // MMC5983MA I2C1 (0x30): SET -> TM_M -> read 18-bit XYZ -> RESET -> TM_M -> read 18-bit XYZ
    last_mag_ok_ = false;
    constexpr uint8_t kMmcAddr = kMmc5983maI2cAddr;
    constexpr uint8_t kStatus = 0x08;
    constexpr uint8_t kMeasDone = 0x01;
    constexpr uint8_t kRegCtrl0 = 0x09;
    auto measure_phase = [&](uint8_t set_reset_cmd, std::array<int32_t, 3>& out_counts) -> bool {
        Wire1.beginTransmission(kMmcAddr);
        Wire1.write(kRegCtrl0);
        Wire1.write(set_reset_cmd);  // SET=0x08 or RESET=0x10
        if (Wire1.endTransmission() != 0) return false;
        delayMicroseconds(1000);
        // Clear any previous completion before starting this conversion.
        Wire1.beginTransmission(kMmcAddr);
        Wire1.write(kStatus);
        Wire1.write(kMeasDone);
        if (Wire1.endTransmission() != 0) return false;
        Wire1.beginTransmission(kMmcAddr);
        Wire1.write(kRegCtrl0);
        Wire1.write(static_cast<uint8_t>(0x01));  // TM_M trigger
        if (Wire1.endTransmission() != 0) return false;
        // MEMSIC MMC5983MA Rev A, pp. 14,17: poll Meas_M_Done.
        for (int attempt = 0; ; ++attempt) {
            if (attempt == 20) return false;
            delayMicroseconds(1000);
            Wire1.beginTransmission(kMmcAddr);
            Wire1.write(kStatus);
            if (Wire1.endTransmission(false) != 0 ||
                Wire1.requestFrom(kMmcAddr, static_cast<uint8_t>(1)) != 1) return false;
            const int status = Wire1.read();
            if (status < 0 || status == 0xff) return false;
            if (status & kMeasDone) break;
        }
        Wire1.beginTransmission(kMmcAddr);
        Wire1.write(static_cast<uint8_t>(0x00));
        if (Wire1.endTransmission(false) != 0 ||
            Wire1.requestFrom(kMmcAddr, static_cast<uint8_t>(7)) != 7) {
            return false;
        }
        uint8_t b[7];
        for (auto& byte : b) {
            const int value = Wire1.read();
            if (value < 0) return false;
            byte = static_cast<uint8_t>(value);
        }
        const uint32_t x18 = (static_cast<uint32_t>(b[0]) << 10) | (static_cast<uint32_t>(b[1]) << 2) | ((b[6] >> 6) & 0x03u);
        const uint32_t y18 = (static_cast<uint32_t>(b[2]) << 10) | (static_cast<uint32_t>(b[3]) << 2) | ((b[6] >> 4) & 0x03u);
        const uint32_t z18 = (static_cast<uint32_t>(b[4]) << 10) | (static_cast<uint32_t>(b[5]) << 2) | ((b[6] >> 2) & 0x03u);
        for (auto v : {x18, y18, z18}) {
            if (v == 0 || v == 0x3ffffu) return false;  // 18-bit saturation
        }
        out_counts = {
            static_cast<int32_t>(x18) - 131072,
            static_cast<int32_t>(y18) - 131072,
            static_cast<int32_t>(z18) - 131072,
        };
        return true;
    };
    std::array<int32_t, 3> set_c{};
    std::array<int32_t, 3> rst_c{};
    last_mag_ok_ = measure_phase(0x08u, set_c) && measure_phase(0x10u, rst_c);
    if (!last_mag_ok_) return {};
    return compute_mmc5983ma_set_reset_uT(set_c, rst_c);
#else
    last_mag_ok_ = true;
    for (std::size_t i = 0; i < 3; ++i) {
        const auto a = sim_mag_set_counts_[i], b = sim_mag_reset_counts_[i];
        if (a <= 0 || a >= 0x3ffff || b <= 0 || b >= 0x3ffff) last_mag_ok_ = false;
    }
    return compute_mmc5983ma_set_reset_uT(sim_mag_set_counts_, sim_mag_reset_counts_);
#endif
}

void SensorHub::set_led(uint8_t brightness, bool cross_pol) noexcept {
    led_brightness_ = brightness;
    led_cross_pol_ = cross_pol;
#ifdef ARDUINO
    const auto grb = encode_ws2812b_grb(brightness, cross_pol);
#if BARYTWIN_USE_FASTLED
    // FastLED expects RGB ordering (color order GRB is handled by template parameter)
    const CRGB color(grb[1], grb[0], grb[2]);
    for (std::size_t p = 0; p < kLedRingPixelCount; ++p) {
        g_led_ring[p] = color;
    }
    FastLED.show();
#elif defined(ESP32)
    // Hardware RMT 800 kHz WS2812B bitstream (100 ns/tick):
    //   '0' bit: 0.4 us HIGH (4 ticks), 0.8 us LOW (8 ticks)
    //   '1' bit: 0.8 us HIGH (8 ticks), 0.5 us LOW (5 ticks)
    rmt_data_t symbols[kLedRingPixelCount * 24];
    std::size_t idx = 0;
    for (std::size_t p = 0; p < kLedRingPixelCount; ++p) {
        for (int ch = 0; ch < 3; ++ch) {
            const uint8_t byte_val = grb[static_cast<std::size_t>(ch)];
            for (int bit = 7; bit >= 0; --bit) {
                const bool one = ((byte_val >> bit) & 0x01u) != 0u;
                symbols[idx].level0 = 1;
                symbols[idx].duration0 = one ? 8 : 4;
                symbols[idx].level1 = 0;
                symbols[idx].duration1 = one ? 5 : 8;
                ++idx;
            }
        }
    }
#if defined(ESP_ARDUINO_VERSION_MAJOR) && (ESP_ARDUINO_VERSION_MAJOR >= 3)
    rmtWrite(contract::Pinout::kLedRingData, symbols, idx, RMT_WAIT_FOR_EVER);
#else
    if (g_rmt_led != nullptr) {
        rmtWriteBlocking(g_rmt_led, symbols, idx);
    }
#endif
#else
    (void)grb;
    digitalWrite(contract::Pinout::kLedRingData, brightness > 0 ? kLevelHigh : kLevelLow);
#endif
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
    const auto& a = snap.accel_mps2;
    const float norm2 = a[0]*a[0] + a[1]*a[1] + a[2]*a[2];
    // Pitch alone cannot detect sideways roll, even with a perfect 1 g reading.
    constexpr float g2 = contract::kGravityMps2 * contract::kGravityMps2;
    constexpr float max_roll_deg = 2.0f;
    last_imu_ok_ = last_imu_ok_ && a[2] > 0 && norm2 >= 0.64f*g2 && norm2 <= 1.44f*g2 &&
                   std::fabs(std::atan2(a[1], a[2]) * kRadToDeg) <= max_roll_deg;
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
