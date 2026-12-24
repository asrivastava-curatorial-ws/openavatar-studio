/*
  OpenAvatar Board
  Moves the motors of a figure for OpenAvatar Animator. The Animator installs this program on the board by itself. It can also be
  uploaded with the Arduino IDE: Arduino Uno, Nano and Mega as they are, Raspberry Pi Pico and ESP32 with their board packages.

  What it takes care of, whatever the PC does:
    - no pulses before the PC has sent the ends of every motor, and never a position outside of them
    - motors are switched on one after another, so that the supply does not break down
    - when the PC falls silent, all motors glide to their rest and are then switched off
    - an emergency stop button on a pin of its own cuts all pulses at once

  Sockets   0 to 63: servo boards PCA9685, 16 sockets for each of the addresses 0x40 to 0x43
            64 and up: 64 + number of a pin of this board
  Frames    0xA5, length, kind, payload, CRC-16 (XMODEM) of length, kind and payload with the high byte first.
            Numbers of two bytes inside the payload have the low byte first.

  From the PC                                                          Answer
    H                                                                  h  what this board is
    B  silence ms(2) emergency(1) relay(1) pulses per second(2)        k  forgets all motors, everything off
    C  slot socket kind lo(2) hi(2) rest(2) fastest(2)                 k  one motor (kind 1) or lamp (kind 2)
    E  slot lo(2) hi(2) rest(2) fastest(2)                             k  other ends for a motor, also while it moves
    G                                                                  k  motors on
    R                                                                  k  glide to rest, then off
    X                                                                  k  everything off now
    M  number(1), a position(2) for every slot; 0: no pulses           -  many times a second
    I  eight bytes                                                     k  a name for this board, kept without power
    S                                                                  s  how things are; also sent by itself

  Copyright (c) 2026 Abhisht Srivastava and contributors. GPL-3.0-or-later.
*/
#include <Arduino.h>
#include <Wire.h>
#include "slot.h"

#define VERSION_MAJOR 1
#define VERSION_MINOR 0

// ------------------------------------------------------------------ boards
#if defined(__AVR__) && !defined(__AVR_ATmega32U4__)  // a Leonardo or Micro has its I2C on the pins 2 and 3, which are taken here
  #include <EEPROM.h>
  #include <Servo.h>
  #define ESTOP_PIN 2
  #define RELAY_PIN 12
  const uint8_t BUTTONS[4] = {A0, A1, A2, A3};
  #if defined(__AVR_ATmega2560__)
    #define BOARD 2
    #define SLOTS 64
    #define DIRECT 32
    static bool usable(uint8_t p) { return (p >= 3 && p <= 11) || (p >= 22 && p <= 53); }
  #else
    #define BOARD 1
    #define SLOTS 40
    #define DIRECT 9
    static bool usable(uint8_t p) { return p >= 3 && p <= 11; }
  #endif
  static Servo servos[DIRECT];
  static uint8_t servoPins[DIRECT];
#elif defined(ARDUINO_ARCH_RP2040)
  #include <hardware/clocks.h>
  #include <hardware/pwm.h>
  #include <pico/unique_id.h>
  #define BOARD 3
  #define SLOTS 64
  #define ESTOP_PIN 2
  #define RELAY_PIN 22
  const uint8_t BUTTONS[4] = {26, 27, 28, 3};
  static bool usable(uint8_t p) { return p >= 6 && p <= 21; } // sixteen pins, each with a PWM channel of its own
#elif defined(ARDUINO_ARCH_ESP32)
  #define BOARD 4
  #define SLOTS 64
  #define ESTOP_PIN 33
  #define RELAY_PIN 15
  const uint8_t BUTTONS[4] = {25, 26, 27, 32};
  static bool usable(uint8_t p) { return p == 4 || p == 5 || p == 13 || p == 14 || (p >= 16 && p <= 19) || p == 23; }
  #ifndef LED_BUILTIN
    #define LED_BUILTIN 2
  #endif
#else
  #error "This board is not supported. Use an Arduino Uno, Nano or Mega, a Raspberry Pi Pico, or an ESP32."
#endif

