#ifndef TWINFORGE_FIRMWARE_CONTROLLER_H
#define TWINFORGE_FIRMWARE_CONTROLLER_H

#include <cstdint>
#include <string>

#include "motion.h"
#include "protocol_contract.h"
#include "sensors.h"

namespace twinforge::firmware {

class FirmwareController {
public:
    FirmwareController() = default;

    // Initializes motion GPIOs (glitch-free ENABLE = HIGH) and sensor buses.
    void init() noexcept;

    // Dispatches any of the 8 RPC commands defined in protocol_contract.h.
    [[nodiscard]] contract::RpcResponse dispatch_rpc(
        const contract::RpcRequest& req) noexcept;

    [[nodiscard]] contract::SystemState state() const noexcept { return state_; }
    [[nodiscard]] motion::MotionController& motion() noexcept { return motion_; }
    [[nodiscard]] const motion::MotionController& motion() const noexcept { return motion_; }
    [[nodiscard]] sensors::SensorHub& sensors() noexcept { return sensors_; }
    [[nodiscard]] const sensors::SensorHub& sensors() const noexcept { return sensors_; }

private:
    [[nodiscard]] contract::SensorSnapshot capture_snapshot() noexcept;

    contract::SystemState state_ = contract::SystemState::IDLE;
    motion::MotionController motion_{};
    sensors::SensorHub sensors_{};
    uint64_t monotonic_ms_ = 0;
};

// Parses a single NDJSON RPC request line (matching backend/hardware/serial_bridge.py)
// into `out`. Returns false if malformed or unsupported command.
[[nodiscard]] bool parse_request_ndjson(std::string_view line, contract::RpcRequest& out) noexcept;

// Serializes an RpcResponse into a single newline-terminated NDJSON line
// matching backend/hardware/serial_bridge.py.
[[nodiscard]] std::string format_response_ndjson(const contract::RpcResponse& resp);

// End-to-end NDJSON line handler shared by Arduino loop() and host unit tests.
[[nodiscard]] std::string handle_ndjson_line(FirmwareController& controller,
                                             std::string_view line);

}  // namespace twinforge::firmware

#endif  // TWINFORGE_FIRMWARE_CONTROLLER_H
