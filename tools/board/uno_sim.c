/* An Arduino Uno with up to four servo boards (PCA9685), imitated down to the pin: for testing the real board program without hardware.
 *
 *   gcc -O2 -o uno_sim uno_sim.c -lsimavr -lelf -lutil
 *   uno_sim program.elf|program.hex [--link /tmp/ttyUNO] [--chips 2] [--boot bootloader.hex] [--mcu atmega2560]
 *
 * It prints the name of a serial port that behaves like the USB port of the board. Orders on its standard input:
 *   pulses           what every pin and every socket gives now, as one line of JSON (microseconds, 0: no pulses)
 *   pin 2 0          the level at a pin
 *   sag 0            servo board 0 loses its supply for a moment      gone 0 / back 0   its cable is pulled out and put in again
 *   reset            what opening a real port does                    quit
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <pty.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>

#include <simavr/avr_ioport.h>
#include <simavr/avr_twi.h>
#include <simavr/avr_uart.h>
#include <simavr/sim_avr.h>
#include <simavr/sim_elf.h>
#include <simavr/sim_io.h>

static avr_t *avr;
static int tty = -1, spare = -1, xon = 1;
static avr_irq_t *uart_in;
static int mega; /* only its serial port and its servo boards are imitated */

/* ------------------------------------------------------------ servo boards */
typedef struct { uint8_t reg[256], at, first, on; int there; avr_irq_t *irq; } chip_t;
static chip_t chip[4];
static int chips = 2;

static void chip_sag(chip_t *c) { memset(c->reg, 0, sizeof c->reg); c->reg[0] = 0x11; c->reg[1] = 0x04; c->reg[0xFE] = 0x1E; for (int i = 0; i < 16; i++) c->reg[9 + 4 * i] = 0x10; }
static void chip_write(chip_t *c, uint8_t v) {
	uint8_t r = c->at;
	if (r >= 0xFA && r <= 0xFD) for (int i = 0; i < 16; i++) c->reg[6 + 4 * i + (r - 0xFA)] = v;
	else if (r == 0xFE) { if (c->reg[0] & 0x10) c->reg[r] = v; } /* only while it sleeps */
	else if (r == 0) c->reg[0] = v & 0x7F;
	else c->reg[r] = v;
	if (c->reg[0] & 0x20) c->at++;
}
static void on_twi(struct avr_irq_t *irq, uint32_t value, void *param) {
	chip_t *c = param; int n = c - chip; (void)irq;
	avr_twi_msg_irq_t v; v.u.v = value;
	if (v.u.twi.msg & TWI_COND_STOP) c->on = 0;
	if (v.u.twi.msg & TWI_COND_START) {
		c->on = 0; c->first = 1;
		if (c->there && (v.u.twi.addr >> 1) == 0x40 + n) { c->on = 1; avr_raise_irq(c->irq + TWI_IRQ_INPUT, avr_twi_irq_msg(TWI_COND_ACK, v.u.twi.addr, 1)); }
	}
	if (!c->on) return;
	if (v.u.twi.msg & TWI_COND_WRITE) {
		avr_raise_irq(c->irq + TWI_IRQ_INPUT, avr_twi_irq_msg(TWI_COND_ACK, v.u.twi.addr, 1));
		if (c->first) { c->at = v.u.twi.data; c->first = 0; } else chip_write(c, v.u.twi.data);
	}
	if (v.u.twi.msg & TWI_COND_READ) { avr_raise_irq(c->irq + TWI_IRQ_INPUT, avr_twi_irq_msg(TWI_COND_READ, v.u.twi.addr, c->reg[c->at])); if (c->reg[0] & 0x20) c->at++; }
}
static double chip_us(chip_t *c, int ch) {
	uint8_t *r = c->reg + 6 + 4 * ch;
	if (!c->there || (c->reg[0] & 0x10) || (r[3] & 0x10)) return 0;
	double period = (c->reg[0xFE] + 1) * 4096 / 25.0;
	if (r[1] & 0x10) return period;
	int on = r[0] | (r[1] & 15) << 8, off = r[2] | (r[3] & 15) << 8;
	return ((off - on) & 4095) * period / 4096;
}

/* ------------------------------------------------------------ pins */
typedef struct { avr_cycle_count_t up, seen; double us; int level; } pin_t;
static pin_t pins[20];
static avr_irq_t *pin_irq(int p) { return p < 8 ? avr_io_getirq(avr, AVR_IOCTL_IOPORT_GETIRQ('D'), p) : p < 14 ? avr_io_getirq(avr, AVR_IOCTL_IOPORT_GETIRQ('B'), p - 8) : avr_io_getirq(avr, AVR_IOCTL_IOPORT_GETIRQ('C'), p - 14); }
static void on_pin(struct avr_irq_t *irq, uint32_t value, void *param) {
	pin_t *p = param; (void)irq;
	if (value && !p->level) p->up = avr->cycle;
	if (!value && p->level) { p->us = (avr->cycle - p->up) / 16.0; p->seen = avr->cycle; }
	p->level = value;
}

