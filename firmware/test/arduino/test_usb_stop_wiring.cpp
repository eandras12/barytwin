// End-to-end Arduino setup()/loop() wiring test for mid-move USB-CDC STOP.
// Compiled WITHOUT -DTWINFORGE_HOST_TEST so the real setup() and loop() in
// firmware/src/main.cpp execute directly. Deleting set_abort_check() in setup()
// MUST fail this test (44,000 steps instead of 5).
#include <algorithm>
#include <cstdlib>
#include <iostream>
#include <initializer_list>
#include <string>
#include <utility>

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
int inject_at_z = 0;
std::string pending_frames;
int rotate_pulses = 0;
bool rotate_high = false;
bool wrote_before_disable = false;
uint64_t last_rotate_us = 0, rotate_period_us = 0, disabled_us = 0, injection_us = 0;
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
    if (pin == Pinout::kStepperEnable) {
        if (level == HIGH && !enable_high) {
            disabled_us = elapsed_us;
            wrote_before_disable = !Serial.tx.empty();
        }
        enable_high = (level == HIGH);
    }
    if (pin == Pinout::kHx711Sck && level == HIGH) ++hx_pulses;
    if (pin == Pinout::kStepperZDir) z_dir = (level == HIGH) ? 1 : -1;
    if (pin == Pinout::kStepperZStep && level == HIGH) {
        z_steps += z_dir;
        if (!injected_stop && z_steps == 5) {
            injected_stop = true;
            Serial.push_rx("{\"seq\":3,\"cmd\":\"STOP\"}\n");
        }
        if (!pending_frames.empty() && z_steps == inject_at_z) {
            Serial.push_rx(pending_frames.c_str());
            pending_frames.clear();
        }
    }
    if (pin == Pinout::kStepperRotateStep) {
        rotate_high = level == HIGH;
        if (rotate_high) {
            ++rotate_pulses;
            rotate_period_us = elapsed_us - last_rotate_us;
            last_rotate_us = elapsed_us;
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

    auto send = [](const std::string& line) {
        Serial.tx.clear();
        Serial.push_rx((line + "\n").c_str());
        loop();
    };
    auto expect = [](std::initializer_list<std::pair<unsigned, const char*>> replies) {
        std::size_t offset = 0;
        for (const auto& reply : replies) {
            const auto prefix = "{\"seq\":" + std::to_string(reply.first) +
                                ",\"status\":\"" + reply.second + "\"";
            const auto end = Serial.tx.find('\n', offset);
            if (end == std::string::npos || Serial.tx.compare(offset, prefix.size(), prefix) != 0) {
                std::cerr << "Expected " << prefix << ", received " << Serial.tx.substr(offset) << '\n';
                check(false, "unexpected wire reply or sequence");
            }
            offset = end + 1;
        }
        check(offset == Serial.tx.size() && Serial.rx.empty(), "exact ordered reply set, no pending input");
    };
    const auto home = [&]() {
        send(R"({"seq":4,"cmd":"HOME"})");
        expect({{4, "OK"}});
        check(!enable_high && z_steps == 0, "fresh HOME recovers");
    };
    const auto move = R"({"seq":5,"cmd":"MOVE_Z","target_mm":1})";
    const auto stop = "{\"seq\":7,\"cmd\":\"STOP\"}\n";

    home();
    inject_at_z = 2;
    pending_frames = "{\"seq\":6,\"cmd\":\"READ_SENSORS\"}\n";
    pending_frames += stop;
    pending_frames += "{\"seq\":8,\"cmd\":\"HOME\"}\n";
    send(move);
    expect({{5,"EMERGENCY_STOP"}, {7,"EMERGENCY_STOP"}, {6,"BUSY"}, {8,"BUSY"}});
    check(enable_high && z_steps == 2 && !wrote_before_disable,
          "STOP has priority over replies and a buffered HOME cannot recover");

    // Interrupt homing on its last step. No subsequent step exists to catch this frame.
    inject_at_z = 0;
    pending_frames = stop;
    send(R"({"seq":9,"cmd":"HOME"})");
    expect({{9,"EMERGENCY_STOP"}, {7,"EMERGENCY_STOP"}});
    check(enable_high && z_steps == 0, "final homing pulse still observes STOP");

    // Both print calls may block while the device is still receiving bytes.
    // Cover a full HOME before the STOP ack and a split one during the ack.
    home();
    inject_at_z = 3;
    pending_frames = stop;
    Serial.before_print = [](const char* frame) {
        const std::string reply(frame);
        if (reply.find("aborted_by_usb_stop") != std::string::npos) {
            Serial.push_rx("{\"seq\":16,\"cmd\":\"HOME\"}\n");
        } else if (reply.find("steppers_disabled_rehome_required") != std::string::npos) {
            Serial.push_rx("{\"seq\":17,\"cmd\":\"HO");
        }
    };
    send(move);
    expect({{5,"EMERGENCY_STOP"}, {7,"EMERGENCY_STOP"}, {16,"BUSY"}});
    send("ME\"}");
    expect({{17,"BUSY"}});
    check(enable_high && z_steps == 3, "pre-ack requests cannot undo a motion STOP");
    send(stop);
    expect({{7,"EMERGENCY_STOP"}});
    send("ME\"}");
    expect({{17,"BUSY"}});
    check(enable_high && z_steps == 3, "pre-ack requests cannot undo a standalone STOP");
    Serial.before_print = nullptr;

    home();
    inject_at_z = 2;
    pending_frames = "{\"seq\":10,\"cmd\":\"MOVE_Z\",\"target_mm\":2}\n"
                     "{\"seq\":11,\"cmd\":\"HO";
    send(move);
    expect({{5,"OK"}, {10,"BUSY"}});
    send("ME\"}");
    expect({{11,"BUSY"}});
    check(z_steps == 400 && !enable_high, "split late frame never executes after the move");

    home();
    inject_at_z = 1;
    pending_frames = std::string(kMaxFrameBytes, 'x') + stop + stop;
    send(R"({"seq":12,"cmd":"MOVE_Z","target_mm":0.0025})");
    expect({{12,"EMERGENCY_STOP"}, {7,"EMERGENCY_STOP"}, {0,"INVALID_COMMAND"}});
    check(enable_high && z_steps == 1, "oversize frame cannot hide the next STOP on the last pulse");

    // A one-step move at 0.12 deg/s requests a 937500 us period. First verify
    // normal pulse spacing, then inject STOP far inside the low part of a step.
    home();
    send(R"({"seq":13,"cmd":"MOVE_ROTATE","target_deg":0.225,"speed_deg_per_s":0.12})");
    expect({{13,"OK"}});
    check(rotate_pulses == 2 && rotate_period_us == 937500, "slow step period preserved");
    after_delay = []() {
        if (rotate_pulses == 3 && elapsed_us - last_rotate_us >= 300000) {
            injection_us = elapsed_us;
            Serial.push_rx("{\"seq\":15,\"cmd\":\"STOP\"}\n");
            after_delay = nullptr;
        }
    };
    send(R"({"seq":14,"cmd":"MOVE_ROTATE","target_deg":0.3375,"speed_deg_per_s":0.12})");
    expect({{14,"EMERGENCY_STOP"}, {15,"EMERGENCY_STOP"}});
    check(injection_us - last_rotate_us <= 301000 && disabled_us - injection_us <= 1000 &&
          enable_high && !rotate_high && rotate_pulses == 3, "interrupt a slow final pulse before completion");

    // Fill the rejection queue. STOP must still have a dedicated slot. The
    // next non-STOP instead triggers fail-closed overload without losing a seq.
    for (int count : {16, 17}) {
        home();
        for (int i = 0; i < count; ++i) {
            pending_frames += "{\"seq\":" + std::to_string(100 + i) + ",\"cmd\":\"READ_SENSORS\"}\n";
        }
        pending_frames += stop;
        pending_frames += "{\"seq\":8,\"cmd\":\"HOME\"}\n";
        send(move);
        check(enable_high && z_steps == 1 && !wrote_before_disable, "queue pressure disables steppers before TX");
        check(Serial.tx.find("{\"seq\":5,\"status\":\"EMERGENCY_STOP\"") == 0 &&
              Serial.tx.find(count == 16 ? "aborted_by_usb_stop" : "motion_rx_overload") != std::string::npos,
              "distinguish STOP from overload");
        const auto ack = Serial.tx.find("{\"seq\":7,\"status\":\"EMERGENCY_STOP\"");
        check(ack != std::string::npos && (count > 16 || ack == Serial.tx.find('\n') + 1),
              "STOP gets priority with full rejection queue");
        bool all = Serial.tx.find("{\"seq\":8,\"status\":\"BUSY\"") != std::string::npos;
        for (int i = 0; i < count; ++i) {
            all &= Serial.tx.find("{\"seq\":" + std::to_string(100 + i) + ",\"status\":\"BUSY\"") != std::string::npos;
        }
        check(all && std::count(Serial.tx.begin(), Serial.tx.end(), '\n') == count + 3,
              "every rejected sequence gets exactly one reply");
    }

    std::cout << checks << " real setup()/loop() USB STOP wiring checks passed\n";
    return 0;
}
