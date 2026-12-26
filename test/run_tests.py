"""Runs the code of the MIDI patch, and the firmware code it uses, from the
stock and the patched 1.13 image on QEMU's mps2-an385, and checks every step
against a reference model of each firmware.

usage: python run_tests.py STOCK.bin PATCHED.bin HARNESS.bin QEMU WORK_DIR

HARNESS.bin is the test harness (harness.c, harness_asm.S) as linked at 0x20000
by harness.ld and written by objcopy -O binary; the build makes it. Each image
is run from 0 as it is, except for its first 16 vector table entries, which
become the harness's, and the ADC task at 0xB650, which drives the ADC and here
only counts its calls: the test image is the firmware image, the harness at
0x20000 and the scenario table at 0x30000, loaded by QEMU as a raw image.
Where the patched image is to do with MIDI what the stock image does with the
33 and 45 buttons, its step differs: the stock image's table has the press of
the buttons in place of nothing, or a press that sets the same speed byte
where the patched image selects 16 2/3 rpm, which is 33 1/3 with the motor's
periods doubled. So too for the pitch fader's range, by notes 8 to 10 and the
8% and 16% buttons. Where the patched image takes the pitch from a MIDI pitch
bend, both images get the pitch fader's readings at a position that gives the
same target speed, and the stock image's step calls 0xB44C after them, as the
patched image does for the pitch bend. The SysEx message for a pad's color goes
to both, and the stock image does nothing with it.
Checked at every step, against the model:
  - the press event, motor and START/STOP-drives-motor bytes;
  - the dials' readings and what their handlers set: the torque limit and its
    0-127 value, the brake time, its ramp and 0-127 value, the display mode and
    its time, and the bytes that their helper 0xB208 sets;
  - the USB-MIDI output queue: the packets queued in the step and its indexes;
  - the calls of the ADC task: one each time the main loop calls at 0x61F2;
  - the speed byte, the buttons down, the patch's speed state, blink clock and
    speed last reported, the 33 and 45 LEDs, and the strobe's timer;
  - the patch's MIDI pitch bend, the pitch bend the firmware reports and the
    one it last sent;
  - the pads' colors, all 640 bytes of them (hashed); the levels of red, green
    and blue that each image works out from them for the 8 pads; and what it
    then sends to the pads' controller, at the brightness set, with the other
    LED of each pad's four and the setup command: levels of 31 in the stock
    image and of 127 in the patched one;
  - the target period, the ramp's periods and those of Platter Play's notes
    and bends: in the patched image, the stock image's doubled at 16 2/3, as
    the patch works them out then; and the motor's drive that the firmware
    works out from the period (0xA684, 0xA788), from its tables, for each
    image's own period;
  - r4-r11 and sp preserved across each call into the firmware, and r3 across
    the strobe's step;
  - the rest of the firmware's RAM (0x20000000-0x20002FFF, hashed) and the TT
    LINK ring index identical in both images, i.e. the patch changes nothing
    else, and the dispatcher still forwards and drops what it did. The RAM is
    left out at the two steps where the patched image alone takes a pitch
    bend whose target speed no position of the pitch fader gives: values
    written down check its target speed and periods there.
Where the button task, the LED update or another of the firmware's own
functions runs, the model takes what it set from the stock image's trace, so
that the patched image is checked against the stock one there. For the
firmware's reports (0x761C) it takes the packets the stock image queued, with
note 3 of the report of the speed as the patched image sends it.
For the patched image, many steps also carry values written down to expect.
"""
import functools
import os
import struct
import subprocess
import sys

OPS = {'end': 0, 'reset': 1, 'send': 2, 'sendfw': 2, 'consume': 3, 'setev': 4, 'setmotor': 5, 'seten': 6,
       'dial': 7, 'tick': 8, 'drain': 9, 'resync': 10, 'poke': 11, 'buttons': 12, 'sendbt': 13, 'call': 14,
       'callbl': 15, 'strobe': 16, 'sendfader': 17, 'sysex': 18, 'pads': 19}
