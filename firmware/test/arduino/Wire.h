#pragma once

#include <cstdint>

struct TestWire {
    bool nack = false;
    bool short_read = false;
    bool mag_ready = true;
    bool missing_imu = false;
    bool tilted = false;
    uint8_t reg = 0;
    int offset = 0;
    int status_reads = 0;

    void begin(int, int, int) {}
    void setTimeOut(int) {}
    void beginTransmission(uint8_t) { offset = 0; }
    void write(uint8_t byte) {
        if (offset++ == 0) reg = byte;
    }
    int endTransmission(bool = true) { return nack ? 1 : 0; }
    int requestFrom(uint8_t, uint8_t count) {
        offset = 0;
        return short_read ? count - 1 : count;
    }
    int read() {
        const int index = offset++;
        switch (reg) {
            case 0x0F: return missing_imu ? 0 : 0x6C;
            case 0x28: return index == 5 ? 0x40 : (tilted && index == 1 ? 0x10 : 0);
            case 0x08: ++status_reads; return mag_ready ? 1 : 0;
            case 0x00: return index < 6 && index % 2 == 0 ? 0x80 : 0;  // midscale
            default: return 0;
        }
    }
};

inline TestWire Wire, Wire1;
