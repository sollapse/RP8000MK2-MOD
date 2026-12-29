/* Test harness for the RP-8000 MK2 firmware 1.13 MIDI patch, run on QEMU's
   mps2-an385 (Cortex-M3; RAM at 0 holds the flash image, RAM at 0x20000000 the
   firmware's SRAM_U). The test image (run_tests.py) is the firmware image, this
   harness after it at 0x20000 and the scenario table at 0x30000. The harness
   calls the firmware's code as the firmware's main loop does: the MIDI packet
   dispatcher at 0x8EA0; the ADC task's steps for a new reading of a dial or of
   a half of the pitch fader (the filter at 0xB1C4, then the handler from the
   table at 0x10A8C); and the functions the main loop calls at 0x61F2, which is
   the ADC task in the stock image and the patch's report task in the patched
   one, and at 0x61E6, the button task; the refresh of the pads' levels at 0x5FD8,
   and 0x55E8, which gives what goes to the pads' controller for a level, and
   its setup command; the interrupt handler's call at 0xCBE6 and 0x4294, which
   light the rows of LEDs, with RAM in place of their pins; 0xB890, which sets
   the strobe, with RAM in place of its timer; and, at another call that the
   patch takes over, the function called there, so that each image runs its own.
   The ADC task drives the ADC, which the board does not have: in both images
   run_tests.py puts a stand-in at 0xB650 that counts its calls in
   adc_task_calls, and stand-ins for the functions that erase and program the
   flash memory, which is RAM here. It also moves what both images keep below
   0x20000000 to LOWER, for the board has no RAM there. The harness prints one
   line per step through semihosting. Unaligned accesses trap, as they do on the
   Cortex-M0+. */
#include <stdint.h>

/* The steps, one word for the operation and then its arguments, up to OP_END;
   at 0x30000 (harness.ld). */
extern const uint32_t scenarios[];
extern volatile uint32_t adc_task_calls; /* harness.ld */

