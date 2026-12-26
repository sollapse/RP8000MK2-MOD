@ MIDI control for the Reloop RP-8000 MK2 firmware 1.13 (Kinetis KL2x,
@ Cortex-M0+, flash at 0): START/STOP by note 1; the pitch fader's range by
@ notes 8 to 10; torque, brake time and speed by Control Change, which the
@ turntable also reports; the pitch by pitch bend; a fourth speed, 16 2/3 rpm,
@ by MIDI and by the speed buttons, which Platter Play keeps; and the pads'
@ colors in red, green and blue by a SysEx message.
@
@ Every message but the pads' SysEx message, which names its deck, is on the
@ deck's external control channel: the channel the Platter Play manual gives an
@ external MIDI device for the deck, 12 for deck 1, 13 for deck 2, 14 for deck
@ 3, 15 for deck 4 (status low nibble 0xB + deck). Like the firmware's own
@ external controls on that channel (notes 0x02, 0x06, 0x07, 0x0C, 0x0D, 0x0E),
@ messages count from the computer's USB port and from TT LINK alike, as cable-0
@ USB-MIDI packets. The firmware ignores notes 1, 8, 9 and 10, every Control
@ Change and pitch bend there, and the SysEx message, so nothing else answers
@ them; it still forwards them to TT LINK as before.
@
@ START/STOP, note 1: the note the firmware sends for START/STOP.
@   Note On, velocity 1-127 (9x 01 7F):            start; nothing if running.
@   Note On, velocity 0 (9x 01 00), or Note Off (8x 01 vv): stop; nothing if stopped.
@ A request sets the panel's own START/STOP press event (PANEL+0x29 bit 0) when
@ the platter is in the other state, and clears it otherwise, so the button task
@ (0xC060) starts or stops the motor exactly as for the button; when a button
@ press is still waiting for the button task, the later of the two wins. The
@ firmware reports the platter with the same note (7F when it starts, 0 when it
@ stops), so its own messages played back to it change nothing.
@ When PANEL+0x24 bit 0 is clear (set from a hardware input, PTE30), START/STOP
@ does not drive the motor: the firmware sends the button as note 1 instead and
@ stops the motor. A request then does nothing, since a press event would only
@ send a Note On without its Note Off.
@
@ The pitch fader's range, notes 8 to 10, Note On with velocity 1-127:
@   note 8 +/-8%, note 9 +/-16%, note 10 +/-50%.
@ Note Off, and Note On with velocity 0, do nothing. A request for a range other
@ than the deck's does what the 8% and 16% buttons do (0xC510-0xC574,
@ 0xC5B2-0xC5F8): the speed byte's bit 7 (8%), 6 (16%) or 5 (50%) in place of
@ the others, then 0xB44C, which works out the target speed, the motor's period
@ and the display. Where the button task drops those buttons, a request does
@ nothing too: when START/STOP does not drive the motor, in display mode 3, and
@ in Platter Play, where they choose the scale. The turntable reports the range
@ with the same notes (in 0x761C: Note On 7F for the range, velocity 0 for the
@ one before), so that report played back to it changes nothing. Notes 3 to 5,
@ its report of the speed, do nothing.
@
@ Torque and brake time, Control Change (Bx cc vv), each as the position of its
@ dial from the left stop (0) to the right stop (127):
@   CC 85, 0-127: torque (the display shows 80 at the left stop and 100, no
@          limit, at the right stop).
@   CC 86, 0-127: brake time (the display shows 0.0 to 6.0 s, in 61 steps).
@   CC 87, any value: report the torque, the brake time, the speed and the
@          pitch.
@ A dial's position is its reading (0-1023) as the firmware's scale function
@ (0xB1AC) puts it on 0-127: (reading - 5) * 127 / 1010 rounded down, a reading
@ below 5 counting as 5 and one above 1015 as 1015. A value byte above 127
@ counts as 127. The patch writes the lowest reading whose position is the value
@ where the ADC task's filter leaves the dial's reading (ADC+0xE torque,
@ ADC+0x12 brake) and calls the dial's own handler (0xB264, 0xB31C), which does
@ what it does when the dial is turned there: it sets the motor's torque limit
@ (ADC+0x22) or brake time (ADC+0x25, in tenths) and ramp, shows the value on
@ the display for as long as for the dial, and sets the firmware's own CC 0 or
@ CC 1. The filter keeps the dial's own smoothed reading (ADC+0xC, ADC+0x10), so
@ the dial takes over again once that moves, which takes a reading more than 2
@ away from it. The firmware does not store either setting: at power-on the
@ dials apply.
@
@ Speed, Control Change 88, by the value's quarter:
@   0-31 16 2/3 rpm, 32-63 33 1/3, 64-95 45, 96-127 78.
@ A value byte above 127 counts as 127. 78 needs the setting that lets the two
@ speed buttons together select it (PKT+0x11 bit 4); without it, a request for
@ 78 does nothing. A request for a speed other than the deck's does what the 33
@ and 45 buttons do once they have set the speed byte (0xC308-0xC390): 0xB44C
@ works out the target speed and the motor's period, 0xB890 sets the strobe, and
@ the brake time's handler (0xB31C) works out the brake ramp for the speed.
@ Where the button task drops the speed buttons, a request does nothing too:
@ when START/STOP does not drive the motor, in display mode 3, and in Platter
@ Play (PANEL20+4 bit 3), where the buttons bend the pitch instead.
@
@ Pitch, pitch bend (Ex ll mm), 14 bits as the turntable reports the pitch
@ fader: 0x2000 to 0x3FFF up by 0 to the whole range, 0x1FFF to 0 down by 0 to
@ the whole range, so 0x2000 and 0x1FFF are both 0%. A data byte above 127
@ counts as 127. The value takes the pitch fader's place until the fader moves:
@ 0xB44C, called at once, takes the target speed from it, in units of 1/100000
@ of the speed 100000 plus or minus (deviation * range + 4095) / 8191, for a
@ deviation of 0 to 8191 and a range of 8000, 16000 or 50000, and works out the
@ motor's period and the display from that as for the fader. As for the fader,
@ the quartz lock (Pitch Reset) holds 0%, Platter Play holds the target until
@ it ends, and the value goes on through changes of speed and range. The
@ turntable reports the value as its pitch bend: the patch sets PKT+0x60C,
@ which the firmware sends (Ex ll mm) when it changes. A value equal to the one
@ reported does nothing, so the report played back to the turntable changes
@ nothing. A move of the fader ends the value, and the fader sets the pitch
@ again: any change that the ADC task's filter passes, a reading more than 2
@ from its smoothed one. The ADC task also calls the fader's handlers for
@ every reading while the power-on countdown (0x20000BA0) runs, which ends
@ nothing.
@
@ The pads' colors, the SysEx message F0 7D 01 dd nn rr gg bb F7:
@   dd the deck, 1-4; nn the pad's note, 20 to 35, 40 to 43 or 93 to 124;
@   rr, gg and bb red, green and blue, 0-127.
@ A message with another deck or note, or a data byte above 127, does nothing.
@ 7D is the manufacturer ID for non-commercial use, and 01 says which message.
@ It comes in three packets: 04 F0 7D 01, 04 dd nn rr and 07 gg bb F7. The
@ firmware collects a SysEx message at SYSEX, which holds its first six bytes
@ when the third packet comes; its parser (0x80E0) acts on its own messages (F0
@ 08), Serato's and the identity request only.
@ The notes are the ones by which the firmware sets a pad's color, a Note On on
@ channel 6 for deck 1 to 9 for deck 4 with the color as the velocity: it keeps
@ the velocity in the deck's part of COLORS, at the note's place, and works out
@ the pad's levels of red, green and blue, 0-31, from it (0x5FD8, one pad at a
@ time): below 64, two bits for each, the levels 0, 10, 20 and 31; from 64 on, a
@ tenth of these, a dim color. The message gives the levels themselves, 0-127.
@ The patch keeps 0x80 + red at the note's place, which no velocity is, and
@ green and blue at two others that the firmware clears with the rest and never
@ reads (COLORS below). So the later of a Note On and a message for a note
@ counts, and the firmware's clearing of the colors, at power-on and on the USB
@ driver's 0x30 packet with 1, clears both. It stores the colors of all four
@ decks and shows its own deck's, in every pad mode. The brightness that the
@ LED CHECK sets, 0 (full) to 8, takes that many tenths off each level, as off
@ a velocity's below 64, but the patch leaves at least 1 of a level above 0.
@
@ The pads' controller. Another microcontroller drives the pads' LEDs, four for
@ each pad: red, green, blue and one more, which on pads 1 to 6 lights a pad
@ mode button. The firmware sends it the four levels of one pad after another,
@ each pad's every 6 ms, and at power-on the command 8F 1F 00 BE, whose first
@ value is the highest level, 31. The patch makes that 127 and scales the
@ firmware's own levels to it where they go out, 4 * level + level / 8, so that
@ its colors and lights stay as bright as they were. The levels that the patch
@ sets for its colors are of 127 already. Bit 7 of a level (DISPLAY+2 to +0x21)
@ tells them apart, by which the firmware says that the brightness does not
@ apply: red, green and blue with bit 7 go out as they are. The firmware sets it
@ for its dim colors, so the patch works these out of 127 too, as 0, 4, 8 and
@ 12. The mode buttons' LEDs are scaled with bit 7 or without. The firmware
@ sends the command once, 0.7 ms after power-on, and not again if the
@ controller, still starting up, misses it: the patch has it sent every 64 ms
@ while the power-on countdown (COUNTDOWN) runs, 1.5 s.
@
@ 16 2/3 rpm is half of 33 1/3: the speed byte says 33 1/3 and bit 0 of the
@ patch's SPEED byte halves it. Every motor period the firmware sets is a
@ constant for the speed divided by a speed in units of 1/100000 or 1/10000 of
@ it, or a bend period of Platter Play worked out from such periods: the target
@ speed, from the pitch fader or MIDI (in 0xB44C); a step of the ramps that
@ start and stop the platter (in 0xC708); a Platter Play note, from the pads or
@ an external MIDI device (0x5C64); and a bend of Platter Play, by the 33 and
@ 45 buttons or MIDI (0xBE34, and 0xBDD4 at its end). The patch doubles the
@ quotients and the periods the bends store, so the pitch fader keeps its range
@ (8, 16 or 50% either way), the display shows the pitch as at 33 1/3, the
@ platter takes as long to start and to stop, and Platter Play plays its notes
@ and bends an octave below 33 1/3's, which the display shows as there (from
@ the note's speed, ADC+0x3C). The bend periods that Platter Play keeps
@ (PANEL20+0x24 to +0x2D, 16 bits) stay those of 33 1/3. At 0% the period,
@ 54000, is that of 33 1/3 at -50%, and the firmware's motor control runs the
@ motor as there: the drive it works out from the period with a table (0xA684,
@ 0xA788) is the same. At -50% the platter turns at 8 1/3 rpm: below 16 2/3 rpm,
@ a period above 54000, the table's line for its slowest periods goes on (its
@ 16-bit arithmetic wraps only past 115535), but the motor control corrects the
@ speed only weakly, so it may waver there. Platter Play's lowest note, and its
@ continuous bend down at its limit, have the same period, 108000. The ramp
@ after STOP keeps the doubling it starts with (SPEED bit 1, set while the
@ platter runs and where START/STOP starts a ramp), so selecting a speed while
@ the platter slows down changes nothing until it has stopped. Besides:
@ - The Pitch Reset LED, which lights when the target period is the speed's
@   own, compares half the target period.
@ - The strobe flashes at 50 Hz instead of 100 Hz (TPM1 MOD 60000; C0V 6000,
@   flashes of 2 ms, a tenth of the period as at the other speeds), so the row
@   of dots that stands still at 33 1/3 stands still at 16 2/3.
@ - Where the firmware lights the 33 LED alone, the 33 and 45 LEDs blink
@   together, 0.26 s on and 0.26 s off; but not in Platter Play, where the
@   firmware lights the 45 LED alone for a bend up and the 33 LED alone for a
@   bend down.
@ - The firmware's report of the speed (in 0x761C), a Note On of note 3 for
@   33 1/3, 4 for 45 or 5 for 78 with velocity 7F, after the Note On with
@   velocity 0 of the one before when the speed changes, sends note 3 with
@   velocity 63 (3F). A change between 33 1/3 and 16 2/3 leaves the speed byte
@   as it was, so the firmware sends nothing for it: the patch sends note 3's
@   Note On with velocity 0, and the firmware's report then sends note 3 again
@   with the new speed's velocity.
@
@ The speed buttons: as before, the two together select 78 when the setting
@ lets them; and they select 16 2/3 when the speed was 78, and 78 again when it
@ was 16 2/3. The speed before the buttons went down decides (SPEED bits 2-3,
@ taken while neither is down), since the first button down selects its own
@ speed before the second goes down. 33 or 45 alone selects that speed.
@
@ Reports: the turntable sends CC 85 and CC 86 with the dials' positions, and
@ CC 88 with the speed as 0, 32, 64 or 96, on the same channel. The torque's is
@ the value its handler sets for the firmware's CC 0 (PKT+0x607); the brake's is
@ worked out from the dial's reading, as the value its handler sets for the
@ firmware's CC 1 (PKT+0x609) is 0 when the dial last moved while the platter
@ ran. All three go out when a host connects to its USB MIDI port and after CC
@ 87, and each one whenever it changes, by the dial, the buttons or MIDI. Like
@ the firmware's own CC 0 and CC 1, a report waits until the USB-MIDI output
@ queue is empty, so a dial turned quickly reports its latest value rather than
@ every step. A message that changes nothing sends nothing, so the turntable's
@ reports played back to it cannot start a loop. The values last reported are
@ kept in ADC+0x26, ADC+0x27 and SPEED_REPORTED, bytes the firmware never uses;
@ 0xFF there, which no value is, means none. Until a host connects (PKT+0xE bit
@ 1, which the dispatcher sets on the USB driver's 0x30 packet with 2), the
@ firmware drops what is queued, and the report task keeps all three at 0xFF.
@ The 0x30 packet with 1 clears that bit, so all three go out again at the next
@ connection; 30 01 00 02, on which the driver starts again, does not, and then
@ CC 87 asks for them. CC 87 also has the firmware send its pitch bend again, as
@ it does when the deck changes: the value last sent (PKT+0x60E) is made to
@ differ from the one to send (PKT+0x60C). The firmware sends it, as its other
@ reports, only while PKT+0x10 & 0x180 enables them, and not in Platter Play.
@
@ The patch's state is kept in bytes the firmware never uses, three of padding
@ between its variables, two of its ADC task's and 104 of each deck's part of
@ COLORS, which its startup clears with the rest of its variables (.bss,
@ 0x20000200-0x200012DF):
@   SPEED (0x20000B91): bit 0 16 2/3; bit 1 the ramp's doubling; bits 2-3 the
@     speed before the speed buttons went down, numbered as CC 88's quarters
@     (0 16 2/3, 1 33 1/3, 2 45, 3 78); bit 4 the speed report's note 3 last
@     went out with velocity 63, for 16 2/3; bits 6-7 the 33 and 45 LEDs as
@     the firmware last set them (DISPLAY+0x2F bits 7 and 6).
@   BLINK (0x20000BB3): bits 0-6 count the changes of bit 7 of the counter that
@     the 8 kHz timer interrupt increments (0x20000BB8), every 16 ms; bit 7 is
@     that bit as last seen.
@   SPEED_REPORTED (0x20000BBF): the CC 88 value last reported.
@   PITCH_BEND (ADC+0x2A, 16 bits): bit 15 a MIDI pitch bend is in effect,
@     bits 0-13 its value.
@   COLORS (PKT+0x382): of each deck's 160 bytes, two for each of the 52 places
@     of its pads' colors, 0-15, 24, 25, 30, 31 and 32-63: green 64 bytes after
@     the place, blue at 16-23 for 0-7, 80-87 for 8-15, 26-29 for 24, 25, 30 and
@     31, and 128-159 for 32-63 (blue_place).
@
@ Hooks, each a bl in place of 4 bytes of the firmware's code, but for 0x5648,
@ one instruction, and the last, two words of a table:
@ - 0x8EA2, in the MIDI packet dispatcher. The dispatcher at 0x8EA0 starts with
@   push {r0-r2, r4-r7, lr}; ldr r4, =PKT; str r0, [sp, #4], r0 being the
@   packet's source (0 the computer, 1 TT LINK). A bl replaces the second and
@   third instructions; midi_in executes them and returns to 0x8EA6 with r4
@   (PKT), r5-r7 and sp kept. The dispatcher's push has already saved lr, and
@   it writes r0-r3, r12 and the flags before it reads them. It runs from the
@   main loop only.
@ - 0x61F2, in the main loop: bl report_task in place of bl 0xB650, the ADC
@   task, which report_task calls first.
@ - 0x61DE, in the main loop: bl led_task in place of bl 0x48D8, the LED
@   update, which led_task calls.
@ - 0x7812 and 0x7840, in the firmware's report of the speed in 0x761C, which
@   the main loop calls through 0x894C: bl speed_sync where it begins, in place
@   of ldr r3, =PANEL; ldr r4, =PKT; and bl speed_note in place of bl 0x7530,
@   which sends a Note On with velocity 7F, for note 3.
@ - 0x604A, in 0x5FD8, the refresh of a pad, which 0x761C calls: bl pad_color in
@   place of ldrb r7, [r2, #2], the velocity, and ldr r4, =DISPLAY; and 0x6076,
@   0x6090 and 0x609E, there, for red, green and blue of a dim color: bl
@   dim_level in place of bl 0x2664, the division of the level by 10.
@ - 0x563C, in 0x55E8, which gives each byte for the pads' controller to the task
@   that sends them (0x5660): bl pad_level in place of uxtb r3, r0;
@   cmp r3, #31, with which it limits a level to 31; and 0x5648, there, for the
@   command's first value: movs r0, #127 in place of movs r0, #31.
@ - 0xB582, in 0xB44C: bl period_div in place of bl 0x2664, the division that
@   gives the target period.
@ - 0xC73C, in 0xC708: bl ramp_div in place of bl 0x2664, the division that
@   gives the ramp's period.
@ - 0xC180, the button task at START/STOP: bl start_stop_ramp in place of
@   bl 0xB2E0, the brake ramp's step, which start_stop_ramp calls.
@ - 0xC35A and 0xC6B6, the 45 and 33 buttons: bl speed_button in place of
@   bl 0xB44C, which speed_button calls.
@ - 0x4A48, in the LED update: bl pitch_reset_period in place of
@   ldr r2, =0x200004A4; ldr r0, [r2, #0x48], the target period.
@ - 0xB8F8, in the strobe's 0xB890, for 33 1/3: bl strobe_33 in place of
@   ldr r1, [r3, #8]; ldr r2, =30000, the timer's MOD and the MOD for 33 1/3.
@ - 0x5CCA, in 0x5C64, a Platter Play note's period: bl period_div in place of
@   bl 0x2664, the division that gives it.
@ - 0xBE90 and 0xBECC, in 0xBE34, a bend up and a bend down: bl platter_bend in
@   place of str r3, [r2, #0x48]; ldr r3, =0x20000BC8, the store of the motor's
@   period and the panel state's base after it; 0xBE00, in 0xBDD4, a bend's
@   end: bl platter_bend_end in place of ldr r3, =0x200004A4;
@   str r2, [r3, #0x48].
@ - 0xB57A, in 0xB44C, where every path has the target speed in r4: bl
@   target_speed in place of ldr r5, =ADC; adds r1, r4, #0.
@ - 0x10A94, entries 2 and 3 of the ADC task's table of handlers (0x10A8C), for
@   the pitch fader's halves: fader_moved in place of 0xB649 and 0xB641, which
@   call 0xB44C.
@ The firmware calls every one of them from the main loop, none from an
@ interrupt handler. No interrupt handler writes the bytes read or written
@ here: the ADC interrupt only stores the dials' raw readings, which the ADC
@ task filters in the main loop, and the timer interrupt only reads the motor's
@ period, which the patch stores with one instruction.

        .syntax unified
        .cpu    cortex-m0plus
        .thumb

        .equ    PKT, 0x20000524         @ MIDI: +5 USB-MIDI header, +6 status, +7 note or controller, +8 velocity
                                        @ or value; +0xE bit 1 a host has connected; +0x11 bit 4 the two speed
                                        @ buttons select 78; +0x14 bit 2 the speed report's note 3 is on; +0x54
                                        @ deck 0-3; +0x1E9, +0x1EA the USB-MIDI output queue's write and read
                                        @ index; +0x607 the torque's 0-127 value
        .equ    BEND_REPORT, PKT + 0x60C @ the pitch bend the firmware reports, 16 bits; +2 the one it last sent
        .equ    COLORS, PKT + 0x382     @ the pads' colors: 160 bytes for each deck; the first 64 hold, at the
                                        @ places of the pads' notes, velocities or 0x80 + the red of the patch's
                                        @ colors, whose green and blue are at places that the firmware only clears
        .equ    SYSEX, PKT + 0x618      @ the SysEx message coming in: how many bytes, then the bytes, 21 at most
        .equ    PANEL, 0x20000BC8       @ panel state, the base the firmware's code loads
        .equ    PANEL20, PANEL + 0x20   @ panel state + 0x20: +0 speed (bit 7 +/-8%, bit 6 +/-16%, bit 5 +/-50%,
                                        @ bit 4 the quartz lock, bit 3 33 1/3, bit 2 45, bit 1 78),
                                        @ +1 motor (bit 0 running), +4 bit 0 START/STOP drives the motor, bit 2
                                        @ the pads' controller is to get its command (0xB74E sends it), bit 3
                                        @ Platter Play, +5 bits 0-1 cleared by the speed buttons, +9 press events
                                        @ (bit 0 START/STOP), +0xA buttons down (bit 2 45, bit 6 33), +0x2E set
                                        @ to 0xFFFF by the speed buttons
        .equ    ADC, 0x20000448         @ dials: +0xE torque, +0x12 brake, +0x16 the pitch fader's - half, +0x1A
                                        @ its + half, filtered readings (0-1023); +0x25 brake time in tenths
        .equ    REPORTED, ADC + 0x26    @ +0 torque, +1 brake position last reported (padding the firmware never uses)
        .equ    PITCH_BEND, ADC + 0x2A  @ bit 15 a MIDI pitch bend is in effect, bits 0-13 its value (16 bits the
                                        @ firmware never uses)
        .equ    COUNTDOWN, 0x20000BA0   @ 16 bits, from power-on, 1.5 s: while nonzero, the ADC task calls the
                                        @ handlers for every reading
        .equ    SPEED, 0x20000B91       @ the patch's speed state (padding the firmware never uses)
        .equ    BLINK, 0x20000BB3       @ the LEDs' blink clock (padding)
        .equ    SPEED_REPORTED, 0x20000BBF @ CC 88 value last reported (padding)
        .equ    TICKS, 0x20000BB8       @ incremented by the 8 kHz timer interrupt
        .equ    SPEED_KEYS, 0x20000BA8  @ two bytes the speed buttons clear
        .equ    MOTION, 0x200004A4      @ the motor's: +0 bit 5 cleared by the speed buttons, +0x48 its target period
        .equ    DISPLAY, 0x20000C1C     @ the LEDs' state: +2 to +5 the levels of pad 1's red, green, blue and fourth
                                        @ LED, and those of the next pads every 4 bytes, bit 7 set where the
                                        @ brightness does not apply; +0x46 the brightness, 0 (full) to 8
        .equ    LEDS, 0x20000C4B        @ DISPLAY+0x2F: the LEDs, bit 7 33, bit 6 45 (both 78), bit 1 Pitch Reset
        .equ    MODE, 0x20000C4D        @ DISPLAY+0x31: the display mode (6 the brake time)
        .equ    MODE_TIME, 0x20000C52   @ DISPLAY+0x36: its time, 16 bits
        .equ    TORQUE_DIAL, 0xB264 + 1 @ firmware functions, Thumb: the dials' handlers,
        .equ    BRAKE_DIAL, 0xB31C + 1
        .equ    SCALE, 0xB1AC + 1       @ their scale: r0 = (r0 - 5) * r1 / 1010 for a reading r0, with r0 - 5
                                        @ limited to 0-1010,
        .equ    ADC_TASK, 0xB650 + 1    @ the ADC task,
        .equ    MIDI_OUT, 0x75F6 + 1    @ queues r0 = status << 8 | data 1 (the deck, 0-3, is added to the
                                        @ status), r1 = data 2 for USB MIDI,
        .equ    NOTE_OFF, 0x748C + 1    @ the Note On with velocity 0 for entry r0 of the firmware's table of the
                                        @ notes it has sent and not yet ended (PKT+0x16 + 2 * r0), if it holds one,
        .equ    SET_SPEED, 0xB44C + 1   @ the target speed, the motor's period and the display, from the speed
                                        @ byte and the pitch fader,
        .equ    SET_STROBE, 0xB890 + 1  @ the strobe's rate,
        .equ    BRAKE_RAMP, 0xB2E0 + 1  @ the brake ramp's step,
        .equ    LED_UPDATE, 0x48D8 + 1  @ the LEDs, when PANEL20+2 bit 6 asks,
        .equ    UDIV, 0x2664 + 1        @ r0 = r0 / r1, unsigned (the library's, in the bootloader)

        .section .hook.4a48, "ax", %progbits
        bl      pitch_reset_period      @ at 0x4A48, in the LED update, in place of:
                                        @ ldr r2, [pc, #0x1b0]; ldr r0, [r2, #0x48]

        .section .hook.563c, "ax", %progbits
        bl      pad_level               @ at 0x563C, in 0x55E8 (what goes to the pads' controller), in place of:
                                        @ uxtb r3, r0; cmp r3, #31

        .section .hook.5648, "ax", %progbits
        movs    r0, #127                @ at 0x5648, in 0x55E8, in place of: movs r0, #31 (the highest level, the
                                        @ first value of the controller's command)

        .section .hook.5cca, "ax", %progbits
        bl      period_div              @ at 0x5CCA, in 0x5C64 (a Platter Play note), in place of: bl 0x2664 (its
                                        @ period)

        .section .hook.604a, "ax", %progbits
        bl      pad_color               @ at 0x604A, in 0x5FD8 (the refresh of a pad), in place of:
                                        @ ldrb r7, [r2, #2]; ldr r4, [pc, #0x88]

        .section .hook.6076, "ax", %progbits
        bl      dim_level               @ at 0x6076, in 0x5FD8 (a dim color's red), in place of: bl 0x2664 (its
                                        @ level / 10)

        .section .hook.6090, "ax", %progbits
        bl      dim_level               @ at 0x6090, likewise (its green)

        .section .hook.609e, "ax", %progbits
        bl      dim_level               @ at 0x609E, likewise (its blue)

        .section .hook.61de, "ax", %progbits
        bl      led_task                @ at 0x61DE, in the main loop, in place of: bl 0x48D8 (the LED update)

        .section .hook.61f2, "ax", %progbits
        bl      report_task             @ at 0x61F2, in the main loop, in place of: bl 0xB650 (the ADC task)

        .section .hook.7812, "ax", %progbits
        bl      speed_sync              @ at 0x7812, in 0x761C (the report of the speed), in place of:
                                        @ ldr r3, [pc, #0xd4]; ldr r4, [pc, #0xd8]

        .section .hook.7840, "ax", %progbits
        bl      speed_note              @ at 0x7840, in 0x761C (note 3), in place of: bl 0x7530 (its Note On)

        .section .hook.8ea2, "ax", %progbits
        bl      midi_in                 @ at 0x8EA2, in place of: ldr r4, [pc, #0x208]; str r0, [sp, #4]

        .section .hook.b57a, "ax", %progbits
        bl      target_speed            @ at 0xB57A, in 0xB44C, in place of: ldr r5, [pc, #0xa8]; adds r1, r4, #0

        .section .hook.b582, "ax", %progbits
        bl      period_div              @ at 0xB582, in 0xB44C, in place of: bl 0x2664 (the target period)

        .section .hook.b8f8, "ax", %progbits
        bl      strobe_33               @ at 0xB8F8, in 0xB890, in place of: ldr r1, [r3, #8]; ldr r2, [pc, #0x64]

        .section .hook.be00, "ax", %progbits
        bl      platter_bend_end        @ at 0xBE00, in 0xBDD4 (a bend's end), in place of:
                                        @ ldr r3, [pc, #0x2c]; str r2, [r3, #0x48]

        .section .hook.be90, "ax", %progbits
        bl      platter_bend            @ at 0xBE90, in 0xBE34 (a bend up), in place of:
                                        @ str r3, [r2, #0x48]; ldr r3, [pc, #0x4c]

        .section .hook.becc, "ax", %progbits
        bl      platter_bend            @ at 0xBECC, in 0xBE34 (a bend down), in place of:
                                        @ str r3, [r2, #0x48]; ldr r3, [pc, #0x10]

        .section .hook.c180, "ax", %progbits
        bl      start_stop_ramp         @ at 0xC180, in the button task, in place of: bl 0xB2E0 (the brake ramp)

        .section .hook.c35a, "ax", %progbits
        bl      speed_button            @ at 0xC35A, the 45 button, in place of: bl 0xB44C

        .section .hook.c6b6, "ax", %progbits
        bl      speed_button            @ at 0xC6B6, the 33 button, in place of: bl 0xB44C

        .section .hook.c73c, "ax", %progbits
        bl      ramp_div                @ at 0xC73C, in 0xC708, in place of: bl 0x2664 (the ramp's period)

        .section .hook.10a94, "a", %progbits
        .p2align 2, 0
        .word   fader_moved             @ at 0x10A94 and 0x10A98, entries 2 and 3 of the ADC task's handlers (the
        .word   fader_moved             @ pitch fader's halves), in place of: .word 0xB649, 0xB641

        .section .patch, "ax", %progbits

@ The dispatcher's packet: notes 1 and 8 to 10, the four controllers, pitch
@ bend and the pads' SysEx message.
        .global midi_in
        .type   midi_in, %function
        .thumb_func
midi_in:
        ldr     r4, =PKT                @ the two instructions the bl replaced
        str     r0, [sp, #4]
        ldrb    r1, [r4, #5]            @ USB-MIDI header, cable 0: 0x08 Note Off, 0x09 Note On, 0x0B Control
        cmp     r1, #0x07               @ Change, 0x0E pitch bend, 0x07 the last three bytes of a SysEx message
        beq     pad_sysex
        movs    r3, #0x54
        ldrb    r3, [r4, r3]            @ deck 0-3
        cmp     r3, #3
        bhi     done
        lsls    r2, r1, #4              @ the status on channel 12 + deck: the header in the high nibble,
        adds    r3, #0x0B               @ 0xB + deck in the low one
        adds    r3, r3, r2
        ldrb    r2, [r4, #6]
        cmp     r2, r3
        bne     done
        cmp     r1, #0x0B
        beq     control_change
        cmp     r1, #0x0E
        beq     pitch_bend
        subs    r1, #8                  @ r1: 0 Note Off, 1 Note On
        cmp     r1, #1
        bhi     done
        ldrb    r2, [r4, #8]            @ velocity
        cmp     r2, #0
        bne     1f
        movs    r1, #0                  @ Note On with velocity 0 is a Note Off
1:      ldrb    r0, [r4, #7]            @ the note
        cmp     r0, #1
        beq     start_stop
        subs    r0, #8                  @ notes 8-10: the pitch fader's range, r0 0-2
        cmp     r0, #2
        bhi     done
        cmp     r1, #0
        beq     done                    @ their Note Off does nothing
        push    {r4, lr}                @ the firmware's functions keep r4-r7
        bl      pitch_range
        pop     {r4, pc}
start_stop:
        ldr     r3, =PANEL20            @ r1: 1 start, 0 stop
        ldrb    r2, [r3, #4]
        lsls    r2, r2, #31
        beq     done                    @ START/STOP does not drive the motor
        ldrb    r2, [r3, #1]
        eors    r1, r2
        movs    r2, #1
        ands    r1, r2                  @ r1: 1 if the platter is in the other state
        ldrb    r2, [r3, #9]
        lsrs    r2, r2, #1
        lsls    r2, r2, #1
        orrs    r2, r1
        strb    r2, [r3, #9]            @ press event bit 0 = r1
done:   bx      lr

pad_sysex:                              @ the packet: green, blue, F7
        ldrb    r0, [r4, #8]
        cmp     r0, #0xF7
        bne     done
        ldr     r2, =SYSEX
        ldr     r0, [r2]
        ldr     r1, =0x017DF006         @ after six bytes: F0 7D 01, the deck, the note, red
        cmp     r0, r1
        bne     done
        ldrb    r3, [r2, #4]            @ the deck, 1-4
        subs    r3, #1
        cmp     r3, #3
        bhi     done
        ldrb    r0, [r2, #5]            @ the note, as its place in the deck's colors, r0:
        subs    r0, #20
        cmp     r0, #15
        bls     3f                      @ 20-35: 0-15
        subs    r0, #73
        cmp     r0, #31
        bls     2f                      @ 93-124: 32-63
        adds    r0, #53
        cmp     r0, #3
        bhi     done
        cmp     r0, #2
        blo     1f                      @ 40, 41: 24, 25
        adds    r0, #4                  @ 42, 43: 30, 31
1:      subs    r0, #8
2:      adds    r0, #32
3:      push    {r4, r5, lr}
        ldrb    r1, [r2, #6]            @ red
        ldrb    r2, [r4, #6]            @ green
        ldrb    r4, [r4, #7]            @ blue
        movs    r5, r1
        orrs    r5, r2
        orrs    r5, r4
        cmp     r5, #127
        bhi     4f                      @ a byte above 127: no SysEx data
        movs    r5, #160
        muls    r3, r5, r3
        ldr     r5, =COLORS
        adds    r3, r3, r5              @ the deck's colors
        adds    r1, #0x80               @ bit 7, as in no velocity, and red
        strb    r1, [r3, r0]
        bl      blue_place
        strb    r4, [r3, r1]            @ blue
        adds    r0, #64
        strb    r2, [r3, r0]            @ green
4:      pop     {r4, r5, pc}

pitch_bend:
        ldrb    r0, [r4, #8]            @ the value's high 7 bits
        cmp     r0, #127
        bls     1f
        movs    r0, #127                @ a data byte above 127 counts as 127
1:      ldrb    r1, [r4, #7]            @ its low 7 bits
        cmp     r1, #127
        bls     2f
        movs    r1, #127
2:      lsls    r0, r0, #7
        adds    r0, r0, r1              @ r0: the value, 0-16383
        ldr     r2, =BEND_REPORT
        ldrh    r1, [r2]
        cmp     r0, r1
        beq     done                    @ the one the turntable reports, played back: nothing
        movs    r1, #1
        lsls    r1, r1, #15
        orrs    r0, r1
        ldr     r1, =PITCH_BEND
        strh    r0, [r1]                @ in effect, with its value
        push    {r4, lr}
        ldr     r3, =SET_SPEED
        blx     r3                      @ the target speed, the motor's period, the display
        pop     {r4, pc}

control_change:
        ldrb    r2, [r4, #7]            @ controller
        subs    r2, #85                 @ r2: 0 torque, 1 brake time, 2 report request, 3 speed
        cmp     r2, #3
        bhi     done
        ldrb    r0, [r4, #8]            @ value
        push    {r4, lr}                @ the firmware's functions keep r4-r7
        cmp     r2, #1
        beq     brake
        bhi     request
        ldr     r2, =ADC + 0xE          @ torque
        ldr     r3, =TORQUE_DIAL
        b       set_dial
brake:  ldr     r2, =ADC + 0x12         @ brake time
        ldr     r3, =BRAKE_DIAL
set_dial:                               @ r0 value, r2 the dial's reading, r3 its handler
        cmp     r0, #127
        bls     1f
        movs    r0, #127                @ a value byte above 127 counts as 127
1:      push    {r2, r3}
        ldr     r2, =1010
        muls    r0, r2, r0
        adds    r0, #126
        movs    r1, #127
        ldr     r2, =UDIV
        blx     r2                      @ ceil(value * 1010 / 127) + 5: the lowest reading whose position,
        adds    r0, #5                  @ (reading - 5) * 127 / 1010 rounded down, is the value
        pop     {r2, r3}
        strh    r0, [r2]                @ the dial's reading, where the filter leaves it
        blx     r3                      @ the dial's handler
        pop     {r4, pc}
request:
        cmp     r2, #3
        bne     1f
        bl      speed_cc                @ the speed
        pop     {r4, pc}
1:      ldr     r3, =REPORTED           @ report all three: no value is 0xFF
        movs    r0, #0xFF
        strb    r0, [r3]
        strb    r0, [r3, #1]
        ldr     r3, =SPEED_REPORTED
        strb    r0, [r3]
        ldr     r3, =BEND_REPORT        @ and the firmware's pitch bend: the one last sent made to differ from
        ldrh    r0, [r3]                @ the one to send, as when the deck changes
        mvns    r0, r0
        strh    r0, [r3, #2]
        pop     {r4, pc}
        .p2align 2, 0                   @ zeros before the literal pool, from any assembler
        .ltorg
        .size   midi_in, . - midi_in

@ The main loop's call of the ADC task: the task, the speed's state, then the reports.
        .global report_task
        .type   report_task, %function
        .thumb_func
report_task:
        push    {r4, lr}
        ldr     r3, =ADC_TASK
        blx     r3                      @ what the bl at 0x61F2 called
        bl      speed_state
        ldr     r4, =REPORTED
        ldr     r3, =PKT
        ldrb    r0, [r3, #0xE]
        lsls    r0, r0, #30             @ bit 1: a host has connected
        bmi     1f
        movs    r0, #0xFF               @ none reported
        strb    r0, [r4]
        strb    r0, [r4, #1]
        ldr     r1, =SPEED_REPORTED
        strb    r0, [r1]
        b       4f
1:      ldr     r1, =0x1E9
        ldrb    r0, [r3, r1]            @ USB-MIDI output queue: write index,
        adds    r1, #1
        ldrb    r1, [r3, r1]            @ read index
        cmp     r0, r1
        bne     4f                      @ messages still queued: report later
        ldr     r1, =0x607
        ldrb    r1, [r3, r1]            @ the torque dial's position, as its handler sets it
        ldrb    r2, [r4]
        cmp     r1, r2
        beq     2f
        strb    r1, [r4]
        ldr     r0, =0xBB00 + 85        @ CC 85 on channel 12 + deck
        ldr     r3, =MIDI_OUT
        blx     r3
2:      ldr     r0, =ADC + 0x12
        ldrh    r0, [r0]                @ the brake dial's reading,
        movs    r1, #127
        ldr     r3, =SCALE
        blx     r3                      @ as its position
        movs    r1, r0
        ldrb    r2, [r4, #1]
        cmp     r1, r2
        beq     3f
        strb    r1, [r4, #1]
        ldr     r0, =0xBB00 + 86        @ CC 86 on channel 12 + deck
        ldr     r3, =MIDI_OUT
        blx     r3
3:      bl      speed_index
        lsls    r1, r0, #5              @ the speed as 0, 32, 64 or 96
        ldr     r4, =SPEED_REPORTED
        ldrb    r2, [r4]
        cmp     r1, r2
        beq     4f
        strb    r1, [r4]
        ldr     r0, =0xBB00 + 88        @ CC 88 on channel 12 + deck
        ldr     r3, =MIDI_OUT
        blx     r3
4:      pop     {r4, pc}
        .p2align 2, 0
        .ltorg
        .size   report_task, . - report_task

@ Every pass of the main loop: 16 2/3 ends with a speed other than 33 1/3 (the
@ patch sets the speed in the speed byte only with it, but nothing else need
@ know of it); a ramp follows the speed while the platter runs; and the speed
@ before the speed buttons go down is kept while neither is down.
        .type   speed_state, %function
        .thumb_func
speed_state:
        push    {r4, lr}
        ldr     r4, =SPEED
        ldr     r3, =PANEL20
        ldrb    r0, [r3]
        lsls    r0, r0, #28             @ the speed byte's bit 3: 33 1/3
        bmi     1f
        ldrb    r0, [r4]
        movs    r1, #1
        bics    r0, r1                  @ not 16 2/3
        strb    r0, [r4]
1:      ldrb    r0, [r3, #1]
        lsls    r0, r0, #31             @ the motor runs:
        beq     2f
        bl      keep_ramp_half          @ the ramp doubles as the target does
2:      ldr     r3, =PANEL20
        ldrb    r0, [r3, #0xA]
        movs    r1, #0x44
        tst     r0, r1
        bne     3f                      @ a speed button is down
        bl      speed_index
        lsls    r0, r0, #2
        ldrb    r1, [r4]
        movs    r2, #0x0C
        bics    r1, r2
        orrs    r1, r0
        strb    r1, [r4]                @ bits 2-3: the speed
3:      pop     {r4, pc}
        .size   speed_state, . - speed_state

@ r0: the deck's speed as CC 88 numbers it, 0 16 2/3, 1 33 1/3, 2 45, 3 78;
@ which of the three the speed byte gives, as 0xB44C reads it. Keeps r2-r7.
        .type   speed_index, %function
        .thumb_func
speed_index:
        ldr     r1, =PANEL20
        ldrb    r0, [r1]
        lsls    r1, r0, #28             @ bit 3: 33 1/3, or 16 2/3
        bmi     2f
        lsls    r1, r0, #29             @ bit 2: 45
        bmi     1f
        movs    r0, #3                  @ else 78
        bx      lr
1:      movs    r0, #2
        bx      lr
2:      ldr     r1, =SPEED
        ldrb    r1, [r1]
        movs    r0, #1
        bics    r0, r1                  @ 0 at 16 2/3
        bx      lr
        .size   speed_index, . - speed_index

@ r0: 1 when the motor's periods are to be doubled now, at 16 2/3, else 0.
@ Keeps r2-r7.
        .type   half_now, %function
        .thumb_func
half_now:
        ldr     r1, =PANEL20
        ldrb    r0, [r1]
        lsls    r0, r0, #28             @ the speed byte's bit 3: 33 1/3
        bpl     1f
        ldr     r1, =SPEED
        ldrb    r0, [r1]
        movs    r1, #1
        ands    r0, r1                  @ 16 2/3
        bx      lr
1:      movs    r0, #0
        bx      lr
        .size   half_now, . - half_now

@ r0: 1 where the button task drops the speed buttons and the 8% and 16%
@ buttons, else 0: when START/STOP does not drive the motor (PANEL20+4 bit 0
@ clear), in Platter Play (bit 3), where they bend the pitch and choose the
@ scale, and in display mode 3. Keeps r2-r7.
        .type   buttons_dropped, %function
        .thumb_func
buttons_dropped:
        ldr     r0, =PANEL20
        ldrb    r0, [r0, #4]
        movs    r1, #0x09
        ands    r0, r1
        cmp     r0, #1                  @ bit 0 set, bit 3 clear
        bne     1f
        ldr     r0, =MODE
        ldrb    r0, [r0]
        cmp     r0, #3
        beq     1f
        movs    r0, #0
        bx      lr
1:      movs    r0, #1
        bx      lr
        .size   buttons_dropped, . - buttons_dropped

@ SPEED bit 1, the ramp's doubling, as the target's now. Keeps r4-r7.
        .type   keep_ramp_half, %function
        .thumb_func
keep_ramp_half:
        push    {r4, lr}
        bl      half_now
        lsls    r0, r0, #1
        ldr     r1, =SPEED
        ldrb    r2, [r1]
        movs    r3, #2
        bics    r2, r3
        orrs    r2, r0
        strb    r2, [r1]
        pop     {r4, pc}
        .p2align 2, 0
        .ltorg
        .size   keep_ramp_half, . - keep_ramp_half

@ CC 88: the speed, by the value's quarter. r0 is the value byte. Keeps r4-r7.
        .type   speed_cc, %function
        .thumb_func
speed_cc:
        push    {r4, r5, r6, lr}
        cmp     r0, #127
        bls     1f
        movs    r0, #127                @ a value byte above 127 counts as 127
1:      lsrs    r4, r0, #5              @ r4: 0 16 2/3, 1 33 1/3, 2 45, 3 78
        bl      buttons_dropped
        cmp     r0, #0
        bne     9f
        ldr     r5, =PANEL20
        cmp     r4, #3
        bne     2f
        ldr     r0, =PKT
        ldrb    r0, [r0, #0x11]
        lsls    r0, r0, #27             @ bit 4: the setting that lets the buttons select 78
        bpl     9f
2:      bl      speed_index
        cmp     r0, r4
        beq     9f                      @ the speed already
        movs    r0, #1                  @ what the 33 and 45 buttons do (0xC308-0xC390):
        rsbs    r0, r0, #0
        strh    r0, [r5, #0x2E]
        ldrb    r0, [r5, #5]
        movs    r1, #3
        bics    r0, r1
        strb    r0, [r5, #5]
        ldrb    r0, [r5]                @ the speed byte's bits 1-3:
        movs    r1, #0x0E
        bics    r0, r1
        movs    r1, #0x10
        movs    r2, r4
        bne     3f
        movs    r2, #1                  @ (16 2/3 is 33 1/3, halved)
3:      lsrs    r1, r1, r2              @ 0x08 33 1/3, 0x04 45, 0x02 78
        orrs    r0, r1
        strb    r0, [r5]
        ldr     r1, =SPEED
        ldrb    r0, [r1]
        movs    r2, #1
        bics    r0, r2
        cmp     r4, #0
        bne     4f
        orrs    r0, r2                  @ 16 2/3
4:      strb    r0, [r1]
        ldr     r3, =SET_SPEED
        blx     r3                      @ the target speed, the motor's period, the display
        ldr     r3, =MOTION
        ldrb    r0, [r3]
        movs    r1, #0x20
        bics    r0, r1
        strb    r0, [r3]
        ldr     r3, =SPEED_KEYS
        movs    r0, #0
        strb    r0, [r3]
        strb    r0, [r3, #1]
        ldr     r3, =SET_STROBE
        blx     r3                      @ the strobe
        ldr     r3, =ADC + 0x25
        movs    r0, #0
        strb    r0, [r3]                @ no brake time, so that its handler works the ramp out for the speed
        ldr     r3, =BRAKE_DIAL
        blx     r3
        ldr     r3, =MODE
        ldrb    r0, [r3]
        cmp     r0, #6
        bne     9f
        movs    r0, #0
        strb    r0, [r3]                @ the display shows the pitch again, not the brake time
        ldr     r3, =MODE_TIME
        strh    r0, [r3]
9:      pop     {r4, r5, r6, pc}
        .p2align 2, 0
        .ltorg
        .size   speed_cc, . - speed_cc

@ Notes 8 to 10: the pitch fader's range, r0 0 +/-8%, 1 +/-16%, 2 +/-50%, as the
@ 8% and 16% buttons set it (0xC510-0xC574, 0xC5B2-0xC5F8). Keeps r4-r7.
        .type   pitch_range, %function
        .thumb_func
pitch_range:
        push    {r4, lr}
        movs    r4, #0x80
        lsrs    r4, r0                  @ r4: the speed byte's bit 7 +/-8%, bit 6 +/-16%, bit 5 +/-50%
        bl      buttons_dropped
        cmp     r0, #0
        bne     9f
        ldr     r3, =PANEL20
        ldrb    r0, [r3]
        movs    r2, #0xE0
        ands    r2, r0
        cmp     r2, r4
        beq     9f                      @ the range already
        bics    r0, r2
        orrs    r0, r4
        strb    r0, [r3]
        ldr     r3, =SET_SPEED
        blx     r3                      @ the target speed, the motor's period, the display
        ldr     r3, =MOTION
        ldrb    r0, [r3]
        movs    r1, #0x20
        bics    r0, r1
        strb    r0, [r3]
        ldr     r3, =SPEED_KEYS
        movs    r0, #0
        strb    r0, [r3]
        strb    r0, [r3, #1]
9:      pop     {r4, pc}
        .p2align 2, 0
        .ltorg
        .size   pitch_range, . - pitch_range

@ The division for the target period in 0xB44C, and for a Platter Play note's
@ period in 0x5C64: r0 / r1, doubled at 16 2/3. Keeps r4-r7.
        .global period_div
        .type   period_div, %function
        .thumb_func
period_div:
        push    {r4, lr}
        ldr     r2, =UDIV
        blx     r2
        mov     r4, r0
        bl      half_now
        lsls    r4, r0
        mov     r0, r4
        pop     {r4, pc}
        .size   period_div, . - period_div

@ 0xB44C's target speed in units of 1/100000 of the speed, r4, which every path
@ has worked out there: the pitch fader's, or 100000 with the quartz lock. With
@ a MIDI pitch bend in effect, the pitch bend's instead, the quartz lock's
@ still, and the turntable reports the pitch bend. Then r5 = ADC and r1 = r4,
@ the two instructions the bl replaced. r6 is the speed byte. Keeps r6 and r7.
        .global target_speed
        .type   target_speed, %function
        .thumb_func
target_speed:
        push    {r7, lr}
        ldr     r5, =ADC
        ldrh    r0, [r5, #0x2A]         @ PITCH_BEND
        lsrs    r1, r0, #15
        beq     9f                      @ none in effect: the fader's
        lsls    r0, r0, #18
        lsrs    r0, r0, #18             @ its value, 0-16383
        ldr     r1, =BEND_REPORT
        strh    r0, [r1]                @ reported as the turntable's pitch bend
        lsls    r1, r6, #27             @ the speed byte's bit 4: the quartz lock's 100000
        bmi     9f
        ldr     r1, =0x2000
        subs    r7, r0, r1              @ r7: value - 0x2000, from 0 up by it
        movs    r0, r7
        bpl     1f
        mvns    r0, r7                  @ below 0 down, by 0x1FFF - value
1:      lsls    r2, r6, #25             @ the speed byte's bit 7 in C, bit 6 in N
        ldr     r1, =8000               @ +/-8%
        bcs     2f
        ldr     r1, =16000              @ +/-16%
        bmi     2f
        ldr     r1, =50000              @ else +/-50%
2:      muls    r0, r1, r0
        ldr     r1, =4095
        adds    r0, r0, r1
        ldr     r1, =8191
        ldr     r2, =UDIV
        blx     r2                      @ (deviation * range + 4095) / 8191
        ldr     r4, =100000
        cmp     r7, #0
        blt     3f
        adds    r4, r4, r0
        b       9f
3:      subs    r4, r4, r0
9:      adds    r1, r4, #0
        pop     {r7, pc}
        .size   target_speed, . - target_speed

@ The ADC task's handler for either half of the pitch fader (entries 2 and 3
@ of its table at 0x10A8C, which called 0xB44C through 0xB648 and 0xB640): a
@ move of the fader ends a MIDI pitch bend, so that the fader sets the pitch
@ again; the calls for every reading while the power-on countdown runs do not.
@ Keeps r4-r7.
        .global fader_moved
        .type   fader_moved, %function
        .thumb_func
fader_moved:
        push    {r4, lr}
        ldr     r0, =COUNTDOWN
        ldrh    r0, [r0]
        cmp     r0, #0
        bne     1f
        ldr     r1, =PITCH_BEND
        strh    r0, [r1]                @ no MIDI pitch bend in effect
1:      ldr     r3, =SET_SPEED
        blx     r3
        pop     {r4, pc}
        .size   fader_moved, . - fader_moved

@ Platter Play's bends store the motor's period: 0xBE34 at 0xBE90 (up) and
@ 0xBECC (down), 0xBDD4 at 0xBE00 (its end, the note's period again). The
@ periods are 33 1/3's; the one stored is doubled at 16 2/3. platter_bend: the
@ period in r3, and r3 = 0x20000BC8 after it, as the instruction the bl
@ replaced sets it; platter_bend_end: the period in r2. Keeps r4-r7.
        .global platter_bend_end
        .type   platter_bend_end, %function
        .thumb_func
platter_bend_end:
        movs    r3, r2
        .size   platter_bend_end, . - platter_bend_end
        .global platter_bend
        .type   platter_bend, %function
        .thumb_func
platter_bend:
        push    {r4, lr}
        bl      half_now                @ keeps r2-r7
        lsls    r3, r0
        ldr     r2, =MOTION
        str     r3, [r2, #0x48]         @ the motor's target period
        ldr     r3, =PANEL
        pop     {r4, pc}
        .p2align 2, 0
        .ltorg
        .size   platter_bend, . - platter_bend

@ 0xC708's division for the ramp's period: r0 / r1, doubled at 16 2/3 while the
@ platter runs, and while it slows down after STOP as it was when it started
@ slowing down. Keeps r4-r7.
        .global ramp_div
        .type   ramp_div, %function
        .thumb_func
ramp_div:
        push    {r4, lr}
        ldr     r2, =UDIV
        blx     r2
        mov     r4, r0
        ldr     r1, =PANEL20
        ldrb    r0, [r1, #1]
        lsls    r0, r0, #31             @ bit 0: the motor runs
        beq     1f
        bl      half_now
        b       2f
1:      ldr     r1, =SPEED
        ldrb    r0, [r1]
        lsls    r0, r0, #30
        lsrs    r0, r0, #31             @ bit 1: the ramp's doubling
2:      lsls    r4, r0
        mov     r0, r4
        pop     {r4, pc}
        .size   ramp_div, . - ramp_div

@ The button task's call of the brake ramp's step (0xB2E0, which takes no
@ arguments) at START/STOP, once the motor's bit 0 says what comes: the ramp
@ starts with the doubling the target has now. Keeps r4-r7.
        .global start_stop_ramp
        .type   start_stop_ramp, %function
        .thumb_func
start_stop_ramp:
        push    {r4, lr}
        bl      keep_ramp_half
        ldr     r3, =BRAKE_RAMP
        blx     r3
        pop     {r4, pc}
        .size   start_stop_ramp, . - start_stop_ramp

@ The LED update's target period, which it compares with the speed's own for the
@ Pitch Reset LED: r0, halved at 16 2/3. Keeps r1 and r3-r7.
        .global pitch_reset_period
        .type   pitch_reset_period, %function
        .thumb_func
pitch_reset_period:
        push    {r1, r3, lr}
        bl      half_now
        ldr     r2, =MOTION
        ldr     r2, [r2, #0x48]
        lsrs    r2, r0
        mov     r0, r2
        pop     {r1, r3, pc}
        .size   pitch_reset_period, . - pitch_reset_period

@ The strobe at 33 1/3, r3 TPM1: r1 = MOD and r2 = the MOD for the speed, which
@ the caller writes, with C0V 3000, unless they are equal. At 16 2/3 the MOD is
@ 60000 (50 Hz): unless it is already, this writes C0V 6000 and the MOD itself,
@ and returns them equal. Keeps r3-r7.
        .global strobe_33
        .type   strobe_33, %function
        .thumb_func
strobe_33:
        push    {r3, lr}
        bl      half_now
        ldr     r1, [r3, #8]            @ MOD
        ldr     r2, =30000              @ 100 Hz
        cmp     r0, #0
        beq     1f
        ldr     r2, =60000              @ 50 Hz at 16 2/3
        cmp     r1, r2
        beq     1f
        ldr     r0, =6000               @ flashes of 2 ms
        str     r0, [r3, #0x10]         @ C0V
        str     r2, [r3, #8]            @ MOD
        mov     r1, r2
1:      pop     {r3, pc}
        .p2align 2, 0
        .ltorg
        .size   strobe_33, . - strobe_33

@ The 33 and 45 buttons' call of 0xB44C, once they have set the speed byte: the
@ two together, which select 78, select 16 2/3 instead when the speed was 78
@ before they went down; any other speed ends 16 2/3. Keeps r4-r7.
        .global speed_button
        .type   speed_button, %function
        .thumb_func
speed_button:
        push    {r4, lr}
        ldr     r4, =SPEED
        ldrb    r0, [r4]
        movs    r1, #1
        bics    r0, r1                  @ not 16 2/3,
        ldr     r2, =PANEL20
        ldrb    r3, [r2]
        lsls    r1, r3, #28
        lsrs    r1, r1, #29             @ the speed byte's bits 3-1:
        cmp     r1, #1                  @ unless the buttons selected 78
        bne     1f
        lsls    r1, r0, #28
        lsrs    r1, r1, #30             @ when the speed was 78 (bits 2-3)
        cmp     r1, #3
        bne     1f
        movs    r1, #0x0E
        bics    r3, r1
        adds    r3, #0x08
        strb    r3, [r2]                @ 33 1/3,
        adds    r0, #1                  @ halved
1:      strb    r0, [r4]
        ldr     r3, =SET_SPEED
        blx     r3                      @ what the bl called
        pop     {r4, pc}
        .size   speed_button, . - speed_button

@ The main loop's call of the LED update. Before it, the 33 and 45 LEDs are
@ put back as the firmware set them; after it, they are kept, and at 16 2/3
@ outside Platter Play, where the 33 LED is lit alone, both blink. Their clock
@ also times the repeats of the pads' controller's command at power-on.
        .global led_task
        .type   led_task, %function
        .thumb_func
led_task:
        push    {r4, lr}
        ldr     r3, =TICKS              @ the blink's clock: a change of bit 7 of the timer's counter,
        ldrb    r2, [r3]                @ every 16 ms, counts in BLINK bits 0-6
        lsrs    r2, r2, #7
        ldr     r3, =BLINK
        ldrb    r1, [r3]
        lsrs    r0, r1, #7
        cmp     r0, r2
        beq     1f
        adds    r1, #1
        lsls    r1, r1, #25
        lsrs    r1, r1, #25
        lsls    r2, r2, #7
        orrs    r1, r2
        strb    r1, [r3]
        lsls    r1, r1, #30             @ At every fourth, 64 ms apart,
        bne     1f
        ldr     r3, =COUNTDOWN
        ldrh    r0, [r3]
        cmp     r0, #0                  @ while the power-on countdown runs:
        beq     1f
        ldr     r3, =PANEL20
        ldrb    r0, [r3, #4]
        movs    r1, #4
        orrs    r0, r1
        strb    r0, [r3, #4]            @ the pads' controller is to get its command again.
1:      ldr     r4, =SPEED
        ldr     r3, =LEDS
        ldrb    r0, [r3]
        movs    r1, #0xC0
        bics    r0, r1
        ldrb    r2, [r4]
        ands    r2, r1
        orrs    r0, r2
        strb    r0, [r3]                @ the 33 and 45 LEDs as the firmware set them
        ldr     r3, =LED_UPDATE
        blx     r3                      @ what the bl at 0x61DE called
        ldr     r3, =LEDS
        ldrb    r0, [r3]
        movs    r1, #0xC0
        ands    r1, r0
        ldrb    r2, [r4]
        lsls    r2, r2, #26
        lsrs    r2, r2, #26
        orrs    r2, r1
        strb    r2, [r4]                @ kept in SPEED bits 6-7
        cmp     r1, #0x80               @ the 33 LED alone,
        bne     2f
        ldr     r3, =PANEL20
        ldrb    r0, [r3, #4]
        lsls    r0, r0, #28             @ outside Platter Play (PANEL20+4 bit 3), where they show its bends,
        bmi     2f
        bl      half_now                @ at 16 2/3:
        cmp     r0, #0
        beq     2f
        ldr     r3, =LEDS
        ldrb    r0, [r3]
        movs    r1, #0xC0
        bics    r0, r1
        ldr     r2, =BLINK
        ldrb    r2, [r2]
        lsls    r2, r2, #27             @ bit 4 of the count: 16 changes, 256 ms
        bpl     3f
        orrs    r0, r1
3:      strb    r0, [r3]                @ both, or neither
2:      pop     {r4, pc}
        .p2align 2, 0
        .ltorg
        .size   led_task, . - led_task

@ The refresh of a pad (0x5FD8), where it reads the pad's color, r2 + 2: r7 =
@ the velocity there and r4 = DISPLAY, the two instructions the bl replaced; r1
@ is the pad, 0-7, and the refresh goes on with it and r3. With one of the
@ patch's colors there, this gives the pad its levels and returns from the
@ refresh: each level times 10 - the pads' brightness, divided by 10, but at
@ least 1 unless it is 0, and with bit 7, as a level that 0x55E8 is to send to
@ the pads as it is.
        .global pad_color
        .type   pad_color, %function
        .thumb_func
pad_color:
        ldrb    r7, [r2, #2]
        ldr     r4, =DISPLAY
        cmp     r7, #127
        bhi     1f
        bx      lr                      @ a velocity
1:      lsls    r1, r1, #2
        adds    r5, r4, r1              @ the pad's levels, less 2
        adds    r4, #0x46
        ldrb    r4, [r4]
        movs    r6, #10
        subs    r6, r6, r4              @ 10 - the brightness
        ldr     r3, =PKT + 0x54
        ldrb    r3, [r3]                @ the deck, 0-3
        movs    r0, #160
        muls    r3, r0, r3
        ldr     r0, =COLORS - 2
        adds    r3, r3, r0              @ the deck's colors, less 2
        subs    r0, r2, r3              @ the color's place
        bl      blue_place
        adds    r1, r1, r3
        ldrb    r1, [r1, #2]            @ blue
        movs    r0, #2 + 64
        ldrb    r0, [r2, r0]            @ green
        lsls    r7, r7, #25             @ red in the seven highest bits,
        lsls    r0, r0, #18
        orrs    r7, r0                  @ then green,
        lsls    r1, r1, #11
        orrs    r7, r1                  @ then blue
        movs    r4, #3
2:      lsrs    r0, r7, #25             @ a level, 0-127
        beq     3f
        muls    r0, r6, r0
        movs    r1, #10
        ldr     r3, =UDIV
        blx     r3                      @ keeps r4-r7
        cmp     r0, #0
        bne     3f
        movs    r0, #1
3:      adds    r0, #0x80
        strb    r0, [r5, #2]
        adds    r5, #1
        lsls    r7, r7, #7
        subs    r4, #1
        bne     2b
        pop     {r0, r1, r2, r4, r5, r6, r7, pc} @ what 0x5FD8 pushed
        .p2align 2, 0
        .ltorg
        .size   pad_color, . - pad_color

@ Where a color's blue is kept: r1 = its place in the deck's part of COLORS for
@ the color's own place r0, 0-15, 24, 25, 30, 31 or 32-63: 16-23, 80-87, 26-29
@ or 128-159, one for each. Keeps r0 and r2-r7.
        .type   blue_place, %function
        .thumb_func
blue_place:
        movs    r1, #0xA0               @ 32-63: 128-159
        cmp     r0, #32
        bhs     1f
        movs    r1, #0x02               @ 24, 25, 30, 31: 26, 27, 28, 29
        cmp     r0, #24
        bhs     1f
        movs    r1, #0x58               @ 8-15: 80-87
        cmp     r0, #8
        bhs     1f
        movs    r1, #0x10               @ 0-7: 16-23
1:      eors    r1, r0
        bx      lr
        .size   blue_place, . - blue_place

@ A level of a dim color in the refresh of a pad, which sets bit 7 with it: r0 /
@ r1, r0 being 0, 10, 20 or 31 and r1 10, as the bl replaced gave it, but of 127
@ instead of 31, so 0, 4, 8 or 12. Keeps r4-r7.
        .type   dim_level, %function
        .thumb_func
dim_level:
        push    {r4, lr}
        ldr     r2, =UDIV
        blx     r2
        lsls    r0, r0, #2
        pop     {r4, pc}
        .size   dim_level, . - dim_level

@ The level r0 of an LED on its way to the pads' controller, where 0x55E8 would
@ limit it to 31, as 0-127. r3 = 0x7F says that it had bit 7, and then r1 is 4 *
@ the pad + which of its LEDs: 0 red, 1 green, 2 blue, which are 0-127 already,
@ or 3, a pad mode button's. Returns with the flags of a level within the limit.
@ Keeps r2-r7.
        .type   pad_level, %function
        .thumb_func
pad_level:
        cmp     r3, #0x7F
        bne     1f                      @ no bit 7
        lsls    r1, r1, #30
        lsrs    r1, r1, #30
        cmp     r1, #3
        bne     3f
1:      cmp     r0, #31                 @ the firmware's limit
        bls     2f
        movs    r0, #31
2:      lsrs    r1, r0, #3
        lsls    r0, r0, #2
        adds    r0, r0, r1              @ 0-31 as 0-127: 10 as 41, 20 as 82
3:      cmp     r0, r0                  @ within the limit
        bx      lr
        .p2align 2, 0
        .ltorg
        .size   pad_level, . - pad_level

@ Where the firmware's report of the speed begins (0x7812, in 0x761C): when the
@ speed byte says 33 1/3, and note 3 is on (PKT+0x14 bit 2) with the velocity
@ of the other of 33 1/3 and 16 2/3 (SPEED bit 4 against bit 0), note 3's Note
@ On with velocity 0, and bit 2 cleared, so that the report sends note 3 again
@ just after, through speed_note. Then what the bl replaced: r3 = PANEL,
@ r4 = PKT. Keeps r5-r7.
        .type   speed_sync, %function
        .thumb_func
speed_sync:
        push    {r0, lr}
        ldr     r4, =PKT
        ldr     r3, =PANEL20
        ldrb    r0, [r3]
        lsls    r0, r0, #28             @ the speed byte's bit 3: 33 1/3, or 16 2/3
        bpl     1f
        ldrb    r0, [r4, #0x14]
        lsls    r0, r0, #29             @ bit 2: note 3 is on
        bpl     1f
        ldr     r1, =SPEED
        ldrb    r1, [r1]
        lsrs    r0, r1, #4
        eors    r0, r1
        lsls    r0, r0, #31             @ bit 4, as note 3 went out, against bit 0, 16 2/3 now
        beq     1f
        movs    r0, #0x0E               @ note 3's entry
        ldr     r3, =NOTE_OFF
        blx     r3
        ldrb    r0, [r4, #0x14]
        movs    r1, #4
        bics    r0, r1
        strb    r0, [r4, #0x14]
1:      ldr     r3, =PANEL
        pop     {r0, pc}
        .size   speed_sync, . - speed_sync

@ Note 3's Note On in the firmware's report of the speed (0x7840, in 0x761C),
@ r0 = 0x9B03: with velocity 63 at 16 2/3, else with 7F as 0x7530 sends it;
@ SPEED bit 4 says which. Returns what 0x7530 returns, the status with the deck
@ and the note (0x9B03 + deck * 0x100), which the firmware keeps for the Note
@ Off. Keeps r4-r7.
        .type   speed_note, %function
        .thumb_func
speed_note:
        push    {r4, lr}
        movs    r4, r0
        bl      speed_index             @ 0 at 16 2/3, else 1
        ldr     r2, =SPEED
        ldrb    r3, [r2]
        movs    r1, #0x10
        bics    r3, r1
        movs    r1, #0x7F
        cmp     r0, #0
        bne     1f
        adds    r3, #0x10               @ bit 4: note 3 goes out with velocity 63
        movs    r1, #63
1:      strb    r3, [r2]
        movs    r0, r4
        ldr     r3, =MIDI_OUT
        blx     r3
        ldr     r0, =PKT + 0x54
        ldrb    r0, [r0]                @ the deck
        lsls    r0, r0, #8
        adds    r0, r0, r4
        uxth    r0, r0
        pop     {r4, pc}
        .p2align 2, 0
        .ltorg
        .size   speed_note, . - speed_note
@ The linker script follows the code with the checksum byte, which the build sets
@ so that the image's bytes keep their sum of 0 mod 256.