ON, OFF, CC, BEND = 0x09, 0x08, 0x0B, 0x0E  # cable-0 USB-MIDI headers
SYSEX = {4: 3, 5: 1, 6: 2, 7: 3}  # those of a SysEx message's packets, with their bytes: 4 the ones before the last
DRIVER = 0x30  # and the USB driver's own
HEAD, IMAGE_SIZE = 0x30, 0x20000  # the update file: header, then the flash image for address 0
HARNESS, SCENARIOS = 0x20000, 0x30000  # where harness.ld puts the harness and the scenario table
ADC_TASK, ADC_TASK_STOCK = 0xB650, b'\xf8\xb5'  # push {r3-r7, lr}
ADC_TASK_CALLS = 0x201F0000  # harness.ld's adc_task_calls
# The ADC task's stand-in: ldr r0, [pc, #8]; ldr r1, [r0]; adds r1, #1;
# str r1, [r0]; bx lr; (2 bytes of padding); .word ADC_TASK_CALLS
ADC_TASK_STAND_IN = bytes.fromhex('024801680131016070470000') + struct.pack('<I', ADC_TASK_CALLS)
TORQUE, BRAKE, FADER_MINUS, FADER_PLUS = 0, 1, 2, 3  # the dials and the pitch fader's halves, as the ADC task numbers them
# Call sites whose function the patch replaces, and firmware functions (Thumb).
LED_CALL, PERIOD_DIV, RAMP_DIV, START_STOP_RAMP, NOTE_DIV = 0x61DE, 0xB582, 0xC73C, 0xC180, 0x5CCA
SET_SPEED, RAMP = 0xB44D, 0xC709
NOTE_PERIOD, PLATTER_BEND, PLATTER_BEND_END = 0x5C65, 0xBE35, 0xBDD5  # Platter Play: a note, a bend, its end
REPORTS = 0x761D  # the firmware's reports of notes and controllers, from the main loop (through 0x894C)
SYSEX_PARSER = 0x80E1  # and what it does with a whole SysEx message

PKT, ADC, MOTION = 0x20000524, 0x20000448, 0x200004A4
# The bytes the scenarios set directly, and the model's name for each.
POKES = {PKT + 0x0E: 'usb', PKT + 0x10: 'p10', PKT + 0x11: 'p11', PKT + 0x4A: 'pm0', PKT + 0x4C: 'pm1',
         PKT + 0x4E: 'pm2', PKT + 0x50: 'pm3', PKT + 0x54: 'deck', PKT + 0x1EA: 'qr',
         ADC + 0x2C: 'ramp',
         ADC + 0x34: 'ap', 0x20000C04: 'ppn', 0x20000C16: 'count',
         ADC + 0x38: 'target', MOTION + 0x44: 'rp', MOTION + 0x48: 'pd', MOTION + 0x4C: 'rc', 0x20000BA0: 'startup',
         0x20000BB8: 'ticks', 0x20000BBB: 'ab', 0x20000BCA: 'p02', 0x20000BE8: 'sp', 0x20000BEA: 'e2',
         0x20000C4D: 'md', 0x20000C52: 'to', 0x20000C60: 'check', 0x20000C62: 'bright', 0x20000C65: 'pn',
         **{0x20000C21 + 4 * i: f'other{i}' for i in range(8)}}
ADDRESS = {name: a for a, name in POKES.items()}
# The fields of a trace line besides the hash, ring index and registers.
FIELDS = ('ev', 'mo', 'en', 'p0', 'p1', 'c0', 'c1', 'tq', 'b7', 'br', 'rt', 'e2', 'aa', 'ab', 'md', 'to', 'ic',
          'qw', 'qr', 'q', 'at', 'sp', 'hd', 'pn', 's0', 's1', 's2', 'lb', 'tg', 'ap', 'pd', 'rp', 'rc', 'm4', 'm6',
          'dv', 'fr', 'sm', 'sc', 'pb', 'pr', 'pe', 'cl', 'lv', 'su', 'sd')
