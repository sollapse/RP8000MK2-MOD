"""Runs the code of the MIDI patch, and the firmware code it uses, from the
stock and the patched 1.13 image on QEMU's mps2-an385, and checks every step
against a reference model of each firmware.

usage: python run_tests.py STOCK.bin PATCHED.bin HARNESS.bin QEMU WORK_DIR

HARNESS.bin is the test harness (harness.c, harness_asm.S) as linked at 0x20000
by harness.ld and written by objcopy -O binary; the build makes it. Each image
is run from 0 as it is, except for
  - its first 16 vector table entries, which become the harness's;
  - the ADC task at 0xB650, which drives the ADC and here only counts its calls;
  - the functions that erase and program the flash memory, 0x1D20 and 0x1C74,
    which do the same here to the RAM that holds the image, and 0x0C08, which
    sets an output before that, and here does nothing;
  - the words that are addresses in 0x1FFFF000-0x1FFFFFFF, the lower part of the
    microcontroller's RAM, which the board does not have: they are moved to
    0x20004000-0x20004FFF;
  - and those of the two ports with the LEDs' pins, which is RAM at 0x20005000
    here, and of the strobe's timer, at 0x20005100.
The test image is the firmware image, the harness at 0x20000 and the scenario
table at 0x30000, loaded by QEMU as a raw image.
Where the patched image is to do with MIDI what the stock image does with the
33 and 45 buttons, its step differs: the stock image's table has the press of
the buttons in place of nothing, or a press that sets the same speed byte
where the patched image selects 16 2/3 rpm, which is 33 1/3 with the motor's
periods doubled. So too for the pitch fader's range, by notes 8 to 10 and the
8% and 16% buttons. Where the patched image takes the pitch from a MIDI pitch
bend, both images get the pitch fader's readings at a position that gives the
same target speed, and the stock image's step calls 0xB44C after them, as the
patched image does for the pitch bend. The SysEx messages for a pad's color and
for the control's memory go to both, and the stock image does nothing with them.
Checked at every step, against the model:
  - the press event, motor and START/STOP-drives-motor bytes;
  - the dials' readings and what their handlers set: the torque limit and its
    0-127 value, the brake time, its ramp and 0-127 value, the display mode and
    its time, and the bytes that their helper 0xB208 sets;
  - the USB-MIDI output queue: the packets queued in the step and its indexes;
  - the calls of the ADC task: one each time the main loop calls at 0x61F2;
  - the speed byte, the buttons down, the patch's speed state and blink clock,
    the 33 and 45 LEDs, and the period and flash of the strobe's timer;
  - the patch's settings (settings.c): its options, the settings as they are
    and as last reported, what note 16 and Control Change 90 ask of the motor's
    control, the options menu's page and text, the turns and stops until a
    calibration is done, which packet of the control's memory is to be sent
    next, and whether SHIFT + START/STOP is held down; the options to store, and
    those in the flash memory, twice, and what a calibration has measured there
    and in the RAM (hashed); the scroll dial's steps; and what the display shows;
  - the patch's MIDI pitch bend, the pitch bend the firmware reports and the
    one it last sent;
  - the pads' colors, all 640 bytes of them (hashed); the levels of red, green
    and blue that each image works out from them for the 8 pads; and what it
    then sends to the pads' controller, at the brightness set, with the other
    LED of each pad's four and the setup command: levels of 31 in the stock
    image and of 127 in the patched one;
  - the six rows of LEDs, the display's four digits and the buttons' two: each
    lit alone and in its turn, with what the display's memory had for it at the
    end of a pass of the main loop;
  - the target period, the ramp's periods and those of Platter Play's notes
    and bends: in the patched image, the target period and a note's rounded to
    the nearest, where the stock image rounds them down, and all of them doubled
    at 16 2/3; and the motor's drive that the firmware works out from the period
    (0xA684, 0xA788), from its tables, for each image's own period;
  - r4-r11 and sp preserved across each call into the firmware;
  - the rest of the firmware's RAM (0x20000000-0x20002FFF, hashed) and the TT
    LINK ring index identical in both images, i.e. the patch changes nothing
    else, and the dispatcher still forwards and drops what it did; and the
    firmware's own settings in the flash memory likewise. The RAM is
    left out at the two steps where the patched image alone takes a pitch
    bend whose target speed no position of the pitch fader gives: values
    written down check its target speed and periods there.
Where the button task, the LED update or another of the firmware's own
functions runs, the model takes what it set from the stock image's trace, so
that the patched image is checked against the stock one there. For the
firmware's reports (0x761C) it takes the packets the stock image queued, with
note 3 of the report of the speed as the patched image sends it.
For the patched image, many steps also carry values written down to expect.
At the end the reader of the control's memory, tools/read_calibration.py, gets
such a message, with values at the addresses that the steps use.
"""
import functools
import os
import runpy
import struct
import subprocess
import sys

OPS = {'end': 0, 'reset': 1, 'send': 2, 'sendfw': 2, 'consume': 3, 'setev': 4, 'setmotor': 5, 'seten': 6,
       'dial': 7, 'tick': 8, 'drain': 9, 'resync': 10, 'poke': 11, 'buttons': 12, 'sendbt': 13, 'call': 14,
       'callbl': 15, 'strobe': 16, 'sendfader': 17, 'sysex': 18, 'pads': 19, 'rows': 20, 'reply': 21}
ON, OFF, CC, BEND = 0x09, 0x08, 0x0B, 0x0E  # cable-0 USB-MIDI headers
SYSEX = {4: 3, 5: 1, 6: 2, 7: 3}  # those of a SysEx message's packets, with their bytes: 4 the ones before the last
DRIVER = 0x30  # and the USB driver's own
HEAD, IMAGE_SIZE = 0x30, 0x20000  # the update file: header, then the flash image for address 0
HARNESS, SCENARIOS = 0x20000, 0x30000  # where harness.ld puts the harness and the scenario table
SETTINGS = 0x1F800  # the stored settings, 1 KiB twice
ADC_TASK, ADC_TASK_STOCK = 0xB650, b'\xf8\xb5'  # push {r3-r7, lr}
ADC_TASK_CALLS = 0x201F0000  # harness.ld's adc_task_calls
# The ADC task's stand-in: ldr r0, [pc, #8]; ldr r1, [r0]; adds r1, #1;
# str r1, [r0]; bx lr; (2 bytes of padding); .word ADC_TASK_CALLS
ADC_TASK_STAND_IN = bytes.fromhex('024801680131016070470000') + struct.pack('<I', ADC_TASK_CALLS)
# The stand-ins for the flash memory's functions, by address: programming whole
# longwords, which only clears bits (push {r4, lr}; adds r2, #3; lsrs r2, r2,
# #2; lsls r2, r2, #2; 1: subs r2, #1; bmi 2f; ldrb r3, [r1, r2]; ldrb r4, [r0,
# r2]; ands r3, r4; strb r3, [r0, r2]; b 1b; 2: movs r0, #0; pop {r4, pc});
# erasing 1 KiB (movs r3, #0xFF; movs r2, #1; lsls r2, r2, #10; 1: subs r2, #1;
# strb r3, [r0, r2]; bne 1b; movs r0, #0; bx lr); and bx lr.
FLASH_STAND_INS = {0x1C74: bytes.fromhex('10b5033292089200013a04d48b5c845c23408354f8e7002010bd'),
                   0x1D20: bytes.fromhex('ff2301229202013a8354fcd100207047'), 0x0C08: bytes.fromhex('7047')}
LOWER, MOVED = 0x1FFFF000, 0x20004000  # the lower part of the RAM, 4 KiB, and where harness.c has it
PORTS, PINS = 0x400FF000, 0x20005000  # the ports, and where harness.c has the two with the LEDs' pins, at +0x40 and +0x80:
TIMER, TIMER_RAM = 0x40039000, 0x20005100  # the strobe's timer, TPM1, and where harness.c has it
ROW_PINS = 0x2, 0x4, 0x8, 0x100, 0x200, 0x40000  # each row's, and those of its LEDs, for the bits of its byte
SEGMENT_PINS = 0x8, 0x4, 0x2, 0x1, 0x400, 0x800, 0x1000, 0x2000
TORQUE, BRAKE, FADER_MINUS, FADER_PLUS = 0, 1, 2, 3  # the dials and the pitch fader's halves, as the ADC task numbers them
# Call sites whose function the patch replaces, and firmware functions (Thumb).
LED_CALL, PERIOD_DIV, RAMP_DIV, START_STOP_RAMP, NOTE_DIV = 0x61DE, 0xB582, 0xC73C, 0xC180, 0x5CCA
SET_SPEED, RAMP = 0xB44D, 0xC709
NOTE_PERIOD, PLATTER_BEND, PLATTER_BEND_END = 0x5C65, 0xBE35, 0xBDD5  # Platter Play: a note, a bend, its end
REPORTS = 0x761D  # the firmware's reports of notes and controllers, from the main loop (through 0x894C)
SYSEX_PARSER = 0x80E1  # and what it does with a whole SysEx message
PANEL_TASK, MENU_TASK = 0x894D, 0x921F  # what calls 0x761C, or lights the options menu's pads; the pads and the dial
LOAD_CALL, STORE, DEFAULTS_CALL = 0x63C6, 0x6675, 0xBD3A  # the settings: loaded at power-on, stored, set back
UDIV = 0x2665  # the library's division
# How `over` in src/motor.s begins, which the patched image has somewhere (movs r3, #255; 1: lsrs r0, r0, #1; adds r3, #1;
# lsrs r1, r0, #11; bne 1b).
OVER = bytes.fromhex('ff2340080133c10afbd1')

PKT, ADC, MOTION = 0x20000524, 0x20000448, 0x200004A4
# The bytes the scenarios set directly, and the model's name for each.
POKES = {0x1F8E4: 'f0', 0x1FCE4: 'f1', 0x1FA58: 'kind0', 0x1FE58: 'kind1', MOVED + 0x400: 'options', MOVED + 0x411: 'guide', MOVED + 0x419: 'left',
         MOVED + 0x41B: 'ky', MOVED + 0x41E: 'ts', MOVED + 0x224: 'angle', MOVED + 0x22A: 'finding', MOVED + 0x7FC: 'record',
         MOVED + 0xCF8: 'last', MOVED + 0xCFC: 'beyond',
         **{MOVED + 0x4BC + 4 * i: f'table{i}' for i in range(94)}, PKT + 0x602: 'turned', PKT + 0x610: 'pause',
         0x20000BCF: 'pads', 0x20000C5A: 'np',
         PKT + 0x0E: 'usb', PKT + 0x0F: 'serato', PKT + 0x10: 'p10', PKT + 0x11: 'p11', PKT + 0x12: 'timed',
         PKT + 0x638: 'length', PKT + 0x648: 'time', PKT + 0x4A: 'pm0', PKT + 0x4C: 'pm1',
         PKT + 0x4E: 'pm2', PKT + 0x50: 'pm3', PKT + 0x54: 'deck', PKT + 0x1EA: 'qr',
         ADC + 0x2C: 'ramp',
         ADC + 0x34: 'ap', 0x20000C04: 'ppn', 0x20000C16: 'count',
         ADC + 0x38: 'target', MOTION + 0x44: 'rp', MOTION + 0x48: 'pd', MOTION + 0x4C: 'rc', 0x20000BA0: 'startup',
         0x20000BB8: 'ticks', 0x20000BBB: 'ab', 0x20000BCA: 'p02', 0x20000BE8: 'sp', 0x20000BEA: 'e2', 0x20000BEB: 'p23',
         0x20000C4D: 'md', 0x20000C52: 'to', 0x20000C60: 'check', 0x20000C62: 'bright', 0x20000C65: 'pn',
         **{0x20000C21 + 4 * i: f'other{i}' for i in range(8)}}
ADDRESS = {name: a for a, name in POKES.items()}
# The fields of a trace line besides the hash, ring index and registers.
FIELDS = ('ev', 'mo', 'en', 'p0', 'p1', 'c0', 'c1', 'tq', 'b7', 'br', 'rt', 'e2', 'aa', 'ab', 'md', 'to', 'ic',
          'qw', 'qr', 'q', 'at', 'sp', 'hd', 'pn', 's0', 's1', 'ow', 'ky', 'ts', 'rq', 'dg', 'np', 'lp', 'pa', 'tu', 'f0',
          'f1',
          'kt', 'k0', 'k1', 'lb', 'tg', 'ap', 'pd', 'rp', 'rc', 'm4', 'm6', 'dv', 'fr', 'sm', 'sc', 'pb', 'pr', 'pe', 'cl',
          'lv', 'su', 'sd', 'rw')
TEXT = ('q', 'ow', 'dg', 'lv', 'sd', 'rw')  # those that are not one number
P11_ONLY = 0x01  # PKT+0x11, the firmware's options: bit 0 it reports by MIDI,
P11 = 0x11  # and bit 4 the two speed buttons together select 78
# The patch's settings, 'ow' (struct own in settings.c): from NOW those that it
# reports, as they are, by the number of their Control Change - 85, or as
# BY_HAND, note 15; from TOLD the same as last reported.
OPTIONS, NOW, TOLD, GUIDE, GUIDED, HELD, FROM, CONNECTED, PAGE, TEXT_SHOWN, TEXT_TIME, LEFT = 0, 1, 9, *range(17, 26)
ALL, RPM, LOCK, PLACE, ARC, BY_HAND, HOLD = range(2, 9)
# The names that the scenarios use for some of its bytes, and what they give:
# the lock 0-3; auto start 0 or 1; how many steps ahead the platter is to be,
# or NOWHERE; the turns and stops until a calibration is done.
OWN_NAMES = {'op': lambda b: b[OPTIONS], 'lk': lambda b: b[NOW + LOCK] >> 5, 'bh': lambda b: b[NOW + BY_HAND] // 127,
             'ar': lambda b: b[NOW + ARC], 'gu': lambda b: (b[GUIDE] + 128 & 0xFF) - 128, 'gd': lambda b: b[GUIDED],
             'ho': lambda b: b[HELD], 'fm': lambda b: b[FROM], 'pg': lambda b: b[PAGE], 'tt': lambda b: b[TEXT_TIME],
             'lf': lambda b: b[LEFT]}
NOWHERE = -128
# The options' bits besides the platter lock's two; MEASURED: there is a calibration;
# OLD: what says so in earlier versions, whose calibration does not do: power-on takes it away.
MAY_START, NO_16, MEASURED, SHOW_SPEED, OLD = 4, 8, 16, 64, 160
TURNS = 84  # those of a calibration, and its stops, which come last
KEPT = 380  # the bytes that are stored with a calibration: a word with the options, then what it has measured,
KIND = 3 << 16  # in the last word but one, with two bytes of that: a calibration of an earlier version has not 3 there
SENT = 1390  # the packets with the control's memory: the first, 1388 halfwords, and the last
UNMEASURED = struct.pack('<III', 256, 32 << 16 | 1024, KIND | 0xCE1A)  # what the brake and the lock go by without one
# What the display shows instead of the pitch: in the options menu, which options
# the pads show; what a press has set: the platter lock, auto start, and the
# other options; and CAL.
MENU_TEXTS = {'1-8': '000902df', '9-13': '9f02098f', 'LOFF': 'd0dd5656', 'SOFt': '9edd56d2', 'MEd': '5d0dd6cb',
              'FIr': '56504200', 'AOFF': '5fdd5656', 'A On': '5f00dd4a', 'OFF': 'dd565600', 'On': 'dd4a0000',
              'CAL': 'd45fd000'}
TEXTS = [*MENU_TEXTS]  # by their numbers
LOCKS, STARTS = TEXTS[2:6], TEXTS[6:8]
SPEEDS = 16, 33, 45, 78  # what it shows for a speed
NUMERALS = bytes.fromhex('dd09c78f1b9ede0ddf9f')  # 0 to 9, from the firmware's table at 0xFC54
# The buttons down and pressed, (HELD, EVENT), that select a speed: 33 1/3 (or 16 2/3), 45, 78.
PRESS33, PRESS45, PRESS78 = (0x40, 0x40), (0x04, 0x04), (0x44, 0x44)
# And that select the pitch fader's range: +/-8%, +/-16%, +/-50% (the 16% button with both down).
PRESS8, PRESS16, PRESS50 = (0x10, 0x10), (0x20, 0x20), (0x30, 0x20)
# The notes that set the pads' colors, by the pads' mode, bit 0 on of the deck's
# mode word (PKT+0x4A + 2 * deck): CUE, CUE's second, USER 1, SAMPLER, its
# second, USER 2 and four LOOP modes. Without and with SHIFT, pads 1 to 8.
CUE, USER1, USER2 = ((range(a, a + 8), range(a + 8, a + 16)) for a in (20, 93, 109))
LOOP = (range(20, 28), (40, 41, 30, 31, 32, 33, 42, 43))
PAD_NOTES = (CUE, CUE, USER1, CUE, CUE, USER2, LOOP, LOOP, LOOP, LOOP)
COLOR_NOTES = (*range(20, 36), *range(40, 44), *range(93, 125))


def clamp(reading):  # 0xB18C: a reading of 5 to 1015 as 0 to 1010
    return 0 if reading <= 5 else min(reading - 5, 1010)


def fader_target(sp, plus, minus):  # 0xB44C's target speed from the pitch fader, without the quartz lock
    up = clamp(plus) > clamp(minus)
    r7, mult = (400, 20) if sp & 0x80 else (800, 20) if sp & 0x40 else (1000, 50)
    step = clamp(plus if up else minus) * r7 // 1010
    if step > 400 and sp & 0x20:
        step &= ~1
    return 100000 + step * mult if up else 100000 - step * mult


def bend_target(sp, value):  # the patch's from a pitch bend
    span = 8000 if sp & 0x80 else 16000 if sp & 0x40 else 50000
    if value >= 0x2000:
        return 100000 + ((value - 0x2000) * span + 4095) // 8191
    return 100000 - ((0x1FFF - value) * span + 4095) // 8191


# Deviations of a pitch bend from 0% (0x2000 up, 0x1FFF down), and the pitch
# fader's positions (readings - 5) that give the same target speed: in each
# range, and at +/-8% only.
SAME_IN_ALL_RANGES = {0: 0, 41: 6, 860: 107, 901: 112, 942: 117, 983: 122, 1761: 218, 1802: 223, 1843: 228,
                      1884: 233, 2662: 329, 2703: 334, 2744: 339, 2785: 344, 3604: 445, 3686: 455, 4505: 556,
                      4587: 566, 5406: 667, 8191: 1010}
SAME_AT_8 = {819: 101, 2027: 250, 4095: 505, 4096: 505}
for _sp, _pairs in ((0x88, {**SAME_IN_ALL_RANGES, **SAME_AT_8}), (0x48, SAME_IN_ALL_RANGES),
                    (0x28, SAME_IN_ALL_RANGES)):
    for _d, _x in _pairs.items():
        if (fader_target(_sp, _x + 5, 0) != bend_target(_sp, 0x2000 + _d)
                or fader_target(_sp, 0, _x + 5) != bend_target(_sp, 0x1FFF - _d)):
            sys.exit(f'pitch bend {_d} and the fader at {_x} differ at speed byte 0x{_sp:02x}')


def over(t):  # 2^22 / t as `over` in src/motor.s works it out
    halved, further = t >> 1, 0
    while halved > 2047:
        halved, further = halved >> 1, further + 1
    line = 2992 - halved
    return (2 * line - ((halved * line >> 10) * line >> 11)) >> further


for _t in (*range(1952, 10000), *range(10000, 1 << 25, 9973), (1 << 25) - 1):
    if not -0.006 * (1 << 22) / _t - 1 < over(_t) - (1 << 22) / _t < 0.006 * (1 << 22) / _t:
        sys.exit(f'2^22 / {_t} is off by more than 0.6% and the rounding: {over(_t)}')


def stored(options):  # the patch's options as the flash memory has them
    return 0x5AA50000 | (options ^ 0xFF) << 8 | options


AS_STOCK = "the stock image's"  # as a value to expect


