#ifndef TWINFORGE_MOTION_H
#define TWINFORGE_MOTION_H

#include <cstdint>

#include "protocol_contract.h"

namespace twinforge::motion {

// ============================================================================
// Mechanical Constants (TMC2209 1/16 microstepping, NEMA17 200 full steps/rev)
// ============================================================================
// Turntable (1:1 direct-drive 5 mm flanged shaft coupler): 3200 / 360 deg = 8.888889 steps/deg
inline constexpr float kStepsPerDegRotate = 3200.0f / 360.0f;
// Tilt axis (3:1 GT2 belt: 20T motor pulley -> 60T shaft pulley, GT2-200mm belt):
// 3200 * 3 / 360 deg = 26.666667 steps/deg
inline constexpr float kStepsPerDegTilt = 3200.0f * 3.0f / 360.0f;
// Z-rail T8 leadscrew (8 mm lead, 4-start): 3200 / 8 mm = 400.0 steps/mm
inline constexpr float kStepsPerMmZ = 3200.0f / 8.0f;

// Default motion dynamics & safe physical speed caps
inline constexpr float kDefaultTiltSpeedDegPerS = 10.0f;
inline constexpr float kDefaultRotateSpeedDegPerS = 30.0f;
inline constexpr float kDefaultZSpeedMmPerS = 20.0f;
inline constexpr float kMaxTiltSpeedDegPerS = 30.0f;
inline constexpr float kMaxRotateSpeedDegPerS = 180.0f;
inline constexpr float kMaxZSpeedMmPerS = 40.0f;
inline constexpr float kDefaultAccelSps2 = 4000.0f;
inline constexpr int32_t kMaxTiltHomingSteps = static_cast<int32_t>(contract::kMaxTiltDeg * kStepsPerDegTilt);
inline constexpr int32_t kMaxZHomingSteps = static_cast<int32_t>(contract::kMaxZMm * kStepsPerMmZ);
inline constexpr int32_t kMaxHomingSteps = kMaxZHomingSteps;
// Cold-start safe homing pulse half-periods [us]:
//   Tilt: 1000 us half-period = 500 steps/s = 18.75 deg/s (<= kMaxTiltSpeedDegPerS)
//   Z:    ramped from 600 us (2.08 mm/s cold-start) down to 125 us (10.0 mm/s cruise over 1000 steps)
//         so full 120 mm Z-homing takes ~12.5 s of pulse time (well below 35 s backend HOME timeout!)
inline constexpr uint32_t kHomingTiltHalfPeriodUs = 1000u;
inline constexpr uint32_t kHomingZStartHalfPeriodUs = 600u;
inline constexpr uint32_t kHomingZRunHalfPeriodUs = 125u;
inline constexpr int32_t kHomingZRampSteps = 1000;
inline constexpr uint32_t kHomingZHalfPeriodUs = kHomingZRunHalfPeriodUs;

// Computes cold-start ramped half-period [us] for Z-rail homing step `step_index`.
[[nodiscard]] uint32_t compute_z_homing_half_period_us(int32_t step_index) noexcept;

struct TrapezoidProfile {
    int32_t total_steps = 0;
    int32_t accel_steps = 0;
    int32_t cruise_steps = 0;
    int32_t decel_steps = 0;
    int8_t direction = 0;  // +1 forward, -1 reverse, 0 stationary
    float peak_rate_sps = 0.0f;
    float estimated_duration_s = 0.0f;
};

// Plans a symmetric trapezoidal (or triangular when short) velocity profile.
// Safe for steps == 0, negative steps, and non-positive speed/accel inputs.
TrapezoidProfile plan_trapezoid_profile(int32_t steps,
                                        float max_speed_sps,
                                        float accel_sps2) noexcept;

class MotionController {
public:
    MotionController() = default;

    // Configures stepper STEP/DIR/ENABLE and endstop GPIOs.
    // Drives ENABLE HIGH (inactive) BEFORE setting pinMode OUTPUT (glitch-free).
    void init_gpio() noexcept;

    // Homes tilt and Z-rail axes against mechanical endstops and zeroes rotation.
    contract::StatusCode home_all(int32_t tilt_search_steps = kMaxTiltHomingSteps) noexcept;

    // Bounded axis moves (require is_homed() == true).
    contract::StatusCode move_tilt_deg(
        float target_deg,
        float speed_deg_per_s = kDefaultTiltSpeedDegPerS) noexcept;
    contract::StatusCode move_rotate_deg(
        float target_deg,
        float speed_deg_per_s = kDefaultRotateSpeedDegPerS) noexcept;
    contract::StatusCode move_z_mm(
        float target_mm,
        float speed_mm_per_s = kDefaultZSpeedMmPerS) noexcept;

    // Polled at every step boundary and within slow pulse periods.
    using AbortCheckFn = bool (*)() noexcept;
    void set_abort_check(AbortCheckFn fn) noexcept { abort_check_ = fn; }

    // Immediately disables all TMC2209 motor coils (ENABLE = HIGH) and clears is_homed.
    void emergency_stop() noexcept;

    [[nodiscard]] bool is_homed() const noexcept { return is_homed_; }
    [[nodiscard]] bool steppers_enabled() const noexcept { return steppers_enabled_; }
    [[nodiscard]] float tilt_deg() const noexcept { return tilt_deg_; }
    [[nodiscard]] float rotation_deg() const noexcept { return rotation_deg_; }
    [[nodiscard]] float z_mm() const noexcept { return z_mm_; }
    [[nodiscard]] bool endstop_tilt_home() const noexcept { return endstop_tilt_home_; }
    [[nodiscard]] bool endstop_z_home() const noexcept { return endstop_z_home_; }
    // Live hardware pin read on ARDUINO (active-low); falls back to cached state on host tests.
    [[nodiscard]] bool read_endstop_tilt_home() const noexcept;
    [[nodiscard]] bool read_endstop_z_home() const noexcept;
    [[nodiscard]] const TrapezoidProfile& last_profile() const noexcept { return last_profile_; }
    [[nodiscard]] int64_t total_steps_executed() const noexcept { return total_steps_executed_; }

private:
    void enable_steppers() noexcept;
    void disable_steppers() noexcept;
    [[nodiscard]] bool abort_requested() const noexcept {
        return abort_check_ != nullptr && abort_check_();
    }
#ifdef ARDUINO
    [[nodiscard]] bool pulse_step(uint8_t pin, uint32_t half_us) const noexcept;
#endif
    [[nodiscard]] contract::StatusCode execute_profile(uint8_t step_pin,
                                                       uint8_t dir_pin,
                                                       const TrapezoidProfile& profile) noexcept;

    bool is_homed_ = false;
    bool steppers_enabled_ = false;
    int32_t tilt_steps_ = 0;
    int32_t rotate_steps_ = 0;
    int32_t z_steps_ = 0;
    float tilt_deg_ = 0.0f;
    float rotation_deg_ = 0.0f;
    float z_mm_ = 0.0f;
    bool endstop_tilt_home_ = false;
    bool endstop_z_home_ = false;
    TrapezoidProfile last_profile_{};
    int64_t total_steps_executed_ = 0;
    AbortCheckFn abort_check_ = nullptr;
};

}  // namespace twinforge::motion

#endif  // TWINFORGE_MOTION_H
