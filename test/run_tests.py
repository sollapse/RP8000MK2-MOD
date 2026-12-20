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
Checked at every step, against the model:
  - the press event, motor and START/STOP-drives-motor bytes;
  - the dials' readings and what their handlers set: the torque limit and its
    0-127 value, the brake time, its ramp and 0-127 value, the display mode and
    its time, and the bytes that their helper 0xB208 sets;
  - the USB-MIDI output queue: the packets queued in the step and its indexes;
  - the calls of the ADC task: one each time the main loop calls at 0x61F2;
  - r4-r11 and sp preserved across each call into the firmware;
  - the rest of the firmware's RAM (0x20000000-0x20002FFF, hashed) and the TT
    LINK ring index identical in both images, i.e. the patch changes nothing
    else, and the dispatcher still forwards and drops what it did.
For the patched image, many steps also carry values written down to expect.
"""
import os
import struct
import subprocess
import sys

OPS = {'end': 0, 'reset': 1, 'send': 2, 'consume': 3, 'setev': 4, 'setmotor': 5, 'seten': 6,
       'dial': 7, 'tick': 8, 'drain': 9, 'resync': 10, 'poke': 11}
ON, OFF, CC = 0x09, 0x08, 0x0B  # cable-0 USB-MIDI headers
HEAD, IMAGE_SIZE = 0x30, 0x20000  # the update file: header, then the flash image for address 0
HARNESS, SCENARIOS = 0x20000, 0x30000  # where harness.ld puts the harness and the scenario table
ADC_TASK, ADC_TASK_STOCK = 0xB650, b'\xf8\xb5'  # push {r3-r7, lr}
ADC_TASK_CALLS = 0x201F0000  # harness.ld's adc_task_calls
# The ADC task's stand-in: ldr r0, [pc, #8]; ldr r1, [r0]; adds r1, #1;
# str r1, [r0]; bx lr; (2 bytes of padding); .word ADC_TASK_CALLS
ADC_TASK_STAND_IN = bytes.fromhex('024801680131016070470000') + struct.pack('<I', ADC_TASK_CALLS)
TORQUE, BRAKE = 0, 1  # the dials, as the ADC task numbers them

PKT, ADC = 0x20000524, 0x20000448
# The bytes the scenarios set directly, and the model's name for each.
POKES = {PKT + 0x0E: 'usb', PKT + 0x1EA: 'qr', ADC + 0x38: 'target', 0x20000BA0: 'startup',
         0x20000BBB: 'ab', 0x20000BCA: 'p02', 0x20000C4D: 'md', 0x20000C52: 'to'}
ADDRESS = {name: a for a, name in POKES.items()}
# The fields of a trace line besides the hash, ring index and registers.
FIELDS = ('ev', 'mo', 'en', 'p0', 'p1', 'c0', 'c1', 'tq', 'b7', 'br', 'rt', 'e2', 'aa', 'ab', 'md', 'to', 'ic',
          'qw', 'qr', 'q', 'at')


def scenarios():
    s = []

    def reset(deck=0, motor=0, event=0, enable=1, note=''):
        s.append(('reset', (deck, motor, event, enable), None, note))

    def send(src, b0, b1, b2, b3, want=None, note=''):
        s.append(('send', (src, b0, b1, b2, b3), want, note))

    def cc(controller, value, want=None, note='', src=0, status=0xBB):
        send(src, CC, status, controller, value, want, note)

    def consume(mo, note=''):
        s.append(('consume', (), mo, note))

    def setev(v, note=''):
        s.append(('setev', (v,), None, note))

    def setmotor(v, note=''):
        s.append(('setmotor', (v,), None, note))

    def seten(v, note=''):
        s.append(('seten', (v,), None, note))

    def dial(i, reading, want=None, note=''):
        s.append(('dial', (i, reading), want, note))

    def tick(q=None, note=''):
        s.append(('tick', (), None if q is None else {'q': q}, note))

    def drain(note=''):
        s.append(('drain', (), None, note))

    def report(q, note=''):  # the main loop's call, then USB sends the queue
        tick(q, note)
        drain()

    def resync(want=None, note=''):
        s.append(('resync', (), want, note))

    def poke(name, value, size=1, note=''):
        s.append(('poke', (ADDRESS[name], value, size), None, note))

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
    send(0, 0x0E, 0xEB, 0, 0x40, 0, 'Pitch Bend on channel 12')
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
    report('0bbb5500,0bbb5600', 'a host connects: both reported')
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
    report('0bbb5500,0bbb5600')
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
    report('0bbb5500,0bbb5635', "the position, while the firmware's CC 1 value is 0")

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
    report('0bbb5528,0bbb5600', 'a host connects: both reported')
    report('-')
    cc(87, 0x7F, note='a report request')
    report('0bbb5528,0bbb5600', 'both again')
    report('-')
    cc(85, 41, {'c0': 41})
    cc(86, 12, {'br': 5})
    poke('qr', 5, note='messages queued')
    tick('-', 'the queue is not empty: no report')
    tick('-')
    drain('USB sends them')
    report('0bbb5529,0bbb560c', 'both reported now')
    cc(87, 0)
    poke('qr', 5, note='messages queued')
    tick('-')
    drain()
    report('0bbb5529,0bbb560c')
    for i in range(40):  # past the end of the queue's 100 packets
        cc(85, 42 + i % 2)
        report(f'0bbb55{42 + i % 2:02x}')
        cc(86, 13 + i % 2)
        cc(87, 0)
        report(f'0bbb55{42 + i % 2:02x},0bbb56{13 + i % 2:02x}')

    # Not ours: other channels, cables, controllers and decks.
    reset(note='other Control Changes')
    connect()
    report('0bbb5500,0bbb5600')
    for status in (0xB0, 0xBA, 0xBC, 0xBF, 0x9B, 0xAB):
        cc(85, 64, {'c0': 0}, f'status {status:02x}', status=status)
        cc(86, 30, {'br': 0}, status=status)
        cc(87, 0, status=status)
    for header in (0x1B, 0x2B, 0x09, 0x0A, 0x0E):
        send(0, header, 0xBB, 85, 64, {'c0': 0}, f'header {header:02x}')
    for controller in (0, 1, 7, 84, 88, 0x7F, 0xD5, 0xD6, 0xD7):
        cc(controller, 64, {'c0': 0, 'br': 0}, f'controller {controller}')
    report('-')
    reset(deck=1, note='deck 2: channel 13')
    connect()
    report('0bbc5500,0bbc5600')
    cc(85, 64, {'c0': 0}, 'channel 12')
    cc(85, 64, {'c0': 64}, status=0xBC)
    cc(86, 7, {'br': 3}, status=0xBC)
    report('0bbc5540,0bbc5607')
    reset(deck=3, note='deck 4: channel 15')
    connect()
    report('0bbe5500,0bbe5600')
    cc(85, 9, {'c0': 0}, status=0xBF)
    cc(85, 9, {'c0': 9}, status=0xBE)
    report('0bbe5509')
    reset(deck=4, note='no deck 5')
    for status in (0xBF, 0xBB):
        cc(85, 64, {'c0': 0}, status=status)
    reset(deck=0xFF)
    cc(85, 64, {'c0': 0}, status=0xBA)
    reset(note='source 1 (TT LINK)')
    connect()
    report('0bbb5500,0bbb5600')
    cc(85, 99, {'c0': 99}, src=1)
    cc(86, 44, {'br': 20}, src=1)
    report('0bbb5563,0bbb562c')

    # The dial and MIDI: the one that moved last wins.
    reset(note='the torque dial and CC 85')
    connect()
    report('0bbb5500,0bbb5600')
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
    report('0bbb5500,0bbb5600')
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
    report('0bbb5500,0bbb5600')
    cc(86, 53, {'br': 25, 'md': 6})
    report('0bbb5635')
    resync({'br': 25, 'md': 0, 'to': 0}, 'the brake time set by MIDI stays')
    report('-')
    dial(BRAKE, 600, {'br': 35})
    resync({'br': 35})
    report('0bbb564a')

    # Mixed traffic, both sources, more than the 32-entry TT LINK ring holds.
    reset(note='mixed traffic')
    connect()
    mixed = [(0x0B, 0xB0, 0, 1), (0x0B, 0xBB, 0, 5), (0x0B, 0xBB, 1, 64), (0x0B, 0xBB, 2, 100),
             (ON, 0x9C, 1, 0x7F), (ON, 0x9A, 1, 0x7F), (0x0E, 0xEB, 0x10, 0x40), (0x0D, 0xDB, 0x40, 0),
             (0x0A, 0xAB, 1, 0x40), (0x0C, 0xCB, 5, 0), (0x0F, 0xFA, 0, 0), (0x0F, 0xFC, 0, 0),
             (ON, 0x91, 0x3C, 0x7F), (OFF, 0x81, 0x3C, 0x00), (0x29, 0x9B, 1, 0x7F), (OFF, 0x8B, 1, 0),
             (ON, 0x9B, 1, 0), (0x0B, 0xBB, 85, 40), (0x0B, 0xBB, 86, 33), (0x0B, 0xBB, 87, 0)]
    for _ in range(2):
        for src in (0, 1):
            for p in mixed:
                send(src, *p, 0)
            report('0bbb5528,0bbb5621')
    send(0, ON, 0x9B, 1, 0x7F, 1)
    consume(1)
    return s


class State:
    def __init__(self, deck, motor, event, enable):
        self.deck, self.motor, self.event, self.enable = deck, motor, event, enable
        self.pos = [0, 0]     # the dials' filtered readings
        self.smooth = [0, 0]  # their filters' own
        self.c0 = self.c1 = self.tq = self.b7 = self.br = self.rt = 0
        self.e2 = self.aa = self.ab = self.md = self.to = self.ic = 0
        self.usb = self.startup = self.target = self.p02 = 0
        self.qw = self.qr = 0
        self.queued = []
        self.reported = [0, 0]  # the patch's, as the startup leaves them

    def fields(self):
        return {'ev': self.event, 'mo': self.motor, 'en': self.enable, 'p0': self.pos[0], 'p1': self.pos[1],
                'c0': self.c0, 'c1': self.c1, 'tq': self.tq, 'b7': self.b7, 'br': self.br, 'rt': self.rt,
                'e2': self.e2, 'aa': self.aa, 'ab': self.ab, 'md': self.md, 'to': self.to, 'ic': self.ic,
                'qw': self.qw, 'qr': self.qr, 'q': ','.join(self.queued) or '-'}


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


HANDLERS = (torque_dial, brake_dial)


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


def resync(st):  # the 33 and 45 buttons after changing the speed
    st.br = 0
    brake_dial(st)
    if st.md == 6:
        st.md, st.to = 0, 0


def stock_send(st, src, p):
    pass


def stock_tick(st):  # the ADC task, whose stand-in only counts its calls
    pass


def patched_send(st, src, p):
    header, status, data1, data2 = p
    if header == CC:
        if st.deck > 3 or status != 0xBB + st.deck or not 85 <= data1 <= 87:
            return
        if data1 == 87:
            st.reported = [0xFF, 0xFF]
            return
        i = TORQUE if data1 == 85 else BRAKE
        st.pos[i] = 5 + (min(data2, 127) * 1010 + 126) // 127
        HANDLERS[i](st)
        return
    if header not in (ON, OFF) or data1 != 1 or st.deck > 3 or status != (header << 4) + 0x0B + st.deck:
        return
    if not st.enable & 1:
        return
    start = 1 if header == ON and data2 else 0
    st.event = (st.event & 0xFE) | ((st.motor & 1) ^ start)


def patched_tick(st):
    if not st.usb & 2:
        st.reported = [0xFF, 0xFF]
        return
    if st.qw != st.qr:
        return
    for i, (controller, value) in enumerate(((85, st.c0), (86, scale(st.pos[BRAKE], 127)))):
        if value != st.reported[i]:
            st.reported[i] = value
            status = (0xBB + st.deck) & 0xFF
            st.queued.append(f'{status >> 4:02x}{status:02x}{controller:02x}{value:02x}')
            st.qw = (st.qw + 1) % 100


def dispatcher_tail(st, src, header):  # 0x9050: forwards a packet from the computer to TT LINK
    if src == 0 and header not in (0xFF, 0x30, 0x31):
        b208(st)


def expected(steps, send, tick):
    out, st, calls = [], None, 0
    for op, args, _, _ in steps:
        if op == 'reset':
            st = State(*args)
        st.queued = []
        if op == 'send':
            if args[1] & 0x0F in (4, 5, 6, 7) or args[1] in (0x30, 0x31):
                sys.exit(f'no model for packets with header 0x{args[1]:02x}')
            send(st, args[0], args[1:])
            dispatcher_tail(st, args[0], args[1])
        elif op == 'consume':
            if st.event & 1:
                st.event &= 0xFE
                if st.enable & 1:
                    st.motor ^= 1
        elif op == 'setev':
            st.event = args[0]
        elif op == 'setmotor':
            st.motor = args[0]
        elif op == 'seten':
            st.enable = args[0]
        elif op == 'dial':
            dial(st, *args)
        elif op == 'tick':
            calls += 1
            tick(st)
        elif op == 'drain':
            st.qr = st.qw
        elif op == 'resync':
            resync(st)
        elif op == 'poke':
            setattr(st, POKES[args[0]], args[1])
        out.append(dict(st.fields(), at=calls))
    return out


def main():
    if len(sys.argv) != 6:
        sys.exit(__doc__)
    stock_bin, patched_bin, harness_bin, qemu, work = sys.argv[1:6]
    for path in (stock_bin, patched_bin, harness_bin):
        if not os.path.isfile(path):
            sys.exit(f'{path} is missing: build the project before running the test')
    os.makedirs(work, exist_ok=True)
    steps = scenarios()
    words = []
    for op, args, _, _ in steps:
        words += [OPS[op], *args]
    words.append(OPS['end'])
    table = struct.pack(f'<{len(words)}I', *words)

    harness = open(harness_bin, 'rb').read()
    if not 64 <= len(harness) <= SCENARIOS - HARNESS:
        sys.exit(f'{harness_bin} is {len(harness)} bytes: not a harness that fits between 0x{HARNESS:x} and 0x{SCENARIOS:x}')

    traces = {}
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
            f.write(image + harness.ljust(SCENARIOS - HARNESS, b'\0') + table)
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

    failures = 0
    for name, send, tick in (('stock', stock_send, stock_tick), ('patched', patched_send, patched_tick)):
        exp = expected(steps, send, tick)
        for i, ((op, args, want, note), model, t) in enumerate(zip(steps, exp, traces[name])):
            got = {k: t[k] if k == 'q' else int(t[k], 16) for k in FIELDS}
            bad = [f'{k} {got[k]} (model {model[k]})' for k in FIELDS if got[k] != model[k]]
            if int(t['r'], 16):
                bad.append(f'registers not preserved: {t["r"]}')
            if t['h'] != traces['stock'][i]['h'] or t['ri'] != traces['stock'][i]['ri']:
                bad.append(f'RAM differs from stock: h {t["h"]} vs {traces["stock"][i]["h"]}, ri {t["ri"]} vs {traces["stock"][i]["ri"]}')
            if name == 'patched' and isinstance(want, dict):
                bad += [f'{k} {got[k]}, written down: {v}' for k, v in want.items() if got[k] != v]
            elif name == 'patched' and want is not None:
                if op == 'send' and (want & 1) != (got['ev'] & 1) or op == 'send' and want > 1 and want != got['ev']:
                    bad.append(f'written expectation ev {want:02x}')
                if op == 'consume' and want != (got['mo'] & 1):
                    bad.append(f'written expectation mo {want}')
            if bad:
                failures += 1
                print(f'FAIL {name} step {i} {op} {[hex(a) for a in args]} {note}: ' + '; '.join(bad))
    sends = sum(op == 'send' for op, *_ in steps)
    forwarded = len({t['ri'] for t in traces['stock']})
    print(f'{len(steps)} steps ({sends} packets) x 2 images; ring index took {forwarded} values')
    diffs = sum(1 for a, b in zip(traces['stock'], traces['patched']) if a['ev'] != b['ev'])
    reports = sum(len(t['q'].split(',')) for t in traces['patched'] if t['q'] != '-')
    print(f'patched: press event differs from stock at {diffs} steps; {reports} reports queued')
    print('FAILURES', failures)
    sys.exit(1 if failures else 0)


main()