// ------------------------------------------------------------------ state
static Slot slots[SLOTS];
static uint8_t used = 0;
static State state = OFF;
static bool ready = false, tripped = false, trouble = false, pressed = false, relay = false;
static uint8_t estop = 0;  // 0 none, 1 the button opens a contact, 2 it closes one
static uint8_t inputs = 0, chips = 0, number = 0;
static uint16_t silence = 500, hz = 50, bad = 0, slips = 0;
static uint32_t heard = 0, since = 0, told = 0;
static uint8_t id[8];

// ------------------------------------------------------------------ talking to the PC
static uint16_t crc(uint16_t c, uint8_t b) {
  c ^= (uint16_t)b << 8;
  for (uint8_t i = 0; i < 8; i++) c = c & 0x8000 ? (c << 1) ^ 0x1021 : c << 1;
  return c;
}
static void say(uint8_t kind, const uint8_t* p, uint8_t n) {
  uint8_t out[40];
  uint16_t c = crc(crc(0, n), kind);
  out[0] = 0xA5; out[1] = n; out[2] = kind;
  for (uint8_t i = 0; i < n; i++) { out[3 + i] = p[i]; c = crc(c, p[i]); }
  out[3 + n] = c >> 8; out[4 + n] = c & 255;
  Serial.write(out, n + 5);
}
static void answer(uint8_t to, uint8_t how) { const uint8_t p[2] = {to, how}; say('k', p, 2); }
static void tell() {
  const uint8_t p[9] = {(uint8_t)state, (uint8_t)((pressed ? 1 : 0) | (ready ? 2 : 0) | (tripped ? 4 : 0) | (trouble ? 8 : 0)), inputs, number,
                        (uint8_t)bad, (uint8_t)(bad >> 8), (uint8_t)slips, (uint8_t)(slips >> 8), used};
  say('s', p, 9);
  told = millis();
}

// ------------------------------------------------------------------ servo boards (PCA9685)
static bool chipWrite(uint8_t chip, uint8_t reg, const uint8_t* p, uint8_t n) {
  Wire.beginTransmission(0x40 + chip);
  Wire.write(reg);
  Wire.write(p, n);
  if (Wire.endTransmission() == 0) return true;
  slips++;
  return false;
}
static bool chipSet(uint8_t chip, uint8_t reg, uint8_t v) { return chipWrite(chip, reg, &v, 1); }
static bool chipStart(uint8_t chip) {
  if (!chipSet(chip, 0xFD, 0x10)) return false;  // all outputs off: also those that were on before this board started again
  chipSet(chip, 0x00, 0x10);                     // sleep: only now may the frequency be changed
  chipSet(chip, 0xFE, (uint8_t)((25000000UL + 2048UL * hz) / (4096UL * hz) - 1));
  chipSet(chip, 0x01, 0x04);
  chipSet(chip, 0x00, 0x00);
  delayMicroseconds(600);
  return chipSet(chip, 0x00, 0x20);              // several registers can be written at once
}
static uint16_t ticks(uint16_t us) { return (uint16_t)(((uint32_t)us * hz * 128UL + 15625UL) / 31250UL); }
static void chipPulse(uint8_t socket, uint8_t kind, uint16_t v) {
  uint8_t p[4] = {0, 0, 0, 0x10};  // off
  const uint8_t channel = socket & 15;
  if (v && kind == LAMP && v >= 4095) { p[1] = 0x10; p[3] = 0; }
  else if (v) {
    const uint16_t on = kind == LAMP ? 0 : channel * ((4095 - ticks(2600)) / 16), off = on + (kind == LAMP ? v : ticks(v));  // pulses begin one after another
    p[0] = on & 255; p[1] = on >> 8; p[2] = off & 255; p[3] = off >> 8;
  }
  chipWrite(socket >> 4, 6 + 4 * channel, p, 4);
}
/** A servo board that has lost its supply for a moment starts afresh and sleeps: wake it and give it its positions again. */
static void chipCheck() {
  trouble = false;
  uint8_t wanted = 0;
  for (uint8_t i = 0; i < used; i++) if (slots[i].socket < 64) wanted |= 1 << (slots[i].socket >> 4);
  for (uint8_t c = 0; c < 4; c++) {
    if (!(wanted & (1 << c))) continue;
    Wire.beginTransmission(0x40 + c);
    Wire.write((uint8_t)0);
    const bool there = Wire.endTransmission() == 0 && Wire.requestFrom((uint8_t)(0x40 + c), (uint8_t)1) == 1;
    const uint8_t mode = there ? Wire.read() : 0xFF;
    if (there && !(mode & 0x10) && (mode & 0x20)) continue;
    if (!there || !chipStart(c)) { trouble = true; continue; }
    for (uint8_t i = 0; i < used; i++) if (slots[i].socket < 64 && slots[i].socket >> 4 == c) slots[i].sent = 0xFFFF;
  }
}

