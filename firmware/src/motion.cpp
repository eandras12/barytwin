#include "motion.h"

#include <algorithm>
#include <cmath>
#include <cstdint>

#ifdef ARDUINO
#include <Arduino.h>
#else
namespace {
constexpr uint8_t kGpioInputPullup = 0x05;
constexpr uint8_t kGpioOutput = 0x03;
constexpr uint8_t kGpioHigh = 0x1;
constexpr uint8_t kGpioLow = 0x0;

inline void pinMode(uint8_t, uint8_t) noexcept {}
inline void digitalWrite(uint8_t, uint8_t) noexcept {}
}  // namespace
#endif

namespace twinforge::motion {

namespace {

#ifdef ARDUINO
constexpr uint8_t kPinModeOutput = OUTPUT;
constexpr uint8_t kPinModeInputPullup = INPUT_PULLUP;
constexpr uint8_t kLevelHigh = HIGH;
constexpr uint8_t kLevelLow = LOW;
#else
constexpr uint8_t kPinModeOutput = kGpioOutput;
constexpr uint8_t kPinModeInputPullup = kGpioInputPullup;
constexpr uint8_t kLevelHigh = kGpioHigh;
constexpr uint8_t kLevelLow = kGpioLow;
#endif

constexpr float kHomeEpsilon = 1e-4f;

}  // namespace

uint32_t compute_z_homing_half_period_us(int32_t step_index) noexcept {
    if (step_index <= 0) {
        return kHomingZStartHalfPeriodUs;
    }
    if (step_index >= kHomingZRampSteps) {
        return kHomingZRunHalfPeriodUs;
    }
    // Smooth linear-in-rate ramp from start_sps (833 sps) to run_sps (4000 sps)
    const float start_sps = 500000.0f / static_cast<float>(kHomingZStartHalfPeriodUs);
    const float run_sps = 500000.0f / static_cast<float>(kHomingZRunHalfPeriodUs);
    const float frac = static_cast<float>(step_index) / static_cast<float>(kHomingZRampSteps);
    const float rate_sps = start_sps + frac * (run_sps - start_sps);
    const uint32_t half_us = static_cast<uint32_t>(std::lround(500000.0f / rate_sps));
    return std::clamp(half_us, kHomingZRunHalfPeriodUs, kHomingZStartHalfPeriodUs);
}

TrapezoidProfile plan_trapezoid_profile(int32_t steps,
                                        float max_speed_sps,
                                        float accel_sps2) noexcept {
    TrapezoidProfile profile{};
    if (steps == 0 || !std::isfinite(max_speed_sps) || !std::isfinite(accel_sps2) ||
        max_speed_sps <= 0.0f || accel_sps2 <= 0.0f) {
        return profile;
    }

    const int64_t abs_steps64 = (steps < 0) ? -static_cast<int64_t>(steps)
                                            : static_cast<int64_t>(steps);
    const int64_t clamped64 = std::min<int64_t>(abs_steps64, INT32_MAX);
    profile.total_steps = static_cast<int32_t>(clamped64);
    profile.direction = (steps > 0) ? static_cast<int8_t>(1) : static_cast<int8_t>(-1);

    const double v_max = static_cast<double>(max_speed_sps);
    const double accel = static_cast<double>(accel_sps2);
    const double total = static_cast<double>(clamped64);

    // Distance to accelerate from rest to v_max: d_a = v_max^2 / (2 * a)
    const double d_accel_full = (v_max * v_max) / (2.0 * accel);

    if (2.0 * d_accel_full <= total) {
        // Trapezoidal profile: accel -> cruise -> decel
        const auto accel_steps = static_cast<int32_t>(std::floor(d_accel_full));
        profile.accel_steps = accel_steps;
        profile.decel_steps = accel_steps;
        profile.cruise_steps = profile.total_steps - profile.accel_steps - profile.decel_steps;
        profile.peak_rate_sps = max_speed_sps;
        profile.estimated_duration_s = static_cast<float>((total / v_max) + (v_max / accel));
    } else {
        // Triangular profile: never reaches v_max
        profile.accel_steps = profile.total_steps / 2;
        profile.cruise_steps = 0;
        profile.decel_steps = profile.total_steps - profile.accel_steps;
        const double v_peak = std::sqrt(accel * total);
        profile.peak_rate_sps = static_cast<float>(std::min(v_max, v_peak));
        profile.estimated_duration_s = static_cast<float>((2.0 * v_peak) / accel);
    }

    return profile;
}

void MotionController::init_gpio() noexcept {
    using contract::Pinout;

    // Glitch-free TMC2209 startup: drive ENABLE HIGH (disabled) BEFORE OUTPUT mode.
    disable_steppers();
    pinMode(Pinout::kStepperEnable, kPinModeOutput);
    disable_steppers();
    is_homed_ = false;

    pinMode(Pinout::kStepperRotateStep, kPinModeOutput);
    pinMode(Pinout::kStepperRotateDir, kPinModeOutput);
    pinMode(Pinout::kStepperTiltStep, kPinModeOutput);
    pinMode(Pinout::kStepperTiltDir, kPinModeOutput);
    pinMode(Pinout::kStepperZStep, kPinModeOutput);
    pinMode(Pinout::kStepperZDir, kPinModeOutput);

    digitalWrite(Pinout::kStepperRotateStep, kLevelLow);
    digitalWrite(Pinout::kStepperTiltStep, kLevelLow);
    digitalWrite(Pinout::kStepperZStep, kLevelLow);

    pinMode(Pinout::kEndstopTiltHome, kPinModeInputPullup);
    pinMode(Pinout::kEndstopZHome, kPinModeInputPullup);
}

void MotionController::enable_steppers() noexcept {
    // Active-low TMC2209 ENABLE
    digitalWrite(contract::Pinout::kStepperEnable, kLevelLow);
    steppers_enabled_ = true;
}

void MotionController::disable_steppers() noexcept {
    // Active-low TMC2209 ENABLE: HIGH disables motor coils immediately
    digitalWrite(contract::Pinout::kStepperEnable, kLevelHigh);
    steppers_enabled_ = false;
}

#ifdef ARDUINO
// Keep short pulses unchanged. For slow moves, keep STEP low during serial
// processing and split the remaining wait without changing the requested period.
bool MotionController::pulse_step(uint8_t pin, uint32_t half_us) const noexcept {
    constexpr uint32_t max_wait_us = 1000;
    const uint32_t high_us = std::min(half_us, max_wait_us);
    digitalWrite(pin, kLevelHigh);
    delayMicroseconds(high_us);
    digitalWrite(pin, kLevelLow);
    uint32_t remaining = 2 * half_us - high_us;
    if (2 * half_us <= max_wait_us) {
        delayMicroseconds(remaining);
        return true;
    }
    while (remaining > 0) {
        if (abort_requested()) return false;
        const uint32_t chunk = std::min(remaining, max_wait_us);
        delayMicroseconds(chunk);
        remaining -= chunk;
    }
    return true;
}
#endif

contract::StatusCode MotionController::execute_profile(uint8_t step_pin,
                                                       uint8_t dir_pin,
                                                       const TrapezoidProfile& profile) noexcept {
    using contract::StatusCode;
    last_profile_ = profile;
    // A zero-step command at home still needs the final limit-switch check.
    if (profile.total_steps > 0) {
        digitalWrite(dir_pin, profile.direction >= 0 ? kLevelHigh : kLevelLow);
    }

#ifdef ARDUINO
    // Real-time pulse generator using trapezoid step intervals.
    const float peak_sps = std::max(1.0f, profile.peak_rate_sps);
    const bool tilt = step_pin == contract::Pinout::kStepperTiltStep;
    const bool z = step_pin == contract::Pinout::kStepperZStep;
    const int32_t start = tilt ? tilt_steps_ : z_steps_;
    const int32_t dest = start + profile.direction * profile.total_steps;
    const int32_t release_steps = static_cast<int32_t>(2 * (tilt ? kStepsPerDegTilt : kStepsPerMmZ));
    const auto at_limit = [&]() {
        return tilt ? read_endstop_tilt_home() : read_endstop_z_home();
    };
    const uint32_t cruise_period_us = static_cast<uint32_t>(1000000.0f / peak_sps);
    for (int32_t i = 0; i < profile.total_steps; ++i) {
        if (abort_requested()) {
            total_steps_executed_ += i;
            emergency_stop();
            return StatusCode::EMERGENCY_STOP;
        }
        // Abort on early contact or a switch which remains asserted after
        // moving 2 deg / 2 mm away. Never report the target as reached.
        const bool unexpected_endstop = (tilt || z) && at_limit() &&
            (profile.direction < 0 || start + i >= release_steps);
        const bool lost_tilt_home = z && profile.direction < 0 &&
            dest < contract::kMinTiltParkZMm * kStepsPerMmZ && !read_endstop_tilt_home();
        if (unexpected_endstop || lost_tilt_home) {
            total_steps_executed_ += i;
            emergency_stop();
            return StatusCode::ENDSTOP_TRIGGERED;
        }
        uint32_t period_us = cruise_period_us;
        if (i < profile.accel_steps && profile.accel_steps > 0) {
            const float frac = static_cast<float>(i + 1) / static_cast<float>(profile.accel_steps);
            const float rate = std::max(50.0f, peak_sps * std::sqrt(frac));
            period_us = static_cast<uint32_t>(1000000.0f / rate);
        } else if (i >= profile.accel_steps + profile.cruise_steps && profile.decel_steps > 0) {
            const int32_t rem = profile.total_steps - i;
            const float frac = static_cast<float>(rem) / static_cast<float>(profile.decel_steps);
            const float rate = std::max(50.0f, peak_sps * std::sqrt(frac));
            period_us = static_cast<uint32_t>(1000000.0f / rate);
        }
        const uint32_t half_us = std::max<uint32_t>(5u, (period_us + 1u) / 2u);
        if (!pulse_step(step_pin, half_us)) {
            total_steps_executed_ += i + 1;  // Rising edge already issued.
            emergency_stop();
            return StatusCode::EMERGENCY_STOP;
        }
        // Feed ESP32 Task Watchdog Timer periodically during multi-second moves
        if ((i & 0xFF) == 0xFF) {
            yield();
        }
    }
    if (abort_requested()) {
        total_steps_executed_ += profile.total_steps;
        emergency_stop();
        return StatusCode::EMERGENCY_STOP;
    }
    if ((tilt || z) && dest == 0 && !at_limit()) {
        total_steps_executed_ += profile.total_steps;
        emergency_stop();
        return StatusCode::ENDSTOP_TRIGGERED;
    }
#else
    (void)step_pin;
    if (profile.total_steps > 0 && abort_requested()) {
        emergency_stop();
        return StatusCode::EMERGENCY_STOP;
    }
#endif

    total_steps_executed_ += profile.total_steps;
    return StatusCode::OK;
}

contract::StatusCode MotionController::home_all(int32_t tilt_search_steps) noexcept {
    using contract::Pinout;
    using contract::StatusCode;

    is_homed_ = false;
    if (abort_requested()) {
        emergency_stop();
        return StatusCode::EMERGENCY_STOP;
    }
    enable_steppers();

#ifdef ARDUINO
    tilt_search_steps = std::clamp(tilt_search_steps, 0, kMaxTiltHomingSteps);
    // Drive tilt axis toward tilt home endstop (active-low) at safe cold-start rate (18.75 deg/s).
    digitalWrite(Pinout::kStepperTiltDir, kLevelLow);
    int32_t tilt_steps = 0;
    while (digitalRead(Pinout::kEndstopTiltHome) != kLevelLow && tilt_steps < tilt_search_steps) {
        if (abort_requested() || !pulse_step(Pinout::kStepperTiltStep, kHomingTiltHalfPeriodUs)) {
            emergency_stop();
            return StatusCode::EMERGENCY_STOP;
        }
        ++tilt_steps;
        if ((tilt_steps & 0xFF) == 0) {
            yield();
        }
    }
    if (digitalRead(Pinout::kEndstopTiltHome) != kLevelLow) {
        disable_steppers();
        is_homed_ = false;
        return StatusCode::ENDSTOP_TRIGGERED;
    }

    // Drive Z-rail carriage toward Z home endstop (active-low) with cold-start ramp (2.08 -> 10.0 mm/s).
    digitalWrite(Pinout::kStepperZDir, kLevelLow);
    int32_t z_steps = 0;
    while (!read_endstop_z_home() && read_endstop_tilt_home() && z_steps < kMaxZHomingSteps) {
        if (abort_requested() || !pulse_step(Pinout::kStepperZStep, compute_z_homing_half_period_us(z_steps))) {
            emergency_stop();
            return StatusCode::EMERGENCY_STOP;
        }
        ++z_steps;
        if ((z_steps & 0xFF) == 0) {
            yield();
        }
    }
    if (!read_endstop_z_home() || !read_endstop_tilt_home()) {
        disable_steppers();
        is_homed_ = false;
        return StatusCode::ENDSTOP_TRIGGERED;
    }
#else
    (void)tilt_search_steps;
#endif
    if (abort_requested()) {
        emergency_stop();
        return StatusCode::EMERGENCY_STOP;
    }

    tilt_steps_ = 0;
    rotate_steps_ = 0;
    z_steps_ = 0;
    tilt_deg_ = 0.0f;
    rotation_deg_ = 0.0f;
    z_mm_ = 0.0f;
    endstop_tilt_home_ = true;
    endstop_z_home_ = true;
    is_homed_ = true;
    last_profile_ = TrapezoidProfile{};
    return StatusCode::OK;
}

contract::StatusCode MotionController::move_tilt_deg(float target_deg,
                                                     float speed_deg_per_s) noexcept {
    using contract::Pinout;
    using contract::StatusCode;

    if (!is_homed_) {
        return StatusCode::NOT_HOMED;
    }
    if (!std::isfinite(target_deg) ||
        target_deg < contract::kMinTiltDeg ||
        target_deg > contract::kMaxTiltDeg ||
        (target_deg > 0.0f && z_mm_ < contract::kMinTiltParkZMm)) {
        return StatusCode::OUT_OF_RANGE;
    }

    if (!std::isfinite(speed_deg_per_s) || speed_deg_per_s <= 0.0f) {
        return StatusCode::OUT_OF_RANGE;
    }
    const float speed = std::min(speed_deg_per_s, kMaxTiltSpeedDegPerS);
    const auto target_steps = std::min(kMaxTiltHomingSteps,
        static_cast<int32_t>(std::lround(target_deg * kStepsPerDegTilt)));
    const int32_t delta_steps = target_steps - tilt_steps_;
    const float max_sps = speed * kStepsPerDegTilt;
    if (max_sps < 1.0f) return StatusCode::OUT_OF_RANGE;
    const TrapezoidProfile profile = plan_trapezoid_profile(delta_steps, max_sps, kDefaultAccelSps2);

    const StatusCode st = execute_profile(Pinout::kStepperTiltStep, Pinout::kStepperTiltDir, profile);
    if (st != StatusCode::OK) {
        return st;
    }

    tilt_steps_ += delta_steps;
    tilt_deg_ = static_cast<float>(tilt_steps_) / kStepsPerDegTilt;
    endstop_tilt_home_ = std::fabs(tilt_deg_) < kHomeEpsilon;
    return StatusCode::OK;
}

contract::StatusCode MotionController::move_rotate_deg(float target_deg,
                                                       float speed_deg_per_s) noexcept {
    using contract::Pinout;
    using contract::StatusCode;

    if (!is_homed_) {
        return StatusCode::NOT_HOMED;
    }
    if (!std::isfinite(target_deg) ||
        target_deg < contract::kMinRotateDeg ||
        target_deg > contract::kMaxRotateDeg) {
        return StatusCode::OUT_OF_RANGE;
    }

    if (!std::isfinite(speed_deg_per_s) || speed_deg_per_s <= 0.0f) {
        return StatusCode::OUT_OF_RANGE;
    }
    const float speed = std::min(speed_deg_per_s, kMaxRotateSpeedDegPerS);
    const auto target_steps = static_cast<int32_t>(std::lround(target_deg * kStepsPerDegRotate));
    const int32_t delta_steps = target_steps - rotate_steps_;
    const float max_sps = speed * kStepsPerDegRotate;
    if (max_sps < 1.0f) return StatusCode::OUT_OF_RANGE;
    const TrapezoidProfile profile = plan_trapezoid_profile(delta_steps, max_sps, kDefaultAccelSps2);

    const StatusCode st = execute_profile(Pinout::kStepperRotateStep, Pinout::kStepperRotateDir, profile);
    if (st != StatusCode::OK) {
        return st;
    }

    rotate_steps_ += delta_steps;
    rotation_deg_ = static_cast<float>(rotate_steps_) / kStepsPerDegRotate;
    return StatusCode::OK;
}

contract::StatusCode MotionController::move_z_mm(float target_mm,
                                                 float speed_mm_per_s) noexcept {
    using contract::Pinout;
    using contract::StatusCode;

    if (!is_homed_) {
        return StatusCode::NOT_HOMED;
    }
    if (!std::isfinite(target_mm) ||
        target_mm < contract::kMinZMm ||
        target_mm > contract::kMaxZMm ||
        (target_mm < contract::kMinTiltParkZMm && tilt_steps_ != 0)) {
        return StatusCode::OUT_OF_RANGE;
    }

    if (!std::isfinite(speed_mm_per_s) || speed_mm_per_s <= 0.0f) {
        return StatusCode::OUT_OF_RANGE;
    }
    const float speed = std::min(speed_mm_per_s, kMaxZSpeedMmPerS);
    const auto target_steps = static_cast<int32_t>(std::lround(target_mm * kStepsPerMmZ));
    const int32_t delta_steps = target_steps - z_steps_;
    const float max_sps = speed * kStepsPerMmZ;
    if (max_sps < 1.0f) return StatusCode::OUT_OF_RANGE;
    const TrapezoidProfile profile = plan_trapezoid_profile(delta_steps, max_sps, kDefaultAccelSps2);

    const StatusCode st = execute_profile(Pinout::kStepperZStep, Pinout::kStepperZDir, profile);
    if (st != StatusCode::OK) {
        return st;
    }

    z_steps_ += delta_steps;
    z_mm_ = static_cast<float>(z_steps_) / kStepsPerMmZ;
    endstop_z_home_ = std::fabs(z_mm_) < kHomeEpsilon;
    return StatusCode::OK;
}

bool MotionController::read_endstop_tilt_home() const noexcept {
#ifdef ARDUINO
    return digitalRead(contract::Pinout::kEndstopTiltHome) == kLevelLow;
#else
    return endstop_tilt_home_;
#endif
}

bool MotionController::read_endstop_z_home() const noexcept {
#ifdef ARDUINO
    return digitalRead(contract::Pinout::kEndstopZHome) == kLevelLow;
#else
    return endstop_z_home_;
#endif
}

void MotionController::emergency_stop() noexcept {
    disable_steppers();
    is_homed_ = false;
    last_profile_ = TrapezoidProfile{};
}

}  // namespace twinforge::motion