#define FW_RAM_START 0x20000000u
#define FW_RAM_END   0x20003000u
#define LOWER        0x20004000u   /* for 0x1FFFF000-0x1FFFFFFF (run_tests.py) */
#define OWN          (LOWER + 0x400) /* the patch's settings, 26 bytes (struct own in settings.c), */
#define PASS         (OWN + 26)    /* the count of the passes after them, whether SHIFT + START/STOP is held */
#define KEYS         (OWN + 27)    /* down, */
#define REPLY        (OWN + 28)    /* the packet of the control's memory that is due, 16 bits, */
#define TO_STORE     (OWN + 30)    /* the options that are to be stored, */
#define MEMORY       (LOWER + 0x224) /* the control's memory, as far as it goes out by SysEx: 2776 bytes, */
#define TABLES       (LOWER + 0x4BC) /* and what its calibration has measured (PLACES, struct tables, and the first sixteen */
#define TABLES_SIZE  376u          /* bytes of struct motor, in motor.c), */
#define STORED       0x0001F8E4u   /* the options in the flash memory, then the tables; and once more 0x400 further on */
#define PKT          0x20000524u
#define OPTIONS      (PKT + 0x11)  /* the firmware's options: bit 0 it reports by MIDI */
#define DECK         (PKT + 0x54)
#define QUEUE        (PKT + 0x59)  /* USB-MIDI output queue: 100 packets of 4 bytes, */
#define QUEUE_WRITE  (PKT + 0x1E9) /* its write index */
#define QUEUE_READ   (PKT + 0x1EA) /* and read index */
#define RING_INDEX   (PKT + 0x37B) /* TT LINK ring's write index */
#define COLORS       (PKT + 0x382) /* the pads' colors, */
#define COLORS_END   (COLORS + 640) /* 160 bytes for each deck */
#define TURNED       (PKT + 0x602) /* the scroll dial, 0x40 and its steps since it was last read */
#define CC0          (PKT + 0x607) /* the torque dial's MIDI value */
#define CC1          (PKT + 0x609) /* the brake dial's */
#define BEND_REPORT  (PKT + 0x60C) /* the pitch bend the firmware reports, 16 bits; +2 the one it last sent */
#define ADC          0x20000448u
#define TORQUE_POS   (ADC + 0x0E)  /* the dials' filtered readings, 16 bits */
#define BRAKE_POS    (ADC + 0x12)
#define TORQUE       (ADC + 0x22)  /* torque limit, 16 bits */
#define BRAKE70      (ADC + 0x24)
#define BRAKE        (ADC + 0x25)  /* brake time in tenths */
#define PITCH_BEND   (ADC + 0x2A)  /* the patch's: a MIDI pitch bend in effect (bit 15) and its value, 16 bits */
#define RATE         (ADC + 0x30)  /* brake ramp, 32 bits */
#define ADC_PERIOD   (ADC + 0x34)  /* the target period, 32 bits, */
#define TARGET       (ADC + 0x38)  /* from the target speed, 32 bits */
#define MOTION       0x200004A4u   /* the motor's: +4 and +6 16 bits, +0xA its drive for its period */
#define RAMP_PERIOD  0x200004E8u   /* the motor's: the ramp's period, */
#define PERIOD       0x200004ECu   /* the target period */
#define RAMP_COPY    0x200004F0u   /* and the ramp's again, 32 bits each */
#define SPEED        0x20000B91u   /* the patch's speed state, */
#define BLINK        0x20000BB3u   /* and blink clock */
#define STARTUP      0x20000BA0u   /* 16 bits; while nonzero, the ADC task calls the handlers for every reading */
#define ACT_A        0x20000BBAu   /* set by 0xB208, which the handlers call */
#define ACT_B        0x20000BBBu
#define SPEED_BYTE   0x20000BE8u   /* panel state + 0x20: bit 3 33 1/3, bit 2 45, bit 1 78 */
#define MOTOR        0x20000BE9u   /* panel state + 0x21, bit 0 running */
#define PANEL22      0x20000BEAu
#define ENABLE       0x20000BECu   /* panel state + 0x24, bit 0 START/STOP drives the motor */
#define EVENT        0x20000BF1u   /* panel state + 0x29, bit 0 START/STOP pressed, bit 2 45, bit 6 33 */
#define HELD         0x20000BF2u   /* panel state + 0x2A: the buttons down, bit 2 45, bit 6 33 */
#define LEVELS       0x20000C1Eu   /* 4 bytes for each of the 8 pads: its red, green and blue, and another LED */
#define PAD_NEXT     0x20000C3Fu   /* the pad whose levels go to the controller next, or 0x8F: its setup command */
#define DIGITS       0x20000C47u   /* what the display shows, a byte for each of the four digits */
#define LEDS         0x20000C4Bu   /* bit 7 33, bit 6 45, bit 1 Pitch Reset */
#define ROW          0x20000C4Cu   /* the row of LEDs that is lit, of which the patch has its own */
#define MODE         0x20000C4Du   /* display mode: 5 torque, 6 brake time */
#define TIMEOUT      0x20000C52u   /* 16 bits, the display mode's */
#define IDLE         0x20000C56u   /* 16 bits, cleared by 0xB208 */
#define NO_PITCH     0x20000C5Au   /* bit 0 set while the display does not show the pitch */
#define SHOWN_PITCH  0x20000B80u   /* for the pitch that a computer sends: the one that the display shows */
#define PADS         0x20000BCFu   /* panel state + 7: the pads that have been pressed */
#define SETTINGS     0x0001F800u   /* the firmware's settings in the flash memory, twice in 2 KiB */
#define PP_NOTE      0x20000C65u   /* bit 3: a Platter Play note set the motor's period */
#define TICKED       0x20000B8Cu   /* set by the interrupt handler every 250 microseconds, for the main loop */
#define COUNTDOWN    0x20000BACu   /* what the handler's call counts down */
#define PINS         0x20005000u   /* for 0x400FF000, where the ports are (run_tests.py): */
#define ROW_PINS     (PINS + 0x40) /* port B, with those that switch the six rows of LEDs, */
#define SEGMENT_PINS (PINS + 0x80) /* and port C, with those for the eight LEDs in a row */
#define TIMER        0x20005100u   /* for 0x40039000, TPM1, the strobe's timer: +8 its MOD, +0x10 its C0V */
#define SCB_CCR      0xE000ED14u

