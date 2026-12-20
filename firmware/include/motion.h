#ifndef TWINFORGE_MOTION_H
#define TWINFORGE_MOTION_H

#include <cstdint>

#include "protocol_contract.h"

namespace twinforge::motion {

// ============================================================================
// Mechanical Constants (TMC2209 1/16 microstepping, NEMA17 200 full steps/rev)
// ============================================================================
// Turntable: 200 * 16 * 4:1 belt reduction / 360 deg = 35.555556 steps/deg
inline constexpr float kStepsPerDegRotate = 3200.0f * 4.0f / 360.0f;
// Worm-gear tilt: 200 * 16 * 20:1 reduction / 360 deg = 177.777778 steps/deg
inline constexpr float kStepsPerDegTilt = 3200.0f * 20.0f / 360.0f;
// Z-rail T8 leadscrew (8 mm lead): 200 * 16 / 8 mm = 400.0 steps/mm
inline constexpr float kStepsPerMmZ = 3200.0f / 8.0f;

// Default motion dynamics
inline constexpr float kDefaultTiltSpeedDegPerS = 10.0f;
inline constexpr float kDefaultRotateSpeedDegPerS = 30.0f;
inline constexpr float kDefaultZSpeedMmPerS = 20.0f;
inline constexpr float kDefaultAccelSps2 = 4000.0f;
inline constexpr int32_t kMaxHomingSteps = 100000;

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
    contract::StatusCode home_all() noexcept;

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

    // Immediately disables all TMC2209 motor coils (ENABLE = HIGH) and clears is_homed.
    void emergency_stop() noexcept;

    [[nodiscard]] bool is_homed() const noexcept { return is_homed_; }
    [[nodiscard]] bool steppers_enabled() const noexcept { return steppers_enabled_; }
    [[nodiscard]] float tilt_deg() const noexcept { return tilt_deg_; }
    [[nodiscard]] float rotation_deg() const noexcept { return rotation_deg_; }
    [[nodiscard]] float z_mm() const noexcept { return z_mm_; }
    [[nodiscard]] bool endstop_tilt_home() const noexcept { return endstop_tilt_home_; }
    [[nodiscard]] bool endstop_z_home() const noexcept { return endstop_z_home_; }
    [[nodiscard]] const TrapezoidProfile& last_profile() const noexcept { return last_profile_; }
    [[nodiscard]] int64_t total_steps_executed() const noexcept { return total_steps_executed_; }

private:
    void enable_steppers() noexcept;
    void disable_steppers() noexcept;
    void execute_profile(uint8_t step_pin,
                         uint8_t dir_pin,
                         const TrapezoidProfile& profile) noexcept;

    bool is_homed_ = false;
    bool steppers_enabled_ = false;
    float tilt_deg_ = 0.0f;
    float rotation_deg_ = 0.0f;
    float z_mm_ = 0.0f;
    bool endstop_tilt_home_ = false;
    bool endstop_z_home_ = false;
    TrapezoidProfile last_profile_{};
    int64_t total_steps_executed_ = 0;
};

}  // namespace twinforge::motion

#endif  // TWINFORGE_MOTION_H