TEXT = ('q', 'lv', 'sd')  # those that are not one number
P11 = 0x10  # PKT+0x11 bit 4: the two speed buttons together select 78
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


def scenarios():
    s = []

    def step(op, args, want=None, note='', stock=None):
        s.append((op, tuple(args), want, note, None if stock is None else tuple(stock)))

    def reset(deck=0, motor=0, event=0, enable=1, speed=0x08, note=''):
        step('reset', (deck, motor, event, enable, speed), note=note)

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
    report('0bbb5500,0bbb5600,0bbb5820', 'a host connects: all three reported')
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
    report('0bbb5500,0bbb5600,0bbb5820')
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
    report('0bbb5500,0bbb5635,0bbb5820', "the position, while the firmware's CC 1 value is 0")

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
    cc(87, 0, note='a report request before a host connects')
    report('-')
    connect()
    report('0bbb5528,0bbb5600,0bbb5820', 'a host connects: all three reported')
    report('-')
    cc(87, 0x7F, note='a report request')
    report('0bbb5528,0bbb5600,0bbb5820', 'all three again')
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
    report('0bbb5529,0bbb560c,0bbb5820')
    for i in range(40):  # past the end of the queue's 100 packets
        cc(85, 42 + i % 2)
        report(f'0bbb55{42 + i % 2:02x}')
        cc(86, 13 + i % 2)
        cc(87, 0)
        report(f'0bbb55{42 + i % 2:02x},0bbb56{13 + i % 2:02x},0bbb5820')

    # Not ours: other channels, cables, controllers and decks.
    reset(note='other Control Changes')
    connect()
    report('0bbb5500,0bbb5600,0bbb5820')
    for status in (0xB0, 0xBA, 0xBC, 0xBF, 0x9B, 0xAB):
        cc(85, 64, {'c0': 0}, f'status {status:02x}', status=status)
        cc(86, 30, {'br': 0}, status=status)
        cc(87, 0, status=status)
        cc(88, 0, {'sp': 0x08, 's0': 0x04}, status=status)
    for header in (0x1B, 0x2B, 0x09, 0x0A, 0x0E):
        send(0, header, 0xBB, 85, 64, {'c0': 0}, f'header {header:02x}')
        send(0, header, 0xBB, 88, 64, {'sp': 0x08})
    for controller in (0, 1, 7, 84, 89, 0x7F, 0xD5, 0xD6, 0xD7, 0xD8):
        cc(controller, 64, {'c0': 0, 'br': 0, 'sp': 0x08}, f'controller {controller}')
    report('-')
    reset(deck=1, note='deck 2: channel 13')
    connect()
    report('0bbc5500,0bbc5600,0bbc5820')
    cc(85, 64, {'c0': 0}, 'channel 12')
    cc(85, 64, {'c0': 64}, status=0xBC)
    cc(86, 7, {'br': 3}, status=0xBC)
    report('0bbc5540,0bbc5607')
    reset(deck=3, note='deck 4: channel 15')
    connect()
    report('0bbe5500,0bbe5600,0bbe5820')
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
    report('0bbb5500,0bbb5600,0bbb5820')
    cc(85, 99, {'c0': 99}, src=1)
    cc(86, 44, {'br': 20}, src=1)
    report('0bbb5563,0bbb562c')

    # The dial and MIDI: the one that moved last wins.
    reset(note='the torque dial and CC 85')
    connect()
    report('0bbb5500,0bbb5600,0bbb5820')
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
    report('0bbb5500,0bbb5600,0bbb5820')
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
    report('0bbb5500,0bbb5600,0bbb5820')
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
    report('0bbb5500,0bbb5600,0bbb5820', 'a host connects: all three reported')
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
    poke('p11', 0, note='the buttons do not select 78')
    speed(127, {'sp': 0x14}, 'then 78 cannot be selected')
    report('-')
    poke('p11', P11)
    cc(87, 0, note='a report request')
    report('0bbb5500,0bbb5600,0bbb5840', 'all three')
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
    report('0bbb5500,0bbb5600,0bbb5820')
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
    report('0bbb5500,0bbb5600,0bbb5820')
    seten(0x09, 'Platter Play (PANEL+0x24 bit 3)')
    speed(64, {'sp': 0x18}, 'nothing')
    speed(0, {'sp': 0x18})
    report('-')
    seten(0x00, 'START/STOP does not drive the motor')
    speed(64, {'sp': 0x18}, 'nothing')
    speed(0, {'sp': 0x18})
    seten(0x01)
    poke('md', 3, note='display mode 3')
    speed(64, {'sp': 0x18}, 'nothing')
    speed(0, {'sp': 0x18})
    report('-')
    poke('md', 0)
    speed(64, {'sp': 0x14}, '45 then', PRESS45)
    report('0bbb5840')

    reset(deck=1, speed=0x18, note='CC 88: deck 2, channel 13')
    poke('p11', P11)
    connect()
    report('0bbc5500,0bbc5600,0bbc5820')
    speed(64, {'sp': 0x18}, 'channel 12')
    speed(64, {'sp': 0x14}, 'channel 13: 45', PRESS45, status=0xBC)
    report('0bbc5840')
    for status in (0xB0, 0xBB, 0xBD, 0xBF, 0x9C, 0xAC, 0xEC):
        speed(0, {'sp': 0x14}, f'status {status:02x}', status=status)
    for header in (0x1B, 0x2B, 0x09, 0x0A, 0x0E):
        speed(0, {'sp': 0x14}, f'header {header:02x}', status=0xBC, header=header)
    speed(0, {'sp': 0x18, 'pd': 54000}, 'source 1 (TT LINK): 16 2/3', PRESS33, src=1, status=0xBC)
    report('0bbc5800')

    # The two speed buttons together: 78 and 16 2/3 in turn. The speed before
    # either went down decides.
    reset(speed=0x18, note='the speed buttons')
    poke('p11', P11)
    connect()
    report('0bbb5500,0bbb5600,0bbb5820', 'the speed before the buttons: 33 1/3')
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
    poke('p11', 0, note='the two buttons do not select 78')
    buttons(0x44, 0x44, {'sp': 0x14, 'pd': 20000}, 'both: 45')
    buttons(0, 0)
    report('0bbb5840')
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
    poke('p11', 0, note='the two buttons do not select 78')
    buttons(0x44, 0x44, {'sp': 0x14, 'pd': 20000}, 'both: 45, from 16 2/3')
    buttons(0, 0)
    report('0bbb5840')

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

    # The strobe: 50 Hz at 16 2/3, so that the 33 1/3 row stands still.
    reset(speed=0x18, note='the strobe')
    poke('p11', P11)
    strobe(0, 0, {'sm': 30000, 'sc': 0xBB8}, '33 1/3: 100 Hz')
    strobe(30000, 0xBB8, {'sm': 30000, 'sc': 0xBB8}, 'already')
    strobe(60000, 6000, {'sm': 30000, 'sc': 0xBB8}, 'from 16 2/3')
    speed(0, {'pd': 54000}, '16 2/3', PRESS33)
    strobe(30000, 0xBB8, {'sm': 60000, 'sc': 6000}, '16 2/3: 50 Hz, flashes of 2 ms')
    strobe(60000, 0x123, {'sm': 60000, 'sc': 0x123}, 'already 50 Hz: unchanged')
    strobe(22222, 0x8AE, {'sm': 60000, 'sc': 6000}, "from 45's")
    strobe(0, 0, {'sm': 60000, 'sc': 6000})
    poke('pn', 0x08, note='a Platter Play note set the period, doubled too')
    strobe(30000, 0xBB8, {'sm': 60000, 'sc': 6000}, '50 Hz')
    poke('pn', 0)
    seten(0x09, 'Platter Play, an octave below 33 1/3')
    strobe(30000, 0xBB8, {'sm': 60000, 'sc': 6000}, '50 Hz')
    seten(0x01)
    strobe(30000, 0xBB8, {'sm': 60000, 'sc': 6000}, '16 2/3 again')
    fresh()
    speed(40, {'pd': 27000}, '33 1/3', PRESS33)
    strobe(60000, 6000, {'sm': 30000, 'sc': 0xBB8}, '33 1/3: 100 Hz again')

    # The divisions that give the periods, as the firmware calls them.
    reset(speed=0x18, note="the periods' divisions")
    poke('p11', P11)
    callbl(PERIOD_DIV, 2700000000, 100000, {'fr': 27000}, "0xB44C's: 33 1/3, 0%")
    callbl(RAMP_DIV, 2700000000, 1000, {'fr': 2700000}, "0xC708's")
    speed(0, {'pd': 54000}, '16 2/3', PRESS33)
    callbl(PERIOD_DIV, 2700000000, 100000, {'fr': 54000}, '16 2/3: doubled')
    callbl(PERIOD_DIV, 2700000000, 150000, {'fr': 36000}, '+50%')
    callbl(PERIOD_DIV, 2700000000, 50000, {'fr': 108000}, '-50%: 8 1/3 rpm')
    callbl(PERIOD_DIV, 2700000000, 92000, {'fr': 2 * 29347}, '-8%')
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
    strobe(30000, 0xBB8, {'sm': 60000, 'sc': 6000}, 'the strobe at 50 Hz')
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
    dial(FADER_PLUS, 510, {'tg': 104000, 'pd': 25961}, "the pitch fader's + half at 505 of 1010: +4%")
    rng(9, {'sp': 0x48, 'tg': 108000, 'pd': 25000}, 'note 9: +/-16%, so +8%', PRESS16)
    poke('md', 5, note='the display showing the torque')
    poke('to', 150, 2)
    rng(9, {'sp': 0x48, 'pd': 25000, 'md': 5}, 'the range already: nothing')
    rng(10, {'sp': 0x28, 'tg': 125000, 'pd': 21600}, 'note 10: +/-50%, so +25%', PRESS50)
    rng(8, {'sp': 0x88, 'tg': 104000, 'pd': 25961}, 'note 8: +/-8%', PRESS8)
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
    rng(9, {'sp': 0x48, 'tg': 92000, 'pd': 58694}, '+/-16%', PRESS16)

    # Pitch by pitch bend, against the stock image's pitch fader at the position
    # that gives the same target speed: 0xB44C works out the motor's period, the
    # display and the rest from it alike. The turntable reports the pitch bend.
    reset(speed=0x88, note='pitch bend: +/-8%')
    bend(8191, True, {'pb': 0xBFFF, 'pr': 0x3FFF, 'tg': 108000, 'ap': 25000, 'pd': 25000}, '0x3FFF: +8%')
    bend(8191, False, {'pb': 0x8000, 'pr': 0, 'tg': 92000, 'ap': 29347, 'pd': 29347}, '0: -8%')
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
    bend(4505, False, {'pb': 0x8E66, 'pr': 0x0E66, 'tg': 95600, 'ap': 28242, 'pd': 26764},
         'Platter Play: the target, not the period')
    seten(0x01)
    bend(901, True, {'pb': 0xA385, 'pr': 0x2385, 'tg': 100880, 'pd': 26764})
    rng(9, {'sp': 0x48, 'tg': 101760, 'pd': 26533, 'pb': 0xA385, 'pr': 0x2385}, 'note 9: the pitch bend at +/-16%',
        PRESS16)
    rng(10, {'sp': 0x28, 'tg': 105500, 'pd': 25592, 'pr': 0x2385}, 'note 10: at +/-50%', PRESS50)
    rng(8, {'sp': 0x88, 'tg': 100880, 'pd': 26764}, 'note 8: at +/-8%', PRESS8)
    poke('p11', P11)
    speed(64, {'sp': 0x84, 'tg': 100880, 'pd': 19825, 'pr': 0x2385}, '45: the pitch bend stays', PRESS45)
    speed(0, {'sp': 0x88, 'tg': 100880, 'pd': 53528}, '16 2/3: its period doubled', PRESS33)
    bend(8191, False, {'pb': 0x8000, 'pr': 0, 'tg': 92000, 'pd': 58694}, '-8% at 16 2/3')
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
    bend(8191, True, {'pb': 0xBFFF, 'pr': 0x3FFF, 'tg': 116000, 'pd': 23275}, 'channel 13: +16%', status=0xEC)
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
    report('0bbb5500,0bbb5600,0bbb5820', 'all three reported')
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
    report('0bbb5500,0bbb5600,0bbb5820', 'all three reported again')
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
            report('0bbb5528,0bbb5621,0bbb5820')
    send(0, ON, 0x9B, 1, 0x7F, 1)
    consume(1)
    return s