#define DISPATCHER   0x00008EA1u   /* firmware functions, Thumb */
#define PAD_OUTPUT   0x000055E9u
#define PAD_REFRESH  0x00005FD9u
#define FILTER       0x0000B1C5u
#define BRAKE_DIAL   0x0000B31Du
#define DIAL_TABLE   0x00010A8Cu
#define MAIN_LOOP_BL 0x000061F2u
#define BUTTON_BL    0x000061E6u   /* in the main loop */
#define ROW_BL       0x0000CBE6u   /* in the interrupt handler of the 250 microseconds */
#define ROW_TASK     0x00004295u   /* the main loop's part for the rows of LEDs */
#define STROBE       0x0000B891u

#define B(a) (*(volatile uint8_t *)(a))
#define H(a) (*(volatile uint16_t *)(a))
#define W(a) (*(volatile uint32_t *)(a))

enum { OP_END, OP_RESET, OP_SEND, OP_CONSUME, OP_SETEV, OP_SETMOTOR, OP_SETEN,
       OP_DIAL, OP_TICK, OP_DRAIN, OP_RESYNC, OP_POKE, OP_BUTTONS, OP_SENDBT,
       OP_CALL, OP_CALLBL, OP_STROBE, OP_SENDFADER, OP_SYSEX, OP_PADS, OP_ROWS, OP_REPLY };

/* harness_asm.S: a bit set = register not preserved; r2 and r3 from fw_args;
   the r0-r3 the function returns in fw_out, r0 also as fw_result */
uint32_t call_firmware(uint32_t a0, uint32_t a1, uint32_t fn);
extern uint32_t fw_result, fw_out[4], fw_args[2];

static uint32_t step_result; /* the r0 of a call step */
static uint8_t sent[32];     /* what a pads step's firmware gives for the pads' LEVELS, */
static uint32_t setup;       /* and for the setup command's three bytes, */
static int pads_sent;        /* in a pads step */
static uint32_t lit[6][2];   /* a row's pin and its LEDs', for six rows in turn, */
static int rows_lit;         /* in a rows step */

static void sh_write0(const char *s)
{
  register uint32_t r0 __asm__("r0") = 0x04;
  register const char *r1 __asm__("r1") = s;
  __asm__ volatile("bkpt 0xab" : "+r"(r0) : "r"(r1) : "memory");
}

__attribute__((noreturn)) static void sh_exit(int ok)
{
  register uint32_t r0 __asm__("r0") = 0x18;
  register uint32_t r1 __asm__("r1") = ok ? 0x20026u : 0x20023u;
  __asm__ volatile("bkpt 0xab" : : "r"(r0), "r"(r1) : "memory");
  for (;;) {
  }
}

static char line[1400]; /* enough for all fields and 99 packets */
static unsigned pos;

static void put_str(const char *s)
{
  while (*s && pos < sizeof line - 2)
    line[pos++] = *s++;
}

static void put_hex(uint32_t v, int digits)
{
  for (int i = digits - 1; i >= 0 && pos < sizeof line - 2; --i)
    line[pos++] = "0123456789abcdef"[(v >> (4 * i)) & 15];
}

static void put_field(const char *name, uint32_t v, int digits)
{
  put_str(" ");
  put_str(name);
  put_str("=");
  put_hex(v, digits);
}

/* The first n of LEVELS' bytes for each of the 8 pads. */
static void put_pads(const uint8_t *v, uint32_t n)
{
  for (uint32_t i = 0; i < 8 * n; ++i) {
    if (i && i % n == 0)
      put_str(",");
    put_hex(v[i], 2);
  }
}

static void flush(void)
{
  line[pos++] = '\n';
  line[pos] = 0;
  sh_write0(line);
  pos = 0;
}

__attribute__((noreturn)) static void fail(const char *s)
{
  pos = 0;
  put_str(s);
  flush();
  sh_exit(0);
}

static uint8_t is_shown[FW_RAM_END - FW_RAM_START]; /* shown(), for each byte of the firmware's RAM */