// ------------------------------------------------------------------ pins of this board
static void pinPulse(uint8_t p, uint8_t kind, uint16_t v) {
  if (kind == LAMP) {
#if defined(__AVR__)
    if (digitalPinHasPWM(p) && p != 9 && p != 10) analogWrite(p, v >> 4); else digitalWrite(p, v > 2047 ? HIGH : LOW);
#else
    analogWrite(p, v >> 4);
#endif
    return;
  }
#if defined(__AVR__)
  uint8_t k = DIRECT;
  for (uint8_t i = 0; i < DIRECT; i++) if (servoPins[i] == p) { k = i; break; }
  if (k == DIRECT) return;
  if (!v) { if (servos[k].attached()) { servos[k].detach(); digitalWrite(p, LOW); } return; }
  servos[k].writeMicroseconds(v);
  if (!servos[k].attached()) { servos[k].attach(p, 400, 2600); servos[k].writeMicroseconds(v); }
#elif defined(ARDUINO_ARCH_RP2040)
  pwm_set_gpio_level(p, v);  // one count is one microsecond
#elif defined(ARDUINO_ARCH_ESP32)
  ledcWrite(p, (uint32_t)((uint64_t)v * hz * 65536ULL / 1000000ULL));
#endif
}
static bool pinStart(uint8_t p, uint8_t kind) {
  if (!usable(p)) return false;
#if defined(__AVR__)
  pinMode(p, OUTPUT);
  digitalWrite(p, LOW);
  if (kind == LAMP) return true;
  for (uint8_t i = 0; i < DIRECT; i++) if (servoPins[i] == 0) { servoPins[i] = p; return true; }
  return false;
#elif defined(ARDUINO_ARCH_RP2040)
  if (kind == LAMP) { pinMode(p, OUTPUT); return true; }
  const uint slice = pwm_gpio_to_slice_num(p);
  pwm_set_clkdiv(slice, clock_get_hz(clk_sys) / 1000000.0f);
  pwm_set_wrap(slice, (uint16_t)(1000000UL / hz - 1));
  pwm_set_gpio_level(p, 0);
  gpio_set_function(p, GPIO_FUNC_PWM);
  pwm_set_enabled(slice, true);
  return true;
#else
  if (kind == LAMP) { pinMode(p, OUTPUT); return true; }
  return ledcAttach(p, hz, 16);
#endif
}

// ------------------------------------------------------------------ motors
static void put(Slot& s, uint16_t v) {
  if (s.sent == v) return;
  s.sent = v;
  if (s.socket < 64) chipPulse(s.socket, s.kind, v); else pinPulse(s.socket - 64, s.kind, v);
}
static void allOff(State next) {
  for (uint8_t i = 0; i < used; i++) { slots[i].want = slots[i].now = 0; put(slots[i], 0); }
  if (relay) digitalWrite(RELAY_PIN, LOW);
  state = next;
}
static void forget() {
  allOff(OFF);
#if defined(__AVR__)
  for (uint8_t i = 0; i < DIRECT; i++) { if (servos[i].attached()) servos[i].detach(); servoPins[i] = 0; }
#endif
  if (relay) pinMode(RELAY_PIN, INPUT);
  used = 0; ready = relay = tripped = trouble = false;
}
/** Fifty times a second: every motor goes a little further towards where it should be, never faster than allowed. */
static void step(uint32_t t) {
  if (state == ON && t - heard > silence) { state = RESTING; since = t; tripped = true; tell(); }
  bool moving = false;
  for (uint8_t i = 0; i < used; i++) {
    Slot& s = slots[i];
    if (s.kind == LAMP) { put(s, t - heard > silence ? s.rest : s.want); continue; }
    if (state != ON && state != RESTING) { put(s, 0); continue; }
    uint16_t goal = state == ON ? s.want : s.now ? s.rest : 0;
    if (state == ON && t - since < (uint32_t)i * 40) goal = 0;  // one after another
    if (goal) {
      const uint16_t pace = state == ON ? s.fastest : (s.fastest + 3) / 4;
      if (!s.now) s.now = goal;
      else if (goal > s.now) s.now = goal - s.now > pace ? s.now + pace : goal;
      else s.now = s.now - goal > pace ? s.now - pace : goal;
      if (s.now != goal) moving = true;
    } else s.now = 0;
    put(s, s.now);
  }
  if (state == RESTING && ((!moving && t - since > 700) || t - since > 12000)) { allOff(OFF); tell(); }
}

