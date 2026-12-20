#ifndef TWINFORGE_SENSORS_H
#define TWINFORGE_SENSORS_H

#include <array>
#include <cstddef>
#include <cstdint>

#include "protocol_contract.h"

namespace twinforge::sensors {

// ============================================================================
// Sensor Conversion Constants
// ============================================================================
// HX711 24-bit ADC with 1 kg load cell @ 128x gain (nominal counts per gram)
inline constexpr float kDefaultHx711CountsPerGram = 420.0f;

// MMC5983MA 18-bit magnetometer sensitivity:
// 16384 counts / Gauss, and 1 Gauss = 100 uT -> 163.84 counts / uT
inline constexpr float kMmc5983CountsPerGauss = 16384.0f;
inline constexpr float kMmc5983CountsPerUt = 163.84f;

// I2C 7-bit addresses (for ARDUINO Wire / Wire1 builds)
inline constexpr uint8_t kLsm6dsoI2cAddr = 0x6A;
inline constexpr uint8_t kMmc5983maI2cAddr = 0x30;

// ============================================================================
// Pure Calibration & Physics Conversion Functions
// ============================================================================

// Converts a raw 24-bit signed HX711 reading to grams using tare offset and scale.
[[nodiscard]] float raw_to_grams(int32_t raw_counts,
                                 int32_t tare_offset,
                                 float counts_per_gram) noexcept;

// Computes table tilt angle [deg] from LSM6DSO 3-axis acceleration [m/s^2]
// in the Z-up right-handed frame using atan2 with safe clamping to [-90, 90] deg.
[[nodiscard]] float accel_to_tilt_deg(float ax_mps2,
                                      float ay_mps2,
                                      float az_mps2) noexcept;

// Computes magnetic field [uT] from a pair of MMC5983MA SET and RESET 18-bit
// readings: B_uT = 0.5 * (set_counts - reset_counts) / 163.84.
// Cancels constant bridge offset and temperature drift completely.
[[nodiscard]] float compute_mmc5983ma_set_reset_uT(int32_t set_counts,
                                                   int32_t reset_counts) noexcept;

[[nodiscard]] std::array<float, 3> compute_mmc5983ma_set_reset_uT(
    const std::array<int32_t, 3>& set_counts,
    const std::array<int32_t, 3>& reset_counts) noexcept;

// ============================================================================
// SensorHub: Synchronized 3x HX711 + LSM6DSO + MMC5983MA + WS2812B LED Ring
// ============================================================================
class SensorHub {
public:
    SensorHub() = default;

    // Initializes HX711 GPIOs, I2C0 (LSM6DSO), I2C1 (MMC5983MA), and WS2812B pin.
    void init() noexcept;

    // Synchronized 24-bit read across all 3 HX711 channels sharing kHx711Sck.
    [[nodiscard]] std::array<int32_t, contract::kLoadCellCount> read_hx711_raw_sync() noexcept;

    // Sets per-channel counts/gram calibration factors.
    void set_calibration(const std::array<float, contract::kLoadCellCount>& counts_per_gram) noexcept;

    // Averages `samples` synchronized reads and stores per-channel tare offsets.
    void tare(std::size_t samples = 8) noexcept;

    // Reads calibrated mass [g] for each of the 3 load cells.
    [[nodiscard]] std::array<float, contract::kLoadCellCount> read_load_cells_g() noexcept;

    // Reads LSM6DSO 3-axis accelerometer [m/s^2] and derived tilt [deg].
    [[nodiscard]] std::array<float, 3> read_accel_mps2() noexcept;
    [[nodiscard]] float read_imu_tilt_deg() noexcept;

    // Reads MMC5983MA magnetic field [uT] using SET/RESET degaussing cycle.
    [[nodiscard]] std::array<float, 3> read_mag_uT() noexcept;

    // Controls WS2812B cross-polarized illumination ring.
    void set_led(uint8_t brightness, bool cross_pol) noexcept;

    // Populates a complete synchronized SensorSnapshot.
    [[nodiscard]] contract::SensorSnapshot sample_all(float tilt_deg,
                                                      float rotation_deg,
                                                      float z_mm,
                                                      bool endstop_tilt_home,
                                                      bool endstop_z_home,
                                                      uint64_t timestamp_ms) noexcept;

    // Deterministic host-side simulation injectors (used in unit tests).
    void set_simulated_hx711_raw(
        const std::array<int32_t, contract::kLoadCellCount>& raw) noexcept;
    void set_simulated_accel_mps2(const std::array<float, 3>& accel_mps2) noexcept;
    void set_simulated_mag_set_reset(const std::array<int32_t, 3>& set_counts,
                                     const std::array<int32_t, 3>& reset_counts) noexcept;

    [[nodiscard]] bool is_tared() const noexcept { return is_tared_; }
    [[nodiscard]] uint8_t led_brightness() const noexcept { return led_brightness_; }
    [[nodiscard]] bool led_cross_pol() const noexcept { return led_cross_pol_; }
    [[nodiscard]] const std::array<int32_t, contract::kLoadCellCount>& tare_offsets()
        const noexcept {
        return tare_offsets_;
    }

private:
    std::array<int32_t, contract::kLoadCellCount> tare_offsets_ = {0, 0, 0};
    std::array<float, contract::kLoadCellCount> counts_per_gram_ = {
        kDefaultHx711CountsPerGram,
        kDefaultHx711CountsPerGram,
        kDefaultHx711CountsPerGram,
    };
    bool is_tared_ = false;
    uint8_t led_brightness_ = 0;
    bool led_cross_pol_ = true;

    // Host simulation backing state (also safe defaults before first I2C read)
    std::array<int32_t, contract::kLoadCellCount> sim_hx711_raw_ = {0, 0, 0};
    std::array<float, 3> sim_accel_mps2_ = {0.0f, 0.0f, contract::kGravityMps2};
    std::array<int32_t, 3> sim_mag_set_counts_ = {131072, 131072, 131072};
    std::array<int32_t, 3> sim_mag_reset_counts_ = {131072, 131072, 131072};
};

}  // namespace twinforge::sensors

#endif  // TWINFORGE_SENSORS_H