/* What the trace shows apart from the hash: the bytes that the patch and the
   firmware's own button task and dial handlers may change, the ones where the
   patch keeps a MIDI pitch bend and has the firmware report it, the pads'
   colors and levels, the display's digits, and the row of LEDs that is lit. */
static int shown(uint32_t a)
{
  return a == EVENT || a == MOTOR || a == PANEL22 || a == ENABLE || a == CC0 || a == CC1 || a == ACT_A || a == ACT_B ||
         a == MODE || (a >= TIMEOUT && a < TIMEOUT + 2) || (a >= IDLE && a < IDLE + 2) ||
         (a >= TORQUE_POS && a < TORQUE_POS + 2) || (a >= BRAKE_POS && a < BRAKE_POS + 2) ||
         (a >= TORQUE && a <= BRAKE) || (a >= RATE && a < ADC_PERIOD + 4) || (a >= QUEUE && a <= QUEUE_READ) ||
         (a >= RAMP_PERIOD && a < RAMP_COPY + 4) || a == SPEED || a == BLINK || a == HELD || a == PADS ||
         (a >= DIGITS && a <= ROW) || a == NO_PITCH || a == TURNED || (a >= SHOWN_PITCH && a < SHOWN_PITCH + 4) ||
         (a >= MOTION + 4 && a < MOTION + 8) ||
         (a >= MOTION + 0xA && a < MOTION + 0xC) ||
         (a >= PITCH_BEND && a < PITCH_BEND + 2) || (a >= BEND_REPORT && a < BEND_REPORT + 4) ||
         (a >= COLORS && a < COLORS_END) || (a >= LEVELS && a < LEVELS + 32 && (a - LEVELS) % 4 != 3);
}

/* FNV-1a over the firmware's RAM from a to end; for the rest of it, all of it
   with 0 for what the trace shows. */
static uint32_t ram_hash(uint32_t a, uint32_t end, int rest)
{
  uint32_t h = 2166136261u;
  for (; a < end; ++a) {
    uint8_t b = B(a);
    if (rest && is_shown[a - FW_RAM_START])
      b = 0;
    h = (h ^ b) * 16777619u;
  }
  return h;
}

/* And over the flash memory's part for settings, without the patch's. */
static uint32_t settings_hash(void)
{
  uint32_t h = 2166136261u;
  for (uint32_t a = SETTINGS; a < SETTINGS + 0x800; ++a)
    h = (h ^ ((a & 0x3FFu) - (STORED & 0x3FFu) < 4 + TABLES_SIZE ? 0 : B(a))) * 16777619u;
  return h;
}

static uint32_t last_write; /* the queue's write index at the last trace */