def scenarios(divide):  # where the patched image has `over`
    s = []

    def step(op, args, want=None, note='', stock=None):
        s.append((op, tuple(args), want, note, None if stock is None else tuple(stock)))

    def reset(deck=0, motor=0, event=0, enable=1, speed=0x08, options=0, note=''):
        # as at power-on, with the patch's options; the stock image has none
        step('reset', (deck, motor, event, enable, speed, options), note=note,
             stock=(deck, motor, event, enable, speed, 0xFF))

    def send(src, b0, b1, b2, b3, want=None, note=''):
        step('send', (src, b0, b1, b2, b3), want, note)

    def sendfw(src, b0, b1, b2, b3, want=None, note=''):  # a packet the firmware itself acts on
        step('sendfw', (src, b0, b1, b2, b3), want, note)

    def cc(controller, value, want=None, note='', src=0, status=0xBB):
        send(src, CC, status, controller, value, want, note)

    def speed(value, want=None, note='', press=None, src=0, status=0xBB, header=CC):
        # CC 88 in the patched image; in the stock one, the press of the buttons
        # that sets the speed byte as it ends up, or none
        held, event = press or (0, 0)
        step('sendbt', (src, header, status, 88, value, 0, 0), want, note,
             (src, header, status, 88, value, held, event))

    def rng(number, want=None, note='', press=None, src=0, status=0x9B, header=ON, velocity=0x7F):
        # notes 8 to 10 in the patched image; in the stock one, the press of the
        # 8% and 16% buttons that sets the speed byte as it ends up, or none
        held, event = press or (0, 0)
        step('sendbt', (src, header, status, number, velocity, 0, 0), want, note,
             (src, header, status, number, velocity, held, event))

    def bend(d, up, want=None, note='', src=0, status=0xEB, data=None):
        # a pitch bend of d from 0% in the patched image, the pitch fader at the
        # position that gives the same target speed in both, and 0xB44C after it
        # in the stock image
        x = SAME_IN_ALL_RANGES.get(d, SAME_AT_8.get(d))
        value = 0x2000 + d if up else 0x1FFF - d
        plus, minus = (x + 5, 0) if up else (0, x + 5)
        lsb, msb = data or (value & 0x7F, value >> 7)
        step('sendfader', (src, BEND, status, lsb, msb, plus, minus, 0), want, note,
             (src, BEND, status, lsb, msb, plus, minus, SET_SPEED))

    def bend_alone(value, want, note):
        # a pitch bend in the patched image alone, whose target speed no
        # position of the pitch fader gives: the values written down check it,
        # and the next step that sets a target speed in both images brings
        # their RAM together again
        step('send', (0, BEND, 0xEB, value & 0x7F, value >> 7), dict(want, alone=True), note)

    def buttons(held, event, want=None, note='', stock=None):
        step('buttons', (held, event), want, note, stock)

    def consume(mo, note=''):
        step('consume', (), mo, note)

    def setev(v, note=''):
        step('setev', (v,), note=note)

    def setmotor(v, note=''):
        step('setmotor', (v,), note=note)

    def seten(v, note=''):
        step('seten', (v,), note=note)

    def dial(i, reading, want=None, note=''):
        step('dial', (i, reading), want, note)

    def tick(q=None, note=''):
        step('tick', (), None if q is None else {'q': q}, note)

    def drain(note=''):
        step('drain', (), note=note)

    def report(q, note=''):  # the main loop's call, then USB sends the queue
        tick(q, note)
        drain()

    def everything(torque=0, brake=0, speed=0x20, lock=0, place=64, arc=64, by_hand=0, deck=0):  # all reports
        values = (85, torque), (86, brake), (88, speed), (89, lock), (90, place), (91, arc)
        return ','.join([f'0b{0xBB + deck:02x}{c:02x}{v:02x}' for c, v in values]
                        + [f'09{0x9B + deck:02x}0f{127 * by_hand:02x}'])

    def resync(want=None, note=''):
        step('resync', (), want, note)

    def poke(name, value, size=1, note='', stock=None):
        step('poke', (ADDRESS[name], value, size), note=note,
             stock=None if stock is None else (ADDRESS[name], stock, size))

    def fresh():  # no target period stored, so that 0xB3BC stores the new one in both images
        poke('pd', 0, 4)
        poke('ap', 0, 4)

    def call(fn, a0=0, a1=0, want=None, note=''):
        step('call', (fn, a0, a1, 0, 0), want, note)

    def callbl(site, a0=0, a1=0, want=None, note=''):
        step('callbl', (site, a0, a1, 0, 0), want, note)

    def led(want=None, note=''):  # the main loop's call of the LED update
        callbl(LED_CALL, want=want, note=note)

    def power_on(first, second, want, note=''):  # these words with the options in the flash memory
        poke('f0', first, 4)
        poke('f1', second, 4)
        callbl(LOAD_CALL, want=want, note=note)

    def strobe(mod, c0v, want=None, note=''):
        step('strobe', (mod, c0v), want, note)

    def sysex(*data, note='', src=0):  # a SysEx message, or what is sent as one
        step('sysex', (src, len(data), *data), note=note)

    def color(deck, number, red, green, blue, note='', src=0):  # the patch's, for the pad of a note
        sysex(0xF0, 0x7D, 1, deck, number, red, green, blue, 0xF7, note=note, src=src)

    def color_note(deck, number, velocity, note=''):  # the firmware's: a Note On on channel 6 for deck 1 to 9 for deck 4
        send(0, ON, 0x94 + deck, number, velocity, note=note)

    def pads(*colors, note=''):
        # the refresh of the 8 pads, and red, green, blue and the other LED
        # (0-127, and 0 where left out) that then go to them; the pads after
        # the last one written down are off
        colors = [(*c, 0, 0, 0, 0)[:4] for c in (*colors, *((),) * (8 - len(colors)))]
        step('pads', (), {'sd': pads_text([level for c in colors for level in c]), 'su': 0x7F00BE}, note)

    def rows(note=''):  # the rows of the display and of the buttons' LEDs
        step('rows', (), note=note)

    def connect():  # the main loop runs until a host opens the USB MIDI port
        report('-', 'no host yet')
        poke('usb', 2, note='a host connects')

    # Note 1 on channel 12 (deck 1) sets the platter's state.
    reset(note='note 1, deck 1, channel 12')
    send(0, ON, 0x9B, 1, 0x7F, 1, 'Note On: start')
    consume(1)
    send(0, ON, 0x9B, 1, 0x7F, 0, 'Note On while running')
    consume(1)
    send(0, ON, 0x9B, 1, 0x00, 1, 'Note On velocity 0: stop')
    consume(0)
    send(0, ON, 0x9B, 1, 0x00, 0, 'velocity 0 while stopped')
    send(0, ON, 0x9B, 1, 0x01, 1, 'velocity 1 starts')
    consume(1)
    send(0, OFF, 0x8B, 1, 0x40, 1, 'Note Off with a release velocity: stop')
    consume(0)
    send(0, OFF, 0x8B, 1, 0x00, 0, 'Note Off while stopped')
    send(0, OFF, 0x8B, 1, 0x7F, 0, 'Note Off 127 is still off')
    send(0, ON, 0x9B, 1, 0x40, 1, 'start again')
    consume(1)
    send(0, OFF, 0x8B, 1, 0x7F, 1, 'Note Off 127: stop')
    consume(0)

    # The deck's own channel only: 12 + deck.
    reset(deck=0, note='deck 1 ignores the other channels')
    for status in (0x90, 0x93, 0x95, 0x9A, 0x9C, 0x9E, 0x9F):
        send(0, ON, status, 1, 0x7F, 0)
    send(0, ON, 0x9B, 1, 0x7F, 1)
    reset(deck=1, note='deck 2 answers on channel 13 only')
    send(0, ON, 0x9B, 1, 0x7F, 0)
    send(0, ON, 0x91, 1, 0x7F, 0, 'channel 2')
    send(0, ON, 0x9C, 1, 0x7F, 1)
    consume(1)
    send(0, OFF, 0x8B, 1, 0, 0, 'Note Off on channel 12')
    send(0, OFF, 0x8C, 1, 0, 1, 'Note Off on channel 13')
    consume(0)
    reset(deck=2, note='deck 3 answers on channel 14 only')
    send(0, ON, 0x9C, 1, 0x7F, 0)
    send(0, ON, 0x9D, 1, 0x7F, 1)
    reset(deck=3, note='deck 4 answers on channel 15 only')
    send(0, ON, 0x9D, 1, 0x7F, 0)
    send(0, ON, 0x9F, 1, 0x7F, 0, 'channel 16')
    send(0, ON, 0x9E, 1, 0x7F, 1)
    consume(1)
    send(0, ON, 0x9E, 1, 0x00, 1)
    consume(0)
    reset(deck=4, note='no deck 5: channel 16 stays unused')
    send(0, ON, 0x9F, 1, 0x7F, 0)
    reset(deck=0xFF)
    send(0, ON, 0x9A, 1, 0x7F, 0)
    send(0, ON, 0x9F, 1, 0x7F, 0)

    # Only a cable-0 Note On or Note Off of note 1.
    reset(note='other packets')
    send(0, 0x19, 0x9B, 1, 0x7F, 0, 'cable 1')
    send(0, 0x29, 0x9B, 1, 0x7F, 0, 'cable 2')
    send(0, ON, 0x8B, 1, 0x7F, 0, 'CIN 9 with a Note Off status byte')
    send(0, OFF, 0x9B, 1, 0x7F, 0, 'CIN 8 with a Note On status byte')
    send(0, 0x0B, 0x9B, 1, 0x7F, 0, 'CIN B with a Note On status byte')
    send(0, ON, 0x9B, 0, 0x7F, 0, 'note 0')
    send(0, ON, 0x9B, 0x81, 0x7F, 0, 'note byte with bit 7')
    send(0, ON, 0x9B, 0x41, 0x7F, 0, 'note 0x41')
    send(0, 0x0A, 0xAB, 1, 0x7F, 0, 'Poly Pressure on note 1')
    send(0, 0x0B, 0xBB, 1, 0x7F, 0, 'CC 1 on channel 12')
    send(0, 0x0B, 0xB0, 20, 0x7F, 0, 'CC 20 on channel 1')
    send(0, 0x0B, 0xB0, 21, 0x7F, 0, 'CC 21 on channel 1')
    send(0, 0x0C, 0xCB, 1, 0, 0, 'Program Change 1')
    send(0, 0x0E, 0xE0, 0, 0x40, 0, 'Pitch Bend on channel 1')
    send(0, 0x0F, 0xF8, 0, 0, 0, 'Clock')
    send(0, 0xFF, 0xFF, 0xFF, 0xFF, 0, 'no packet')
    send(0, ON, 0x95, 1, 0x7F, 0, 'note 1 on channel 6')
    send(0, ON, 0x9B, 2, 0x7F, 0, 'note 2 (Reverse) on')
    send(0, ON, 0x9B, 2, 0x00, 0, 'note 2 (Reverse) off')
    send(0, ON, 0x9B, 0x3C, 0x7F, 0, 'note 0x3C (Platter Play C4)')
    send(0, OFF, 0x8B, 0x3C, 0x40, 0, 'its Note Off')
    send(0, ON, 0x9B, 1, 0x7F, 1, 'note 1 after all that')
    consume(1)

    # Notes that came in on TT LINK count too (a USB MIDI controller there).
    reset(note='source 1 (TT LINK)')
    send(1, ON, 0x9B, 1, 0x7F, 1)
    consume(1)
    send(1, OFF, 0x8B, 1, 0x40, 1)
    consume(0)
    send(1, ON, 0x9B, 1, 0x00, 0)

    # A request and a press still waiting for the button task: the later one wins.
    reset(note='requests and a waiting press')
    setev(1, 'a panel press waits, motor off')
    send(0, OFF, 0x8B, 1, 0, 0, 'stop request after it wins')
    consume(0)
    setev(1, 'a panel press waits, motor off')
    send(0, ON, 0x9B, 1, 0x7F, 1, 'start request after it')
    consume(1)
    setev(1, 'a panel press waits, motor on')
    send(0, ON, 0x9B, 1, 0x7F, 0, 'start request after it wins')
    consume(1)
    send(0, ON, 0x9B, 1, 0x00, 1, 'stop, then before the button task runs ...')
    send(0, ON, 0x9B, 1, 0x7F, 0, '... start: the later request wins')
    consume(1)

    # Only bit 0 of the event byte changes; the motor and enable bytes are only read.
    reset(motor=0xFE, event=0xFE, enable=0xFF, note='other bits')
    send(0, ON, 0x9B, 1, 0x7F, 0xFF)
    reset(motor=0xFF, event=0xFF, enable=0xFF)
    send(0, ON, 0x9B, 1, 0x7F, 0xFE)
    reset(motor=0x00, event=0x06)
    send(0, OFF, 0x8B, 1, 0, 0x06)
    send(0, ON, 0x9B, 1, 0x7F, 0x07)
    reset(motor=0x08, note='braking (bit 3) is not running')
    send(0, ON, 0x9B, 1, 0x7F, 1)
    send(0, OFF, 0x8B, 1, 0, 0)

    # START/STOP not driving the motor (PANEL+0x24 bit 0 clear): requests do nothing.
    reset(enable=0, note='PANEL+0x24 bit 0 clear')
    send(0, ON, 0x9B, 1, 0x7F, 0)
    send(0, OFF, 0x8B, 1, 0, 0)
    setmotor(1)
    send(0, OFF, 0x8B, 1, 0, 0)
    setev(1, 'a press waits')
    send(0, ON, 0x9B, 1, 0x7F, 1, 'the press stays')
    send(0, OFF, 0x8B, 1, 0, 1, 'the press stays')
    reset(enable=0xFE, note='other bits of PANEL+0x24 set, bit 0 clear')
    send(0, ON, 0x9B, 1, 0x7F, 0)
    seten(1, 'bit 0 set')
    send(0, ON, 0x9B, 1, 0x7F, 1)

    # Torque by CC 85: the reading that gives the value, set where the filter
    # leaves the dial's, and what the dial's handler then sets; then the report.
    reset(note='CC 85: torque')
    connect()
    report(everything(), 'a host connects: everything is reported')
    report('-', 'once')
    for v, p0, tq in ((0, 5, 2670), (1, 13, 2674), (2, 21, 2679), (63, 507, 2983), (64, 514, 2987),
                      (100, 801, 3166), (126, 1008, 3295), (127, 1015, 12000)):
        cc(85, v, {'c0': v, 'p0': p0, 'tq': tq, 'md': 5, 'to': 200})
        report('-' if v == 0 else f'0bbb55{v:02x}')
    poke('md', 0, note='the display back to the pitch')
    cc(85, 127, {'c0': 127, 'md': 0}, 'the same value: the handler changes nothing')
    report('-', 'nor is it reported')
    cc(85, 0x80, {'c0': 127, 'p0': 1015}, 'a value byte with bit 7 counts as 127')
    cc(85, 0xFF, {'c0': 127, 'p0': 1015})
    cc(85, 0, {'c0': 0, 'p0': 5, 'tq': 2670})
    cc(85, 1, {'c0': 1, 'p0': 13}, 'two changes before the main loop reports ...')
    report('0bbb5501', '... the latest value only')

    # Brake time by CC 86: the brake dial's position, 0-127, for 0.0 to 6.0 s.
    reset(note='CC 86: brake time')
    connect()
    report(everything())
    cc(86, 0, {'br': 0, 'p1': 5, 'md': 0}, 'position 0: unchanged')
    for v, p1 in ((1, 13), (2, 21)):
        cc(86, v, {'br': 0, 'p1': p1, 'c1': v, 'md': 0}, 'still 0.0 s: the handler sets only its MIDI value')
        report(f'0bbb56{v:02x}', 'the position is reported')
    # 21 * 1010 + 126 is a multiple of 127: rounding up needs all of the 126.
    for v, p1, br, b7 in ((3, 29, 1, 1), (21, 173, 9, 11), (64, 514, 30, 35), (126, 1008, 59, 69),
                          (127, 1015, 60, 70)):
        cc(86, v, {'br': br, 'p1': p1, 'b7': b7, 'c1': v, 'md': 6, 'to': 200})
        report(f'0bbb56{v:02x}')
    cc(86, 0x80, {'br': 60, 'p1': 1015}, 'a value byte with bit 7 counts as 127: unchanged')
    cc(86, 0xFF, {'br': 60, 'p1': 1015})
    report('-')
    setmotor(0x80, 'motor byte bit 7 set')
    cc(86, 0, {'br': 0, 'b7': 0, 'mo': 0x00}, 'brake time 0: the handler clears motor bit 7')
    report('0bbb5600')
    reset(motor=1, note='CC 86 while the platter runs: the ramp from the brake time')
    poke('target', 101000, 4, 'target speed')
    connect()
    cc(86, 53, {'br': 25, 'c1': 0, 'rt': 4000})
    report(everything(brake=0x35), "the position, while the firmware's CC 1 value is 0")

    # The display shows the value as for the dial: not in modes 7 and 2 (torque) or
    # 7 (brake), nor while the startup timer runs. Mode 4 ends at a change.
    reset(note='display modes')
    poke('md', 7)
    cc(85, 50, {'c0': 50, 'md': 7})
    cc(86, 20, {'br': 9, 'md': 7})
    poke('md', 2)
    cc(85, 60, {'c0': 60, 'md': 2})
    cc(86, 30, {'br': 14, 'md': 6, 'to': 200})
    poke('md', 4)
    poke('to', 0, 2)
    cc(85, 70, {'c0': 70, 'md': 5, 'to': 200})
    poke('startup', 100, 2, 'the startup timer runs')
    poke('md', 4)
    poke('to', 0, 2)
    cc(85, 80, {'c0': 80, 'md': 4, 'to': 0})
    cc(86, 40, {'br': 18, 'md': 4, 'to': 0})
    poke('startup', 0, 2)
    poke('ab', 1)
    poke('p02', 4)
    cc(85, 90, {'c0': 90, 'ab': 0x32, 'md': 5}, '0xB208 with its other bytes set')

    # Reports: CC 87, and only when the output queue is empty.
    reset(note='reports')
    report('-', 'no host yet: nothing')
    cc(85, 40, {'c0': 40})
    report('-', 'no host yet: nothing')
    cc(87, 0, note='everything asked for before a host connects')
    report('-')
    connect()
    report(everything(torque=0x28), 'a host connects: everything is reported')
    report('-')
    cc(87, 0x7F, note='a report request')
    report(everything(torque=0x28), 'everything again')
    report('-')
    cc(85, 41, {'c0': 41})
    cc(86, 12, {'br': 5})
    poke('qr', 5, note='messages queued')
    tick('-', 'the queue is not empty: no report')
    tick('-')
    drain('USB sends them')
    report('0bbb5529,0bbb560c', 'the two that changed reported now')
    cc(87, 0)
    poke('qr', 5, note='messages queued')
    tick('-')
    drain()
    report(everything(torque=0x29, brake=0x0c))
    poke('p11', 0, note="the firmware's option 1 off: no reports")
    cc(85, 60, {'c0': 60})
    report('-')
    cc(87, 0)
    report('-')
    poke('p11', P11_ONLY, note='on again')
    report(everything(torque=60, brake=0x0c), 'everything')
    for i in range(40):  # past the end of the queue's 100 packets
        cc(85, 42 + i % 2)
        report(f'0bbb55{42 + i % 2:02x}')
        cc(86, 13 + i % 2)
        cc(87, 0)
        report(everything(torque=42 + i % 2, brake=13 + i % 2))

    # Not ours: other channels, cables, controllers and decks.
    reset(note='other Control Changes')
    connect()
    report(everything())
    for status in (0xB0, 0xBA, 0xBC, 0xBF, 0x9B, 0xAB):
        cc(85, 64, {'c0': 0}, f'status {status:02x}', status=status)
        cc(86, 30, {'br': 0}, status=status)
        cc(87, 0, status=status)
        cc(88, 0, {'sp': 0x08, 's0': 0x04}, status=status)
    for header in (0x1B, 0x2B, 0x09, 0x0A, 0x0E):
        send(0, header, 0xBB, 85, 64, {'c0': 0}, f'header {header:02x}')
        send(0, header, 0xBB, 88, 64, {'sp': 0x08})
    for controller in (0, 1, 7, 84, 92, 0x7F, 0xD5, 0xD6, 0xD7, 0xD8, 0xD9, 0xDA, 0xDB):
        cc(controller, 64, {'c0': 0, 'br': 0, 'sp': 0x08}, f'controller {controller}')
    report('-')
    reset(deck=1, note='deck 2: channel 13')
    connect()
    report(everything(deck=1))
    cc(85, 64, {'c0': 0}, 'channel 12')
    cc(85, 64, {'c0': 64}, status=0xBC)
    cc(86, 7, {'br': 3}, status=0xBC)
    report('0bbc5540,0bbc5607')
    reset(deck=3, note='deck 4: channel 15')
    connect()
    report(everything(deck=3))
    cc(85, 9, {'c0': 0}, status=0xBF)
    cc(85, 9, {'c0': 9}, status=0xBE)
    report('0bbe5509')
    reset(deck=4, note='no deck 5')
    for status in (0xBF, 0xBB):
        cc(85, 64, {'c0': 0}, status=status)
        cc(88, 64, {'sp': 0x08}, status=status)
    reset(deck=0xFF)
    cc(85, 64, {'c0': 0}, status=0xBA)
    cc(88, 64, {'sp': 0x08}, status=0xBA)
    reset(note='source 1 (TT LINK)')
    connect()
    report(everything())
    cc(85, 99, {'c0': 99}, src=1)
    cc(86, 44, {'br': 20}, src=1)
    report('0bbb5563,0bbb562c')

    # The dial and MIDI: the one that moved last wins.
    reset(note='the torque dial and CC 85')
    connect()
    report(everything())
    dial(TORQUE, 500, {'p0': 500, 'c0': 62}, 'the dial at 500')
    report('0bbb553e')
    cc(85, 10, {'p0': 85, 'c0': 10})
    report('0bbb550a')
    dial(TORQUE, 502, {'p0': 85, 'c0': 10}, 'the dial reads 2 more: MIDI\'s value stays')
    dial(TORQUE, 498, {'p0': 85, 'c0': 10}, '2 less')
    report('-')
    dial(TORQUE, 503, {'p0': 501, 'c0': 62}, '3 more: its filter takes a step, and the dial takes over')
    report('0bbb553e')
    cc(85, 127, {'p0': 1015, 'c0': 127, 'tq': 12000})
    dial(TORQUE, 700, {'p0': 700, 'c0': 87}, 'far: the dial')
    report('0bbb5557')
    reset(note='the brake dial and CC 86')
    connect()
    report(everything())
    dial(BRAKE, 300, {'p1': 300, 'br': 17}, 'the dial at 300')
    report('0bbb5625', 'its position, 37')
    cc(86, 45, {'p1': 363, 'br': 21})
    report('0bbb562d')
    dial(BRAKE, 302, {'p1': 363, 'br': 21})
    dial(BRAKE, 309, {'p1': 309, 'br': 18}, '9 more: the dial')
    report('0bbb5626')
    reset(note='the startup timer: the ADC task calls the handlers for every reading')
    poke('startup', 50, 2)
    cc(85, 30, {'c0': 30, 'md': 0})
    dial(TORQUE, 1, {'p0': 244, 'c0': 30}, 'a reading within 2: the handler keeps MIDI\'s value')
    dial(TORQUE, 2, {'p0': 244, 'c0': 30})

    # The 33 and 45 buttons recompute the brake time from the dial's reading.
    reset(note='33/45')
    connect()
    report(everything())
    cc(86, 53, {'br': 25, 'md': 6})
    report('0bbb5635')
    resync({'br': 25, 'md': 0, 'to': 0}, 'the brake time set by MIDI stays')
    report('-')
    dial(BRAKE, 600, {'br': 35})
    resync({'br': 35})
    report('0bbb564a')

    # Speed by CC 88, against the stock image's press of the buttons. With the
    # quartz lock (speed byte bit 4) the target is 0%: periods 27000 (33 1/3),
    # 20000 (45), 11538 (78), and 54000 at 16 2/3.
    reset(speed=0x18, note='CC 88: speed')
    poke('p11', P11, note='the two speed buttons select 78')
    connect()
    report(everything(), 'a host connects: everything is reported')
    speed(64, {'sp': 0x14, 'tg': 100000, 'ap': 20000, 'pd': 20000}, '64: 45', PRESS45)
    report('0bbb5840')
    speed(127, {'sp': 0x12, 'ap': 11538, 'pd': 11538}, '127: 78', PRESS78)
    report('0bbb5860')
    speed(0, {'sp': 0x18, 'ap': 54000, 'pd': 54000}, '0: 16 2/3', PRESS33)
    report('0bbb5800')
    report('-', 'once')
    fresh()
    speed(32, {'sp': 0x18, 'ap': 27000, 'pd': 27000}, '32: 33 1/3', PRESS33)
    report('0bbb5820')
    speed(63, {'sp': 0x18, 'pd': 27000}, '63: 33 1/3 already: nothing')
    report('-')
    fresh()
    speed(31, {'sp': 0x18, 'ap': 54000, 'pd': 54000}, '31: 16 2/3', PRESS33)
    speed(0, {'sp': 0x18, 'pd': 54000}, '16 2/3 already: nothing')
    speed(95, {'sp': 0x14, 'pd': 20000}, '95: 45', PRESS45)
    speed(96, {'sp': 0x12, 'pd': 11538}, '96: 78', PRESS78)
    speed(0x80, {'sp': 0x12}, 'a value byte with bit 7 counts as 127: 78 already')
    speed(0xFF, {'sp': 0x12})
    speed(1, {'sp': 0x18, 'pd': 54000}, 'two changes before the main loop reports ...', PRESS33)
    report('0bbb5800', '... the latest only')
    speed(65, {'sp': 0x14, 'pd': 20000}, '65: 45', PRESS45)
    report('0bbb5840')
    poke('p11', P11_ONLY, note='the buttons do not select 78')
    speed(127, {'sp': 0x14}, 'then 78 cannot be selected')
    report('0bbb5840', 'the turntable says what the speed is')
    speed(64, {'sp': 0x14}, '45 already')
    report('-')
    poke('p11', P11)
    cc(87, 0, note='a report request')
    report(everything(speed=0x40), 'everything')
    poke('sp', 0x18, note='the speed byte set to 33 1/3 from elsewhere')
    report('0bbb5820')
    speed(0, {'pd': 54000}, '16 2/3', PRESS33)
    report('0bbb5800')
    poke('sp', 0x14, note='and to 45 from elsewhere: 16 2/3 ends')
    report('0bbb5840')
    poke('sp', 0x18)
    report('0bbb5820', 'and is not 16 2/3 when the speed byte says 33 1/3 again')

    reset(motor=1, speed=0x18, note='CC 88 while the platter runs')
    poke('p11', P11)
    connect()
    report(everything())
    speed(0, {'pd': 54000}, '16 2/3', PRESS33)
    report('0bbb5800')
    speed(127, {'sp': 0x12, 'pd': 11538}, '78', PRESS78)
    report('0bbb5860')
    speed(16, {'sp': 0x18, 'pd': 54000}, '16 2/3', PRESS33)
    report('0bbb5800')
    fresh()
    speed(48, {'sp': 0x18, 'pd': 27000}, '33 1/3', PRESS33)
    report('0bbb5820')

    reset(speed=0x18, note='CC 88: where the buttons do nothing')
    poke('p11', P11)
    connect()
    report(everything())
    for change, back in ((lambda: seten(0x09, 'Platter Play (PANEL+0x24 bit 3)'), lambda: seten(0x01)),
                         (lambda: seten(0x00, 'START/STOP does not drive the motor'), lambda: seten(0x01)),
                         (lambda: poke('md', 3, note='display mode 3'), lambda: poke('md', 0))):
        change()
        for value in (64, 0, 127):
            speed(value, {'sp': 0x18}, 'nothing')
            report('0bbb5820', 'the turntable says what the speed is')
        speed(40, {'sp': 0x18}, '33 1/3 already')
        report('-')
        back()
    speed(64, {'sp': 0x14}, '45 then', PRESS45)
    report('0bbb5840')

    reset(deck=1, speed=0x18, note='CC 88: deck 2, channel 13')
    poke('p11', P11)
    connect()
    report(everything(deck=1))
    speed(64, {'sp': 0x18}, 'channel 12')
    speed(64, {'sp': 0x14}, 'channel 13: 45', PRESS45, status=0xBC)
    report('0bbc5840')
    for status in (0xB0, 0xBB, 0xBD, 0xBF, 0x9C, 0xAC, 0xEC):
        speed(0, {'sp': 0x14}, f'status {status:02x}', status=status)
    for header in (0x1B, 0x2B, 0x09, 0x0A, 0x0E):
        speed(0, {'sp': 0x14}, f'header {header:02x}', status=0xBC, header=header)
    speed(0, {'sp': 0x18, 'pd': 54000}, 'source 1 (TT LINK): 16 2/3', PRESS33, src=1, status=0xBC)
    report('0bbc5800')

    # 16 2/3 rpm switched off in the options menu: by MIDI and by the buttons.
    reset(speed=0x18, options=NO_16, note='16 2/3 rpm switched off')
    poke('p11', P11)
    connect()
    report(everything())
    speed(0, {'sp': 0x18, 's0': 0x04}, 'nothing')
    report('0bbb5820', 'the turntable says what the speed is')
    speed(127, {'sp': 0x12, 'pd': 11538}, '78', PRESS78)
    report('0bbb5860')
    speed(31, {'sp': 0x12}, 'nothing')
    report('0bbb5860')
    buttons(0x44, 0x44, {'sp': 0x12, 's0': 0x0C}, 'both speed buttons: 78, from 78 too')
    buttons(0, 0)
    report('-')
    poke('p11', P11_ONLY, note='78 off as well')
    buttons(0x44, 0x44, {'sp': 0x14}, 'both: 45, as the firmware has it')
    buttons(0x40, 0x40, {'sp': 0x18}, '45 up: 33 1/3, likewise')
    buttons(0, 0)
    report('0bbb5820')

    # The platter lock by CC 89, by the value's quarter: off, soft, medium, firm,
    # while the option is on. At power-on it is as the option says.
    for options in range(1, 4):
        reset(options=options, note='CC 89: the platter lock')
        connect()
        report(everything(lock=32 * options), 'at power-on')
    reset(options=1, note='CC 89: the platter lock')
    cc(89, 127, {'lk': 3}, 'before a host connects')
    connect()
    report(everything(lock=0x60), 'a host connects: everything is reported')
    report('-', 'once')
    last = 3
    for v, lock in ((0, 0), (31, 0), (32, 1), (63, 1), (64, 2), (95, 2), (96, 3), (126, 3), (1, 0), (127, 3),
                    (33, 1), (0x80, 3), (65, 2), (0xFF, 3), (0, 0)):  # a value byte with bit 7 counts as 127
        cc(89, v, {'lk': lock}, f'{v}')
        report('-' if lock == last else f'0bbb59{32 * lock:02x}', 'reported when it changes')
        last = lock
    cc(89, 40, {'lk': 1}, 'two changes before the main loop reports ...')
    cc(89, 70, {'lk': 2})
    report('0bbb5940', '... the latest only')
    for v in (0x40, 0x5F):
        cc(89, v, {'lk': 2}, 'the same quarter: nothing changes')
        report('-')
    cc(87, 0, note='a report request')
    report(everything(lock=0x40), 'everything')
    poke('qr', 5, note='messages queued')
    cc(89, 0, {'lk': 0})
    tick('-', 'the queue is not empty: no report')
    drain()
    report('0bbb5900')
    cc(89, 100, {'lk': 3}, 'source 1 (TT LINK)', src=1)
    report('0bbb5960')
    for status in (0xB0, 0xBA, 0xBC, 0xBF, 0x9B, 0xAB, 0xEB):
        cc(89, 0, {'lk': 3}, f'status {status:02x}', status=status)
    for header in (0x1B, 0x2B, 0x09, 0x0A, 0x0E):
        send(0, header, 0xBB, 89, 0, {'lk': 3}, f'header {header:02x}')
    report('-')
    seten(0x00, 'START/STOP does not drive the motor')
    cc(89, 64, {'lk': 2}, 'the setting changes all the same')
    report('0bbb5940')
    seten(0x09, 'Platter Play')
    cc(89, 32, {'lk': 1})
    report('0bbb5920')
    reset(options=NO_16 | MAY_START, note='CC 89: the option off')
    connect()
    report(everything(by_hand=1))
    for v in (32, 64, 127, 0xFF):
        cc(89, v, {'lk': 0}, 'nothing')
        report('0bbb5900', 'the turntable says that it is off')
    cc(89, 31, {'lk': 0}, 'off already')
    report('-')
    reset(deck=2, motor=1, options=1, note='CC 89: deck 3, channel 14, the platter turning')
    connect()
    report(everything(lock=0x20, deck=2))
    cc(89, 127, {'lk': 1}, 'channel 12')
    cc(89, 127, {'lk': 3}, 'channel 14', status=0xBD)
    report('0bbd5960')
    reset(deck=4, options=1, note='no deck 5')
    for status in (0xBF, 0xBB):
        cc(89, 127, {'lk': 1}, status=status)

    # Auto start by note 15, while the option is on; at power-on it is as the
    # option says.
    reset(options=MAY_START, note='note 15: auto start')
    connect()
    report(everything(by_hand=1), 'on at power-on')
    send(0, ON, 0x9B, 15, 0, {'bh': 0}, 'velocity 0: off')
    report('099b0f00')
    for velocity in (1, 64, 127, 0xFF):
        send(0, ON, 0x9B, 15, velocity, {'bh': 1}, f'velocity {velocity}: on')
        report('099b0f7f' if velocity == 1 else '-', 'reported when it changes')
    send(0, OFF, 0x8B, 15, 64, {'bh': 0}, 'Note Off: off')
    report('099b0f00')
    send(0, OFF, 0x8B, 15, 0, {'bh': 0}, 'off already')
    report('-')
    send(1, ON, 0x9B, 15, 127, {'bh': 1}, 'source 1 (TT LINK)')
    report('099b0f7f')
    for status in (0x90, 0x9A, 0x9C, 0x9F, 0x8B, 0xBB):
        send(0, ON, status, 15, 0, {'bh': 1}, f'status {status:02x}')
    for header in (0x19, 0x29, 0x0A, 0x0E):
        send(0, header, 0x9B, 15, 0, {'bh': 1}, f'header {header:02x}')
    for number in (13, 14, 14 | 0x80, 15 | 0x80, 17):
        send(0, ON, 0x9B, number, 0, {'bh': 1}, f'note 0x{number:02x}')
    report('-')
    seten(0x00, 'START/STOP does not drive the motor')
    send(0, ON, 0x9B, 15, 0, {'bh': 0}, 'the setting changes all the same')
    report('099b0f00')
    reset(deck=1, options=MAY_START, note='note 15: deck 2, channel 13')
    send(0, ON, 0x9B, 15, 0, {'bh': 1}, 'channel 12')
    send(0, ON, 0x9C, 15, 0, {'bh': 0}, 'channel 13')
    connect()
    report(everything(deck=1))
    reset(options=3, note='note 15: the option off')
    connect()
    report(everything(lock=0x60))
    send(0, ON, 0x9B, 15, 127, {'bh': 0}, 'nothing')
    report('099b0f00', 'the turntable says that it is off')
    send(0, ON, 0x9B, 15, 0, {'bh': 0}, 'off already')
    report('-')

    # Where the platter is to be, CC 90, and how far that moves it, CC 91, which
    # the motor's control takes from here.
    reset(note="CC 90 and 91: the platter's place and the arc")
    connect()
    report(everything())
    for v in (65, 127, 0, 63, 0xFF):
        cc(90, v, {'gu': min(v, 127) - 64}, f'{v}')
        report('-', 'not sent back')
    cc(87, 0, note='a report request')
    report(everything(place=127), 'everything')
    poke('guide', 128, note="the motor's control lets go of the platter")
    report('0bbb5a40', 'that is reported')
    cc(90, 64, {'gu': NOWHERE}, '64: the motor does not take the platter for it')
    report('-')
    for v in (0, 127, 127, 0x80):
        cc(91, v, {'ar': min(v, 127)}, f'{v}')
    report('0bbb5b7f', 'the latest only')
    cc(91, 64, {'ar': 64}, src=1, note='source 1 (TT LINK)')
    report('0bbb5b40')
    cc(90, 30, {'gu': -34}, src=1)
    for status in (0xB0, 0xBA, 0xBC, 0xBF, 0x9B, 0xEB):
        cc(90, 0, {'gu': -34}, f'status {status:02x}', status=status)
        cc(91, 0, {'ar': 64}, f'status {status:02x}', status=status)
    report('-')
    sendfw(0, DRIVER, 1, 0, 1, note='the host has gone')
    step('tick', (), {'q': '-', 'gu': 0, 'gd': 2}, 'the platter is to stop where it is')
    poke('guide', 128, note="the motor's control lets go of it")
    sendfw(0, DRIVER, 0, 0, 2, {'q': '099f7f7f', 'gu': NOWHERE}, 'a host connects')
    drain()
    report(everything(), 'everything is reported')
    reset(deck=3, note='CC 90 and 91: deck 4, channel 15')
    cc(90, 99, {'gu': NOWHERE}, 'channel 12')
    cc(91, 99, {'ar': 64})
    cc(90, 99, {'gu': 35}, 'channel 15, before a host connects', status=0xBE)
    cc(91, 98, {'ar': 98}, status=0xBE)
    connect()
    report(everything(place=99, arc=98, deck=3))

    # Note 16: while it is held, the motor takes the platter where it is, and CC
    # 90 moves it from there. The first value only says from where the others
    # count.
    reset(note='note 16: the platter stopped')
    connect()
    report(everything())
    send(0, ON, 0x9B, 16, 1, {'gu': 0, 'gd': 2, 'ho': 1, 'fm': 0}, 'held')
    report('-')
    for v, place in ((100, 0), (101, 1), (127, 27), (0, -100), (0xFF, 27), (99, -1), (100, 0)):
        cc(90, v, {'gu': place, 'ho': 1, 'fm': 128 + 100}, f'{v}')
        report('-', 'nothing is reported')
    cc(90, 30, {'gu': -70}, 'source 1 (TT LINK)', src=1)
    cc(87, 0, note='a report request')
    report(everything(), 'CC 90 is as without the note')
    send(0, ON, 0x9B, 16, 127, {'gu': 0, 'gd': 2, 'ho': 1, 'fm': 0}, 'once more: from where the platter is now')
    cc(90, 0, {'gu': 0, 'fm': 128})
    cc(90, 127, {'gu': 127}, 'the whole way')
    send(0, OFF, 0x8B, 16, 64, {'gu': 0, 'gd': 2, 'ho': 0}, 'Note Off: it is to stop where it is')
    report('-')
    for v in (126, 65, 0):
        cc(90, v, {'gu': 0}, f'{v}: without the note, only after 64')
    poke('guide', 128, note="the motor's control lets go of the platter")
    cc(90, 127, {'gu': NOWHERE}, 'still')
    cc(90, 64, {'gu': NOWHERE, 'fm': 64}, '64')
    cc(90, 70, {'gu': 6}, 'as before the note')
    report('-')
    send(0, OFF, 0x8B, 16, 0, {'gu': 0, 'gd': 2, 'ho': 0, 'fm': 64}, 'a Note Off alone ends that too')
    poke('guide', 128, note="the motor's control lets go of the platter")
    report('0bbb5a40', 'that is reported')
    send(0, OFF, 0x8B, 16, 0, {'gu': NOWHERE, 'gd': 2, 'ho': 0}, 'nothing to end')
    for status in (0x90, 0x9A, 0x9C, 0x9F, 0x8B, 0xBB):
        send(0, ON, status, 16, 127, {'ho': 0}, f'status {status:02x}')
    for header in (0x19, 0x29, 0x0A, 0x0E):
        send(0, header, 0x9B, 16, 127, {'ho': 0}, f'header {header:02x}')
    report('-')
    reset(motor=1, note='note 16: the platter turning')
    connect()
    report(everything())
    for v in (100, 64, 0):
        cc(90, v, {'gu': NOWHERE}, f'{v}: nothing without the note')
        report('-')
    for velocity in (127, 1, 0xFF):
        send(0, ON, 0x9B, 16, velocity, {'gu': 0, 'gd': 2, 'ho': 1}, f'velocity {velocity}: held')
        cc(90, 64, {'gu': 0, 'fm': 128 + 64})
        cc(90, 1, {'gu': -63})
        send(0, ON, 0x9B, 16, 0, {'gu': NOWHERE, 'ho': 0}, 'velocity 0: the platter plays on')
        report('-')
        cc(90, 100, {'gu': NOWHERE}, 'nothing without the note')
        cc(90, 64, {'gu': NOWHERE, 'fm': 64})
        cc(90, 65, {'gu': NOWHERE})
    send(1, ON, 0x9B, 16, 127, {'gu': 0, 'ho': 1}, 'source 1 (TT LINK)')
    cc(90, 10, {'gu': 0})
    cc(90, 20, {'gu': 10})
    sendfw(0, DRIVER, 1, 0, 1, note='the host has gone')
    step('tick', (), {'q': '-', 'gu': NOWHERE, 'ho': 0, 'fm': 64}, 'the platter plays on')
    reset(deck=2, note='note 16: deck 3, channel 14')
    send(0, ON, 0x9B, 16, 127, {'ho': 0}, 'channel 12')
    send(0, ON, 0x9D, 16, 127, {'ho': 1, 'gu': 0}, 'channel 14, before a host connects')
    send(0, OFF, 0x8B, 16, 0, {'ho': 1}, 'channel 12')
    send(0, OFF, 0x8D, 16, 0, {'ho': 0}, 'channel 14')

    # The two speed buttons together: 78 and 16 2/3 in turn. The speed before
    # either went down decides.
    reset(speed=0x18, note='the speed buttons')
    poke('p11', P11)
    connect()
    report(everything(), 'the speed before the buttons: 33 1/3')
    buttons(0x44, 0x44, {'sp': 0x12, 'pd': 11538}, 'both: 78')
    buttons(0, 0, note='released')
    report('0bbb5860')
    fresh()
    buttons(0x44, 0x44, {'sp': 0x18, 'pd': 54000}, 'both: 16 2/3, from 78', stock=PRESS33)
    buttons(0, 0)
    report('0bbb5800')
    buttons(0x44, 0x44, {'sp': 0x12, 'pd': 11538}, 'both: 78, from 16 2/3')
    buttons(0, 0)
    report('0bbb5860')
    # As fingers press them: the first selects its own speed before the second goes down.
    buttons(0x40, 0x40, {'sp': 0x18, 'pd': 27000}, '33 first: 33 1/3')
    report('0bbb5820', 'while it is down, the speed before stays 78')
    fresh()
    buttons(0x44, 0x04, {'sp': 0x18, 'pd': 54000}, 'then 45: 16 2/3', stock=PRESS33)
    report('0bbb5800')
    buttons(0x04, 0, note='33 up')
    buttons(0, 0, note='45 up')
    report('-')
    buttons(0x04, 0x04, {'sp': 0x14, 'pd': 20000}, '45 first: 45')
    buttons(0x44, 0x40, {'sp': 0x12, 'pd': 11538}, 'then 33: 78, from 16 2/3')
    buttons(0, 0)
    report('0bbb5860')
    buttons(0x04, 0x04, {'sp': 0x14, 'pd': 20000}, '45 first')
    fresh()
    buttons(0x44, 0x40, {'sp': 0x18, 'pd': 54000}, 'then 33: 16 2/3, from 78', stock=PRESS33)
    buttons(0, 0)
    report('0bbb5800')
    buttons(0x04, 0x04, {'sp': 0x14, 'pd': 20000}, '45 alone ends 16 2/3')
    buttons(0, 0)
    report('0bbb5840')
    speed(0, {'sp': 0x18, 'pd': 54000}, '16 2/3 by MIDI', PRESS33)
    fresh()
    buttons(0x40, 0x40, {'sp': 0x18, 'pd': 27000}, '33 alone ends it too')
    buttons(0, 0)
    report('0bbb5820')
    poke('p11', P11_ONLY, note="the firmware's option for 78 off: both always select 16 2/3")
    fresh()
    buttons(0x44, 0x44, {'sp': 0x18, 'pd': 54000, 's0': 0x25}, 'both: 16 2/3', stock=PRESS33)
    report('0bbb5800')
    fresh()
    buttons(0x40, 0x40, {'sp': 0x18, 'pd': 54000}, '45 up first: the firmware takes that for a press of 33')
    buttons(0, 0, note='33 up')
    report('-')
    fresh()
    buttons(0x40, 0x40, {'sp': 0x18, 'pd': 27000}, '33 alone: 33 1/3')
    buttons(0, 0)
    report('0bbb5820')
    buttons(0x04, 0x04, {'sp': 0x14, 'pd': 20000}, '45 first: 45')
    fresh()
    buttons(0x44, 0x40, {'sp': 0x18, 'pd': 54000}, 'then 33: 16 2/3', stock=PRESS33)
    buttons(0x04, 0, note='33 up first')
    buttons(0, 0)
    report('0bbb5800')
    fresh()
    buttons(0x44, 0x44, {'sp': 0x18, 'pd': 54000}, 'both: 16 2/3 already', stock=PRESS33)
    buttons(0, 0)
    report('-')
    poke('p11', P11)
    buttons(0x44, 0x44, {'sp': 0x12}, 'both: 78')
    buttons(0, 0)
    report('0bbb5860')
    seten(0x09, 'Platter Play: the buttons bend the pitch')
    buttons(0x44, 0x44, {'sp': 0x12})
    buttons(0, 0)
    report('-')
    seten(0x01)
    fresh()
    buttons(0x44, 0x44, {'sp': 0x18, 'pd': 54000}, 'both: 16 2/3', stock=PRESS33)
    buttons(0, 0)
    report('0bbb5800')
    buttons(0x04, 0x04, {'sp': 0x14, 'pd': 20000}, '45 alone: 45')
    buttons(0, 0)
    report('0bbb5840')

    # The options menu (PKT+0xE bit 2): the dial turned clockwise shows the
    # patch's options on pads 1 to 4, turned back the firmware's again. A pad
    # changes its option at once; pad 4 starts and ends a calibration, or shows OFF while the motor is switched off.
    # The stock image has no second page: there the pads are not pressed.
    def menu(want, note=''):  # the lights of its pads, then its display
        poke('pause', 0)
        call(PANEL_TASK, want={'lv': want[0]} if want[0] else None, note='0x894C: ' + (note or "the menu's pads"))
        poke('e2', 0x40)
        led({'dg': MENU_TEXTS.get(want[1], want[1]), 'np': 0}, 'the display')

    def press(pad, want, note=''):
        poke('pads', pad, note=note, stock=0)
        tick()
        poke('pads', 0)
        s[-2] = (*s[-2][:2], dict(want, pa=0), *s[-2][3:])

    lights = lambda lock, by_hand, half, measured=0, speed=0: ','.join([
        ('1f0000', '001f00', '00001f', '1f1f1f')[lock],
        *('001f00' if on else '1f0000' for on in (by_hand, half, measured, speed)), *['000000'] * 3])
    reset(note='the options menu')
    poke('p11', 0x33, note="the firmware's options of a new turntable")
    poke('usb', 6, note='a host has connected; the options menu')
    report(everything())
    poke('np', 1, note='the display does not show the pitch')
    for options in 0x5A, 0xA5, 0xCC, 0x01, 0x00, 0xFF:  # on its own page the stock image has the same lights
        poke('p11', options, note="others of the firmware's options")
        poke('p23', options & 0x12)
        menu((None, '1-8'))
    poke('p23', 0)
    poke('p11', 0x33)
    menu(('001f00,001f00,1f0000,1f0000,001f00,001f00,1f0000,1f0000', '1-8'), "the firmware's options")
    rows('the rows of LEDs: the display and the buttons')
    poke('turned', 0x43, note='the dial clockwise')
    call(MENU_TASK, want={'pg': 1}, note="0x921E: the patch's options")
    menu((lights(0, 0, 1), '9-13'), "the patch's options")
    poke('p23', 0x12)
    menu((lights(0, 0, 1), '9-13'))
    poke('p23', 0)
    for lock in (1, 2, 3, 0, 1, 2):
        press(0x80, {'op': lock, 'lk': lock, 'tt': 150}, 'pad 1: the platter lock')
        drain()
        menu((lights(lock, 0, 1), LOCKS[lock]))
    press(0x01, {'op': 6, 'bh': 1, 'tt': 150, 'q': '099b0f7f'}, 'pad 2: auto start')
    drain()
    menu((lights(2, 1, 1), 'A On'))
    press(0x02, {'op': 14, 'tt': 150, 'q': '-'}, 'pad 3: 16 2/3 rpm')
    menu((lights(2, 1, 0), 'OFF'))
    press(0x02, {'op': 6}, 'pad 3 again')
    menu((lights(2, 1, 1), 'On'))
    press(0x01, {'op': 2, 'bh': 0, 'q': '099b0f00'}, 'pad 2 again')
    drain()
    menu((lights(2, 0, 1), 'AOFF'))
    press(0x08, {'op': 2 | SHOW_SPEED, 'tt': 150}, 'pad 5: the speed on the display')
    menu((lights(2, 0, 1, 0, 1), 'On'))
    press(0x08, {'op': 2, 'tt': 150}, 'pad 5 again')
    menu((lights(2, 0, 1), 'OFF'))
    press(0x70, {'op': 2}, 'pads 6 to 8: nothing')
    press(0x02, {'op': 10}, 'pad 3 once more')
    poke('turned', 0x41, note='the dial clockwise by a step')
    call(MENU_TASK, want={'pg': 1, 'tt': 0}, note='0x921E: the text goes at once')
    menu((lights(2, 0, 0), '9-13'))
    press(0x02, {'op': 2}, 'pad 3 again')
    cc(89, 0, {'lk': 0}, 'the lock switched off by MIDI: the option stays')
    report('0bbb5900')
    menu((lights(2, 0, 1), 'On'))
    for i in range(149):  # the text goes after 1.5 s, 150 calls
        poke('e2', 0x40)
        led({'dg': MENU_TEXTS['On']})
    menu((lights(2, 0, 1), '9-13'), 'the text has gone')
    poke('md', 5, note='the torque dial turned: the display shows the torque')
    poke('to', 200, 2)
    poke('e2', 0x40)
    led()
    press(0x08, {'op': 2 | SHOW_SPEED, 'md': 0, 'to': 0, 'tt': 150, 'lk': 2, 'q': '0bbb5940'},
          'pad 5 meanwhile: the display shows the option')
    drain()
    press(0x08, {'op': 2, 'q': '-'}, 'pad 5 again')
    poke('md', 0)
    poke('to', 0, 2)
    menu((lights(2, 0, 1), 'OFF'))
    poke('turned', 0x41, note='the dial clockwise')
    call(MENU_TASK, want={'pg': 1, 'tt': 0})
    menu((lights(2, 0, 1), '9-13'))
    poke('turned', 0x40, note='the dial not turned')
    call(MENU_TASK, want={'pg': 1})
    poke('turned', 0x3F, note='the dial back')
    call(MENU_TASK, want={'pg': 0}, note="0x921E: the firmware's options again")
    menu(('001f00,001f00,1f0000,1f0000,001f00,001f00,1f0000,1f0000', '1-8'))
    poke('pads', 0x04, note="pad 4 on the firmware's page", stock=0)
    tick()
    s[-1] = (*s[-1][:2], {'pa': 4, 'lf': 0, 'ev': 0}, "left to the firmware: its option 4", s[-1][4])
    poke('pads', 0)
    poke('turned', 0x41, note='the dial clockwise')
    call(MENU_TASK, want={'pg': 1})
    press(0x04, {'lf': TURNS, 'ev': 1, 'tt': 0}, 'pad 4: a calibration, and START/STOP starts the platter')
    setev(0)
    setmotor(1, 'the platter turns')
    menu((lights(2, 0, 1), '0000df1b'))
    for left, digits in ((68, '0000dedf'), (63, '0000de8f'), (55, '00009e9e'), (40, '00001bdd'), (39, '00008f9f'),
                         (12, '000009c7'), (10, '000009dd'), (9, '0000dd9f'), (1, '0000dd09')):
        poke('left', left, note=f'{left} to go')
        poke('e2', 0x40)
        led({'dg': digits})
        rows()
    press(0x04, {'lf': 0, 'ev': 1}, 'pad 4 again: the calibration ends, and START/STOP stops the platter')
    setev(0)
    menu((lights(2, 0, 1), '9-13'))
    press(0x04, {'lf': TURNS, 'ev': 0}, 'pad 4 while the platter turns: no START/STOP')
    press(0x01, {'op': 6, 'bh': 1, 'lf': TURNS, 'q': '099b0f7f'}, 'pad 2 meanwhile')
    drain()
    menu((lights(2, 1, 1), '0000df1b'), 'the turns to go rather than the text')
    poke('usb', 2, note='LOOP: the menu ends')
    tick()
    s[-1] = (*s[-1][:2], {'lf': 0, 'ev': 1, 'q': '-'}, 'and with it the calibration', s[-1][4])
    setev(0)
    setmotor(0, 'the platter stands')
    tick()
    s[-1] = (*s[-1][:2], {'lf': 0, 'ev': 0, 'q': '-'}, 'nothing more', s[-1][4])
    poke('usb', 6, note='the options menu')
    poke('left', 5, note='a calibration that has stopped the platter for a moment')
    press(0x04, {'lf': 0, 'ev': 0}, 'pad 4 then: the calibration ends, without START/STOP')
    poke('left', 3, note='another')
    poke('usb', 2, note='LOOP: the menu ends')
    tick()
    s[-1] = (*s[-1][:2], {'lf': 0, 'ev': 0}, 'and the calibration, without START/STOP', s[-1][4])
    poke('usb', 6, note='the options menu')
    seten(0x00, 'START/STOP does not drive the motor')
    press(0x04, {'lf': 0, 'ev': 0, 'op': 6, 'tt': 150}, 'pad 4: no calibration')
    drain()
    menu((lights(2, 1, 1), 'OFF'), 'OFF instead')
    seten(0x01)
    poke('options', 6 | MEASURED, note='a calibration is done')
    menu((lights(2, 1, 1, 1), 'OFF'))
    press(0x01, {'op': 2 | MEASURED, 'bh': 0, 'q': '099b0f00'}, 'pad 2 keeps it')
    drain()
    menu((lights(2, 0, 1, 1), 'AOFF'))
    press(0x80, {'op': 3 | MEASURED, 'lk': 3}, 'pad 1 too')
    press(0x80, {'op': MEASURED, 'lk': 0}, 'pad 1 again')
    drain()
    press(0x80, {'op': 1 | MEASURED, 'lk': 1})
    drain()
    poke('p10', 1, 2)
    call(STORE, want={'tt': 0}, note='LOOP: the options are stored, and the text goes')
    poke('usb', 2, note='the menu ends')
    poke('e2', 0x40)
    led(note='the display shows the pitch')

    # Instead of the pitch the display shows the speed for 2 s when it has
    # changed, by a button or by MIDI, with that option on; and CAL while the
    # platter runs and the control is finding its angle, which it counts up to 24.
    def shows(text, note=''):  # the display, None as the stock image has it
        poke('e2', 0x40)
        led({'dg': AS_STOCK, 'np': AS_STOCK, 'lp': AS_STOCK} if text is None else
            {'dg': MENU_TEXTS.get(text) or bytes([0, 0, *(NUMERALS[int(c)] for c in text)]).hex(), 'np': 0}, note)

    reset(options=SHOW_SPEED, note='the speed on the display')
    power_on(stored(SHOW_SPEED), stored(SHOW_SPEED), {'op': SHOW_SPEED})
    poke('p11', P11)
    connect()
    report(everything())
    shows(None, 'at power-on: the pitch')
    for value, text, press in (64, '45', PRESS45), (127, '78', PRESS78), (0, '16', PRESS33), (32, '33', PRESS33):
        fresh()
        speed(value, None, f'CC 88: {text}', press)
        tick()
        s[-1] = (*s[-1][:2], {'tt': 200}, 'the speed has changed', s[-1][4])
        drain()
        shows(text)
    for i in range(199):
        shows('33')
    shows(None, 'after 2 s: the pitch')
    fresh()
    buttons(0x04, 0x04, {'sp': 0x04}, 'the 45 button')
    tick()
    s[-1] = (*s[-1][:2], {'tt': 0}, 'it is still down', s[-1][4])
    buttons(0, 0)
    tick()
    s[-1] = (*s[-1][:2], {'tt': 200}, 'and up again', s[-1][4])
    drain()
    shows('45')
    poke('md', 5, note='the torque dial turned: the display shows the torque')
    poke('to', 200, 2)
    poke('e2', 0x40)
    led()
    poke('md', 0)
    shows('45', 'then the speed again')
    poke('finding', 5, note='the control is finding the angle')
    setmotor(1, 'the platter turns')
    shows('45', 'the speed first')
    poke('options', 0, note='the option off')
    for i in range(197):
        shows('45')
    for n in (1, 24):
        poke('finding', n)
        shows('CAL')
    for n in (0, 128, 129, 152):
        poke('finding', n, note='not begun, found, or begun once more')
        shows(None)
    poke('finding', 7)
    shows('CAL')
    poke('md', 6, note='the brake dial turned: the display shows the brake time')
    poke('to', 200, 2)
    poke('e2', 0x40)
    led()
    poke('md', 0)
    setmotor(0, 'the platter is to stand')
    shows(None, 'the pitch')
    fresh()
    speed(32, None, 'CC 88 with the option off', PRESS33)
    tick()
    s[-1] = (*s[-1][:2], {'tt': 0}, 'the speed has changed', s[-1][4])
    drain()
    shows(None, 'the pitch')
    # With Serato the display can show the track's time instead, which the
    # firmware writes only when it has changed: it has to come back as well.
    reset(options=SHOW_SPEED, note="the track's time on the display")
    power_on(stored(SHOW_SPEED), stored(SHOW_SPEED), {'op': SHOW_SPEED})
    poke('p11', P11)
    connect()
    report(everything())
    poke('serato', 4)
    poke('length', 300000, 4)
    for timed, value, text, press in (2, 64, '45', PRESS45), (3, 32, '33', PRESS33):
        poke('timed', timed)
        poke('time', 60000 + 1000 * timed, 4)
        shows(None, 'the time played, or the time left')
        fresh()
        speed(value, None, f'CC 88: {text}', press)
        tick()
        drain()
        for i in range(200):
            shows(text)
        shows(None, 'the time again, which has not moved')

    # SHIFT + START/STOP, outside the options menu, neither starts nor stops the
    # platter: the display shows the platter lock, and until START/STOP is up,
    # the dial changes it. Without that, auto start changes when START/STOP
    # comes up while the display still shows the lock. In the stock image
    # START/STOP is not pressed then, nor is the dial turned.
    def start_stop(down, want, note='', pressed=None):
        buttons(down, down if pressed is None else pressed, want, 'START/STOP ' + (note or 'up' if not down else note or 'down'),
                stock=(down, 0))

    def turned(steps, want, note=''):
        poke('turned', 0x40 + steps, note=f'the dial by {steps}', stock=0x40)
        call(MENU_TASK, want=dict(want, q='-'), note='0x921E: ' + (note or 'the platter lock'))

    for running, enable in (0, 1), (1, 1), (0, 0), (1, 9):
        reset(motor=running, enable=enable, note='SHIFT + START/STOP; the platter ' + ('plays' if running else 'stands')
              + {0: ', the motor is switched off', 1: '', 9: ' in Platter Play'}[enable])
        poke('p11', P11)
        connect()
        report(everything())
        same = {'mo': running, 'ev': 0, 'q': '-'}
        poke('p02', 4, note='SHIFT down')
        start_stop(1, {**same, 'ky': 1, 'op': 0, 'lk': 0, 'bh': 0, 'tt': 150})
        report('-')
        shows('LOFF', 'the platter lock')
        start_stop(1, {**same, 'ky': 1, 'tt': 149}, 'still down', 0)
        poke('p02', 0, note='SHIFT up')
        start_stop(1, {**same, 'ky': 1, 'tt': 149}, 'still down', 0)
        start_stop(0, {**same, 'ky': 0, 'op': MAY_START, 'lk': 0, 'bh': 1, 'tt': 150}, 'up: auto start')
        report('099b0f7f')
        shows('A On')
        start_stop(0, {**same, 'ky': 0, 'op': MAY_START, 'tt': 149}, 'still up')
        poke('p02', 4, note='SHIFT down')
        start_stop(1, {**same, 'ky': 1, 'op': MAY_START, 'tt': 150})
        shows('LOFF')
        start_stop(0, {**same, 'ky': 0, 'op': 0, 'bh': 0, 'tt': 150})
        report('099b0f00')
        shows('AOFF')
        start_stop(1, {**same, 'ky': 1, 'op': 0})
        for steps, lock in (1, 1), (1, 2), (1, 3), (1, 0), (-1, 3), (-1, 2), (3, 1), (-2, 3), (6, 1), (63, 0), (-64, 0), (2, 2):
            turned(steps, {'ky': 2, 'op': lock, 'lk': lock, 'bh': 0, 'tt': 150})
            report(f'0bbb59{lock * 32:02x}' if lock or steps != -64 else '-')
            shows(LOCKS[lock])
            start_stop(1, {**same, 'ky': 2, 'op': lock, 'tt': 149}, 'still down', 0)
        turned(0, {'ky': 2, 'op': 2, 'tt': 149}, 'nothing')
        start_stop(0, {**same, 'ky': 0, 'op': 2, 'lk': 2, 'bh': 0, 'tt': 149}, 'up: auto start stays')
        report('-')
        start_stop(1, {**same, 'ky': 1, 'op': 2, 'tt': 150})
        for i in range(150):
            shows('MEd')
        poke('e2', 0x40)
        led({'dg': AS_STOCK, 'np': AS_STOCK}, 'after 1.5 s: what the display shows else')
        start_stop(0, {**same, 'ky': 0, 'op': 2, 'lk': 2, 'bh': 0, 'tt': 0}, 'up only then: nothing')
        report('-')
        start_stop(1, {**same, 'ky': 1})
        for i in range(150):
            shows('MEd')
        turned(-1, {'ky': 2, 'op': 1, 'lk': 1, 'tt': 150}, 'the platter lock, as long as START/STOP is down')
        report('0bbb5920')
        start_stop(0, {**same, 'ky': 0, 'op': 1})
        poke('options', 3 | MAY_START | SHOW_SPEED | MEASURED, note='a firm lock and others as the options')
        cc(89, 64, {'lk': 2}, 'by MIDI: medium')
        report('0bbb5940')
        cc(89, 32, {'lk': 1}, 'soft')
        report('0bbb5920')
        start_stop(1, {**same, 'ky': 1, 'op': 3 | MAY_START | SHOW_SPEED | MEASURED, 'lk': 1}, 'down: only shows the lock')
        report('-')
        shows('SOFt')
        turned(1, {'op': 2 | MAY_START | SHOW_SPEED | MEASURED, 'lk': 2, 'bh': 0}, 'from soft to medium, as an option too')
        report('0bbb5940')
        start_stop(0, {**same, 'ky': 0, 'bh': 0})
        start_stop(1, {**same, 'ky': 1})
        start_stop(0, {**same, 'op': 2 | MAY_START | SHOW_SPEED | MEASURED, 'bh': 1}, 'up: auto start, off by MIDI, is on')
        report('099b0f7f')
        for mode, shown in (5, 'the torque'), (6, 'the brake time'):
            poke('md', mode, note=f'the display shows {shown}')
            poke('to', 150, 2)
            start_stop(1, {**same, 'ky': 1, 'md': 0, 'to': 0, 'tt': 150}, 'down: the lock instead')
            poke('md', 0)
            poke('to', 0, 2)
            shows('MEd')
            turned(0, {'ky': 1}, 'nothing')
            start_stop(0, {**same, 'ky': 0})
            drain()
    # What is no such press, in both images: START/STOP without SHIFT, or before
    # it; in the menu; and a press by MIDI or a hand on the platter, for which
    # START/STOP is not down.
    reset(note='START/STOP, and what does the same')
    poke('p11', P11)
    connect()
    report(everything())
    none = {'ky': 0, 'op': 0, 'bh': 0, 'lk': 0, 'tt': 0}
    buttons(1, 1, {**none, 'mo': 1}, 'START/STOP')
    poke('p02', 4, note='SHIFT then')
    buttons(1, 0, {**none, 'mo': 1})
    buttons(0, 0, {**none, 'mo': 1}, 'START/STOP up')
    buttons(0, 1, {**none, 'mo': 8}, 'a press without START/STOP being down: the platter stops')
    poke('usb', 6, note='the options menu')
    buttons(1, 1, {**none, 'mo': 1}, 'SHIFT + START/STOP')
    buttons(0, 0, {**none, 'mo': 1})
    poke('usb', 2, note='the menu ends')
    start_stop(1, {'ky': 1, 'mo': 1})
    buttons(1, 1, {'ky': 1, 'mo': 8}, 'a press by MIDI meanwhile: the platter stops')
    buttons(1, 0, {'ky': 1})
    buttons(1, 0x04, {'ky': 1, 'sp': 0x04}, 'and the 45 button')
    start_stop(0, {'ky': 0, 'op': MAY_START})
    drain()
    # The dial does what it does in the stock image, with SHIFT and without.
    for enable in 1, 9:
        seten(enable, 'the dial in Platter Play' if enable & 8 else 'the dial')
        for shift in 0, 4, 12:
            poke('p02', shift)
            for steps in (1, -1, 5, -7):
                poke('turned', 0x40 + steps)
                call(MENU_TASK, want={'ky': 0, 'lk': 0}, note='0x921E')
                drain()
    poke('p02', 0)
    poke('ky', 1, note='anything there at power-on')
    power_on(stored(1), stored(1), {'op': 1, 'ky': 0})
    # What it changes is not stored, though the firmware stores its settings
    # outside the menu too, when the deck has been changed.
    reset(options=1 | SHOW_SPEED, note='stored after SHIFT + START/STOP')
    connect()
    report(everything(lock=0x20))
    poke('p02', 4)
    start_stop(1, {'ky': 1, 'op': 1 | SHOW_SPEED})
    turned(2, {'ky': 2, 'op': 3 | SHOW_SPEED, 'ts': 1 | SHOW_SPEED}, 'firm')
    start_stop(0, {'ky': 0, 'op': 3 | SHOW_SPEED})
    start_stop(1, {'ky': 1})
    start_stop(0, {'ky': 0, 'op': 3 | MAY_START | SHOW_SPEED})
    drain()
    poke('p10', 1, 2)
    call(STORE, want={'f0': stored(1 | SHOW_SPEED), 'f1': stored(1 | SHOW_SPEED), 'op': 3 | MAY_START | SHOW_SPEED,
                      'lk': 3, 'bh': 1}, note='as the options were at power-on')
    callbl(LOAD_CALL, want={'op': 1 | SHOW_SPEED, 'lk': 1, 'bh': 0}, note='power on')

    # The options in the flash memory: stored after the firmware's settings, and
    # loaded at power-on, from the second place when the first has none.
    none = 0xFFFFFFFF
    reset(note='the options in the flash memory')
    connect()
    report(everything())
    poke('kind0', none, 4, note='erased, as earlier versions leave it, which have stored less')
    poke('kind1', none, 4)
    for options in range(256):
        power_on(stored(options), stored(options),
                 {'op': options & ~OLD & ~MEASURED, 'lk': options & 3, 'bh': options >> 2 & 1},
                 f'options {options}, and no calibration after them')
    power_on(none, none, {'op': 0, 'lk': 0, 'bh': 0, 'gu': NOWHERE, 'ho': 0, 'fm': 64, 'ar': 64},
             'none: those of a new turntable')
    power_on(none, stored(6), {'op': 6}, 'in the second place only')
    power_on(stored(3), none, {'op': 3}, 'in the first only')
    power_on(stored(3), stored(6), {'op': 3}, 'the first counts')
    for wrong in (0, stored(5) ^ 1, stored(5) ^ 0x80, stored(5) ^ 0x100, stored(5) ^ 0x8000, stored(5) ^ 0x10000):
        power_on(wrong, stored(6), {'op': 6}, 'not the options')
        power_on(wrong, wrong, {'op': 0})
    power_on(stored(7), stored(7), {'op': 7, 'lk': 3, 'bh': 1})
    callbl(DEFAULTS_CALL, want={'op': 0, 'lk': 0, 'bh': 0}, note='the settings set back')
    reset(options=6, note='the options stored')
    call(STORE, want={'f0': stored(7)}, note='0x6674: nothing to store')
    poke('p10', 1, 2, note='something to store (PKT+0x10 bit 0)')
    call(STORE, want={'f0': stored(6), 'f1': stored(6)}, note='stored twice')
    callbl(LOAD_CALL, want={'op': 6, 'lk': 2, 'bh': 1}, note='power on')
    reset(options=NO_16, note='stored again')
    poke('p10', 1, 2)
    call(STORE, want={'f0': stored(8), 'f1': stored(8)})
    callbl(LOAD_CALL, want={'op': 8, 'lk': 0, 'bh': 0})
    reset(options=2, note='a calibration stored')
    poke('options', 2 | MEASURED, note='it is done:')
    poke('usb', 6)
    tick(note='in the options menu')
    poke('usb', 2)
    for i in range(94):
        poke(f'table{i}', i * 0x9E3779B1 + 0x12345678 & 0xFFFFFFFF, 4)
    poke('table92', KIND | 0xF10E, 4)
    poke('p10', 1, 2)
    call(STORE, want={'f0': stored(2 | MEASURED), 'f1': stored(2 | MEASURED)},
         note='stored twice, with the tables')
    for i in (0, 24, 25, 49, 74, 89, 90, 92, 93):
        poke(f'table{i}', 0, 4)
    callbl(LOAD_CALL, want={'op': 2 | MEASURED, 'lk': 2}, note='power on: the tables are back')
    poke('table7', 0x55AA55AA, 4)
    poke('p10', 1, 2)
    call(STORE, want={'f0': stored(2 | MEASURED)}, note='others')
    poke('table7', 0, 4)
    power_on(0, stored(2 | MEASURED), {'op': 2 | MEASURED}, 'the options and the tables from the second place')
    for kind in 0xFFFFFFFF, 0xF10E, KIND - 0x10000 | 0xF10E, 2 * KIND | 0xF10E, 257 * KIND:
        poke('kind1', kind, 4, note='less than that, or something else, as earlier versions have stored it:')
        power_on(0, stored(2 | MEASURED), {'op': 2}, 'no calibration then')
        power_on(stored(3 | MEASURED), stored(2 | MEASURED), {'op': 3 | MEASURED}, 'but in the first place')
    poke('kind0', 0xFFFFFFFF, 4)
    power_on(stored(3 | OLD), 0, {'op': 3}, "an earlier version's own mark")
    poke('kind0', KIND, 4, note="this version's")
    power_on(stored(3 | OLD), 0, {'op': 3})
    power_on(stored(3 | OLD | MEASURED), 0, {'op': 3 | MEASURED})
    callbl(DEFAULTS_CALL, want={'op': 0}, note='the settings set back: no calibration')

    # The control's memory for the computer: the pads' SysEx message with note 0
    # and this turntable's deck asks for it. A packet of the reply goes out in each
    # pass of the main loop that finds the queue empty, and the reports wait.
    def ask(deck, note='', src=0):
        sysex(0xF0, 0x7D, 1, deck, 0, 0, 0, 0, 0xF7, note=note, src=src)

    def packet(v):  # one with the 16 bits v
        return f'04{v >> 14:02x}{v >> 7 & 127:02x}{v & 127:02x}'

    for deck in 0, 1:
        reset(deck=deck, options=2, note="the control's memory, deck %d" % (deck + 1))
        poke('kind0', KIND, 4)
        power_on(stored(2 | MEASURED), stored(2 | MEASURED), {'op': 2 | MEASURED, 'rq': 0}, 'a calibration is stored')
        poke('p11', P11, note='the firmware reports by MIDI')
        poke('deck', deck)
        poke('usb', 2, note='a host has connected')
        report(everything(lock=0x40, deck=deck))
        for i in range(94):
            poke(f'table{i}', i * 0x9E3779B1 + 0x89ABCDEF & 0xFFFFFFFF, 4)
        poke('angle', 0xFFFE0C7F, 4)
        poke('record', 0x12345603, 4)
        poke('last', 0xFFFE8001, 4)
        poke('beyond', 0x55555555, 4, note='what does not go out')
        report('-', 'nothing unless asked')
        for other in {0, 1, 2, 3, 4, 5, 127} - {deck + 1}:
            ask(other, f'deck {other}')
            report('-')
        sysex(0xF0, 0x7D, 1, deck + 1, 1, 0, 0, 0, 0xF7, note='note 1')
        report('-')
        sysex(0xF0, 0x7D, 1, deck + 1, 0, 0, 0, 0xF7, note='a byte less')
        report('-')
        sysex(0xF0, 0x7D, 2, deck + 1, 0, 0, 0, 0, 0xF7, note='another message')
        report('-')
        ask(deck + 1, 'this one', src=deck)
        cc(91, 32, status=0xBB + deck, note='a setting changes meanwhile')
        tick('04f07d06', 'the reply begins')
        tick('-', 'nothing while the queue is not empty')
        drain()
        report(packet(0x0C7F), "the platter's angle")
        report(packet(0xFFFE), 'the next two bytes')
        ask(deck + 1, 'again')
        report('04f07d06', 'from the beginning')
        step('reply', (), {'fr': SENT - 1, 'rq': 0}, 'the rest')
        report(f'0b{0xBB + deck:02x}5b20', 'then the report')
        report('-')
        poke('p11', P11 & ~P11_ONLY, note='no reports')
        poke('usb', 6, note='the options menu')
        ask(deck + 1, 'the reply all the same')
        step('reply', (), {'fr': SENT, 'rq': 0})
        report('-')
        ask(deck + 1)
        report('04f07d06')
        callbl(LOAD_CALL, want={'rq': 0}, note='power on: nothing is left to send')

    # The LEDs: where the firmware lights the 33 LED alone at 16 2/3, the 33 and
    # 45 LEDs blink together, by the 8 kHz timer's counter (bit 7, every 16 ms).
    reset(speed=0x18, note='the LEDs')
    poke('p11', P11)
    call(SET_SPEED, want={'pd': 27000}, note='0xB44C: the target speed and period')
    poke('e2', 0x40, note='the LEDs to be updated')
    led({'lb': 0x8B}, '33 1/3: the 33 LED, Pitch Reset at 0%, and others (bits 3 and 0)')
    led({'lb': 0x8B}, 'again')
    fresh()
    speed(0, {'pd': 54000}, '16 2/3', PRESS33)
    poke('e2', 0x40)
    led({'lb': 0x0B}, '16 2/3: both off for the first 16 changes of the clock')
    for i in range(1, 40):
        poke('ticks', 0x80 if i % 2 else 0x7F, note='the clock')
        led({'lb': 0xCB if i // 16 % 2 else 0x0B, 's1': (0x80 if i % 2 else 0) | i})
        if i == 20:
            poke('e2', 0x40, note='an update of the LEDs while they are on')
        if i == 25:
            poke('e2', 0x40, note='and while they are off')
    poke('ticks', 0x80)
    led(note='no change of the clock')
    led(note='nor here')
    speed(64, {'pd': 20000}, '45', PRESS45)
    poke('e2', 0x40)
    led({'lb': 0x4B}, '45: the 45 LED')
    led({'lb': 0x4B})
    speed(127, {'pd': 11538}, '78', PRESS78)
    poke('e2', 0x40)
    led({'lb': 0xCB}, '78: both, still')
    poke('ticks', 0)
    led({'lb': 0xCB})
    speed(0, {'pd': 54000}, '16 2/3', PRESS33)
    poke('e2', 0x40)
    led(note='16 2/3: they blink again')
    seten(0x09, 'Platter Play')
    poke('e2', 0x40)
    led(note="the firmware's LEDs")
    seten(0x01)
    poke('e2', 0x40)
    led()
    fresh()
    speed(40, {'pd': 27000}, '33 1/3', PRESS33)
    poke('e2', 0x40)
    led({'lb': 0x8B}, '33 1/3: the 33 LED alone')
    reset(speed=0x08, note='the LEDs without the quartz lock')
    poke('p11', P11)
    call(SET_SPEED, note='0xB44C: the target speed from the pitch fader')
    poke('e2', 0x40)
    led()
    fresh()
    speed(0, None, '16 2/3', PRESS33)
    poke('e2', 0x40)
    led(note='the Pitch Reset LED as at 33 1/3')
    for i in range(1, 18):
        poke('ticks', 0x80 if i % 2 else 0)
        led()

    # While the power-on countdown runs, every fourth change of the clock has
    # the firmware send the pads' controller its setup command again (bit 2).
    for enable, changes in ((0x01, 131), (0x09, 7), (0x00, 7)):  # the count of the changes starts again after 127
        reset(enable=enable, note="the pads' controller's setup command at power-on")
        poke('startup', 150, 2, note='the power-on countdown runs')
        for i in range(1, changes + 1):
            poke('ticks', 0x80 if i % 2 else 0x7F, note='the clock')
            led({'en': enable | (4 if i % 4 == 0 else 0)})
            if i % 4 == 0:
                seten(enable, 'the firmware sends it')
                led({'en': enable}, 'no change of the clock: not again')
        poke('startup', 1, 2, note='the last of it')
        poke('ticks', 0x7F)
        led({'en': enable | 4})
        seten(enable)
        poke('startup', 0, 2, note='it is over')
        for i in range(1, 6):
            poke('ticks', 0x80 if i % 2 else 0x7F)
            led({'en': enable})

    # The strobe: at each speed a flash for each dot of the row for 0%, whose dots
    # pass every 30000 counts of its timer at 33 1/3, 60000 at 16 2/3, 22222.2 at
    # 45 and 12820 at 78. A flash comes every MOD + 1 counts.
    reset(motor=1, speed=0x18, note='the strobe')
    poke('p11', P11)
    strobe(0, 0, {'sm': 29999, 'sc': 3000}, '33 1/3: 100 Hz')
    strobe(29999, 0x123, {'sm': 29999, 'sc': 0x123}, 'already: unchanged')
    strobe(30000, 3000, {'sm': 29999, 'sc': 3000}, "from the stock firmware's")
    strobe(59999, 6000, {'sm': 29999, 'sc': 3000}, 'from 16 2/3')
    speed(0, {'pd': 54000, 'sm': 59999, 'sc': 6000}, '16 2/3: 50 Hz, flashes of 2 ms', PRESS33)
    strobe(59999, 0x123, {'sm': 59999, 'sc': 0x123}, 'already: unchanged')
    strobe(22221, 2222, {'sm': 59999, 'sc': 6000}, "from 45's")
    strobe(0, 0, {'sm': 59999, 'sc': 6000})
    speed(64, {'pd': 20000, 'sm': 22222, 'sc': 2222}, '45: 135 Hz', PRESS45)
    for ticks, mod in ((0, 22222), (56, 22222), (57, 22221), (255, 22221)):
        poke('ticks', ticks)
        for before in (29999, 22221, 22222):
            strobe(before, 2222, {'sm': mod, 'sc': 2222}, '45: 22222.2 counts on average')
    speed(127, {'pd': 11538, 'sm': 12819, 'sc': 1281}, '78: 234 Hz', PRESS78)
    strobe(12816, 1281, {'sm': 12819, 'sc': 1281}, "from the stock firmware's")
    strobe(12819, 0x123, {'sm': 12819, 'sc': 0x123}, 'already: unchanged')
    setmotor(0, 'the platter stops')
    strobe(29999, 3000, {'sm': 29999, 'sc': 3000}, 'unchanged')
    setmotor(1)
    speed(40, {'pd': 27000, 'sm': 29999, 'sc': 3000}, '33 1/3', PRESS33)
    for base, mod, c0v in ((1, 29999, 3000), (2, 22221, 2222), (4, 12819, 1281)):
        poke('pn', 8 | base, note="Platter Play's notes from 33 1/3, 45 and 78")
        strobe(0, 0, {'sm': mod, 'sc': c0v}, 'a note has set the period')
        seten(9, 'Platter Play')
        poke('pn', base)
        strobe(0, 0, {'sm': mod, 'sc': c0v})
        strobe(mod, 0x123, {'sm': mod, 'sc': 0x123}, 'already: unchanged')
        seten(1)
    poke('pn', 0)
    fresh()
    speed(0, {'pd': 54000, 'sm': 59999, 'sc': 6000}, '16 2/3', PRESS33)
    for base, mod, c0v in ((1, 59999, 6000), (2, 22221, 2222), (4, 12819, 1281)):
        poke('pn', 8 | base, note='and an octave lower, at 16 2/3')
        strobe(0, 0, {'sm': mod, 'sc': c0v})
        seten(9, 'Platter Play')
        strobe(29999, 3000, {'sm': mod, 'sc': c0v})
        strobe(mod, 0x123, {'sm': mod, 'sc': 0x123}, 'already: unchanged')
        seten(1)
    poke('pn', 0)
    fresh()
    speed(40, {'pd': 27000, 'sm': 29999, 'sc': 3000}, '33 1/3 again', PRESS33)

    # The divisions that give the periods, as the firmware calls them.
    reset(speed=0x18, note="the periods' divisions")
    poke('p11', P11)
    callbl(PERIOD_DIV, 2700000000, 100000, {'fr': 27000}, "0xB44C's: 33 1/3, 0%")
    callbl(RAMP_DIV, 2700000000, 1000, {'fr': 2700000}, "0xC708's")
    speed(0, {'pd': 54000}, '16 2/3', PRESS33)
    callbl(PERIOD_DIV, 2700000000, 100000, {'fr': 54000}, '16 2/3: doubled')
    callbl(PERIOD_DIV, 2700000000, 150000, {'fr': 36000}, '+50%')
    callbl(PERIOD_DIV, 2700000000, 50000, {'fr': 108000}, '-50%: 8 1/3 rpm')
    callbl(PERIOD_DIV, 2700000000, 92000, {'fr': 2 * 29348}, '-8%, to the nearest')
    callbl(RAMP_DIV, 2700000000, 1000, {'fr': 2700000}, 'the ramp while stopped: as when it started, not doubled')
    setmotor(1, 'running')
    callbl(RAMP_DIV, 2700000000, 1000, {'fr': 5400000}, 'running: doubled')
    callbl(RAMP_DIV, 2700000000, 99000, {'fr': 2 * 27272})
    tick(note="the ramp's doubling as the target's")
    setmotor(0, 'stopped')
    callbl(RAMP_DIV, 2700000000, 50000, {'fr': 108000}, 'the ramp after STOP: doubled as when it started')
    callbl(NOTE_DIV, 2700000000, 100000, {'fr': 54000}, "0x5C64's: a Platter Play note, doubled")
    callbl(NOTE_DIV, 2700000000, 50000, {'fr': 108000}, 'its lowest')
    seten(0x09, 'Platter Play')
    callbl(PERIOD_DIV, 2700000000, 100000, {'fr': 54000}, 'Platter Play: doubled as well')
    callbl(NOTE_DIV, 2700000000, 100000, {'fr': 54000})
    setmotor(1)
    callbl(RAMP_DIV, 2700000000, 1000, {'fr': 5400000})
    seten(0x01)
    callbl(RAMP_DIV, 2700000000, 1000, {'fr': 5400000})
    poke('pn', 0x08, note='a Platter Play note set the period')
    callbl(PERIOD_DIV, 2700000000, 100000, {'fr': 54000}, 'doubled as well')
    poke('pn', 0)
    call(SET_SPEED, want={'ap': 54000, 'pd': 54000}, note='0xB44C at 16 2/3')
    poke('sp', 0x14, note='the speed byte says 45')
    callbl(PERIOD_DIV, 2000000000, 100000, {'fr': 20000}, 'not doubled')
    tick(note='16 2/3 ends')
    poke('sp', 0x18)
    callbl(PERIOD_DIV, 2700000000, 100000, {'fr': 27000}, '33 1/3 again, not 16 2/3')
    callbl(NOTE_DIV, 2700000000, 100000, {'fr': 27000}, 'nor a Platter Play note')

    # The motor's control divides 2^22 by itself; the stock image, with the library's division.
    reset(note="the control's division")
    for t in (*range(1952, 4095, 97), 4095, 4096, 4097, 8191, 8192, 48000, 378000, 1 << 21, 1 << 22, (1 << 25) - 1):
        step('call', (divide, t, 0, 0, 0), {'fr': over(t)}, f'2^22 / {t}', stock=(UDIV, 1 << 22, t, 0, 0))

    # START/STOP with a brake time: the ramps that start (with soft start) and
    # stop the platter, as the button task runs them.
    reset(speed=0x18, note='START/STOP at 16 2/3')
    poke('p11', P11 | 0x80, note='soft start (PKT+0x11 bit 7)')
    dial(BRAKE, 300, {'br': 17, 'b7': 20}, 'a brake time, 1.7 s')
    speed(0, {'pd': 54000}, '16 2/3', PRESS33)
    buttons(0, 0x01, {'mo': 0x81, 's0': 0x03}, 'START/STOP: start, from 1/100 of the speed')
    for i in range(18):
        if i % 6 == 0:
            tick()
        call(RAMP + 0x58, note="0xC760: the ramp's step")
    buttons(0, 0x01, {'mo': 0x88, 's0': 0x03}, 'START/STOP: stop')
    call(RAMP + 0x58)
    speed(64, {'pd': 20000, 's0': 0x02}, '45 while the platter slows down', PRESS45)
    tick()
    for _ in range(4):
        call(RAMP + 0x58, note='the ramp as at 16 2/3 until the platter has stopped')
    call(RAMP, note="0xC708: the ramp's period")
    buttons(0, 0x01, {'s0': 0x08}, 'START/STOP: start, at 45')
    for _ in range(3):
        call(RAMP + 0x58)
    buttons(0, 0x01, note='stop')
    speed(0, {'pd': 54000}, '16 2/3 while the platter slows down', PRESS33)
    call(RAMP + 0x58, note='the ramp as at 45')
    call(RAMP)
    callbl(START_STOP_RAMP, note="the button task's call at START/STOP")
    buttons(0, 0x01, note='start, at 16 2/3')
    call(RAMP)
    for _ in range(3):
        call(RAMP + 0x58)
    reset(motor=1, speed=0x18, note='STOP at 16 2/3, without soft start')
    poke('p11', P11)
    dial(BRAKE, 600, {'br': 35})
    speed(0, {'pd': 54000}, '16 2/3', PRESS33)
    callbl(START_STOP_RAMP)
    buttons(0, 0x01, {'mo': 0x88}, 'stop')
    for _ in range(3):
        call(RAMP + 0x58)
    buttons(0, 0x01, {'mo': 0x01, 'm4': 0x8000}, 'start: no soft start, no ramp')
    reset(motor=1, speed=0x18, note='START/STOP without a brake time: no ramps')
    speed(0, {'pd': 54000}, '16 2/3', PRESS33)
    tick()
    poke('rc', 54000, 4, 'the period the motor runs at, 0%', stock=27000)
    buttons(0, 0x01, {'s0': 0x03, 'dv': 304}, "stop: the motor's drive for 54000, as at 33 1/3 -50%")
    poke('rc', 108000, 4, '-50%', stock=54000)
    buttons(0, 0x01, {'m4': 0x8000, 'dv': 151}, 'start: and for 108000, 8 1/3 rpm')
    poke('p02', 0x08, note='PANEL+2 bit 3')
    dial(BRAKE, 600, {'br': 35})
    buttons(0, 0x01, note='stop: no ramp')

    # The firmware's own changes of the target period at 16 2/3: the quartz lock
    # by note 12 on the deck's channel, on with a Note On, off with velocity 0.
    reset(speed=0x18, note='note 12 (quartz lock) at 16 2/3')
    poke('p11', P11)
    speed(0, {'pd': 54000}, '16 2/3', PRESS33)
    sendfw(0, ON, 0x9B, 12, 0x7F, {'sp': 0x18, 'pd': 54000}, 'note 12: the quartz lock on already')
    dial(FADER_PLUS, 510, {'tg': 100000, 'pd': 54000}, 'the pitch fader at +25%: 0% held')
    sendfw(0, ON, 0x9B, 12, 0x00, {'sp': 0x08, 'tg': 125000, 'pd': 43200}, 'velocity 0: the quartz lock off')
    sendfw(0, ON, 0x9B, 12, 0x7F, {'sp': 0x18, 'pd': 54000}, 'and on again')

    # Platter Play at 16 2/3: its notes and bends an octave below 33 1/3's
    # (C4 27000, a semitone up 25483, down 28604; the lowest note 54000, the
    # highest 8027; continuous bends by 65 up and 90 down, from 7692 to 54000).
    reset(speed=0x18, note='Platter Play at 16 2/3')
    poke('p11', P11)
    speed(0, {'pd': 54000}, '16 2/3', PRESS33)
    seten(0x09, 'Platter Play')
    call(NOTE_PERIOD, 0, want={'pd': 108000}, note="0x5C64: the lowest note's period, doubled")
    call(NOTE_PERIOD, 33, want={'pd': 16054}, note='the highest')
    call(NOTE_PERIOD, 12, want={'pd': 54000}, note='C4: as 16 2/3 at 0%')
    poke('ppn', 13, note='the note playing')
    call(PLATTER_BEND, 1, want={'pd': 2 * (27000 - 65)}, note='0xBE34: a continuous bend up, its first step')
    poke('count', 100, 2)
    call(PLATTER_BEND, 1, want={'pd': 2 * (27000 - 6500)}, note='its 100th')
    poke('count', 1000, 2)
    call(PLATTER_BEND, 1, want={'pd': 2 * 7692}, note='to its limit')
    call(PLATTER_BEND_END, want={'pd': 54000}, note="0xBDD4: the bend's end, the note again")
    call(PLATTER_BEND, 0, want={'pd': 2 * (27000 + 90)}, note='down')
    poke('count', 1000, 2)
    call(PLATTER_BEND, 0, want={'pd': 108000}, note='to its limit, 8 1/3 rpm')
    call(PLATTER_BEND_END, want={'pd': 54000})
    poke('p11', P11 | 0x20, note='semitone bends (PKT+0x11 bit 5)')
    call(NOTE_PERIOD, 12, want={'pd': 54000}, note="C4 again: the semitones' periods")
    call(PLATTER_BEND, 1, want={'pd': 50966}, note='a semitone up')
    call(PLATTER_BEND_END, want={'pd': 54000})
    call(PLATTER_BEND, 0, want={'pd': 57208}, note='a semitone down')
    call(PLATTER_BEND_END, want={'pd': 54000})
    seten(0x01, 'Platter Play ends')
    fresh()
    call(SET_SPEED, want={'pd': 54000}, note='0xB44C: 16 2/3 at 0%')
    reset(speed=0x18, note='Platter Play at 33 1/3 and 45: not doubled')
    seten(0x09)
    call(NOTE_PERIOD, 12, want={'pd': 27000})
    poke('ppn', 13)
    call(PLATTER_BEND, 1, want={'pd': 27000 - 65})
    call(PLATTER_BEND_END, want={'pd': 27000})
    poke('sp', 0x14, note='45')
    call(NOTE_PERIOD, 0, want={'pd': 54000})
    call(PLATTER_BEND, 0, want={'pd': 54000})
    call(PLATTER_BEND_END, want={'pd': 54000})

    # The pitch fader's range by notes 8 to 10, against the stock image's press
    # of the 8% and 16% buttons, or of both for +/-50%.
    reset(speed=0x88, note="notes 8-10: the pitch fader's range")
    dial(FADER_PLUS, 510, {'tg': 104000, 'pd': 25962}, "the pitch fader's + half at 505 of 1010: +4%")
    rng(9, {'sp': 0x48, 'tg': 108000, 'pd': 25000}, 'note 9: +/-16%, so +8%', PRESS16)
    poke('md', 5, note='the display showing the torque')
    poke('to', 150, 2)
    rng(9, {'sp': 0x48, 'pd': 25000, 'md': 5}, 'the range already: nothing')
    rng(10, {'sp': 0x28, 'tg': 125000, 'pd': 21600}, 'note 10: +/-50%, so +25%', PRESS50)
    rng(8, {'sp': 0x88, 'tg': 104000, 'pd': 25962}, 'note 8: +/-8%', PRESS8)
    rng(10, {'sp': 0x28, 'tg': 125000}, 'velocity 1', PRESS50, velocity=1)
    rng(8, {'sp': 0x28}, 'velocity 0: nothing', velocity=0)
    rng(8, {'sp': 0x28}, 'Note Off: nothing', status=0x8B, header=OFF, velocity=0x40)
    for status in (0x9A, 0x9C, 0x90, 0x8B, 0xBB, 0xEB):
        rng(8, {'sp': 0x28}, f'status {status:02x}', status=status)
    for header in (0x19, 0x29, 0x0B, 0x0E):
        rng(8, {'sp': 0x28}, f'header {header:02x}', header=header)
    for number in (0, 3, 4, 5, 7, 11, 0x88, 0x8A):  # 3 to 5: the turntable's report of the speed
        rng(number, {'sp': 0x28}, f'note 0x{number:02x}')
    rng(9, {'sp': 0x48, 'tg': 108000}, 'source 1 (TT LINK)', PRESS16, src=1)
    seten(0x09, 'Platter Play: the 8% and 16% buttons choose the scale')
    rng(8, {'sp': 0x48}, 'nothing')
    seten(0x00, 'START/STOP does not drive the motor')
    rng(8, {'sp': 0x48}, 'nothing')
    seten(0x01)
    poke('md', 3, note='display mode 3')
    rng(8, {'sp': 0x48}, 'nothing')
    poke('md', 0)
    rng(8, {'sp': 0x88, 'tg': 104000}, '+/-8% then', PRESS8)
    reset(deck=1, speed=0x88, note='notes 8-10: deck 2, channel 13')
    rng(10, {'sp': 0x88}, 'channel 12')
    rng(10, {'sp': 0x28}, 'channel 13: +/-50%', PRESS50, status=0x9C)
    reset(speed=0x98, note='notes 8-10 with the quartz lock')
    dial(FADER_PLUS, 510, {'tg': 100000, 'pd': 27000}, 'the quartz lock holds 0%')
    rng(9, {'sp': 0x58, 'tg': 100000, 'pd': 27000}, '+/-16%', PRESS16)
    reset(speed=0x88, note='notes 8-10 at 16 2/3')
    poke('p11', P11)
    speed(0, {'sp': 0x88, 'pd': 54000}, '16 2/3', PRESS33)
    dial(FADER_MINUS, 510, {'tg': 96000, 'pd': 56250}, '-4%')
    rng(10, {'sp': 0x28, 'tg': 75000, 'pd': 72000}, '+/-50%: -25%, at 16 2/3', PRESS50)
    rng(9, {'sp': 0x48, 'tg': 92000, 'pd': 58696}, '+/-16%', PRESS16)

    # Pitch by pitch bend, against the stock image's pitch fader at the position
    # that gives the same target speed: 0xB44C works out the motor's period, the
    # display and the rest from it alike. The turntable reports the pitch bend.
    reset(speed=0x88, note='pitch bend: +/-8%')
    bend(8191, True, {'pb': 0xBFFF, 'pr': 0x3FFF, 'tg': 108000, 'ap': 25000, 'pd': 25000}, '0x3FFF: +8%')
    bend(8191, False, {'pb': 0x8000, 'pr': 0, 'tg': 92000, 'ap': 29348, 'pd': 29348}, '0: -8%')
    send(0, BEND, 0xEB, 0, 0, {'pb': 0x8000, 'pr': 0, 'tg': 92000}, 'the value reported, played back: nothing')
    bend(0, True, {'pb': 0xA000, 'pr': 0x2000, 'tg': 100000, 'pd': 27000}, '0x2000: 0%')
    bend(0, False, {'pb': 0x9FFF, 'pr': 0x1FFF, 'tg': 100000, 'pd': 27000}, '0x1FFF: 0% as well')
    for d in sorted(SAME_IN_ALL_RANGES) + sorted(SAME_AT_8):
        for up in (True, False):
            value = 0x2000 + d if up else 0x1FFF - d
            if value not in (0x2000, 0x1FFF):
                bend(d, up, {'pb': 0x8000 | value, 'pr': value, 'tg': bend_target(0x88, value)}, f'0x{value:04x}')
    # 3538 * 8000 is 4095 over a multiple of 8191: the one deviation in each
    # direction that rounds down from 0.49994 of a step, to a target speed that
    # no position of the fader gives (it gives every 20th)
    bend_alone(0x2DD2, {'pb': 0xADD2, 'pr': 0x2DD2, 'tg': 103455, 'ap': 26098, 'pd': 26098}, '0x2dd2: +3.455%')
    bend_alone(0x122D, {'pb': 0x922D, 'pr': 0x122D, 'tg': 96545, 'ap': 27966, 'pd': 27966}, '0x122d: -3.455%')
    bend(0, False, {'pb': 0x9FFF, 'pr': 0x1FFF, 'tg': 100000}, 'a data byte above 127 counts as 127', data=(0xFF, 0x3F))
    bend(8191, True, {'pb': 0xBFFF, 'pr': 0x3FFF, 'tg': 108000}, data=(0x7F, 0xC0))
    send(0, BEND, 0xEB, 0xFF, 0xFF, {'pb': 0xBFFF, 'pr': 0x3FFF}, '0x3FFF, reported: nothing')
    send(0, BEND, 0xEB, 0x80, 0x80, {'pb': 0xBFFF, 'pr': 0x3FFF})
    bend(4505, True, {'pb': 0xB199, 'pr': 0x3199, 'tg': 104400, 'pd': 25862}, 'source 1 (TT LINK)', src=1)
    cc(87, 0, {'pr': 0x3199, 'pe': 0xCE66}, "CC 87: the firmware's pitch bend sent again")
    sendfw(0, ON, 0x9B, 12, 0x7F, {'sp': 0x98, 'tg': 100000, 'pd': 27000, 'pb': 0xB199, 'pr': 0x3199},
           'note 12: the quartz lock holds 0%')
    bend(901, False, {'pb': 0x9C7A, 'pr': 0x1C7A, 'tg': 100000, 'pd': 27000}, 'a pitch bend: still 0%')
    poke('p10', 0x180, 2, note="the firmware's reports on (PKT+0x10): it sets its pitch bend with the quartz lock")
    bend(901, True, {'pb': 0xA385, 'pr': 0x2385, 'tg': 100000}, 'the pitch bend reported, not the fader')
    sendfw(0, ON, 0x9B, 12, 0x00, {'sp': 0x88, 'tg': 100880, 'pd': 26764, 'pr': 0x2385},
           'velocity 0: the quartz lock off, the pitch bend')
    seten(0x09, 'Platter Play')
    bend(4505, False, {'pb': 0x8E66, 'pr': 0x0E66, 'tg': 95600, 'ap': 28243, 'pd': 26764},
         'Platter Play: the target, not the period')
    seten(0x01)
    bend(901, True, {'pb': 0xA385, 'pr': 0x2385, 'tg': 100880, 'pd': 26764})
    rng(9, {'sp': 0x48, 'tg': 101760, 'pd': 26533, 'pb': 0xA385, 'pr': 0x2385}, 'note 9: the pitch bend at +/-16%',
        PRESS16)
    rng(10, {'sp': 0x28, 'tg': 105500, 'pd': 25592, 'pr': 0x2385}, 'note 10: at +/-50%', PRESS50)
    rng(8, {'sp': 0x88, 'tg': 100880, 'pd': 26764}, 'note 8: at +/-8%', PRESS8)
    poke('p11', P11)
    speed(64, {'sp': 0x84, 'tg': 100880, 'pd': 19826, 'pr': 0x2385}, '45: the pitch bend stays', PRESS45)
    speed(0, {'sp': 0x88, 'tg': 100880, 'pd': 53528}, '16 2/3: its period doubled', PRESS33)
    bend(8191, False, {'pb': 0x8000, 'pr': 0, 'tg': 92000, 'pd': 58696}, '-8% at 16 2/3')
    dial(FADER_MINUS, 1013, {'pb': 0x8000, 'pr': 0, 'tg': 92000}, "the - half's reading within 2: the pitch bend stays")
    dial(FADER_MINUS, 300, {'pb': 0, 'pr': 0x16A7, 'tg': 97680, 'pd': 55282}, 'the fader moves: it sets the pitch again')
    send(0, BEND, 0xEB, 0x27, 0x2D, {'pb': 0, 'pr': 0x16A7}, 'the value reported, played back: nothing')
    dial(FADER_MINUS, 0, {'pb': 0, 'tg': 100000, 'pd': 54000}, 'the fader at 0%')
    bend(2662, True, {'pb': 0xAA66, 'pr': 0x2A66, 'tg': 102600}, 'a pitch bend again')
    poke('startup', 50, 2, note='the power-on countdown: the ADC task calls the handlers for every reading')
    dial(FADER_PLUS, 334, {'pb': 0xAA66, 'pr': 0x2A66, 'tg': 102600}, 'the same reading: the pitch bend stays')
    dial(FADER_MINUS, 0, {'pb': 0xAA66, 'pr': 0x2A66, 'tg': 102600})
    poke('startup', 0, 2)
    dial(FADER_PLUS, 500, {'pb': 0, 'tg': 103920}, 'then a move ends it')
    for status in (0xE0, 0xEA, 0xEC, 0xEF, 0xBB, 0x9B):
        send(0, BEND, status, 0x00, 0x30, {'pb': 0, 'tg': 103920}, f'status {status:02x}')
    for header in (0x1E, 0x2E, 0x0B):
        send(0, header, 0xEB, 0x00, 0x30, {'pb': 0, 'tg': 103920}, f'header {header:02x}')
    reset(deck=1, speed=0x48, note='pitch bend: deck 2, channel 13')
    send(0, BEND, 0xEB, 0x7F, 0x7F, {'pb': 0}, 'channel 12')
    bend(8191, True, {'pb': 0xBFFF, 'pr': 0x3FFF, 'tg': 116000, 'pd': 23276}, 'channel 13: +16%', status=0xEC)
    reset(deck=3, speed=0x28, note='pitch bend: deck 4, channel 15, +/-50%')
    poke('p11', P11)
    bend(8191, True, {'pb': 0xBFFF, 'tg': 150000, 'pd': 18000}, '+50%', status=0xEE)
    bend(8191, False, {'pb': 0x8000, 'tg': 50000, 'pd': 54000}, '-50%', status=0xEE)
    fresh()
    speed(0, {'sp': 0x28, 'pd': 108000}, '16 2/3: 8 1/3 rpm', PRESS33, status=0xBE)
    bend(8191, True, {'pb': 0xBFFF, 'tg': 150000, 'pd': 36000}, '+50%: 25 rpm', status=0xEE)
    reset(deck=4, speed=0x88, note='pitch bend: no deck 5')
    for status in (0xEF, 0xEB):
        send(0, BEND, status, 0x7F, 0x7F, {'pb': 0}, f'status {status:02x}')

    # The firmware's report of the speed (in 0x761C): a Note On of note 3, 4 or
    # 5 with velocity 7F for 33 1/3, 45 or 78, after the Note On with velocity 0
    # of the one before. The patched image sends note 3 with velocity 63 at
    # 16 2/3, and again when the speed changes between 33 1/3 and 16 2/3, which
    # leaves the speed byte as it was.
    reset(speed=0x88, note="the firmware's report of the speed")
    poke('usb', 0x2002, 2, note='a host has connected (PKT+0xE bits 1 and 13), for the reports')
    poke('p10', 0x180, 2, note='the reports on')
    call(REPORTS, want={'q': '099b037f,099b087f,099b0b7f', 's0': 0x00},
         note='33 1/3: note 3 with 7F, then the range (note 8) and the quartz lock off (note 11)')
    call(REPORTS, want={'q': '-'}, note='nothing changed: nothing')
    poke('p11', P11)
    speed(0, {'s0': 0x01, 'pd': 54000}, '16 2/3 by CC 88', PRESS33)
    call(REPORTS, want={'q': '099b0300,099b033f', 's0': 0x11}, note='note 3 again, with 63')
    call(REPORTS, want={'q': '-', 's0': 0x11}, note='nothing changed: nothing')
    fresh()
    speed(32, {'s0': 0x10, 'pd': 27000}, '33 1/3 by CC 88', PRESS33)
    setmotor(1)
    call(REPORTS, want={'q': '099b017f,099b0300,099b037f', 's0': 0x00},
         note='note 3 again, with 7F, after note 1 for the platter, which the report sends first')
    speed(64, {'sp': 0x84}, '45', PRESS45)
    call(REPORTS, want={'q': '099b0300,099b047f'}, note="45: note 3's end, note 4")
    fresh()
    speed(0, {'sp': 0x88, 's0': 0x01}, '16 2/3 from 45, by the 33 button in the stock image', PRESS33)
    call(REPORTS, want={'q': '099b0400,099b033f', 's0': 0x11}, note="note 4's end, note 3 with 63")
    poke('p10', 0, 2, note='the reports off')
    fresh()
    speed(32, {'s0': 0x10}, '33 1/3', PRESS33)
    call(REPORTS, want={'q': '-', 's0': 0x10}, note='nothing')
    poke('p10', 0x180, 2, note='the reports on again')
    call(REPORTS, want={'q': '099b0300,099b037f', 's0': 0x00}, note='note 3 again, with 7F')
    fresh()
    speed(0, {'s0': 0x01}, '16 2/3', PRESS33)
    poke('deck', 1, note='deck 2 (PKT+0x54): the report sends everything again, on channel 13')
    call(REPORTS, want={'q': '099c017f,099c033f,099c087f,099c0b7f', 's0': 0x11},
         note='note 3 with 63 on channel 13, and no Note On with velocity 0 before it')
    speed(64, {'sp': 0x84}, '45 on channel 13', PRESS45, status=0xBC)
    call(REPORTS, want={'q': '099c0300,099c047f'},
         note="note 3's end on channel 13, from what the patch returned for its Note On; note 4")

    # The pads' colors by the SysEx message F0 7D 01, deck, note, red, green,
    # blue, F7: each color's value is the pad's level, 0 to 127. The firmware
    # takes a color from a Note On's velocity, two bits of each, for the levels
    # 0, 10, 20 and 31 of 31, which go to the pads as 0, 41, 82 and 127 of 127.
    reset(note="the pads' colors")
    color(1, 20, 127, 40, 0, 'pad 1 of deck 1')
    pads((127, 40, 0), note='orange')
    color_note(1, 20, 0x0C, 'a Note On after it')
    pads((0, 127, 0), note='counts: green')
    color(1, 20, 0, 0, 127, 'the message again')
    pads((0, 0, 127), note='counts: blue')
    color_note(1, 20, 0x80, 'a velocity byte with bit 7: the firmware takes none')
    send(0, OFF, 0x85, 20, 0, note='nor a Note Off')
    pads((0, 0, 127), note='still blue')
    color_note(1, 21, 0x40 | 0x36, 'dim')
    color(1, 22, 4, 8, 12)
    color(1, 23, 1, 2, 3, 'the lowest levels')
    color_note(1, 24, 0x36, 'the color that is dim on pad 2')
    pads((0, 0, 127), (12, 4, 8), (4, 8, 12), (1, 2, 3), (127, 41, 82))
    color(1, 21, 127, 127, 127, 'white in place of the dim color')
    color(1, 20, 0, 0, 0, 'off')
    pads((0, 0, 0), (127, 127, 127), (4, 8, 12), (1, 2, 3), (127, 41, 82))
    color_note(1, 21, 0, 'velocity 0')
    pads((0, 0, 0), (0, 0, 0), (4, 8, 12), (1, 2, 3), (127, 41, 82), note='off too')
    reset(note="the pads' colors: every value of each color")
    for v in range(0, 128, 8):
        rgb = [(x, (5 * x + 3) & 127, 127 - x) for x in range(v, v + 8)]
        for i, c in enumerate(rgb):
            color(1, 20 + i, *c)
        pads(*rgb)
    reset(note="the pads' colors: every velocity of a Note On")
    for v in range(0, 128, 8):
        for i in range(8):
            color_note(1, 20 + i, v + i)
        pads(*[tuple((0, 4, 8, 12)[x >> k & 3] if x & 64 else (0, 41, 82, 127)[x >> k & 3] for k in (4, 2, 0))
               for x in range(v, v + 8)])

    # The brightness that the LED CHECK sets, 0 (full) to 8: the message's
    # colors about as the same ones by Note On. A dim color has its own level.
    reset(note="the pads' brightness")
    by_note = {0: (0, 41, 82, 127), 1: (0, 37, 74, 111), 2: (0, 33, 66, 99), 3: (0, 28, 57, 86), 4: (0, 24, 49, 74),
               5: (0, 20, 41, 61), 6: (0, 16, 33, 49), 7: (0, 12, 24, 37), 8: (0, 8, 16, 24)}
    bits = [(v >> 4, v >> 2 & 3, v & 3) for v in (0x34, 0x1B, 0x3F)]
    for i, c in enumerate(bits):
        color_note(1, 20 + i, c[0] << 4 | c[1] << 2 | c[2])
        color(1, 24 + i, *(by_note[0][k] for k in c))
    color_note(1, 23, 0x40 | 0x1B, 'dim')
    color(1, 27, 4, 8, 12)
    for b in range(9):
        poke('bright', b)
        pads(*[tuple(by_note[b][k] for k in c) for c in bits], (4, 8, 12),
             *[tuple(by_note[0][k] * (10 - b) // 10 for k in c) for c in bits],
             (4 * (10 - b) // 10 or 1, 8 * (10 - b) // 10, 12 * (10 - b) // 10), note=f'{10 - b} tenths')
    for i in range(8):
        color(1, 20 + i, i, 4 * i + 3, 127 - 4 * i)
    pads(*[(min(i, 1), (4 * i + 3) // 5 or 1, (127 - 4 * i) // 5) for i in range(8)],
         note='2 tenths of the lowest levels: still lit')
    poke('bright', 0)
    pads(*[(i, 4 * i + 3, 127 - 4 * i) for i in range(8)])

    # The other LED of each pad's four, a pad mode button's: the firmware gives
    # it 1 to 3 of 31 with bit 7, which are to stay so whatever the brightness.
    reset(note="the pad mode buttons' LEDs")
    color(1, 20, 1, 100, 127)
    for i, v in enumerate((0x81, 0x82, 0x83, 0x80, 0x1F, 0x14, 0x0A, 0x03)):
        poke(f'other{i}', v)
    others = [4, 8, 12, 0, 127, 82, 41, 12]
    pads((1, 100, 127, others[0]), *[(0, 0, 0, x) for x in others[1:]])
    poke('bright', 3)
    others[4:] = [86, 57, 28, 0]
    pads((1, 70, 88, others[0]), *[(0, 0, 0, x) for x in others[1:]], note='7 tenths')
    poke('bright', 0)
    for i, v in enumerate((0x9F, 0xA0, 0xFF, 0x20, 0x7F, 0x1E, 0x01, 0x02)):
        poke(f'other{i}', v, note='31 at most')
    others = [127, 127, 127, 127, 127, 123, 4, 8]
    pads((1, 100, 127, others[0]), *[(0, 0, 0, x) for x in others[1:]])
    # The LED CHECK, display mode 3: every LED at the brightness it sets, until
    # it sets a color itself (DISPLAY+0x44); then the levels again.
    poke('md', 3, note='the LED CHECK')
    for b, level in enumerate(by_note[k][3] for k in range(9)):
        poke('bright', b)
        pads(*((level,) * 4,) * 8, note=f'{10 - b} tenths')
    poke('bright', 0)
    poke('check', 1)
    pads((1, 100, 127, others[0]), *[(0, 0, 0, x) for x in others[1:]])

    # Every note that sets a color, for all four decks; each deck shows its own,
    # in every mode of the pads, without and with SHIFT.
    reset(note="the pads' colors: every note, deck and mode")
    shade = lambda deck, n: ((5 * n + 31 * deck) & 127, (11 * n + 17 * deck) & 127, (23 * n + 7 * deck) & 127)
    for deck in range(1, 5):
        for n in COLOR_NOTES:
            color(deck, n, *shade(deck, n))
    for deck in range(1, 5):
        poke('deck', deck - 1, note=f'deck {deck}')
        for mode in (range(10) if deck == 1 else (0, 2, 5, 6)):
            poke(f'pm{deck - 1}', 1 << mode | 0x400, 2, note=f"the pads' mode {mode}")
            for shift in (0, 1):
                poke('p02', 4 * shift, note='SHIFT' if shift else 'no SHIFT')
                pads(*[shade(deck, n) for n in PAD_NOTES[mode][shift]])
    poke('pm3', 0, 2, note='no mode: as LOOP')
    pads(*[shade(4, n) for n in LOOP[1]])
    poke('p02', 0)
    poke('pm3', 4, 2, note='USER 1, where the firmware shows the velocities 52, 116 and 127 as 116, 127 and 52')
    for i, velocity in enumerate((52, 116, 127)):
        color_note(4, 93 + i, velocity)
    color(4, 96, 0x34, 0x74, 0x7F, 'the same bytes in a message are levels')
    pads((12, 4, 0), (12, 12, 12), (127, 41, 0), (52, 116, 127), *[shade(4, n) for n in range(97, 101)])
    poke('deck', 4, note='no deck 5: a message names its deck')
    color(4, 93, 127, 0, 0)
    poke('deck', 3)
    pads((127, 0, 0), (12, 12, 12), (127, 41, 0), (52, 116, 127), *[shade(4, n) for n in range(97, 101)])

    # Anything else changes no color: pad 1 of each deck stays as it was.
    reset(note="not the pads' message")
    for deck in range(1, 5):
        color(deck, 20, 40, 80, 120)
    for deck in (0, 5, 6, 0x7F, 0x81, 0xFF):
        color(deck, 20, 127, 0, 0, f'deck {deck}')
    for n in set(range(256)) - set(COLOR_NOTES):
        if n in (0, 1, 19, 36, 39, 44, 45, 92, 125, 126, 127, 128, 148, 168, 221, 255):  # next to the ranges, or with bit 7
            color(1, n, 127, 0, 0, f'note {n}')
    for c in ((0x80, 0, 0), (0, 0x80, 0), (0, 0, 0x80), (0xFF, 127, 127)):
        color(1, 20, *c, note='a data byte above 127')
    for data in ((0xF0, 0x7D, 0, 1, 20, 127, 0, 0, 0xF7), (0xF0, 0x7D, 2, 1, 20, 127, 0, 0, 0xF7),
                 (0xF0, 0x7E, 1, 1, 20, 127, 0, 0, 0xF7), (0xF0, 0x7C, 1, 1, 20, 127, 0, 0, 0xF7),
                 (0xF0, 0x7D, 1, 1, 20, 127, 0, 0, 0xF6), (0xF0, 0x7D, 1, 1, 20, 127, 0, 0, 0),
                 (0xF0, 0x7D, 1, 0xF7), (0xF0, 0x7D, 1, 1, 0xF7), (0xF0, 0x7D, 1, 1, 20, 0xF7),
                 (0xF0, 0x7D, 1, 1, 20, 127, 0xF7), (0xF0, 0x7D, 1, 1, 20, 127, 0, 0xF7),
                 (0xF0, 0x7D, 1, 1, 20, 127, 0, 0, 0, 0xF7), (0xF0, 0x7D, 1, 1, 20, 127, 0, 0, 0, 0, 0xF7),
                 (0xF0, 0x7D, 1, 1, 20, 127, 1, 20, 127, 0, 0, 0xF7), (0xF0, *(0x7D, 1, 1, 20, 127) * 6, 0, 0, 0xF7),
                 (0xF0, 0, 0x20, 0x7F, 1, 20, 127, 0, 0xF7), (0xF0, 0x7E, 0x7F, 6, 1, 0xF7), (0xF0, 0xF7),
                 (1, 20, 127, 0, 0, 0xF7)):
        sysex(*data, note='another message')
    pads((40, 80, 120), note='as it was')
    for deck in range(1, 4):
        poke('deck', deck, note=f'deck {deck + 1}')
        pads((40, 80, 120))
    poke('deck', 0)
    call(SYSEX_PARSER, note='0x80E0: the firmware drops the message')
    for header, *data in ((4, 1, 20, 127), (7, 0, 0, 0xF7)):
        send(0, header, *data, note='the end of a message alone')
    call(SYSEX_PARSER)
    for header, *data in ((0x14, 0xF0, 0x7D, 1), (0x14, 1, 20, 127), (0x17, 0, 0, 0xF7)):
        send(0, header, *data, note='cable 1')
    for header, *data in ((4, 0xF0, 0x7D, 1), (4, 1, 20, 127), (0x17, 0, 0, 0xF7), (5, 0xF7, 0, 0)):
        send(0, header, *data, note='its last packet on cable 1')
    pads((40, 80, 120), note='as it was')

    # Its three packets with others between them.
    reset(note="the pads' message among others")
    for header, *data in ((4, 0xF0, 0x7D, 1), (0x0F, 0xF8, 0, 0), (4, 1, 20, 127), (ON, 0x95, 21, 0x30),
                          (CC, 0xBB, 85, 99), (0x0F, 0xFE, 0, 0), (7, 64, 0, 0xF7)):
        send(0, header, *data, note='clock, Note On, CC 85 and Active Sensing between its packets')
    pads((127, 64, 0), (127, 0, 0))
    reset(note="the pads' message begun again, from TT LINK, and one after the other")
    color(1, 20, 127, 64, 0)
    for header, *data in ((4, 0xF0, 0x7D, 1), (4, 0xF0, 0x7D, 1), (4, 1, 22, 0), (4, 0xF0, 0x7D, 1), (4, 1, 23, 8),
                          (7, 16, 24, 0xF7)):
        send(0, header, *data, note='begun again twice')
    pads((127, 64, 0), (0, 0, 0), (0, 0, 0), (8, 16, 24))
    color(1, 24, 100, 50, 25, 'source 1 (TT LINK)', src=1)
    color(1, 25, 25, 50, 100, 'then source 0')
    call(SYSEX_PARSER, note='0x80E0')
    color(1, 26, 50, 100, 25, 'after the firmware dropped the one before')
    pads((127, 64, 0), (0, 0, 0), (0, 0, 0), (8, 16, 24), (100, 50, 25), (25, 50, 100), (50, 100, 25))
    for _ in range(3):  # the TT LINK ring of 32 packets goes round
        for i in range(8):
            color(1, 20 + i, 16 * i, 127 - 16 * i, 64)
    pads(*[(16 * i, 127 - 16 * i, 64) for i in range(8)])

    # In the main loop the firmware refreshes one pad a pass, while a host is
    # connected; the USB driver's packet that says it has gone clears the colors.
    # The driver's packets as in the firmware's dispatcher (0x8EEE).
    reset(note='the USB driver connects and disconnects')
    color(1, 20, 127, 40, 0, 'before a host connects')
    report('-', 'no host yet')
    sendfw(0, DRIVER, 0, 0, 2, {'q': '099f7f7f'}, 'a host connects: the firmware sends its note 7F')
    drain()
    report(everything(), 'everything is reported')
    pads((127, 40, 0))
    sendfw(0, DRIVER, 1, 0, 2, note='the driver starts again')
    sendfw(0, DRIVER, 0, 0, 2, {'q': '099f7f7f'}, 'the host connects again')
    drain()
    report('-', 'not reported again')
    pads((127, 40, 0), note='the color stays')
    sendfw(0, DRIVER, 1, 0, 1, note='the host has gone')
    pads(note='the colors cleared')
    report('-', 'no host')
    sendfw(0, DRIVER, 0, 0, 2, {'q': '099f7f7f'}, 'a host connects')
    drain()
    report(everything(), 'everything is reported again')
    pads(note='off')
    reset(note="the main loop's refresh of the pads")
    for i in range(8):
        color(1, 20 + i, 127, 16 * i, 0)
    poke('usb', 0x2002, 2, note='a host has connected (PKT+0xE bits 1 and 13)')
    lit = {}
    for i in (1, 2, 3, 4, 5, 6, 7, 0):
        lit[i] = (0xFF, 0x80 | 16 * i, 0x80)
        call(REPORTS, want={'lv': pads_text([x for k in range(8) for x in lit.get(k, (0, 0, 0))])},
             note=f'0x761C: pad {i + 1} refreshed')
    color(1, 21, 0, 0, 127)
    seten(0x09, 'Platter Play: the pads in its colors')
    call(REPORTS)
    color(1, 22, 127, 127, 127, 'a message in Platter Play')
    call(REPORTS)
    seten(0x01)
    call(REPORTS, want={'lv': '000000,8080ff,000000,000000,000000,000000,000000,000000'}, note='pad 2 refreshed')
    call(REPORTS, want={'lv': '000000,8080ff,ffffff,000000,000000,000000,000000,000000'}, note='pad 3')

    # Mixed traffic, both sources, more than the 32-entry TT LINK ring holds.
    reset(note='mixed traffic')
    connect()
    mixed = [(0x0B, 0xB0, 0, 1), (0x0B, 0xBB, 0, 5), (0x0B, 0xBB, 1, 64), (0x0B, 0xBB, 2, 100),
             (ON, 0x9C, 1, 0x7F), (ON, 0x9A, 1, 0x7F), (0x0E, 0xEA, 0x10, 0x40), (0x0D, 0xDB, 0x40, 0),
             (0x0A, 0xAB, 1, 0x40), (0x0C, 0xCB, 5, 0), (0x0F, 0xFA, 0, 0), (0x0F, 0xFC, 0, 0),
             (ON, 0x91, 0x3C, 0x7F), (OFF, 0x81, 0x3C, 0x00), (0x29, 0x9B, 1, 0x7F), (OFF, 0x8B, 1, 0),
             (ON, 0x9B, 1, 0), (0x0B, 0xBB, 85, 40), (0x0B, 0xBB, 86, 33), (0x0B, 0xBB, 87, 0)]
    for _ in range(2):
        for src in (0, 1):
            for p in mixed:
                send(src, *p, 0)
            report(everything(torque=0x28, brake=0x21))
    send(0, ON, 0x9B, 1, 0x7F, 1)
    consume(1)
    return s


NOTHING_TOLD = [0xFF] * 8  # the settings' values last reported: none


class State:
    def __init__(self, deck, motor, event, enable, speed, options, flash):
        self.deck, self.motor, self.event, self.enable, self.sp = deck, motor, event, enable, speed
        self.pos = [0, 0, 0, 0]     # the filtered readings of the dials and the pitch fader's halves
        self.smooth = [0, 0, 0, 0]  # their filters' own
        self.c0 = self.c1 = self.tq = self.b7 = self.br = self.rt = 0
        self.e2 = self.aa = self.ab = self.md = self.to = self.ic = 0
        self.usb = self.startup = self.target = self.p02 = self.ticks = self.ramp = 0
        self.p11 = 1
        self.qw = self.qr = 0
        self.queued = []
        self.own = [0] * 26  # the patch's settings
        self.ky = 0  # SHIFT + START/STOP is held down: 1, or 2 once the dial has been turned
        self.ts = 0  # the options to store
        self.rq = 0  # the packet of the control's memory that is due, 1 to SENT
        self.angle = 0  # that memory's first four bytes, as far as this test sets them
        self.p23 = 0
        if options < 128:
            now = [0, 0, 0xFF, 0, (options & 3) << 5, 0, 64, 127 * (options >> 2 & 1)]
            self.own[:FROM + 1] = [options, *now, *NOTHING_TOLD, 128, 0, 0, 64]
            self.ts = options
        self.f0, self.f1, self.k0, self.k1 = flash
        self.tables = bytearray(KEPT - 4)  # what a calibration has measured
        self.dg, self.np, self.lp, self.pads, self.turned, self.pause = '00000000', 0, 0, 0, 0, 0
        self.hd = self.pn = self.s0 = self.s1 = self.lb = self.finding = self.time = 0
        self.record = self.last = self.beyond = 0
        self.ap = self.pd = self.rp = self.rc = self.fr = self.sm = self.sc = 0
        self.m4 = self.m6 = self.dv = 0
        self.pb = self.pr = self.pe = self.p10 = self.ppn = self.count = 0
        self.n3 = 0  # the firmware's report of the speed has note 3 on (PKT+0x14 bit 2)
        self.rdeck = 0  # and the deck it last reported (PKT+0x381)
        self.colors = bytearray(640)  # the pads' (PKT+0x382): for each deck 160 bytes, ten rows of 16
        self.levels = [0] * 24  # red, green and blue of the 8 pads, and of each the other LED
        self.other0 = self.other1 = self.other2 = self.other3 = self.other4 = self.other5 = self.other6 = self.other7 = 0
        self.sent, self.setup = None, 0  # what goes to their controller, and its setup command, in a pads step
        self.pad = 0  # the pad refreshed last
        self.row, self.lit = 0, '-'  # the row lit last, and what a rows step lights
        self.pm0 = self.pm1 = self.pm2 = self.pm3 = self.bright = self.check = 0
        self.sx, self.sxn = bytearray(21), 0  # the SysEx message coming in (PKT+0x619) and its length so far (PKT+0x618)

    def fields(self):
        return {'ev': self.event, 'mo': self.motor, 'en': self.enable, 'p0': self.pos[0], 'p1': self.pos[1],
                'c0': self.c0, 'c1': self.c1, 'tq': self.tq, 'b7': self.b7, 'br': self.br, 'rt': self.rt,
                'e2': self.e2, 'aa': self.aa, 'ab': self.ab, 'md': self.md, 'to': self.to, 'ic': self.ic,
                'qw': self.qw, 'qr': self.qr, 'q': ','.join(self.queued) or '-', 'sp': self.sp, 'hd': self.hd,
                'pn': self.pn, 's0': self.s0, 's1': self.s1, 'ow': bytes(self.own).hex(), 'ky': self.ky, 'ts': self.ts,
                'rq': self.rq, 'dg': self.dg, 'np': self.np,
                'lp': self.lp, 'pa': self.pads, 'tu': self.turned, 'f0': self.f0, 'f1': self.f1,
                'kt': fnv(bytes(self.tables)), 'k0': fnv(self.k0), 'k1': fnv(self.k1),
                'lb': self.lb, 'tg': self.target, 'ap': self.ap, 'pd': self.pd, 'rp': self.rp, 'rc': self.rc,
                'm4': self.m4, 'm6': self.m6, 'dv': self.dv, 'fr': self.fr, 'sm': self.sm, 'sc': self.sc,
                'pb': self.pb, 'pr': self.pr,
                'pe': self.pe, 'cl': fnv(bytes(self.colors)), 'lv': pads_text(self.levels), 'su': self.setup,
                'sd': '-' if self.sent is None else pads_text(self.sent), 'rw': self.lit}


def pads_text(levels):  # as the harness writes the levels of the 8 pads, 3 or 4 of each
    n = len(levels) // 8
    return ','.join(bytes(levels[i:i + n]).hex() for i in range(0, len(levels), n))


@functools.lru_cache(None)
def fnv(data):  # the harness's hash
    h = 2166136261
    for b in data:
        h = (h ^ b) * 16777619 & 0xFFFFFFFF
    return h


# The firmware's code that the scenarios run, in both images.
def scale(reading, n):  # 0xB1AC: a reading of 5 to 1015 as 0 to n
    return (0 if reading <= 5 else min(reading - 5, 1010)) * n // 1010


def b208(st):  # called by the dials' handlers after a change
    if st.ab and st.p02 & 0x0C:
        st.ab = 0x32
    if st.md == 4 and not st.startup and not st.ab:
        st.md = 0
    st.ic = 0
    if not st.aa:
        st.aa = 0x0C


def torque_dial(st):  # 0xB264
    st.c0 = scale(st.pos[TORQUE], 127)
    limit = (scale(st.pos[TORQUE], 630) + 2670) & 0xFFFF
    if limit > 3299:
        limit = 12000
    if limit == st.tq:
        return
    st.tq = limit
    b208(st)
    if not st.startup and st.md not in (7, 2):
        st.md, st.to = 5, 200


def brake_dial(st):  # 0xB31C
    st.c1 = 0 if st.motor & 1 else scale(st.pos[BRAKE], 127)
    tenths = scale(st.pos[BRAKE], 60)
    if tenths == st.br:
        return
    st.br = tenths
    st.b7 = scale(st.pos[BRAKE], 70)
    if not st.b7:
        st.motor &= 0x7F
        st.e2 &= 0xFB
    if st.br:  # 0xB2E0: the ramp
        st.rt = ((st.target - 1000) & 0xFFFFFFFF) // (st.br if st.motor & 1 else st.b7)
    b208(st)
    if not st.startup and st.md != 7:
        st.md, st.to = 6, 200


def pitch_fader(st):  # 0xB648 and 0xB640, either half: 0xB44C, as the stock image's trace shows it
    pass


HANDLERS = (torque_dial, brake_dial, pitch_fader, pitch_fader)


def dial(st, i, reading):  # the ADC task with a new reading: the filter (0xB1C4), then the handler
    s, changed = st.smooth[i], False
    if abs(reading - s) > 2:
        if abs(reading - s) > 6 or (reading <= s and not s):
            s = reading
        else:
            s += 1 if reading > s else -1
        st.smooth[i] = s
        if st.pos[i] != s:
            st.pos[i], changed = s, True
    if changed or st.startup:
        HANDLERS[i](st)
        return True
    return False


def drive_table(image):
    """0xA684 and 0xA788: the motor's drive for its period, MOTION+0x4C, from
    the image's tables: a line for each band of periods."""
    word = lambda a: struct.unpack_from('<I', image, a)[0]
    half = lambda a: struct.unpack_from('<H', image, a)[0]
    bounds = [word(a) for a in range(0xA6D4, 0xA6F4, 4)]  # the bands' lower ends

    def drive(period):
        band = next((b for b, low in enumerate(bounds) if period > low), len(bounds))
        step = ((period - half(0x109D0 + 2 * band)) & 0xFFFF) // half(0x109E4 + 4 * band)
        return (half(0x109E6 + 4 * band) - step) & 0xFFFF
    return drive


def resync(st):  # the 33 and 45 buttons after changing the speed
    st.br = 0
    brake_dial(st)
    if st.md == 6:
        st.md, st.to = 0, 0


# The pads. The deck's notes for them have their places in its colors: the
# first two rows of 16 are the CUE, SAMPLER and LOOP modes', then USER 1 and 2.
def place(note):
    if 20 <= note <= 35:
        return note - 20
    if 93 <= note <= 124:
        return 32 + note - 93
    return {40: 24, 41: 25, 42: 30, 43: 31}.get(note)


def take_color_note(st, header, status, note, velocity):  # 0x8AB4
    if header == ON and 0x95 <= status <= 0x98 and velocity < 0x80 and place(note) is not None:
        st.colors[160 * (status - 0x95) + place(note)] = velocity


def take_own_sysex(st, data):  # the patch, at a message's last packet of three bytes, before the firmware takes it
    if st.sxn != 6 or st.sx[:3] != bytes((0xF0, 0x7D, 1)) or data[2] != 0xF7:
        return
    deck, note, red = st.sx[3:6]
    green, blue = data[:2]
    if note == 0 and deck == st.deck + 1:  # not a color: the control's memory is asked for
        st.rq = 1
    if 1 <= deck <= 4 and place(note) is not None and max(red, green, blue) < 0x80:
        for at, level in zip(color_bytes(deck - 1, place(note)), (0x80 | red, green, blue)):
            st.colors[at] = level


def color_bytes(deck, at):  # the patch's: where it keeps the red, green and blue of the color at a place
    blue = (at + 16 if at < 8 else at + 72 if at < 16 else {24: 26, 25: 27, 30: 28, 31: 29}[at] if at < 32
            else at + 96)
    return [160 * deck + b for b in (at, at + 64, blue)]


def take_sysex(st, header, data):  # 0x7E44: only the first packet's kind begins a message, only the others end it
    if header == 4 and data[0] == 0xF0:
        st.sxn = 0
        if data[1] == 8:
            sys.exit("no model for the firmware's own SysEx messages")
    for b in data[:SYSEX[header]]:
        if st.sxn < 21:
            st.sx[st.sxn] = b
            st.sxn += 1
    if header != 4:
        st.sxn = 0xFF


def refresh_pad(st, patched):  # 0x5FD8: the next pad's levels from its color
    st.pad = (st.pad + 1) % 8
    modes = (st.pm0, st.pm1, st.pm2, st.pm3)[st.deck]
    mode = next((k for k in range(10) if modes >> k & 1), 6)
    kept = [st.colors[at] for at in color_bytes(st.deck, place(PAD_NOTES[mode][st.p02 >> 2 & 1][st.pad]))]
    color = kept[0]
    if color & 0x80:  # the patch's: levels of 127, at the brightness already
        levels = [0x80 | (max(1, v * (10 - st.bright) // 10) if v else 0) for v in (color & 0x7F, *kept[1:])]
    else:
        if mode in (2, 5):
            color = {52: 116, 116: 127, 127: 52}.get(color, color)
        levels = [(0, 10, 20, 31)[color >> k & 3] for k in (4, 2, 0)]
        if color & 0x40:  # dim: levels of 31, or of 127 in the patched image
            levels = [0x80 | v // 10 * (4 if patched else 1) for v in levels]
    st.levels[3 * st.pad:3 * st.pad + 3] = levels


def pad_output(st, level, led, patched):  # 0x55E8: a level at the brightness, or with bit 7 as it is
    if st.md == 3 and not st.check:  # the LED CHECK lights all
        level = 31
    if level & 0x80:
        level &= 0x7F
        if patched and led < 3:  # red, green and blue: of 127 already
            return level
    elif st.bright:
        level = level // 10 * (10 - st.bright)
    return of_127(min(level, 31)) if patched else min(level, 31)


def of_127(level):  # the patch's: a level of 31 as the same part of 127
    return 4 * level + level // 8


def driver_packet(st, p):  # 0x8EEE: the USB driver's packets, for what the patch and the pads' colors depend on
    if p[1:] == (0, 0, 2):  # a host has connected
        st.usb |= 0x2002
    elif p[1:] == (1, 0, 1):  # it has gone
        st.usb = st.usb & ~0x2002 | 0x4000
        st.colors[:] = bytes(640)
    elif p[1:] == (1, 0, 2):  # the driver starts again
        st.usb &= ~0x2000
    else:
        sys.exit(f'no model for the driver packet {p}')


# What the firmware's button task, LED update and other functions set, as the
# stock image's trace shows it: the model's attribute for each field.
ADOPTED = (('ev', 'event'), ('mo', 'motor'), ('en', 'enable'), ('c0', 'c0'), ('c1', 'c1'), ('tq', 'tq'),
           ('b7', 'b7'), ('br', 'br'), ('rt', 'rt'), ('e2', 'e2'), ('aa', 'aa'), ('ab', 'ab'), ('md', 'md'),
           ('to', 'to'), ('ic', 'ic'), ('tu', 'turned'))
# Set by the firmware alone, and by the patch only where the stock image's
# table has the press that sets them the same: taken at every step.
ALWAYS_ADOPTED = (('sp', 'sp'), ('pn', 'pn'), ('tg', 'target'))


def adopt(st, t, fields, before=None):
    for field, attr in fields:
        setattr(st, attr, t[field])
    if before is not None:  # the packets queued, after the patched image's own reports
        st.queued = [] if t['q'] == '-' else t['q'].split(',')
        st.qw = (st.qw + t['qw'] - before['qw']) % 100


def stock_send(st, src, p):
    pass


def stock_tick(st):  # the ADC task, whose stand-in only counts its calls
    pass


# The strobe's MOD and C0V by the speed, in the stock and in the patched image
# (at 45, MOD is one more for 57 of 256 ticks).
STROBE = ({33: (30000, 3000), 45: (22222, 2222), 78: (12816, 1281)},
          {16: (59999, 6000), 33: (29999, 3000), 45: (22221, 2222), 78: (12819, 1281)})


# The patch.
def half_now(st):  # the periods doubled: at 16 2/3
    return st.s0 & 1 if st.sp & 8 else 0


def nearest(st, period):
    # 0xB44C's division: the target period, which the stock image rounds down
    whole = {8: 2700000000, 4: 2000000000, 2: 1153846154}.get(st.sp & 14)
    return (whole + st.target // 2) // st.target if whole and st.target and whole // st.target == period else period


def ramp_half(st):  # the ramp's: while the motor runs as the target's, else as at START/STOP
    return half_now(st) if st.motor & 1 else st.s0 >> 1 & 1


def speed_report(st, patched):
    # 0x761C: what the stock image's trace queued; in the patched image, note
    # 3 with velocity 63 at 16 2/3, after its Note On with velocity 0 where it
    # went out with the other velocity while the reports are on; the reports
    # of notes 1 and 2 go first
    note3 = f'09{0x9B + st.deck:02x}03'
    if st.deck != st.rdeck:  # a new deck: the firmware forgets the notes it sent, and sends them again
        st.n3, st.rdeck = 0, st.deck
    if patched:
        if st.p10 & 0x180 and st.sp & 8 and st.n3 and (st.s0 >> 4 ^ st.s0) & 1:
            k = 0
            while k < len(st.queued) and st.queued[k][4:6] in ('01', '02'):
                k += 1
            st.queued[k:k] = [note3 + '00', note3 + '7f']
            st.qw = (st.qw + 2) % 100
        for j, p in enumerate(st.queued):
            if p.startswith(note3) and p != note3 + '00':
                slow = speed_index(st) == 0
                st.queued[j] = note3 + ('3f' if slow else '7f')
                st.s0 = st.s0 & ~0x10 | slow << 4
    for p in st.queued:
        if p.startswith(note3):
            st.n3 = p != note3 + '00'


def speed_index(st):  # CC 88's quarters
    if st.sp & 8:
        return 0 if st.s0 & 1 else 1
    return 2 if st.sp & 4 else 3


def speed_state(st):  # every pass of the main loop
    if not st.sp & 8:
        st.s0 &= ~1
    if st.motor & 1:
        st.s0 = st.s0 & ~2 | half_now(st) << 1
    if not st.hd & 0x44:
        st.s0 = st.s0 & ~0x2C | speed_index(st) << 2


def speed_cc(st, quarter):  # CC 88: whether it gives that speed; the speed byte and the rest are the stock press's
    if quarter == speed_index(st):
        return True
    if (not st.enable & 1 or st.enable & 8 or st.md == 3 or quarter == 3 and not st.p11 & 0x10
            or quarter == 0 and st.own[OPTIONS] & NO_16):
        return False
    st.s0 = st.s0 & ~1 | (quarter == 0)
    return True


def strobe(st, patched):  # 0xB890: the strobe's timer
    if not st.motor & 1:
        return
    if st.enable & 8 or st.pn & 8:  # by the note's base speed
        base = 33 if st.pn & 1 else 45 if st.pn & 2 else 78
    else:
        base = 33 if st.sp & 8 else 45 if st.sp & 4 else 78
    mod, c0v = STROBE[patched][16 if patched and base == 33 and half_now(st) else base]
    if patched and base == 45 and not (st.enable | st.pn) & 8 and st.ticks & 0xFF < 57:
        mod += 1
    if st.sm != mod:
        st.sm, st.sc = mod, c0v


def show(st, text, time=150):  # a text on the display, or a speed, in place of a dial's value too
    st.own[TEXT_SHOWN], st.own[TEXT_TIME] = TEXTS.index(text) if text in TEXTS else text, time
    if st.md in (5, 6):
        st.md = st.to = 0


def next_lock(st, steps):  # the platter lock from what it is now, as an option, and on the display
    lock = (st.own[NOW + LOCK] >> 5) + steps & 3
    if steps:
        st.own[OPTIONS] = st.own[OPTIONS] & ~3 | lock
    st.own[NOW + LOCK] = lock << 5
    show(st, LOCKS[lock])


def next_start(st):  # auto start likewise, the other way
    on = st.own[NOW + BY_HAND] == 0
    st.own[OPTIONS] = st.own[OPTIONS] & ~MAY_START | MAY_START * on
    st.own[NOW + BY_HAND] = 127 * on
    show(st, STARTS[on])


def shortcut(st, event):  # whether START/STOP has been pressed with SHIFT, or let go of in time without the dial
    if not st.hd & 1:
        was, st.ky = st.ky, 0
        return was == 1 and st.own[TEXT_TIME] > 0
    if st.ky or not (event | st.event) & 1 or st.usb & 4 or not st.p02 & 4:
        return False
    st.ky = 1
    st.event &= ~1
    return True


def button_task(st, event):  # the button task's calls that the patch takes over
    if not st.enable & 1 or st.md == 3:
        return
    event |= st.event
    # START/STOP with a brake time (0xC148), at START with soft start (PKT+0x11
    # bit 7), at STOP unless PANEL+2 bit 3: the ramp starts with the target's doubling
    if event & 1 and st.br and (st.p11 & 0x80 if not st.motor & 1 else not st.p02 & 8):
        st.s0 = st.s0 & ~2 | half_now(st) << 1
    if event & 0x44 and not st.enable & 8:  # a speed button
        both = st.hd & 0x44 == 0x44
        if st.p11 & 0x10:  # both select 78, or 16 2/3 from 78
            half = both and st.s0 >> 2 & 3 == 3
        else:  # both select 16 2/3, which 33 still down keeps
            half = both or st.hd & 0x44 == 0x40 and st.s0 & 0x20
        st.s0 = st.s0 & ~0x21 | (0x21 if half and not st.own[OPTIONS] & NO_16 else 0)


def apply(st, options):  # the patch's options, changed or loaded
    st.own[OPTIONS], st.own[NOW + LOCK], st.own[NOW + BY_HAND] = options, (options & 3) << 5, 127 * (options >> 2 & 1)
    st.ts = options
    if options & NO_16 and speed_index(st) == 0:
        sys.exit('no model for 16 2/3 rpm switched off while it is selected')


def load_options(st):
    options = next((f & 255 for f in (st.f0, st.f1) if f == stored(f & 255)), 0) & ~OLD
    st.tables[:] = st.k0 if st.f0 == stored(st.f0 & 255) else st.k1
    if st.tables[370:372] != struct.pack('<H', KIND >> 16):  # an earlier version's
        options &= ~MEASURED
    st.rq = 0
    speed_state(st)
    st.own[NOW + ALL], st.own[NOW + ARC] = 0xFF, 64
    st.own[TOLD:LEFT + 1] = [*NOTHING_TOLD, 128, 0, 0, 64, 0, 0, st.own[TEXT_SHOWN], 0, 0]
    st.ky = 0
    apply(st, options)


def calibrate(st, turns):
    if (turns == 0) == (st.motor & 1):
        st.event |= 1
    st.own[LEFT] = turns


def menu_pads(st):  # the pads of the options menu's second page
    own, pads = st.own, st.pads
    if not pads or not own[PAGE]:
        return
    st.pads = 0
    options, on = own[OPTIONS], False
    if pads & 0x80:
        next_lock(st, 1)
        return
    elif pads & 1:
        next_start(st)
        return
    elif pads & 2:
        options ^= NO_16
        on = not options & NO_16
    elif pads & 8:
        options ^= SHOW_SPEED
        on = options & SHOW_SPEED
    elif not pads & 4:
        return
    elif st.enable & 1:  # or the motor is switched off
        calibrate(st, 0 if own[LEFT] else TURNS)
        return
    show(st, 'On' if on else 'OFF')
    if options != own[OPTIONS]:
        apply(st, options)


def menu_levels(options):  # red, green and blue of the 8 pads there
    lock = ((31, 0, 0), (0, 31, 0), (0, 0, 31), (31, 31, 31))[options & 3]
    others = ((0, 31, 0) if on else (31, 0, 0) for on in (options & MAY_START, not options & NO_16,
                                                          options & MEASURED, options & SHOW_SPEED))
    return [x for color in (lock, *others) for x in color] + [0] * 9


def menu_digits(st):  # what the display shows instead of the pitch; False for nothing
    own = st.own
    if own[TEXT_TIME]:
        own[TEXT_TIME] -= 1
        text = own[TEXT_SHOWN]
    elif st.usb & 4:
        text = own[PAGE]
    elif st.motor & 1 and 0 < st.finding < 128:
        text = TEXTS.index('CAL')
    else:
        return False
    st.lp = ~st.time & 0xFFFFFFFF  # the track's time last shown: another one
    number = own[LEFT] or (text if text >= len(TEXTS) else 0)
    st.dg = bytes([0, 0, *(NUMERALS[n] for n in divmod(number, 10))]).hex() if number else MENU_TEXTS[TEXTS[text]]
    st.np &= ~1
    return True


def led_update(st, t):  # the LED update, after the firmware's
    bit = st.ticks >> 7 & 1
    if bit != st.s1 >> 7:
        st.s1 = (st.s1 + 1) & 0x7F | bit << 7
        if st.startup and not st.s1 & 3:
            st.enable |= 4  # the setup command of the pads' controller, to be sent again
    st.s0 = st.s0 & 0x3F | t['lb'] & 0xC0
    st.lb = t['lb']
    if t['lb'] & 0xC0 == 0x80 and half_now(st) and not st.enable & 8:  # in Platter Play they show its bends
        st.lb = t['lb'] & 0x3F | (0xC0 if st.s1 & 0x10 else 0)


def queue(st, header, number, value, channel=11):  # on channel 12 for deck 1
    st.queued.append(f'{header:02x}{(header << 4) + channel + st.deck & 0xFF:02x}{number:02x}{value:02x}')
    st.qw = (st.qw + 1) % 100


def hold(st, on):  # note 16; its end, and the host's going, also end what Control Change 90 does
    own = st.own
    own[HELD] = on
    if on:
        own[FROM] = 0
    elif own[GUIDE] == 128:
        return
    own[GUIDE], own[GUIDED] = 128 if not on and st.motor & 1 else 0, 2


def guide(st, value):  # Control Change 90
    own = st.own
    if own[HELD]:
        own[FROM] = own[FROM] or 128 + value
        own[GUIDE] = value - (own[FROM] - 128) & 0xFF
        return
    if value == 64:
        own[FROM] = 64
    if own[FROM] == 64 and not st.motor & 1 and not (value == 64 and own[GUIDE] == 128):
        own[NOW + PLACE] = own[TOLD + PLACE] = value
        own[GUIDE] = value - 64 & 0xFF


def setting(st, which, value):  # Control Change 85 to 91, which being its number - 85; BY_HAND and HOLD are notes 15, 16
    own, value = st.own, min(value, 127)
    if which in (0, 1):
        i = (TORQUE, BRAKE)[which]
        st.pos[i] = 5 + (value * 1010 + 126) // 127
        HANDLERS[i](st)
    elif which == ALL:
        own[TOLD:TOLD + 8] = NOTHING_TOLD
        st.pe = ~st.pr & 0xFFFF  # the firmware's pitch bend, to be sent again
    elif which == PLACE:
        guide(st, value)
    elif which == HOLD:
        hold(st, value)
    elif which == ARC:
        own[NOW + ARC] = value
    else:
        value = value & 0x60 if which != BY_HAND else 127 * (value > 0)
        if which == RPM:
            done = value if speed_cc(st, value >> 5) else speed_index(st) << 5
        else:
            done = value if own[OPTIONS] & (3 if which == LOCK else MAY_START) else 0
        own[NOW + which] = done
        if done != value:  # it is reported as it is
            own[TOLD + which] = 0xFF


def patched_send(st, src, p):
    header, status, data1, data2 = p
    if st.deck > 3 or status != (header << 4) + 0x0B + st.deck:  # cable 0, channel 12 + deck
        return
    if header == BEND:
        value = min(data2, 127) << 7 | min(data1, 127)
        if value != st.pr:  # then 0xB44C, as the stock image's trace shows it
            st.pb = 0x8000 | value
        return
    if header == CC:
        if 85 <= data1 <= 91:
            setting(st, data1 - 85, data2)
        return
    if header in (ON, OFF) and data1 in (15, 16):
        setting(st, BY_HAND if data1 == 15 else HOLD, int(header == ON and data2 > 0))
    if header not in (ON, OFF) or data1 != 1:  # notes 8 to 10: the speed byte and the rest are the stock press's
        return
    if not st.enable & 1:
        return
    start = 1 if header == ON and data2 else 0
    st.event = (st.event & 0xFE) | ((st.motor & 1) ^ start)


def patched_tick(st):
    own, was = st.own, st.s0 >> 2 & 3
    speed_state(st)
    if st.s0 >> 2 & 3 != was and own[OPTIONS] & SHOW_SPEED:
        show(st, SPEEDS[st.s0 >> 2 & 3], 200)
    if st.usb & 4:
        menu_pads(st)
        st.ts = own[OPTIONS]  # the turntable stores what the menu has set, not what the shortcut changes
    elif own[LEFT]:
        calibrate(st, 0)
    connected = st.usb & 2
    if connected < own[CONNECTED]:  # the host has gone
        hold(st, 0)
        own[FROM] = 64
    own[CONNECTED] = connected
    if st.qw != st.qr:
        return
    if st.rq:  # the control's memory first
        packets(st, 1)
        return
    if not connected or not st.p11 & 1:
        own[TOLD:TOLD + 8] = NOTHING_TOLD
        return
    own[NOW], own[NOW + 1], own[NOW + RPM] = st.c0, scale(st.pos[BRAKE], 127), speed_index(st) << 5
    if own[GUIDE] == 128:
        own[NOW + PLACE] = 64
    for i, value in enumerate(own[NOW:NOW + 8]):
        if value != own[TOLD + i]:
            own[TOLD + i] = value
            queue(st, *((ON, 15) if i == BY_HAND else (CC, 85 + i)), value)


def packets(st, n):  # the next ones of the control's memory
    for _ in range(n):
        if st.rq > 3 and n == 1:
            sys.exit("no model for the control's memory after its first four bytes")
        v = st.angle >> 16 * (st.rq - 2) & 0xFFFF if 1 < st.rq < 4 else 0
        st.queued.append('04f07d06' if st.rq == 1 else f'04{v >> 14:02x}{v >> 7 & 127:02x}{v & 127:02x}')
        st.qw = (st.qw + 1) % 100
        st.rq = 0 if st.rq == SENT else st.rq + 1


def dispatcher(st, src, p, send, patched):  # 0x8EA0, a packet from the computer (source 0) or from TT LINK
    send(st, src, p)
    if p[0] == DRIVER:
        driver_packet(st, p)
    elif p[0] in SYSEX:
        if patched and p[0] == 7:
            take_own_sysex(st, p[1:])
        take_sysex(st, p[0], p[1:])
    else:
        take_color_note(st, *p)
    if src == 0 and p[0] not in (0xFF, DRIVER, 0x31):  # 0x9050: forwards it to TT LINK
        b208(st)


def pressed(st, t, was, patched):  # the strobe again, with the speed that the step sets and the motor as before it
    st.sp, st.pn = t['sp'], t['pn']
    now, st.motor = st.motor, was
    strobe(st, patched)
    st.motor = now


def expected(steps, image, stock, own, drive, flash):
    """The model's fields for each step; stock and own are the two images' traces."""
    out, st, calls = [], None, 0
    patched = image == 'patched'
    send, tick = (patched_send, patched_tick) if patched else (stock_send, stock_tick)
    for i, (op, args, want, _, stock_args) in enumerate(steps):
        a = stock_args if not patched and stock_args is not None else args
        t = stock[i]
        if op == 'reset':
            st = State(*a, flash if st is None else (st.f0, st.f1, st.k0, st.k1))
            out.append(dict(st.fields(), at=calls))
            continue
        st.queued = []
        st.fr = 0
        st.sent, st.setup, st.lit = None, 0, '-'
        if op in ('send', 'sendfw', 'sendbt', 'sendfader'):
            if a[1] == 0x31 or a[1] == DRIVER and op != 'sendfw':
                sys.exit(f'no model for packets with header 0x{a[1]:02x}')
            dispatcher(st, a[0], a[1:5], send, patched)
            if op == 'sendbt':
                st.hd = a[5]
                was = st.motor
                strobe(st, patched)
                if patched:
                    button_task(st, a[6])
                adopt(st, t, ADOPTED, stock[i - 1])
                pressed(st, t, was, patched)
                st.hd = 0
            elif op == 'sendfw':
                adopt(st, t, ADOPTED, stock[i - 1])
            elif op == 'sendfader':  # the pitch fader's readings, then 0xB44C in the stock image
                st.pos[FADER_PLUS] = st.smooth[FADER_PLUS] = a[5]
                st.pos[FADER_MINUS] = st.smooth[FADER_MINUS] = a[6]
                adopt(st, t, ADOPTED, stock[i - 1])
        elif op == 'sysex':
            for k in range(2, 2 + a[1], 3):
                data = (*a[k:k + 3], 0, 0)[:3]
                left = a[1] + 2 - k
                dispatcher(st, a[0], (4 if left > 3 else 4 + left, *data), send, patched)
        elif op == 'pads':
            for _ in range(8):
                refresh_pad(st, patched)
            st.sent = [pad_output(st, level, led, patched) for i in range(8)
                       for led, level in enumerate((*st.levels[3 * i:3 * i + 3], getattr(st, f'other{i}')))]
            st.setup = 0x7F00BE if patched else 0x1F00BE  # its first byte is the highest level
        elif op == 'rows':  # 0x4294: seven rows, of which the first is not traced; it also marks the buttons as read
            shown = *bytes.fromhex(st.dg), st.lb, 5 * (st.np & 1)
            st.lit = ','.join(f'{ROW_PINS[r % 6]:05x}:{sum(p for i, p in enumerate(SEGMENT_PINS) if shown[r % 6] >> i & 1):04x}'
                              for r in range(st.row + 2, st.row + 8))
            st.row = (st.row + 7) % 6
            st.motor |= 0x10
        elif op == 'consume':
            if st.event & 1:
                st.event &= 0xFE
                if st.enable & 1:
                    st.motor ^= 1
        elif op == 'setev':
            st.event = a[0]
        elif op == 'setmotor':
            st.motor = a[0]
        elif op == 'seten':
            st.enable = a[0]
        elif op == 'dial':
            if dial(st, *a) and a[0] in (FADER_MINUS, FADER_PLUS):
                if patched and not st.startup:
                    st.pb = 0  # a move of the fader ends a MIDI pitch bend
                adopt(st, t, ADOPTED)
        elif op == 'tick':
            calls += 1
            tick(st)
        elif op == 'reply':
            if patched:
                st.fr = SENT + 1 - st.rq
                calls += st.fr
                packets(st, st.fr)
            st.queued, st.qr = [], st.qw
        elif op == 'drain':
            st.qr = st.qw
        elif op == 'resync':
            resync(st)
        elif op == 'poke':
            if POKES[a[0]] in ('options', 'guide', 'left'):
                st.own[{'options': OPTIONS, 'guide': GUIDE, 'left': LEFT}[POKES[a[0]]]] = a[1]
            elif POKES[a[0]].startswith('kind'):
                k = 'k' + POKES[a[0]][4:]
                setattr(st, k, getattr(st, k)[:-8] + struct.pack('<I', a[1]) + getattr(st, k)[-4:])
            elif POKES[a[0]].startswith('table'):
                i = 4 * int(POKES[a[0]][5:])
                st.tables[i:i + 4] = a[1].to_bytes(4, 'little')
            else:
                setattr(st, POKES[a[0]], a[1])
        elif op == 'buttons':
            st.hd = a[0]
            was, own_press = st.motor, patched and shortcut(st, a[1])
            strobe(st, patched)
            if patched:
                button_task(st, a[1] & ~1 if own_press else a[1])
            adopt(st, t, ADOPTED, stock[i - 1])
            if own_press:  # START/STOP has not been pressed in the stock image
                next_lock(st, 0) if st.hd & 1 else next_start(st)
            pressed(st, t, was, patched)
        elif op in ('call', 'callbl'):
            fn = a[0] if op == 'call' else a[0] | 0x10000  # call sites apart from functions
            if fn in (PERIOD_DIV | 0x10000, NOTE_DIV | 0x10000):
                st.fr = ((a[1] + (a[2] // 2 if patched else 0)) // a[2]) << half_now(st) & 0xFFFFFFFF
            elif fn == RAMP_DIV | 0x10000:
                st.fr = (a[1] // a[2]) << ramp_half(st) & 0xFFFFFFFF
            else:
                if fn == START_STOP_RAMP | 0x10000 and patched:
                    st.s0 = st.s0 & ~2 | half_now(st) << 1
                st.fr = own[i]['fr']
            timeout, turned = st.to, st.turned
            adopt(st, t, ADOPTED, stock[i - 1])
            adopt(st, t, ALWAYS_ADOPTED)
            if fn == REPORTS:
                speed_report(st, patched)
                if st.enable & 8:  # Platter Play: its own colors (0x5890)
                    st.levels = [*bytes.fromhex(t['lv'].replace(',', ''))]
                elif st.usb & 0x2002 == 0x2002 and st.md != 3:
                    refresh_pad(st, patched)
            if fn == SYSEX_PARSER and st.sxn == 0xFF:
                st.sxn = 0
            if fn == LED_CALL | 0x10000:
                if patched and not st.md and menu_digits(st):
                    st.to = timeout  # which the firmware's display of the track's time would end
                else:
                    st.dg, st.np = t['dg'], t['np']
                    if not patched or st.enable & 9 == 1:  # else neither the pitch nor the time is shown
                        st.lp = t['lp']
                if patched:
                    led_update(st, t)
                else:
                    st.lb = t['lb']
            if fn == PANEL_TASK:  # in the options menu
                st.levels = (menu_levels(st.own[OPTIONS]) if patched and st.own[PAGE]
                             else [*bytes.fromhex(t['lv'].replace(',', ''))])
            if fn == MENU_TASK:
                if patched and turned != 0x40 and st.usb & 4:
                    st.own[PAGE], st.own[TEXT_TIME] = int(turned > 0x40), 0
                elif patched and turned != 0x40 and st.ky:  # in the stock image the dial has not been turned
                    st.ky = 2
                    next_lock(st, turned - 0x40)
            if fn == LOAD_CALL | 0x10000:
                st.p11, st.own[:] = 0x33, st.own
                if patched:
                    load_options(st)
            if fn == DEFAULTS_CALL | 0x10000 and patched:
                st.tables[360:372] = UNMEASURED
                apply(st, 0)
            if fn == STORE and st.p10 & 1:
                st.f0 = st.f1 = stored(st.ts) if patched else 0xFFFFFFFF
                st.own[TEXT_TIME] = 0
                st.k0 = st.k1 = bytes(st.tables) if patched else b'\xFF' * (KEPT - 4)
        elif op == 'strobe':
            st.sm, st.sc = a
            strobe(st, patched)
        adopt(st, t, ALWAYS_ADOPTED)
        if op != 'poke':
            # The periods: the stock image's where it set them, the target's to the
            # nearest and doubled as the patch works them out (the scenarios clear
            # the target period before a step that sets the same one in the stock
            # image and another in the patched).
            for f, half in (('ap', half_now(st)), ('pd', half_now(st)), ('rp', ramp_half(st)),
                            ('rc', ramp_half(st))):
                if t[f] != stock[i - 1][f]:
                    period = nearest(st, t[f]) if patched and f in ('ap', 'pd') else t[f]
                    setattr(st, f, period << half & 0xFFFFFFFF)
            # The motor's drive, from each image's own period (0xC218); and
            # MOTION+4 and +6: from the drive at STOP (0xC1D0), else 0x8000 (0xAE10).
            if t['dv'] != stock[i - 1]['dv']:
                st.dv = drive(st.rc)
            for f in ('m4', 'm6'):
                if t[f] != stock[i - 1][f]:
                    from_drive = t[f] == (t['dv'] + 0x8000) & 0xFFFF
                    setattr(st, f, (st.dv + 0x8000) & 0xFFFF if from_drive else t[f])
            if not (op == 'callbl' and a[0] == LED_CALL):  # only the LED update sets the 33 and 45 LEDs
                st.lb = t['lb'] & 0x3F | st.lb & 0xC0
        # The pitch bend the firmware reports, which 0xB44C sets from the pitch
        # fader, or the patch from a MIDI pitch bend in effect; and the one it
        # last sent, which the patch changes only at CC 87.
        if patched and st.pb & 0x8000:
            st.pr = st.pb & 0x3FFF
        elif t['pr'] != stock[i - 1]['pr']:
            st.pr = t['pr']
        if t['pe'] != stock[i - 1]['pe']:
            st.pe = t['pe']
        if patched and isinstance(want, dict) and want.get('alone'):
            # a target speed that the stock image cannot reach: the patched
            # image's own, which the values written down check
            st.target, st.ap, st.pd = own[i]['tg'], own[i]['ap'], own[i]['pd']
        out.append(dict(st.fields(), at=calls))
    return out


def table(steps, image):
    words = []
    for op, args, _, _, stock_args in steps:
        words += [OPS[op], *(stock_args if image == 'stock' and stock_args is not None else args)]
    words.append(OPS['end'])
    return struct.pack(f'<{len(words)}I', *words)


def reader_errors():  # what tools/read_calibration.py does not understand in a message as the patched image sends it
    reader = runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools', 'read_calibration.py'))
    memory = bytearray(2 * (SENT - 2))
    own, measured, record = (ADDRESS[name] - ADDRESS['angle'] for name in ('options', 'table90', 'record'))
    memory[own + OPTIONS] = 3 | MAY_START | MEASURED
    memory[own + NOW + LOCK], memory[own + NOW + BY_HAND] = 64, 0  # MIDI has changed both
    memory[own + TOLD], memory[own + TOLD + 1], memory[own + TOLD + RPM] = 100, 5, 64  # by Control Change 85, 86 and 88
    memory[measured:measured + 12] = UNMEASURED
    # The list, from its oldest entry on: a stop at 90 degrees, and an edge forwards 0.25 s after it.
    entries = 800 << 2 | 3 << 19 | 159 << 21 | 2, 3000000 << 2 | 1
    struct.pack_into('<I256I', memory, record, 0, *[0] * 254, *entries)
    numbers = struct.unpack(f'<{SENT - 2}H', memory)
    message = bytes.fromhex('f07d06') + b''.join(bytes((n >> 14, n >> 7 & 127, n & 127)) for n in numbers) + b'\xf7'
    errors = [] if reader['unpack'](message) == memory else ['it does not take the message']
    if any(reader['unpack'](message[:2] + bytes([n]) + message[3:]) for n in range(6)):
        errors.append('it takes an older message')
    words = ' '.join('\n'.join(reader['describe'](bytes(memory))).split())
    for wanted in ('ok Calibrated.', 'Platter lock: medium. Auto start: off (in the menu: platter lock firm, auto start on). 16 2/3 rpm: on.',
                   'Torque: 100 of 127. Brake time: 5 of 127. Speed: 45 rpm.', '(256 with a 12-inch record): 256 Friction',
                   'greatest force is 8900): 64', '(2 without a calibration): 2.0', 'without a calibration): +24 and +26, -24 and -50',
                   '90.00 0.217 0.11 0.00 0.11 0.11 0.250:+0.11'):
        if wanted not in words:
            errors.append(f'its words do not have: {wanted}')
    return errors


def main():
    if len(sys.argv) != 6:
        sys.exit(__doc__)
    stock_bin, patched_bin, harness_bin, qemu, work = sys.argv[1:6]
    for path in (stock_bin, patched_bin, harness_bin):
        if not os.path.isfile(path):
            sys.exit(f'{path} is missing: build the project before running the test')
    os.makedirs(work, exist_ok=True)
    image = open(patched_bin, 'rb').read()[HEAD:HEAD + IMAGE_SIZE]
    divide = image.find(OVER)
    if divide < 0:
        sys.exit(f'{patched_bin} does not have `over` of src/motor.s')
    steps = scenarios(divide | 1)

    harness = open(harness_bin, 'rb').read()
    if not 64 <= len(harness) <= SCENARIOS - HARNESS:
        sys.exit(f'{harness_bin} is {len(harness)} bytes: not a harness that fits between 0x{HARNESS:x} and 0x{SCENARIOS:x}')

    traces, values = {}, {}
    drive = drive_table(open(stock_bin, 'rb').read()[HEAD:HEAD + IMAGE_SIZE])
    for name, path in (('stock', stock_bin), ('patched', patched_bin)):
        image = bytearray(open(path, 'rb').read()[HEAD:HEAD + IMAGE_SIZE])
        if len(image) != IMAGE_SIZE:
            sys.exit(f'{path} is too short for an update file')
        if image[ADC_TASK:ADC_TASK + 2] != ADC_TASK_STOCK:
            sys.exit(f'{path} has no ADC task at 0x{ADC_TASK:x}')
        flash = (*struct.unpack_from('<I', image, 0x1F8E4), *struct.unpack_from('<I', image, 0x1FCE4),
                 bytes(image[0x1F8E8:0x1F8E4 + KEPT]), bytes(image[0x1FCE8:0x1FCE4 + KEPT]))
        for a in range(0, SETTINGS, 4):
            word, = struct.unpack_from('<I', image, a)
            if LOWER <= word < LOWER + 0x1000:
                struct.pack_into('<I', image, a, word - LOWER + MOVED)
            elif word in (PORTS + 0x40, PORTS + 0x80):
                struct.pack_into('<I', image, a, word - PORTS + PINS)
            elif word == TIMER:
                struct.pack_into('<I', image, a, TIMER_RAM)
        image[:64] = harness[:64]   # the harness's vector table
        for a, code in ((ADC_TASK, ADC_TASK_STAND_IN), *FLASH_STAND_INS.items()):
            image[a:a + len(code)] = code
        test_bin = os.path.join(work, f'test_{name}.bin')
        with open(test_bin, 'wb') as f:
            f.write(image + harness.ljust(SCENARIOS - HARNESS, b'\0') + table(steps, name))
        try:  # a run takes seconds; a wrong return address can leave the CPU in a firmware loop
            r = subprocess.run([qemu, '-M', 'mps2-an385', '-display', 'none', '-monitor', 'none', '-serial', 'none',
                                '-semihosting-config', 'enable=on,target=native', '-kernel', test_bin],
                               capture_output=True, text=True, timeout=120)
        except subprocess.TimeoutExpired as e:
            so_far = e.stdout or ''
            if isinstance(so_far, bytes):
                so_far = so_far.decode(errors='replace')
            print(name, 'hung: no result within 120 s; output so far:')
            print(so_far[-2000:])
            sys.exit(1)
        out = r.stdout + r.stderr
        with open(os.path.join(work, f'trace_{name}.txt'), 'w') as f:
            f.write(out)
        lines = [l for l in out.splitlines() if l.startswith('T ')]
        if 'BEGIN' not in out or 'END' not in out or r.returncode != 0 or len(lines) != len(steps):
            print(name, 'did not run to the end: exit', r.returncode, 'lines', len(lines), 'of', len(steps))
            print(out[-2000:])
            sys.exit(1)
        traces[name] = [dict(kv.split('=') for kv in l.split()[2:]) for l in lines]
        values[name] = [{k: t[k] if k in TEXT else int(t[k], 16) for k in FIELDS} for t in traces[name]]
        for t in values[name]:
            t.update({k: f(bytes.fromhex(t['ow'])) for k, f in OWN_NAMES.items()})

    failures = 0
    for name in ('stock', 'patched'):
        exp = expected(steps, name, values['stock'], values[name], drive, flash)
        for i, ((op, args, want, note, stock_args), model, t, got) in enumerate(
                zip(steps, exp, traces[name], values[name])):
            a = stock_args if name == 'stock' and stock_args is not None else args
            bad = [f'{k} {got[k]} (model {model[k]})' for k in FIELDS if got[k] != model[k]]
            if int(t['r'], 16):
                bad.append(f'registers not preserved: {t["r"]}')
            alone = isinstance(want, dict) and want.get('alone')  # the patched image alone: its RAM apart
            if t['h'] != traces['stock'][i]['h'] and not alone or t['ri'] != traces['stock'][i]['ri']:
                bad.append(f'RAM differs from stock: h {t["h"]} vs {traces["stock"][i]["h"]}, ri {t["ri"]} vs {traces["stock"][i]["ri"]}')
            if t['hs'] != traces['stock'][i]['hs']:
                bad.append(f'the stored settings differ from stock: {t["hs"]} vs {traces["stock"][i]["hs"]}')
            if name == 'patched' and isinstance(want, dict):
                wanted = {k: values['stock'][i][k] if v is AS_STOCK else v for k, v in want.items() if k != 'alone'}
                bad += [f'{k} {got[k]}, to expect: {v}' for k, v in wanted.items() if got[k] != v]
            elif name == 'patched' and want is not None:
                if op == 'send' and (want & 1) != (got['ev'] & 1) or op == 'send' and want > 1 and want != got['ev']:
                    bad.append(f'written expectation ev {want:02x}')
                if op == 'consume' and want != (got['mo'] & 1):
                    bad.append(f'written expectation mo {want}')
            if bad:
                failures += 1
                print(f'FAIL {name} step {i} {op} {[hex(x) for x in a]} {note}: ' + '; '.join(bad))
    for error in reader_errors():
        failures += 1
        print('FAIL tools/read_calibration.py:', error)
    sends = sum((args[1] + 2) // 3 if op == 'sysex' else op in ('send', 'sendfw', 'sendbt', 'sendfader')
                for op, args, *_ in steps)
    forwarded = len({t['ri'] for t in traces['stock']})
    print(f'{len(steps)} steps ({sends} packets) x 2 images; ring index took {forwarded} values')
    diffs = sum(1 for a, b in zip(traces['stock'], traces['patched']) if a['ev'] != b['ev'])
    reports = sum(len(t['q'].split(',')) for t in traces['patched'] if t['q'] != '-')
    slow = sum(1 for t in values['patched'] if t['s0'] & 1)
    doubled = sum(1 for p, s in zip(values['patched'], values['stock']) if p['pd'] and p['pd'] == 2 * s['pd'])
    bent = sum(1 for t in values['patched'] if t['pb'] & 0x8000)
    colored = sum(1 for s, a, b in zip(steps, traces['stock'], traces['patched']) if s[0] == 'pads'
                  and pads_text([of_127(x) for x in bytes.fromhex(a['sd'].replace(',', ''))]) != b['sd'])
    print(f'patched: press event differs from stock at {diffs} steps; {reports} reports queued; '
          f'16 2/3 at {slow} steps, the target period doubled at {doubled}; a MIDI pitch bend at {bent}; '
          f'the pads in other colors than the stock image at {colored}')
    print('FAILURES', failures)
    sys.exit(1 if failures else 0)


main()