class State:
    def __init__(self, deck, motor, event, enable, speed):
        self.deck, self.motor, self.event, self.enable, self.sp = deck, motor, event, enable, speed
        self.pos = [0, 0, 0, 0]     # the filtered readings of the dials and the pitch fader's halves
        self.smooth = [0, 0, 0, 0]  # their filters' own
        self.c0 = self.c1 = self.tq = self.b7 = self.br = self.rt = 0
        self.e2 = self.aa = self.ab = self.md = self.to = self.ic = 0
        self.usb = self.startup = self.target = self.p02 = self.p11 = self.ticks = self.ramp = 0
        self.qw = self.qr = 0
        self.queued = []
        self.reported = [0, 0]  # the patch's, as the startup leaves them
        self.hd = self.pn = self.s0 = self.s1 = self.s2 = self.lb = 0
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
        self.pm0 = self.pm1 = self.pm2 = self.pm3 = self.bright = self.check = 0
        self.sx, self.sxn = bytearray(21), 0  # the SysEx message coming in (PKT+0x619) and its length so far (PKT+0x618)

    def fields(self):
        return {'ev': self.event, 'mo': self.motor, 'en': self.enable, 'p0': self.pos[0], 'p1': self.pos[1],
                'c0': self.c0, 'c1': self.c1, 'tq': self.tq, 'b7': self.b7, 'br': self.br, 'rt': self.rt,
                'e2': self.e2, 'aa': self.aa, 'ab': self.ab, 'md': self.md, 'to': self.to, 'ic': self.ic,
                'qw': self.qw, 'qr': self.qr, 'q': ','.join(self.queued) or '-', 'sp': self.sp, 'hd': self.hd,
                'pn': self.pn, 's0': self.s0, 's1': self.s1, 's2': self.s2, 'lb': self.lb, 'tg': self.target,
                'ap': self.ap, 'pd': self.pd, 'rp': self.rp, 'rc': self.rc, 'm4': self.m4, 'm6': self.m6,
                'dv': self.dv, 'fr': self.fr, 'sm': self.sm, 'sc': self.sc, 'pb': self.pb, 'pr': self.pr,
                'pe': self.pe, 'cl': fnv(bytes(self.colors)), 'lv': pads_text(self.levels), 'su': self.setup,
                'sd': '-' if self.sent is None else pads_text(self.sent)}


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


