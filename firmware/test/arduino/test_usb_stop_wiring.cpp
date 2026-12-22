// End-to-end Arduino setup()/loop() wiring test for mid-move USB-CDC STOP.
// Compiled WITHOUT -DTWINFORGE_HOST_TEST so the real setup() and loop() in
// firmware/src/main.cpp execute directly. Deleting set_abort_check() in setup()
// MUST fail this test (44,000 steps instead of 5).
#include <cstdlib>
#include <iostream>
#include <string>

#include "Arduino.h"
#include "Wire.h"
#include "protocol_contract.h"

void setup();
void loop();

using namespace twinforge::contract;

namespace {
int hx_pulses = 0;
int z_steps = 0;
int z_dir = 1;
bool enable_high = true;
bool injected_stop = false;
int checks = 0;

void check(bool ok, const char* msg) {
    if (!ok) {
        std::cerr << "FAIL: " << msg << " (z_steps=" << z_steps << ")\n";
        std::exit(1);
    }
    ++checks;
}
}  // namespace

void digitalWrite(uint8_t pin, uint8_t level) {
    if (pin == Pinout::kStepperEnable) enable_high = (level == HIGH);
    if (pin == Pinout::kHx711Sck && level == HIGH) ++hx_pulses;
    if (pin == Pinout::kStepperZDir) z_dir = (level == HIGH) ? 1 : -1;
    if (pin == Pinout::kStepperZStep && level == HIGH) {
        z_steps += z_dir;
        if (!injected_stop && z_steps == 5) {
            injected_stop = true;
            Serial.push_rx("{\"seq\":3,\"cmd\":\"STOP\"}\n");
        }
    }
}

int digitalRead(uint8_t pin) {
    switch (pin) {
        case Pinout::kEndstopTiltHome: return LOW;
        case Pinout::kEndstopZHome: return (z_steps <= 0) ? LOW : HIGH;
        case Pinout::kHx711Dout1:
        case Pinout::kHx711Dout2:
        case Pinout::kHx711Dout3:
            if (hx_pulses == 25) {
                if (pin == Pinout::kHx711Dout3) hx_pulses = 0;
                return HIGH;
            }
            return LOW;
        default: return HIGH;
    }
}

int main() {
    setup();
    Serial.push_rx("{\"seq\":1,\"cmd\":\"HOME\"}\n");
    loop();
    check(Serial.tx.find("\"seq\":1,\"status\":\"OK\"") != std::string::npos, "HOME OK via setup/loop");
    check(!enable_high, "steppers enabled after HOME");

    Serial.tx.clear();
    Serial.push_rx("{\"seq\":2,\"cmd\":\"MOVE_Z\",\"target_mm\":110}\n");
    loop();

    check(z_steps == 5, "real setup()/loop() aborts 44000-step MOVE_Z at step 5 when USB STOP arrives");
    check(enable_high, "real setup()/loop() disables TMC2209 ENABLE immediately on mid-move STOP");
    check(Serial.tx.find("\"seq\":2,\"status\":\"EMERGENCY_STOP\"") != std::string::npos,
          "aborted MOVE_Z emits EMERGENCY_STOP with seq=2");
    check(Serial.tx.find("\"message\":\"aborted_by_usb_stop\"") != std::string::npos,
          "aborted MOVE_Z reports aborted_by_usb_stop");
    check(Serial.tx.find("\"seq\":3,\"status\":\"EMERGENCY_STOP\"") != std::string::npos,
          "latched USB STOP emits EMERGENCY_STOP with seq=3");

    std::cout << checks << " real setup()/loop() USB STOP wiring checks passed\n";
    return 0;
}