static void trace(uint32_t step, uint32_t regs)
{
  put_str("T ");
  put_hex(step, 4);
  put_field("ev", B(EVENT), 2);
  put_field("mo", B(MOTOR), 2);
  put_field("en", B(ENABLE), 2);
  put_field("ri", B(RING_INDEX), 2);
  put_field("h", ram_hash(FW_RAM_START, FW_RAM_END, 1), 8);
  put_field("hs", settings_hash(), 8);
  put_field("r", regs, 3);
  put_field("p0", H(TORQUE_POS), 4);
  put_field("p1", H(BRAKE_POS), 4);
  put_field("c0", B(CC0), 2);
  put_field("c1", B(CC1), 2);
  put_field("tq", H(TORQUE), 4);
  put_field("b7", B(BRAKE70), 2);
  put_field("br", B(BRAKE), 2);
  put_field("rt", W(RATE), 8);
  put_field("e2", B(PANEL22), 2);
  put_field("aa", B(ACT_A), 2);
  put_field("ab", B(ACT_B), 2);
  put_field("md", B(MODE), 2);
  put_field("to", H(TIMEOUT), 4);
  put_field("ic", H(IDLE), 4);
  put_field("qw", B(QUEUE_WRITE), 2);
  put_field("qr", B(QUEUE_READ), 2);
  put_field("at", adc_task_calls, 4);
  put_field("sp", B(SPEED_BYTE), 2);
  put_field("hd", B(HELD), 2);
  put_field("pn", B(PP_NOTE), 2);
  put_field("s0", B(SPEED), 2);
  put_field("s1", B(BLINK), 2);
  put_field("lb", B(LEDS), 2);
  put_field("tg", W(TARGET), 8);
  put_field("ap", W(ADC_PERIOD), 8);
  put_field("pd", W(PERIOD), 8);
  put_field("rp", W(RAMP_PERIOD), 8);
  put_field("rc", W(RAMP_COPY), 8);
  put_field("m4", H(MOTION + 4), 4);
  put_field("m6", H(MOTION + 6), 4);
  put_field("dv", H(MOTION + 0xA), 4);
  put_field("fr", step_result, 8);
  put_field("sm", W(TIMER + 8), 8);
  put_field("sc", W(TIMER + 0x10), 8);
  put_field("pb", H(PITCH_BEND), 4);
  put_field("pr", H(BEND_REPORT), 4);
  put_field("pe", H(BEND_REPORT + 2), 4);
  put_field("cl", ram_hash(COLORS, COLORS_END, 0), 8);
  put_str(" ow=");
  for (uint32_t i = 0; i < 26; ++i)
    put_hex(B(OWN + i), 2);
  put_field("ky", B(KEYS), 2);
  put_field("ts", B(TO_STORE), 2);
  put_field("rq", H(REPLY), 4);
  put_str(" dg=");
  for (uint32_t i = 0; i < 4; ++i)
    put_hex(B(DIGITS + i), 2);
  put_field("np", B(NO_PITCH), 2);
  put_field("lp", W(SHOWN_PITCH), 8);
  put_field("pa", B(PADS), 2);
  put_field("tu", B(TURNED), 2);
  put_field("f0", W(STORED), 8);
  put_field("f1", W(STORED + 0x400), 8);
  put_field("kt", ram_hash(TABLES, TABLES + TABLES_SIZE, 0), 8);
  put_field("k0", ram_hash(STORED + 4, STORED + 4 + TABLES_SIZE, 0), 8);
  put_field("k1", ram_hash(STORED + 0x404, STORED + 0x404 + TABLES_SIZE, 0), 8);
  put_str(" lv=");
  uint8_t level[24];
  for (uint32_t i = 0; i < 24; ++i)
    level[i] = B(LEVELS + i / 3 * 4 + i % 3);
  put_pads(level, 3);
  put_field("su", setup, 6);
  put_str(" sd=");
  if (pads_sent)
    put_pads(sent, 4);
  else
    put_str("-");
  put_str(" rw=");
  for (uint32_t i = 0; i < 6 && rows_lit; ++i) {
    put_str(i ? "," : "");
    put_hex(lit[i][0], 5);
    put_str(":");
    put_hex(lit[i][1], 4);
  }
  if (!rows_lit)
    put_str("-");
  /* the packets queued since the last trace */
  put_str(" q=");
  uint32_t end = B(QUEUE_WRITE);
  if (end == last_write)
    put_str("-");
  for (uint32_t i = last_write, n = 0; i != end && n < 100; i = (i + 1) % 100, ++n) {
    if (n)
      put_str(",");
    for (uint32_t k = 0; k < 4; ++k)
      put_hex(B(QUEUE + 4 * i + k), 2);
  }
  last_write = end;
  flush();
}

void fault_report(const uint32_t *frame)
{
  pos = 0;
  put_str("FAULT pc=");
  put_hex(frame[6], 8);
  put_str(" lr=");
  put_hex(frame[5], 8);
  put_str(" cfsr=");
  put_hex(W(0xE000ED28u), 8);
  put_str(" hfsr=");
  put_hex(W(0xE000ED2Cu), 8);
  put_str(" bfar=");
  put_hex(W(0xE000ED38u), 8);
  flush();
  sh_exit(0);
}

/* The target of the Thumb-2 BL at a, as a Thumb address. */
static uint32_t bl_target(uint32_t a)
{
  uint32_t hi = H(a), lo = H(a + 2);
  if ((hi & 0xF800u) != 0xF000u || (lo & 0xD000u) != 0xD000u)
    fail("NO BL at a call site");
  uint32_t s = (hi >> 10) & 1, i1 = !(((lo >> 13) & 1) ^ s), i2 = !(((lo >> 11) & 1) ^ s);
  uint32_t offset = (s << 24) | (i1 << 23) | (i2 << 22) | ((hi & 0x3FFu) << 12) | ((lo & 0x7FFu) << 1);
  if (s)
    offset |= 0xFE000000u;
  return (a + 4 + offset) | 1;
}

