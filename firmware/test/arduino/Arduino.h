#pragma once

// Host test doubles. These headers are only on the include path of the
// peripheral fault test, never the PlatformIO target.
#include <cstdint>

inline constexpr uint8_t LOW = 0, HIGH = 1, INPUT = 1, OUTPUT = 3, INPUT_PULLUP = 5;
inline void pinMode(uint8_t, uint8_t) {}
inline void noInterrupts() {}
inline void interrupts() {}
inline void yield() {}
inline void delayMicroseconds(uint32_t) {}
inline uint32_t millis() { return 1; }
void digitalWrite(uint8_t pin, uint8_t level);
int digitalRead(uint8_t pin);