/* ------------------------------------------------------------ serial port */
static void on_uart(struct avr_irq_t *irq, uint32_t value, void *param) { uint8_t b = value; (void)irq; (void)param; if (write(tty, &b, 1) < 0 && errno != EAGAIN && errno != EIO) perror("tty"); }
static void on_xon(struct avr_irq_t *irq, uint32_t value, void *param) { (void)irq; (void)value; (void)param; xon = 1; }
static void on_xoff(struct avr_irq_t *irq, uint32_t value, void *param) { (void)irq; (void)value; (void)param; xon = 0; }

static void levels(void) { if (mega) return; for (int p = 2; p < 20; p++) if (p < 3 || p > 13) avr_raise_irq(pin_irq(p), 1); /* pulled up */ }

static void order(char *l) {
	int a = 0, b = 0; char w[16] = "";
	if (sscanf(l, "%15s %d %d", w, &a, &b) < 1) return;
	if (!strcmp(w, "pulses")) {
		printf("{\"pins\":{");
		for (int p = 3, k = 0; p < 14; p++) { pin_t *q = pins + p; double age = (avr->cycle - q->seen) / 16e6; if (p == 13) continue; printf("%s\"D%d\":%.1f", k++ ? "," : "", p, q->level && (avr->cycle - q->up) / 16.0 > 30000 ? -1.0 : q->seen && age < 0.06 ? q->us : 0.0); }
		printf("},\"led\":%d,\"boards\":[", pins[13].level);
		for (int c = 0; c < chips; c++) { printf("%s[", c ? "," : ""); for (int i = 0; i < 16; i++) printf("%s%.1f", i ? "," : "", chip_us(chip + c, i)); printf("]"); }
		printf("],\"t\":%.3f}\n", avr->cycle / 16e6);
	} else if (!strcmp(w, "pin")) { avr_raise_irq(pin_irq(a), b); printf("ok\n"); }
	else if (!strcmp(w, "sag")) { chip_sag(chip + (a & 3)); printf("ok\n"); }
	else if (!strcmp(w, "gone")) { chip[a & 3].there = 0; printf("ok\n"); }
	else if (!strcmp(w, "back")) { chip_sag(chip + (a & 3)); chip[a & 3].there = 1; printf("ok\n"); }
	else if (!strcmp(w, "reset")) { avr_reset(avr); avr->data[0x54] = 2; /* MCUSR: from outside */ xon = 1; levels(); printf("ok\n"); }
	else if (!strcmp(w, "quit")) exit(0);
	fflush(stdout);
}

/* Puts an Intel HEX file into the flash memory. Returns the lowest address. */
static uint32_t load_hex(const char *name) {
	FILE *f = fopen(name, "r"); char l[600]; uint32_t base = 0, low = ~0u;
	if (!f) { perror(name); exit(1); }
	while (fgets(l, sizeof l, f)) {
		unsigned len, at, kind, b;
		if (sscanf(l, ":%2x%4x%2x", &len, &at, &kind) != 3) continue;
		if (kind == 4 && sscanf(l + 9, "%4x", &b) == 1) base = b << 16;
		if (kind == 2 && sscanf(l + 9, "%4x", &b) == 1) base = b << 4;
		if (kind) continue;
		if (base + at < low) low = base + at;
		for (unsigned i = 0; i < len; i++) if (sscanf(l + 9 + 2 * i, "%2x", &b) == 1) avr->flash[base + at + i] = b;
	}
	fclose(f); avr->codeend = avr->flashend;
	return low;
}

