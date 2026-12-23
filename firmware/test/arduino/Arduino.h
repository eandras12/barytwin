#pragma once

// Host test doubles. These headers are only on the include path of the
// peripheral fault test, never the PlatformIO target.
#include <cstdint>
#include <deque>
#include <string>

inline constexpr uint8_t LOW = 0, HIGH = 1, INPUT = 1, OUTPUT = 3, INPUT_PULLUP = 5;
inline void pinMode(uint8_t, uint8_t) {}
inline void noInterrupts() {}
inline void interrupts() {}
inline void yield() {}
inline uint64_t elapsed_us = 0;
inline void (*after_delay)() = nullptr;
inline void delayMicroseconds(uint32_t us) {
    elapsed_us += us;
    if (after_delay != nullptr) after_delay();
}
inline uint32_t millis() { return 1; }
void digitalWrite(uint8_t pin, uint8_t level);
int digitalRead(uint8_t pin);

struct FakeSerial {
    std::deque<char> rx;
    std::string tx;
    void (*before_print)(const char*) = nullptr;
    void begin(uint32_t) {}
    void push_rx(const char* s) {
        for (; *s != '\0'; ++s) rx.push_back(*s);
    }
    int available() const { return static_cast<int>(rx.size()); }
    int read() {
        if (rx.empty()) return -1;
        const int ch = static_cast<unsigned char>(rx.front());
        rx.pop_front();
        return ch;
    }
    void print(const char* s) {
        if (before_print != nullptr) before_print(s);
        tx += s;
    }
};

inline FakeSerial Serial;
