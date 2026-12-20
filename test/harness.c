/* Test harness for the RP-8000 MK2 firmware 1.13 MIDI patch, run on QEMU's
   mps2-an385 (Cortex-M3; RAM at 0 holds the flash image, RAM at 0x20000000 the
   firmware's SRAM_U). The test image (run_tests.py) is the firmware image, this
   harness after it at 0x20000 and the scenario table at 0x30000. The harness
   calls the firmware's code as the firmware's main loop does: the MIDI packet
   dispatcher at 0x8EA0; the ADC task's steps for a new reading of a dial (the
   filter at 0xB1C4, then the dial's handler from the table at 0x10A8C); and
   the function the main loop calls at 0x61F2, which is the ADC task in the
   stock image and the patch's report task in the patched one. The ADC task
   drives the ADC, which the board does not have: in both images run_tests.py
   puts a stand-in at 0xB650 that counts its calls in adc_task_calls. The
   harness prints one line per step through semihosting. Unaligned accesses
   trap, as they do on the Cortex-M0+. */
#include <stdint.h>

/* The steps, one word for the operation and then its arguments, up to OP_END;
   at 0x30000 (harness.ld). */
extern const uint32_t scenarios[];
extern volatile uint32_t adc_task_calls; /* harness.ld */

#define FW_RAM_START 0x20000000u
#define FW_RAM_END   0x20003000u
#define PKT          0x20000524u
#define DECK         (PKT + 0x54)
#define QUEUE        (PKT + 0x59)  /* USB-MIDI output queue: 100 packets of 4 bytes, */
#define QUEUE_WRITE  (PKT + 0x1E9) /* its write index */
#define QUEUE_READ   (PKT + 0x1EA) /* and read index */
#define RING_INDEX   (PKT + 0x37B) /* TT LINK ring's write index */
#define CC0          (PKT + 0x607) /* the torque dial's MIDI value */
#define CC1          (PKT + 0x609) /* the brake dial's */
#define ADC          0x20000448u
#define TORQUE_POS   (ADC + 0x0E)  /* the dials' filtered readings, 16 bits */
#define BRAKE_POS    (ADC + 0x12)
#define TORQUE       (ADC + 0x22)  /* torque limit, 16 bits */
#define BRAKE70      (ADC + 0x24)
#define BRAKE        (ADC + 0x25)  /* brake time in tenths */
#define REPORTED     (ADC + 0x26)  /* the patch's: the values last reported, 2 bytes */
#define RATE         (ADC + 0x30)  /* brake ramp, 32 bits */
#define STARTUP      0x20000BA0u   /* 16 bits; while nonzero, the ADC task calls the handlers for every reading */
#define ACT_A        0x20000BBAu   /* set by 0xB208, which the handlers call */
#define ACT_B        0x20000BBBu
#define MOTOR        0x20000BE9u   /* panel state + 0x21, bit 0 running */
#define PANEL22      0x20000BEAu
#define ENABLE       0x20000BECu   /* panel state + 0x24, bit 0 START/STOP drives the motor */
#define EVENT        0x20000BF1u   /* panel state + 0x29, bit 0 START/STOP pressed */
#define MODE         0x20000C4Du   /* display mode: 5 torque, 6 brake time */
#define TIMEOUT      0x20000C52u   /* 16 bits, the display mode's */
#define IDLE         0x20000C56u   /* 16 bits, cleared by 0xB208 */
#define SCB_CCR      0xE000ED14u

#define DISPATCHER   0x00008EA1u   /* firmware functions, Thumb */
#define FILTER       0x0000B1C5u
#define BRAKE_DIAL   0x0000B31Du
#define DIAL_TABLE   0x00010A8Cu
#define MAIN_LOOP_BL 0x000061F2u

#define B(a) (*(volatile uint8_t *)(a))
#define H(a) (*(volatile uint16_t *)(a))
#define W(a) (*(volatile uint32_t *)(a))

enum { OP_END, OP_RESET, OP_SEND, OP_CONSUME, OP_SETEV, OP_SETMOTOR, OP_SETEN,
       OP_DIAL, OP_TICK, OP_DRAIN, OP_RESYNC, OP_POKE };

/* harness_asm.S: a bit set = register not preserved; the function's r0 in fw_result */
uint32_t call_firmware(uint32_t a0, uint32_t a1, uint32_t fn);
extern uint32_t fw_result;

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

static char line[1100];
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

/* What the trace shows apart from the hash: the bytes that the patch and the
   firmware's own button task and dial handlers may change. */
static int shown(uint32_t a)
{
  return a == EVENT || a == MOTOR || a == PANEL22 || a == CC0 || a == CC1 || a == ACT_A || a == ACT_B ||
         a == MODE || (a >= TIMEOUT && a < TIMEOUT + 2) || (a >= IDLE && a < IDLE + 2) ||
         (a >= TORQUE_POS && a < TORQUE_POS + 2) || (a >= BRAKE_POS && a < BRAKE_POS + 2) ||
         (a >= TORQUE && a < REPORTED + 2) || (a >= RATE && a < RATE + 4) || (a >= QUEUE && a <= QUEUE_READ);
}

/* FNV-1a over the rest of the firmware's RAM. */
static uint32_t ram_hash(void)
{
  uint32_t h = 2166136261u;
  for (uint32_t a = FW_RAM_START; a < FW_RAM_END; ++a) {
    uint8_t b = B(a);
    if (shown(a))
      b = 0;
    h = (h ^ b) * 16777619u;
  }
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
  put_field("h", ram_hash(), 8);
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
    fail("NO BL at the main loop's call");
  uint32_t s = (hi >> 10) & 1, i1 = !(((lo >> 13) & 1) ^ s), i2 = !(((lo >> 11) & 1) ^ s);
  uint32_t offset = (s << 24) | (i1 << 23) | (i2 << 22) | ((hi & 0x3FFu) << 12) | ((lo & 0x7FFu) << 1);
  if (s)
    offset |= 0xFE000000u;
  return (a + 4 + offset) | 1;
}

void harness_main(void)
{
  W(SCB_CCR) |= 1u << 3; /* UNALIGN_TRP */
  sh_write0("BEGIN\n");
  const uint32_t main_loop_call = bl_target(MAIN_LOOP_BL);
  const uint32_t *p = scenarios;
  for (uint32_t step = 0;; ++step) {
    switch (*p++) {
    case OP_END:
      sh_write0("END\n");
      sh_exit(1);
    case OP_RESET:
      for (uint32_t a = FW_RAM_START; a < FW_RAM_END; a += 4)
        W(a) = 0;
      last_write = 0;
      B(DECK) = (uint8_t)p[0];
      B(MOTOR) = (uint8_t)p[1];
      B(EVENT) = (uint8_t)p[2];
      B(ENABLE) = (uint8_t)p[3];
      p += 4;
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
    case OP_DIAL: { /* the ADC task with a new reading of dial i (0 torque, 1 brake) */
      uint32_t i = p[0], reading = p[1];
      p += 2;
      H(ADC + 4 + 2 * i) = (uint16_t)reading;
      uint32_t regs = call_firmware(ADC + 0x0C + 4 * i, reading, FILTER);
      if (fw_result || H(STARTUP))
        regs |= call_firmware(0, 0, W(DIAL_TABLE + 4 * i));
      trace(step, regs);
      break;
    }
    case OP_TICK: /* the main loop's call at 0x61F2 */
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
    default:
      fail("BAD OP");
    }
  }
}
