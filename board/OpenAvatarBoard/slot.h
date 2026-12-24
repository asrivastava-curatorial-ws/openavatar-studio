// In a file of its own, because the Arduino IDE puts its list of functions in front of everything that stands in the sketch itself.
#pragma once
#include <stdint.h>

enum { NOTHING = 0, SERVO = 1, LAMP = 2 };
enum State : uint8_t { OFF = 0, ON = 1, RESTING = 2, HALTED = 3 };

struct Slot {
  uint8_t socket, kind;
  uint16_t lo, hi, rest;
  uint16_t fastest;  // per 20 ms
  uint16_t want;     // what the PC asked for; 0: no pulses
  uint16_t now;      // what the motor gets; 0: no pulses
  uint16_t sent;     // what has been written to the hardware
};