def take_color_sysex(st, data):  # the patch, at a message's last packet of three bytes, before the firmware takes it
    if st.sxn != 6 or st.sx[:3] != bytes((0xF0, 0x7D, 1)) or data[2] != 0xF7:
        return
    deck, note, red = st.sx[3:6]
    green, blue = data[:2]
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
           ('to', 'to'), ('ic', 'ic'))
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


# The patch.
def half_now(st):  # the periods doubled: at 16 2/3
    return st.s0 & 1 if st.sp & 8 else 0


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
        st.s0 = st.s0 & ~0x0C | speed_index(st) << 2


def speed_cc(st, value):  # CC 88; the speed byte and the rest are the stock press's
    quarter = min(value, 127) >> 5
    if not st.enable & 1 or st.enable & 8 or st.md == 3 or quarter == 3 and not st.p11 & 0x10:
        return
    if quarter != speed_index(st):
        st.s0 = st.s0 & ~1 | (quarter == 0)


def button_task(st, event):  # the button task's calls that the patch takes over
    if not st.enable & 1 or st.md == 3:
        return
    event |= st.event
    # START/STOP with a brake time (0xC148), at START with soft start (PKT+0x11
    # bit 7), at STOP unless PANEL+2 bit 3: the ramp starts with the target's doubling
    if event & 1 and st.br and (st.p11 & 0x80 if not st.motor & 1 else not st.p02 & 8):
        st.s0 = st.s0 & ~2 | half_now(st) << 1
    if event & 0x44 and not st.enable & 8:  # a speed button
        if st.hd & 0x44 == 0x44 and st.p11 & 0x10 and st.s0 >> 2 & 3 == 3:
            st.s0 |= 1
        else:
            st.s0 &= ~1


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


