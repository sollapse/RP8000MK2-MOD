@ MIDI control for the Reloop RP-8000 MK2 firmware 1.13 (Kinetis KL2x,
@ Cortex-M0+, flash at 0): START/STOP by note 1, and torque and brake time by
@ Control Change, which the turntable also reports.
@
@ Every message is on the deck's external control channel: the channel the
@ Platter Play manual gives an external MIDI device for the deck, 12 for deck 1,
@ 13 for deck 2, 14 for deck 3, 15 for deck 4 (status low nibble 0xB + deck).
@ Like the firmware's own external controls on that channel (notes 0x02, 0x06,
@ 0x07, 0x0C, 0x0D, 0x0E), messages count from the computer's USB port and from
@ TT LINK alike, as cable-0 USB-MIDI packets. The firmware ignores note 1 and
@ every Control Change there, so nothing else answers them; it still forwards
@ them to TT LINK as before.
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
@ Torque and brake time, Control Change (Bx cc vv), each as the position of its
@ dial from the left stop (0) to the right stop (127):
@   CC 85, 0-127: torque (the display shows 80 at the left stop and 100, no
@          limit, at the right stop).
@   CC 86, 0-127: brake time (the display shows 0.0 to 6.0 s, in 61 steps).
@   CC 87, any value: report both.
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
@ Reports: the turntable sends CC 85 and CC 86 with the dials' positions, on the
@ same channel. The torque's is the value its handler sets for the firmware's
@ CC 0 (PKT+0x607); the brake's is worked out from the dial's reading, as the
@ value its handler sets for the firmware's CC 1 (PKT+0x609) is 0 when the dial
@ last moved while the platter ran. Both go out when a host first connects to
@ its USB MIDI port and after CC 87, and each one whenever it changes, by the
@ dial or by MIDI. Like the firmware's own CC 0 and CC 1, a report waits until
@ the USB-MIDI output queue is empty, so a dial turned quickly reports its
@ latest value rather than every step. A message that changes nothing sends
@ nothing, so the turntable's reports played back to it cannot start a loop. The
@ values last reported are kept in ADC+0x26 and ADC+0x27, two bytes of padding
@ that the firmware never uses; 0xFF there, which no value is, means none. Until
@ a host connects (PKT+0xE bit 1, which the dispatcher sets on the USB driver's
@ 0x30 packet with 2), the firmware drops what is queued, and the report task
@ keeps both at 0xFF. Only the firmware's initialization clears that bit, so
@ when a host connects again before the turntable is switched off, CC 87 asks
@ for both.
@
@ Hooks:
@ - 0x8EA2, in the MIDI packet dispatcher. The dispatcher at 0x8EA0 starts with
@   push {r0-r2, r4-r7, lr}; ldr r4, =PKT; str r0, [sp, #4], r0 being the
@   packet's source (0 the computer, 1 TT LINK). A bl replaces the second and
@   third instructions; midi_in executes them and returns to 0x8EA6 with r4
@   (PKT), r5-r7 and sp kept. The dispatcher's push has already saved lr, and
@   it writes r0-r3, r12 and the flags before it reads them. It runs from the
@   main loop only.
@ - 0x61F2, in the main loop: bl report_task in place of bl 0xB650, the ADC
@   task, which report_task calls first.
@ No interrupt handler writes the bytes read or written here: the ADC interrupt
@ only stores the dials' raw readings, which the ADC task filters in the main
@ loop.

        .syntax unified
        .cpu    cortex-m0plus
        .thumb

        .equ    PKT, 0x20000524         @ MIDI: +5 USB-MIDI header, +6 status, +7 note or controller, +8 velocity
                                        @ or value; +0xE bit 1 a host has connected; +0x54 deck 0-3; +0x1E9,
                                        @ +0x1EA the USB-MIDI output queue's write and read index; +0x607 the
                                        @ torque's 0-127 value
        .equ    PANEL20, 0x20000BE8     @ panel state + 0x20: +1 motor (bit 0 running),
                                        @ +4 bit 0 START/STOP drives the motor, +9 press events (bit 0 START/STOP)
        .equ    ADC, 0x20000448         @ dials: +0xE torque, +0x12 brake, filtered readings (0-1023)
        .equ    REPORTED, ADC + 0x26    @ +0 torque, +1 brake position last reported (padding the firmware never uses)
        .equ    TORQUE_DIAL, 0xB264 + 1 @ firmware functions, Thumb: the dials' handlers,
        .equ    BRAKE_DIAL, 0xB31C + 1
        .equ    SCALE, 0xB1AC + 1       @ their scale: r0 = (r0 - 5) * r1 / 1010 for a reading r0, with r0 - 5
                                        @ limited to 0-1010,
        .equ    ADC_TASK, 0xB650 + 1    @ the ADC task,
        .equ    MIDI_OUT, 0x75F6 + 1    @ queues r0 = status << 8 | data 1 (the deck, 0-3, is added to the
                                        @ status), r1 = data 2 for USB MIDI,
        .equ    UDIV, 0x2664 + 1        @ r0 = r0 / r1, unsigned (the library's, in the bootloader)

        .section .hook.61f2, "ax", %progbits
        bl      report_task             @ at 0x61F2, in the main loop, in place of: bl 0xB650 (the ADC task)

        .section .hook.8ea2, "ax", %progbits
        bl      midi_in                 @ at 0x8EA2, in place of: ldr r4, [pc, #0x208]; str r0, [sp, #4]

        .section .patch, "ax", %progbits

@ The dispatcher's packet: note 1 and the three controllers.
        .global midi_in
        .type   midi_in, %function
        .thumb_func
midi_in:
        ldr     r4, =PKT                @ the two instructions the bl replaced
        str     r0, [sp, #4]
        ldrb    r1, [r4, #5]            @ USB-MIDI header, cable 0: 0x08 Note Off, 0x09 Note On, 0x0B Control Change
        cmp     r1, #0x0B
        beq     control_change
        subs    r1, #8                  @ r1: 0 Note Off, 1 Note On
        cmp     r1, #1
        bhi     done
        ldrb    r2, [r4, #7]
        cmp     r2, #1                  @ note 1
        bne     done
        movs    r3, #0x54
        ldrb    r3, [r4, r3]            @ deck 0-3
        cmp     r3, #3
        bhi     done
        adds    r3, #0x8B               @ Note Off status on channel 12 + deck,
        lsls    r2, r1, #4
        adds    r3, r3, r2              @ or Note On status
        ldrb    r2, [r4, #6]
        cmp     r2, r3
        bne     done
        ldrb    r2, [r4, #8]            @ velocity
        cmp     r2, #0
        bne     1f
        movs    r1, #0                  @ Note On with velocity 0 is a Note Off
1:      ldr     r3, =PANEL20            @ r1: 1 start, 0 stop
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

control_change:
        movs    r3, #0x54
        ldrb    r3, [r4, r3]            @ deck 0-3
        cmp     r3, #3
        bhi     done
        adds    r3, #0xBB               @ Control Change status on channel 12 + deck
        ldrb    r2, [r4, #6]
        cmp     r2, r3
        bne     done
        ldrb    r2, [r4, #7]            @ controller
        subs    r2, #85                 @ r2: 0 torque, 1 brake time, 2 report request
        cmp     r2, #2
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
        ldr     r3, =REPORTED           @ report both: no value is 0xFF
        movs    r0, #0xFF
        strb    r0, [r3]
        strb    r0, [r3, #1]
        pop     {r4, pc}
        .p2align 2, 0                   @ zeros before the literal pool, from any assembler
        .ltorg
        .size   midi_in, . - midi_in

@ The main loop's call of the ADC task: the task, then the reports.
        .global report_task
        .type   report_task, %function
        .thumb_func
report_task:
        push    {r4, lr}
        ldr     r3, =ADC_TASK
        blx     r3                      @ what the bl at 0x61F2 called
        ldr     r4, =REPORTED
        ldr     r3, =PKT
        ldrb    r0, [r3, #0xE]
        lsls    r0, r0, #30             @ bit 1: a host has connected
        bmi     1f
        movs    r0, #0xFF               @ none reported
        strb    r0, [r4]
        strb    r0, [r4, #1]
        b       3f
1:      ldr     r1, =0x1E9
        ldrb    r0, [r3, r1]            @ USB-MIDI output queue: write index,
        adds    r1, #1
        ldrb    r1, [r3, r1]            @ read index
        cmp     r0, r1
        bne     3f                      @ messages still queued: report later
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
3:      pop     {r4, pc}
        .p2align 2, 0
        .ltorg
        .size   report_task, . - report_task
@ The linker script follows the code with the checksum byte, which the build sets
@ so that the image's bytes keep their sum of 0 mod 256.