/* A port's pins after a call, from those before it: at +4 is what the call has
   set, at +8 what it has cleared before that. */
static uint32_t pins(uint32_t port, uint32_t before)
{
  uint32_t now = (before & ~W(port + 8)) | W(port + 4);
  W(port + 4) = W(port + 8) = 0;
  return now;
}

/* The display's memory with something else in it, or as it was again. */
static void other_display(void)
{
  for (uint32_t a = DIGITS; a <= LEDS; ++a)
    B(a) = (uint8_t)~B(a);
  B(NO_PITCH) ^= 1;
}

void harness_main(void)
{
  W(SCB_CCR) |= 1u << 3; /* UNALIGN_TRP */
  sh_write0("BEGIN\n");
  for (uint32_t a = FW_RAM_START; a < FW_RAM_END; ++a)
    is_shown[a - FW_RAM_START] = (uint8_t)shown(a);
  const uint32_t main_loop_call = bl_target(MAIN_LOOP_BL);
  const uint32_t *p = scenarios;
  for (uint32_t step = 0;; ++step) {
    step_result = 0;
    pads_sent = rows_lit = 0;
    setup = 0;
    switch (*p++) {
    case OP_END:
      sh_write0("END\n");
      sh_exit(1);
    case OP_RESET:
      for (uint32_t a = FW_RAM_START; a < FW_RAM_END; a += 4)
        W(a) = 0;
      for (uint32_t a = LOWER; a < LOWER + 0x1000; a += 4)
        W(a) = 0;
      last_write = 0;
      B(DECK) = (uint8_t)p[0];
      B(MOTOR) = (uint8_t)p[1];
      B(EVENT) = (uint8_t)p[2];
      B(ENABLE) = (uint8_t)p[3];
      B(SPEED_BYTE) = (uint8_t)p[4];
      B(OPTIONS) = 1;
      if (p[5] < 128) { /* the patch's settings, as at power-on with these options stored; 255 in the stock image */
        B(OWN) = B(TO_STORE) = (uint8_t)p[5];
        B(OWN + 3) = 0xFF;
        B(OWN + 5) = (uint8_t)((p[5] & 3) << 5);
        B(OWN + 7) = B(OWN + 20) = 64;
        B(OWN + 8) = p[5] & 4 ? 127 : 0;
        for (uint32_t i = 9; i < 17; ++i)
          B(OWN + i) = 0xFF;
        B(OWN + 17) = 128;
      }
      p += 6;
      W(TIMER + 8) = W(TIMER + 0x10) = 0;
      trace(step, 0);
      break;
    case OP_SEND: {
      uint32_t source = p[0];
      B(PKT + 5) = (uint8_t)p[1];
      B(PKT + 6) = (uint8_t)p[2];
      B(PKT + 7) = (uint8_t)p[3];
      B(PKT + 8) = (uint8_t)p[4];
      p += 5;
      trace(step, call_firmware(source, 0, DISPATCHER));
      break;
    }
    case OP_CONSUME: /* what the firmware's button task does with the press */
      if (B(EVENT) & 1) {
        B(EVENT) = B(EVENT) & ~1u;
        if (B(ENABLE) & 1)
          B(MOTOR) = B(MOTOR) ^ 1u;
      }
      trace(step, 0);
      break;
    case OP_SETEV:
      B(EVENT) = (uint8_t)*p++;
      trace(step, 0);
      break;
    case OP_SETMOTOR:
      B(MOTOR) = (uint8_t)*p++;
      trace(step, 0);
      break;
    case OP_SETEN:
      B(ENABLE) = (uint8_t)*p++;
      trace(step, 0);
      break;
    case OP_DIAL: { /* the ADC task with a new reading of channel i (0 torque, 1 brake, 2 and 3 the pitch fader) */
      uint32_t i = p[0], reading = p[1];
      p += 2;
      H(ADC + 4 + 2 * i) = (uint16_t)reading;
      uint32_t regs = call_firmware(ADC + 0x0C + 4 * i, reading, FILTER);
      if (fw_result || H(STARTUP))
        regs |= call_firmware(0, 0, W(DIAL_TABLE + 4 * i));
      trace(step, regs);
      break;
    }
    case OP_TICK: /* the main loop's call at 0x61F2; every eighth one reports, this one */
      B(PASS) = 0;
      trace(step, call_firmware(0, 0, main_loop_call));
      break;
    case OP_DRAIN: /* USB sends what is queued */
      B(QUEUE_READ) = B(QUEUE_WRITE);
      trace(step, 0);
      break;
    case OP_RESYNC: { /* what the 33 and 45 buttons do after changing the speed (0xC378, 0xC6D4) */
      B(BRAKE) = 0;
      uint32_t regs = call_firmware(0, 0, BRAKE_DIAL);
      if (B(MODE) == 6) {
        B(MODE) = 0;
        H(TIMEOUT) = 0;
      }
      trace(step, regs);
      break;
    }
    case OP_POKE: { /* address, value, size */
      uint32_t a = p[0], v = p[1], size = p[2];
      p += 3;
      if (size == 1)
        B(a) = (uint8_t)v;
      else if (size == 2)
        H(a) = (uint16_t)v;
      else
        W(a) = v;
      trace(step, 0);
      break;
    }
    case OP_BUTTONS: { /* the buttons down, the presses, then the button task */
      B(HELD) = (uint8_t)p[0];
      B(EVENT) = B(EVENT) | (uint8_t)p[1];
      p += 2;
      trace(step, call_firmware(0, 0, bl_target(BUTTON_BL)));
      break;
    }
    case OP_SENDBT: { /* a packet, then a press of the buttons down and the button task, then none down */
      uint32_t source = p[0];
      B(PKT + 5) = (uint8_t)p[1];
      B(PKT + 6) = (uint8_t)p[2];
      B(PKT + 7) = (uint8_t)p[3];
      B(PKT + 8) = (uint8_t)p[4];
      uint32_t regs = call_firmware(source, 0, DISPATCHER);
      B(HELD) = (uint8_t)p[5];
      B(EVENT) = B(EVENT) | (uint8_t)p[6];
      p += 7;
      regs |= call_firmware(0, 0, bl_target(BUTTON_BL));
      B(HELD) = 0;
      trace(step, regs);
      break;
    }
    case OP_CALL:   /* function, r0-r3 */
    case OP_CALLBL: { /* the function a BL calls, r0-r3 */
      uint32_t fn = p[-1] == OP_CALL ? p[0] : bl_target(p[0]);
      fw_args[0] = p[3];
      fw_args[1] = p[4];
      uint32_t regs = call_firmware(p[1], p[2], fn);
      fw_args[0] = fw_args[1] = 0;
      step_result = fw_result;
      p += 5;
      trace(step, regs);
      break;
    }
    case OP_STROBE: /* the strobe, with its timer's MOD and C0V */
      W(TIMER + 8) = p[0];
      W(TIMER + 0x10) = p[1];
      p += 2;
      trace(step, call_firmware(0, 0, STROBE));
      break;
    case OP_SENDFADER: { /* a packet, then the pitch fader's halves where the ADC task leaves them, then a function */
      uint32_t source = p[0], plus = p[5], minus = p[6], fn = p[7];
      B(PKT + 5) = (uint8_t)p[1];
      B(PKT + 6) = (uint8_t)p[2];
      B(PKT + 7) = (uint8_t)p[3];
      B(PKT + 8) = (uint8_t)p[4];
      p += 8;
      uint32_t regs = call_firmware(source, 0, DISPATCHER);
      H(ADC + 0x0A) = (uint16_t)plus; /* channel 3, the + half: its reading, */
      H(ADC + 0x18) = (uint16_t)plus; /* the filter's own */
      H(ADC + 0x1A) = (uint16_t)plus; /* and the filtered one */
      H(ADC + 0x08) = (uint16_t)minus; /* channel 2, the - half */
      H(ADC + 0x14) = (uint16_t)minus;
      H(ADC + 0x16) = (uint16_t)minus;
      if (fn)
        regs |= call_firmware(0, 0, fn);
      trace(step, regs);
      break;
    }
    case OP_SYSEX: { /* a SysEx message, its source, length and bytes, in its cable-0 USB-MIDI packets */
      uint32_t source = p[0], left = p[1], regs = 0;
      p += 2;
      while (left) {
        uint32_t n = left < 3 ? left : 3;
        B(PKT + 5) = (uint8_t)(left > 3 ? 4 : 4 + n);
        for (uint32_t i = 0; i < 3; ++i)
          B(PKT + 6 + i) = i < n ? (uint8_t)p[i] : 0;
        p += n;
        left -= n;
        regs |= call_firmware(source, 0, DISPATCHER);
      }
      trace(step, regs);
      break;
    }
    case OP_PADS: { /* the refresh of all 8 pads, one a call, then what goes to their controller: levels, setup */
      uint32_t regs = 0;
      for (uint32_t i = 0; i < 8; ++i)
        regs |= call_firmware(0, 0, PAD_REFRESH);
      for (uint32_t i = 0; i < 32; ++i) {
        regs |= call_firmware(i / 4, i % 4, PAD_OUTPUT);
        sent[i] = (uint8_t)fw_result;
      }
      uint8_t next = B(PAD_NEXT);
      B(PAD_NEXT) = 0x8F;
      for (uint32_t i = 0; i < 3; ++i) {
        regs |= call_firmware(0, i, PAD_OUTPUT);
        setup = setup << 8 | (uint8_t)fw_result;
      }
      B(PAD_NEXT) = next;
      pads_sent = 1;
      trace(step, regs);
      break;
    }
    case OP_ROWS: { /* seven times 250 microseconds, and the last six rows: the interrupt's call in the middle of a pass,
                       where the display's memory can hold what is not to be seen, then the main loop's part */
      uint32_t regs = 0, row = pins(ROW_PINS, 0), leds = pins(SEGMENT_PINS, 0);
      for (uint32_t i = 0; i < 7; ++i) {
        other_display();
        regs |= call_firmware(COUNTDOWN, 0, bl_target(ROW_BL));
        other_display();
        B(TICKED) = 1;
        regs |= call_firmware(0, 0, ROW_TASK);
        row = pins(ROW_PINS, row);
        leds = pins(SEGMENT_PINS, leds);
        if (i) {
          lit[i - 1][0] = row;
          lit[i - 1][1] = leds;
        }
      }
      rows_lit = 1;
      trace(step, regs);
      break;
    }
    case OP_REPLY: { /* the main loop's call, and USB sends the queue, until the control's memory has gone; the result: how many
                        packets that took, or the first wrong one of them. They are 4 F0 7D 06, 1388 halfwords from MEMORY on,
                        which nothing changes between the call and here, and 5 F7 00 00 */
      uint32_t regs = 0, wrong = 0, n = 0;
      for (; H(REPLY) && n < 2000; ++n) {
        uint32_t i = H(REPLY), at = QUEUE + 4 * B(QUEUE_WRITE);
        regs |= call_firmware(0, 0, main_loop_call);
        uint32_t v = H(MEMORY + 2 * i - 4), want = i == 1 ? 0x067DF004u : i == 1390 ? 0xF705u
                         : 4 | v >> 14 << 8 | (v >> 7 & 127) << 16 | (v & 127) << 24;
        uint32_t has = B(at) | (uint32_t)B(at + 1) << 8 | (uint32_t)B(at + 2) << 16 | (uint32_t)B(at + 3) << 24;
        if (!wrong && (has != want || B(QUEUE_WRITE) != (B(QUEUE_READ) + 1) % 100))
          wrong = 0x80000000u | i;
        B(QUEUE_READ) = B(QUEUE_WRITE);
      }
      last_write = B(QUEUE_WRITE);
      step_result = wrong ? wrong : n;
      trace(step, regs);
      break;
    }
    default:
      fail("BAD OP");
    }
  }
}