def queue(st, controller, value):
    status = (0xBB + st.deck) & 0xFF
    st.queued.append(f'{status >> 4:02x}{status:02x}{controller:02x}{value:02x}')
    st.qw = (st.qw + 1) % 100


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
        if not 85 <= data1 <= 88:
            return
        if data1 == 87:
            st.reported = [0xFF, 0xFF]
            st.s2 = 0xFF
            st.pe = ~st.pr & 0xFFFF  # the firmware's pitch bend, to be sent again
            return
        if data1 == 88:
            speed_cc(st, data2)
            return
        i = TORQUE if data1 == 85 else BRAKE
        st.pos[i] = 5 + (min(data2, 127) * 1010 + 126) // 127
        HANDLERS[i](st)
        return
    if header not in (ON, OFF) or data1 != 1:  # notes 8 to 10: the speed byte and the rest are the stock press's
        return
    if not st.enable & 1:
        return
    start = 1 if header == ON and data2 else 0
    st.event = (st.event & 0xFE) | ((st.motor & 1) ^ start)


def patched_tick(st):
    speed_state(st)
    if not st.usb & 2:
        st.reported = [0xFF, 0xFF]
        st.s2 = 0xFF
        return
    if st.qw != st.qr:
        return
    for i, (controller, value) in enumerate(((85, st.c0), (86, scale(st.pos[BRAKE], 127)))):
        if value != st.reported[i]:
            st.reported[i] = value
            queue(st, controller, value)
    value = speed_index(st) << 5
    if value != st.s2:
        st.s2 = value
        queue(st, 88, value)