// ------------------------------------------------------------------ orders
static uint16_t two(const uint8_t* p) { return p[0] | (uint16_t)p[1] << 8; }
static bool sound(const Slot& s) { return s.lo >= 400 && s.hi <= 2600 && s.lo <= s.hi && s.rest >= s.lo && s.rest <= s.hi; }
static bool halted() { return estop && (digitalRead(ESTOP_PIN) == HIGH) == (estop == 1); }

static void order(uint8_t kind, const uint8_t* p, uint8_t n) {
  if (kind == 'M' && n >= 1) {
    heard = millis();
    number = p[0];
    for (uint8_t i = 0; i < used && 2 + 2 * i < n; i++) {
      Slot& s = slots[i];
      const uint16_t v = two(p + 1 + 2 * i);
      s.want = s.kind == LAMP ? (v > 4095 ? 4095 : v) : v == 0 ? 0 : v < s.lo ? s.lo : v > s.hi ? s.hi : v;
    }
  } else if (kind == 'H') {
    uint8_t q[14] = {1, VERSION_MAJOR, VERSION_MINOR, BOARD, SLOTS, 0};
    chips = 0;
    for (uint8_t c = 0; c < 4; c++) { Wire.beginTransmission(0x40 + c); Wire.write((uint8_t)0); if (Wire.endTransmission() == 0) chips |= 1 << c; }
    q[5] = chips;
    memcpy(q + 6, id, 8);
    say('h', q, 14);
  } else if (kind == 'B' && n >= 6) {
    forget();
    silence = two(p); estop = p[2]; relay = p[3]; hz = two(p + 4);
    if (silence < 100) silence = 100;
    if (hz < 40 || hz > 330) hz = 50;
    if (relay) { pinMode(RELAY_PIN, OUTPUT); digitalWrite(RELAY_PIN, LOW); }
    for (uint8_t c = 0; c < 4; c++) if (chips & (1 << c)) chipStart(c);
    answer(kind, 0);
  } else if (kind == 'C' && n >= 11) {
    Slot s = {p[1], p[2], two(p + 3), two(p + 5), two(p + 7), (uint16_t)(two(p + 9) / 50), 0, 0, 0};
    if (s.fastest < 1) s.fastest = 1;
    if (p[0] != used || used >= SLOTS || (s.kind != SERVO && s.kind != LAMP)) { answer(kind, 1); return; }
    if (s.kind == SERVO && !sound(s)) { answer(kind, 3); return; }
    if (s.socket < 64 ? !(chips & (1 << (s.socket >> 4))) : !pinStart(s.socket - 64, s.kind)) { answer(kind, 2); return; }
    slots[used++] = s;
    ready = true;
    answer(kind, 0);
  } else if (kind == 'E' && n >= 9) {  // other ends for a motor that may be moving just now
    if (p[0] >= used || slots[p[0]].kind != SERVO) { answer(kind, 1); return; }
    Slot s = slots[p[0]];
    s.lo = two(p + 1); s.hi = two(p + 3); s.rest = two(p + 5); s.fastest = two(p + 7) / 50;
    if (s.fastest < 1) s.fastest = 1;
    if (!sound(s)) { answer(kind, 3); return; }
    if (s.want) s.want = s.want < s.lo ? s.lo : s.want > s.hi ? s.hi : s.want;
    slots[p[0]] = s;
    answer(kind, 0);
  } else if (kind == 'G') {
    if (!ready) { answer(kind, 1); return; }
    if (halted()) { answer(kind, 2); return; }
    if (state != ON) {
      if (state != RESTING) for (uint8_t i = 0; i < used; i++) if (slots[i].kind == SERVO) slots[i].want = slots[i].now = 0;
      state = ON; tripped = false; since = heard = millis();
      if (relay) digitalWrite(RELAY_PIN, HIGH);
    }
    answer(kind, 0); tell();
  } else if (kind == 'R') {
    if (state == ON) { state = RESTING; since = millis(); }
    answer(kind, 0); tell();
  } else if (kind == 'X') {
    allOff(HALTED);
    answer(kind, 0); tell();
  } else if (kind == 'S') tell();
  else if (kind == 'I' && n >= 8) {
    memcpy(id, p, 8);
#if defined(__AVR__)
    EEPROM.update(0, 0x0A);
    for (uint8_t i = 0; i < 8; i++) EEPROM.update(1 + i, id[i]);
#endif
    answer(kind, 0);
  } else answer(kind, 9);
}