int main(int n, char **v) {
	const char *program = NULL, *link = NULL, *boot = NULL, *mcu = "atmega328p";
	for (int i = 1; i < n; i++) { if (!strcmp(v[i], "--link")) link = v[++i]; else if (!strcmp(v[i], "--chips")) chips = atoi(v[++i]); else if (!strcmp(v[i], "--boot")) boot = v[++i]; else if (!strcmp(v[i], "--mcu")) mcu = v[++i]; else program = v[i]; }
	avr = avr_make_mcu_by_name(mcu); if (!avr) return 1; avr_init(avr); mega = !strcmp(mcu, "atmega2560"); avr->frequency = 16000000; avr->log = 1;
	if (program && strstr(program, ".elf")) { elf_firmware_t f = {0}; if (elf_read_firmware(program, &f)) return 1; f.frequency = 16000000; avr_load_firmware(avr, &f); }
	else if (program) load_hex(program);
	if (boot) avr->reset_pc = avr->pc = load_hex(boot);
	else if (!program) return 1;

	if (!mega) for (int p = 3; p < 14; p++) avr_irq_register_notify(pin_irq(p), on_pin, pins + p);
	static const char *names[2] = {"8>twi.in", "8<twi.out"};
	for (int c = 0; c < chips; c++) {
		chip_sag(chip + c); chip[c].there = 1;
		chip[c].irq = avr_alloc_irq(&avr->irq_pool, 0, 2, names);
		avr_irq_register_notify(chip[c].irq + TWI_IRQ_OUTPUT, on_twi, chip + c);
		avr_connect_irq(chip[c].irq + TWI_IRQ_INPUT, avr_io_getirq(avr, AVR_IOCTL_TWI_GETIRQ(0), TWI_IRQ_INPUT));
		avr_connect_irq(avr_io_getirq(avr, AVR_IOCTL_TWI_GETIRQ(0), TWI_IRQ_OUTPUT), chip[c].irq + TWI_IRQ_OUTPUT);
	}
	uint32_t flags = 0; avr_ioctl(avr, AVR_IOCTL_UART_SET_FLAGS('0'), &flags); /* nothing on our own output, and no pauses while a program waits for its serial port */
	avr_irq_register_notify(avr_io_getirq(avr, AVR_IOCTL_UART_GETIRQ('0'), UART_IRQ_OUTPUT), on_uart, NULL);
	avr_irq_register_notify(avr_io_getirq(avr, AVR_IOCTL_UART_GETIRQ('0'), UART_IRQ_OUT_XON), on_xon, NULL);
	avr_irq_register_notify(avr_io_getirq(avr, AVR_IOCTL_UART_GETIRQ('0'), UART_IRQ_OUT_XOFF), on_xoff, NULL);
	uart_in = avr_io_getirq(avr, AVR_IOCTL_UART_GETIRQ('0'), UART_IRQ_INPUT);

	char name[128]; struct termios raw; memset(&raw, 0, sizeof raw); cfmakeraw(&raw);
	if (openpty(&tty, &spare, name, &raw, NULL)) { perror("openpty"); return 1; } /* our own end stays open, so that the port survives a client that leaves */
	fcntl(tty, F_SETFL, O_NONBLOCK); fcntl(0, F_SETFL, O_NONBLOCK);
	if (link) { unlink(link); if (symlink(name, link)) perror("link"); }
	printf("%s\n", name); fflush(stdout);
	avr->data[0x54] = 2; levels();

	struct timespec t0, t; clock_gettime(CLOCK_MONOTONIC, &t0);
	avr_cycle_count_t begun = avr->cycle, next = 0; char line[256]; int len = 0;
	for (;;) {
		if (avr->pc == 0 && avr->cycle > 1) { /* the simulator takes a jump to the beginning for a crash; a start program does just that */
			uint16_t word = avr->flash[0] | avr->flash[1] << 8;
			if (word == 0xFFFF && boot) { avr_reset(avr); avr->data[0x54] = 2; continue; } /* empty: a real chip runs on through nothing until it meets the start program again */
			avr->pc = word == 0x940C ? 2 * (avr->flash[2] | avr->flash[3] << 8) : (word & 0xF000) == 0xC000 ? 2 * ((word & 0xFFF) + 1) : 2;
			avr->cycle += 3;
		}
		int s = avr_run(avr);
		if (s == cpu_Done || s == cpu_Crashed) { fprintf(stderr, "the program has stopped (%d) at %x\n", s, avr->pc); return 2; }
		if (avr->cycle < next) continue;
		next = avr->cycle + 1000; /* 62 microseconds; a byte takes 87 */
		uint8_t b;
		static avr_cycle_count_t gap = 0;
		if (xon && avr->cycle >= gap && read(tty, &b, 1) == 1) { avr_raise_irq(uart_in, b); gap = avr->cycle + 1389; }
		clock_gettime(CLOCK_MONOTONIC, &t);
		double wall = (t.tv_sec - t0.tv_sec) + (t.tv_nsec - t0.tv_nsec) / 1e9, sim = (avr->cycle - begun) / 16e6;
		if (sim - wall > 0.001) usleep(500); else if (wall - sim > 0.2) { t0 = t; begun = avr->cycle; } /* a busy PC: go on from here */
		static int often = 0;
		if (++often % 8 == 0) { char c; ssize_t r; while ((r = read(0, &c, 1)) == 1) { if (c == '\n') { line[len] = 0; order(line); len = 0; } else if (len < 250) line[len++] = c; } }
	}
}
