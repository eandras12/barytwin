// Exercise the ARDUINO branches with simulated I/O, no serial device attached.
#include <cstdlib>
#include <iostream>

#include "Arduino.h"
#include "Wire.h"
#include "firmware_controller.h"

using namespace twinforge::contract;
using twinforge::firmware::FirmwareController;

namespace {
bool hx_timeout = false, hx_stuck_low = false, z_stuck_low = false;
bool z_stuck_high = false;
int hx_pulses = 0, z_steps = 0, z_dir = 1;
int abort_after_z_steps = -1;
int checks = 0;

bool simulated_usb_stop_abort() noexcept {
    return abort_after_z_steps >= 0 && z_steps >= abort_after_z_steps;
}

void check(bool value, const char* message) {
    if (!value) {
        std::cerr << "FAIL: " << message << '\n';
        std::exit(1);
    }
    ++checks;
}
}  // namespace

void digitalWrite(uint8_t pin, uint8_t level) {
    if (pin == Pinout::kHx711Sck && level == HIGH) ++hx_pulses;
    if (pin == Pinout::kStepperZDir) z_dir = level == HIGH ? 1 : -1;
    if (pin == Pinout::kStepperZStep && level == HIGH) z_steps += z_dir;
}

int digitalRead(uint8_t pin) {
    switch (pin) {
        case Pinout::kEndstopTiltHome: return LOW;
        case Pinout::kEndstopZHome:
            if (z_stuck_high) return HIGH;
            return z_stuck_low || z_steps <= 0 ? LOW : HIGH;
        case Pinout::kHx711Dout1:
        case Pinout::kHx711Dout2:
        case Pinout::kHx711Dout3:
            if (hx_timeout) return HIGH;
            if (hx_stuck_low) return LOW;
            // Each conversion is ready immediately after the high check on pulse 25.
            if (hx_pulses == 25) {
                if (pin == Pinout::kHx711Dout3) hx_pulses = 0;
                return HIGH;
            }
            return LOW;
        default: return HIGH;
    }
}

int main() {
    FirmwareController fw;
    fw.init();
    auto request = [&](CommandType cmd, float z = 0) {
        RpcRequest req;
        req.cmd = cmd;
        req.target_mm = z;
        return fw.dispatch_rpc(req);
    };
    auto expect_fault = [&](const char* reason) {
        const auto resp = request(CommandType::READ_SENSORS);
        check(resp.status == StatusCode::SENSOR_FAULT && resp.state == SystemState::FAULT &&
              !fw.motion().steppers_enabled(), reason);
    };

    check(request(CommandType::HOME).status == StatusCode::OK, "initial HOME");
    check(Wire1.status_reads == 4, "check READY for both SET and RESET");
    check(request(CommandType::TARE).status == StatusCode::OK, "initial TARE");
    hx_timeout = true;
    check(request(CommandType::TARE).status == StatusCode::SENSOR_FAULT &&
          !fw.sensors().is_tared(), "HX711 timeout invalidates tare");
    hx_timeout = false;
    hx_stuck_low = true;
    expect_fault("HX711 stuck low");
    hx_stuck_low = false;
    hx_pulses = 0;
    Wire.nack = true;
    expect_fault("IMU NACK");
    Wire.nack = false;
    Wire.short_read = true;
    expect_fault("short IMU read");
    Wire.short_read = false;
    Wire1.nack = true;
    expect_fault("MMC NACK");
    Wire1.nack = false;
    Wire1.short_read = true;
    expect_fault("short MMC read");
    Wire1.short_read = false;
    Wire1.mag_ready = false;
    const auto reads = Wire1.status_reads;
    expect_fault("MMC conversion timeout");
    check(Wire1.status_reads - reads == 20, "bounded MMC polling");
    Wire1.mag_ready = true;
    Wire.missing_imu = true;
    fw.init();
    expect_fault("unknown IMU identity");
    Wire.missing_imu = false;
    fw.init();
    check(request(CommandType::HOME).status == StatusCode::OK, "recovery HOME");
    check(request(CommandType::MOVE_Z, 110).status == StatusCode::OK && z_steps == 44000,
          "Z pulse count");
    check(request(CommandType::MOVE_Z, 0).status == StatusCode::OK && z_steps == 0,
          "return to Z endstop");
    check(request(CommandType::MOVE_Z, 3).status == StatusCode::OK && z_steps == 1200,
          "leave Z home before failed return");
    z_stuck_high = true;
    check(request(CommandType::MOVE_Z, 0).status == StatusCode::ENDSTOP_TRIGGERED &&
          fw.state() == SystemState::FAULT && !fw.motion().steppers_enabled() &&
          !fw.motion().is_homed() && z_steps == 0, "missing switch at Z return");
    z_stuck_high = false;
    check(request(CommandType::HOME).status == StatusCode::OK, "recover after failed Z return");
    z_stuck_high = true;
    check(request(CommandType::MOVE_Z, 0).status == StatusCode::ENDSTOP_TRIGGERED &&
          fw.state() == SystemState::FAULT && !fw.motion().steppers_enabled() &&
          z_steps == 0, "no-op at home must still verify the switch");
    z_stuck_high = false;
    Wire.tilted = true;
    z_steps = 600;
    check(request(CommandType::HOME).status == StatusCode::SENSOR_FAULT && z_steps == 600,
          "asserted tilt switch with nonzero IMU pitch must prevent Z descent");
    Wire.tilted = false;
    check(request(CommandType::HOME).status == StatusCode::OK && z_steps == 0,
          "level IMU permits Z homing");
    z_stuck_low = true;
    check(request(CommandType::MOVE_Z, 110).status == StatusCode::ENDSTOP_TRIGGERED &&
          fw.state() == SystemState::FAULT && !fw.motion().steppers_enabled() &&
          z_steps == 800, "Z stuck-low endstop must abort travel");
    z_stuck_low = false;
    z_steps = 0;
    check(request(CommandType::HOME).status == StatusCode::OK, "recover HOME before USB STOP test");
    RpcRequest led_req{};
    led_req.cmd = CommandType::SET_LED;
    led_req.led_brightness = 180;
    led_req.led_cross_pol = true;
    check(fw.dispatch_rpc(led_req).status == StatusCode::OK, "turn LED on before mid-move STOP");
    fw.motion().set_abort_check(&simulated_usb_stop_abort);
    abort_after_z_steps = 5;
    const auto stop_resp = request(CommandType::MOVE_Z, 110);
    check(stop_resp.status == StatusCode::EMERGENCY_STOP &&
          fw.state() == SystemState::FAULT && !fw.motion().steppers_enabled() &&
          !fw.motion().is_homed() && fw.sensors().led_brightness() == 0 &&
          z_steps == 5, "mid-move USB STOP halts 44000-step Z move on 1-step boundary (step 5)");
    abort_after_z_steps = -1;
    fw.motion().set_abort_check(nullptr);
    std::cout << checks << " simulated Arduino I/O checks passed\n";
}