static void listen() {
  static uint8_t buf[2 * SLOTS + 8], at = 0, stage = 0, length = 0, kind = 0;
  static uint16_t sum = 0;
  static uint32_t last = 0;
  if (stage && millis() - last > 30) stage = 0;  // the rest of a frame never came
  while (Serial.available()) {
    const uint8_t b = Serial.read();
    last = millis();
    switch (stage) {
      case 0: if (b == 0xA5) stage = 1; break;
      case 1: length = b; sum = crc(0, b); at = 0; stage = b <= sizeof buf ? 2 : 0; break;
      case 2: kind = b; sum = crc(sum, b); stage = length ? 3 : 4; break;
      case 3: buf[at++] = b; sum = crc(sum, b); if (at == length) stage = 4; break;
      case 4: if (b == sum >> 8) stage = 5; else { bad++; stage = 0; } break;
      case 5: stage = 0; if (b == (sum & 255)) order(kind, buf, length); else bad++; break;
    }
  }
}

static void look(uint32_t t) {
  static uint32_t seen = 0;
  static uint8_t last = 0, same = 0;
  static uint8_t open = 0;
  if (t == seen) return;
  seen = t;
  // the emergency stop counts after three milliseconds, buttons after thirty
  if (halted()) { if (open < 3 && ++open == 3) { pressed = true; allOff(HALTED); tell(); } }
  else { if (open >= 3) { pressed = false; tell(); } open = 0; }
  uint8_t in = 0;
  for (uint8_t i = 0; i < 4; i++) if (digitalRead(BUTTONS[i]) == LOW) in |= 1 << i;
  if (in != last) { last = in; same = 0; } else if (same < 30 && ++same == 30 && in != inputs) { inputs = in; tell(); }
}

static void blink(uint32_t t) {
  const bool on = state == ON ? true : state == HALTED ? (t & 128) != 0 : state == RESTING ? (t & 256) != 0 : ready ? (t & 1023) < 512 : (t & 1023) < 60;
  digitalWrite(LED_BUILTIN, on ? HIGH : LOW);
}

void setup() {
  Serial.begin(115200);
  pinMode(LED_BUILTIN, OUTPUT);
  pinMode(ESTOP_PIN, INPUT_PULLUP);
  for (uint8_t i = 0; i < 4; i++) pinMode(BUTTONS[i], INPUT_PULLUP);
  Wire.begin();
  // a short circuit in the cable to the servo boards must not stop this program
#if defined(WIRE_HAS_TIMEOUT)
  Wire.setWireTimeout(3000, true);
#elif defined(ARDUINO_ARCH_RP2040)
  Wire.setTimeout(4, true);
#elif defined(ARDUINO_ARCH_ESP32)
  Wire.setTimeOut(4);
#endif
  Wire.setClock(400000);
  for (uint8_t c = 0; c < 4; c++) { const uint8_t off = 0x10; chipWrite(c, 0xFD, &off, 1); }
  slips = 0;
#if defined(__AVR__)
  if (EEPROM.read(0) == 0x0A) for (uint8_t i = 0; i < 8; i++) id[i] = EEPROM.read(1 + i);
#elif defined(ARDUINO_ARCH_RP2040)
  pico_unique_board_id_t u; pico_get_unique_board_id(&u); memcpy(id, u.id, 8);
#elif defined(ARDUINO_ARCH_ESP32)
  const uint64_t mac = ESP.getEfuseMac(); memcpy(id, &mac, 8);
#endif
}

void loop() {
  static uint32_t frame = 0, checked = 0;
  const uint32_t t = millis();
  listen();
  look(t);
  if (t - frame >= 20) { frame = t - frame > 100 ? t : frame + 20; step(t); blink(t); }
  if (t - checked >= 500) { checked = t; if (used) chipCheck(); }
  if (ready && t - told >= 250) tell();
}