def dispatcher(st, src, p, send, patched):  # 0x8EA0, a packet from the computer (source 0) or from TT LINK
    send(st, src, p)
    if p[0] == DRIVER:
        driver_packet(st, p)
    elif p[0] in SYSEX:
        if patched and p[0] == 7:
            take_color_sysex(st, p[1:])
        take_sysex(st, p[0], p[1:])
    else:
        take_color_note(st, *p)
    if src == 0 and p[0] not in (0xFF, DRIVER, 0x31):  # 0x9050: forwards it to TT LINK
        b208(st)


def expected(steps, image, stock, own, drive):
    """The model's fields for each step; stock and own are the two images' traces."""
    out, st, calls = [], None, 0
    patched = image == 'patched'
    send, tick = (patched_send, patched_tick) if patched else (stock_send, stock_tick)
    for i, (op, args, want, _, stock_args) in enumerate(steps):
        a = stock_args if not patched and stock_args is not None else args
        t = stock[i]
        if op == 'reset':
            st = State(*a)
            out.append(dict(st.fields(), at=calls))
            continue
        st.queued = []
        st.fr = 0
        st.sent, st.setup = None, 0
        if op in ('send', 'sendfw', 'sendbt', 'sendfader'):
            if a[1] == 0x31 or a[1] == DRIVER and op != 'sendfw':
                sys.exit(f'no model for packets with header 0x{a[1]:02x}')
            dispatcher(st, a[0], a[1:5], send, patched)
            if op == 'sendbt':
                st.hd = a[5]
                if patched:
                    button_task(st, a[6])
                adopt(st, t, ADOPTED, stock[i - 1])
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
        elif op == 'drain':
            st.qr = st.qw
        elif op == 'resync':
            resync(st)
        elif op == 'poke':
            setattr(st, POKES[a[0]], a[1])
        elif op == 'buttons':
            st.hd = a[0]
            if patched:
                button_task(st, a[1])
            adopt(st, t, ADOPTED, stock[i - 1])
        elif op in ('call', 'callbl'):
            fn = a[0] if op == 'call' else a[0] | 0x10000  # call sites apart from functions
            if fn in (PERIOD_DIV | 0x10000, NOTE_DIV | 0x10000):
                st.fr = (a[1] // a[2]) << half_now(st) & 0xFFFFFFFF
            elif fn == RAMP_DIV | 0x10000:
                st.fr = (a[1] // a[2]) << ramp_half(st) & 0xFFFFFFFF
            else:
                if fn == START_STOP_RAMP | 0x10000 and patched:
                    st.s0 = st.s0 & ~2 | half_now(st) << 1
                st.fr = own[i]['fr']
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
                if patched:
                    led_update(st, t)
                else:
                    st.lb = t['lb']
        elif op == 'strobe':
            mod, c0v = a
            if half_now(st):
                if mod != 60000:
                    mod, c0v = 60000, 6000
            elif mod != 30000:
                mod, c0v = 30000, 0xBB8
            st.sm, st.sc = mod, c0v
        adopt(st, t, ALWAYS_ADOPTED)
        if op != 'poke':
            # The periods: the stock image's where it set them, doubled as the patch
            # works them out (the scenarios clear the target period before a step
            # that sets the same one in the stock image and another in the patched).
            for f, half in (('ap', half_now(st)), ('pd', half_now(st)), ('rp', ramp_half(st)),
                            ('rc', ramp_half(st))):
                if t[f] != stock[i - 1][f]:
                    setattr(st, f, t[f] << half & 0xFFFFFFFF)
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


def main():
    if len(sys.argv) != 6:
        sys.exit(__doc__)
    stock_bin, patched_bin, harness_bin, qemu, work = sys.argv[1:6]
    for path in (stock_bin, patched_bin, harness_bin):
        if not os.path.isfile(path):
            sys.exit(f'{path} is missing: build the project before running the test')
    os.makedirs(work, exist_ok=True)
    steps = scenarios()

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
        image[:64] = harness[:64]   # the harness's vector table
        image[ADC_TASK:ADC_TASK + len(ADC_TASK_STAND_IN)] = ADC_TASK_STAND_IN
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

    failures = 0
    for name in ('stock', 'patched'):
        exp = expected(steps, name, values['stock'], values[name], drive)
        for i, ((op, args, want, note, stock_args), model, t, got) in enumerate(
                zip(steps, exp, traces[name], values[name])):
            a = stock_args if name == 'stock' and stock_args is not None else args
            bad = [f'{k} {got[k]} (model {model[k]})' for k in FIELDS if got[k] != model[k]]
            if int(t['r'], 16):
                bad.append(f'registers not preserved: {t["r"]}')
            alone = isinstance(want, dict) and want.get('alone')  # the patched image alone: its RAM apart
            if t['h'] != traces['stock'][i]['h'] and not alone or t['ri'] != traces['stock'][i]['ri']:
                bad.append(f'RAM differs from stock: h {t["h"]} vs {traces["stock"][i]["h"]}, ri {t["ri"]} vs {traces["stock"][i]["ri"]}')
            if name == 'patched' and isinstance(want, dict):
                bad += [f'{k} {got[k]}, written down: {v}' for k, v in want.items() if k != 'alone' and got[k] != v]
            elif name == 'patched' and want is not None:
                if op == 'send' and (want & 1) != (got['ev'] & 1) or op == 'send' and want > 1 and want != got['ev']:
                    bad.append(f'written expectation ev {want:02x}')
                if op == 'consume' and want != (got['mo'] & 1):
                    bad.append(f'written expectation mo {want}')
            if bad:
                failures += 1
                print(f'FAIL {name} step {i} {op} {[hex(x) for x in a]} {note}: ' + '; '.join(bad))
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
