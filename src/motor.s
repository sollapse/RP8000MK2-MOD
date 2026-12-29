@ The motor's control (motor.c), where the firmware calls it:
@ - 0x61EA, in the main loop: bl motor_task in place of bl 0xAE6C, the motor's
@   routine, which motor_task calls.
@ - 0xCDCE and 0xCDFC, in the encoder's interrupt handler (0xCD74), one for each
@   of the encoder's two signals: bl edge_a and bl edge_b in place of bl 0xCC38,
@   which takes the edge's period, and where they go on.
@ - 0xAF0A and 0xAF10, in the motor's routine (0xAE6C): bl brake_task in place of
@   bl 0xAD70, the brake, and bl idle_task in place of bl 0xAE10, which switches
@   the motor off in every pass while the platter is stopped. Both call what they
@   replace unless the control has the motor.
@ - 0xAF66, there: bl regulation in place of bl 0xAB48, the firmware's
@   regulation, which regulation calls.
@ - 0xAF60, there: bl run_ramp in place of bl 0xC88C, a pass of the ramps with
@   which the platter stops within the brake time and, with the firmware's option
@   8, starts. It calls that unless note 16 or Control Change 90 has the
@   platter.
@ - 0xAFEC and 0xB04C, there too: bl run_blocks in place of bl 0xA520, the full
@   drive by the Hall sensors, and bl run_sines in place of the first of the three
@   bl 0xA480 that set the phases while the motor runs. Both do what they replace
@   unless the control has the motor.
@
@ And the rows of the display and the buttons' LEDs, whose light the control's
@ time would make uneven:
@ - 0xCBE6, in the interrupt handler of the 250 microseconds (0xCBC0): bl
@   next_row in place of bl 0x6180, a countdown, which next_row calls.
@ - 0x42A2 and 0x42EA, in 0x4294, the main loop's part for the rows, at the end
@   of a pass: bl publish in place of the two bl that switch a row off, and it
@   does not switch the next one on any more, but for a call from next_row at
@   0x42EC.
@ - 0x428C, the word from which 0x4204, which sets a row's segments, takes where
@   they are: SHOWN in place of the display's own memory.
@
@ The handler starts with r6 = TPM2's counter + 15 and sets the counter to 0, so
@ the period that the firmware measures ends when the handler runs, not at the
@ edge. The timer has also stored the counter's value at the edge, in the
@ channel's register, which the firmware does not read. edge_a and edge_b take the
@ edge's exact time from it.

        .syntax unified
        .cpu    cortex-m0plus
        .thumb

        .equ    EDGES, 0x1FFFF738       @ in struct motor in motor.c, at 0x114: edge_in, 3 bytes, then edges
        .equ    SYSTICK, 0xE000E010     @ +8 the counter, 24 bits, 48 MHz, counting down
        .equ    DISPLAY, 0x20000C1C     @ +0x2B what the first five rows of LEDs show, +0x30 the row that is lit, +0x3E
                                        @ bit 0 what the sixth shows
        .equ    SHOWN, 0x1FFFF3F4       @ the same for next_row: from `row` on in struct own in settings.c

        .section .hook.428c, "a", %progbits
        .word   SHOWN                   @ at 0x428C, in 0x4204 (a row's segments), in place of: .word 0x20000C1C

        .section .hook.42a2, "ax", %progbits
        bl      publish                 @ at 0x42A2, in 0x4294, in place of: bl 0x41F0; bl 0x41DC (the LEDs' rows off)
        nop
        nop

        .section .hook.42ea, "ax", %progbits
        pop     {r3, r4, r5, pc}        @ at 0x42EA, there, in place of: ldr r3, [pc, #0xac], where the next row begins

        .section .hook.cbe6, "ax", %progbits
        bl      next_row                @ at 0xCBE6, in the interrupt of the 250 microseconds, in place of: bl 0x6180

        .section .hook.61ea, "ax", %progbits
        bl      motor_task              @ at 0x61EA, in the main loop, in place of: bl 0xAE6C (the motor)

        .section .hook.af0a, "ax", %progbits
        bl      brake_task              @ at 0xAF0A, in 0xAE6C, in place of: bl 0xAD70 (the brake)

        .section .hook.af10, "ax", %progbits
        bl      idle_task               @ at 0xAF10, in 0xAE6C, in place of: bl 0xAE10 (the motor off)

        .section .hook.af60, "ax", %progbits
        bl      run_ramp                @ at 0xAF60, in 0xAE6C, in place of: bl 0xC88C (a ramp)

        .section .hook.af66, "ax", %progbits
        bl      regulation              @ at 0xAF66, in 0xAE6C, in place of: bl 0xAB48 (the regulation)

        .section .hook.afec, "ax", %progbits
        bl      run_blocks              @ at 0xAFEC, in 0xAE6C, in place of: bl 0xA520 (full drive by the Hall sensors)

        .section .hook.b04c, "ax", %progbits
        bl      run_sines               @ at 0xB04C, in 0xAE6C, in place of the first of three: bl 0xA480 (a phase)

        .section .hook.cdce, "ax", %progbits
        bl      edge_a                  @ at 0xCDCE, in 0xCD74, in place of: bl 0xCC38

        .section .hook.cdfc, "ax", %progbits
        bl      edge_b                  @ at 0xCDFC, in 0xCD74, in place of: bl 0xCC38

@ As in midi_mod.s, in places of functions that nothing calls:
        .section .spare.43e8, "ax", %progbits

@ An edge of the encoder: r0 = the counter as the handler read it + 15, r1 = the
@ direction, r4 = TPM2. Keeps r0, r1 and r4-r7, and goes on to 0xCC38, which
@ returns to the handler.
        .type   edge_b, %function
        .thumb_func
edge_b:
        ldr     r3, [r4, #0x18]         @ C1V, the counter at the edge
        b       1f
        .size   edge_b, . - edge_b
        .type   edge_a, %function
        .thumb_func
edge_a:
        ldr     r3, [r4, #0x10]         @ C0V
1:      push    {r0, r5}
        ldr     r5, =SYSTICK
        ldr     r2, [r5, #8]
        ldr     r5, [r4, #4]            @ the counter now: since the handler set it to 0
        adds    r2, r2, r5
        subs    r0, #15
        subs    r0, r0, r3
        uxth    r0, r0                  @ from the edge until the handler read the counter
        adds    r2, r2, r0
        rsbs    r2, r2, #0              @ the edge's time, in bits 0-23
        lsls    r2, r2, #8
        orrs    r2, r1                  @ bits 8-31 the time, 0 the direction
        ldr     r5, =EDGES
        ldrb    r3, [r5]
        adds    r0, r3, #1
        strb    r0, [r5]                @ edge_in
        lsls    r3, r3, #27
        lsrs    r3, r3, #25
        adds    r5, r5, r3
        str     r2, [r5, #4]            @ edges[its value before, mod 32]
        pop     {r0, r5}
        ldr     r2, =EDGE
        bx      r2
        .p2align 2, 0
        .ltorg
        .size   edge_a, . - edge_a

        .section .spare.d448, "ax", %progbits

@ The next of the six rows of LEDs, four of the display's digits and two of the
@ buttons' LEDs. The firmware changes them in the main loop, in the first pass
@ after each 250 microseconds. A row was so lit for one pass or two, which showed
@ as a flicker the longer the control's passes were. The interrupt's times are
@ even. r0 is what 0x6180 counts down.
        .type   next_row, %function
        .thumb_func
next_row:
        push    {r3, r4, r5, lr}        @ as 0x4294, whose end pops them
        ldr     r3, =0x6180 + 1
        blx     r3
        ldr     r3, =0x41F0 + 1
        blx     r3                      @ the rows off,
        ldr     r3, =0x41DC + 1
        blx     r3                      @ and the segments
        ldr     r3, =SHOWN              @ 0x42EA loads DISPLAY
        ldr     r2, =0x42EC + 1
        bx      r2                      @ the next row on
        .size   next_row, . - next_row
        .p2align 2, 0
        .ltorg

        .section .spare.f078, "ax", %progbits

@ What the rows are to show, for next_row: a copy from the end of a pass of the
@ main loop, where the firmware itself lit them. In the middle of a pass the
@ display's memory can hold something for a moment that is not to be seen, such
@ as the menu's text, which menu_digits puts there before the countdown. r5 is
@ 0x20000B88 and stays so.
        .type   publish, %function
        .thumb_func
publish:
        movs    r0, #DISPLAY + 0x28 - 0x20000B88
        adds    r0, r5, r0
        ldr     r1, =SHOWN + 0x28
        ldrb    r3, [r0, #3]            @ the display's first digit,
        strb    r3, [r1, #3]
        ldr     r3, [r0, #4]            @ the other three and the first of the buttons' rows,
        str     r3, [r1, #4]
        ldrb    r3, [r0, #0x3E - 0x28]  @ and the second
        strb    r3, [r1, #0x3E - 0x28]
        bx      lr
        .size   publish, . - publish
        .p2align 2, 0
        .ltorg

        .section .spare.f7f4, "ax", %progbits

@ r0 = r0, but at most r1 and at least -r1.
        .global bounded
        .type   bounded, %function
        .thumb_func
bounded:
        cmp     r0, r1
        bgt     1f
        rsbs    r1, r1, #0
        cmp     r0, r1
        bge     2f
1:      movs    r0, r1
2:      bx      lr
        .size   bounded, . - bounded

@ r0 = 2^22 / r0, for r0 from 1952 on. The processor cannot divide, and the
@ library works out a quotient bit by bit, in some 150 cycles. For the control's
@ gains, which it needs at each of the encoder's edges, this is as good: r0 is
@ halved, and again until it is below 2048. There 2992 - r0, a line, is within
@ 8% of the quotient q = 2^21 / r0, and a step after Newton, 2q - r0 q^2 / 2^21,
@ leaves the square of that error, 0.6% at most. r3 counts the further halvings
@ from 255 on: a shift goes by the lowest byte.
        .global over
        .type   over, %function
        .thumb_func
over:
        movs    r3, #255
1:      lsrs    r0, r0, #1
        adds    r3, #1
        lsrs    r1, r0, #11
        bne     1b
        movs    r1, #2992 >> 4
        lsls    r1, r1, #4
        subs    r1, r1, r0
        muls    r0, r1, r0
        lsrs    r0, r0, #10
        muls    r0, r1, r0
        lsrs    r0, r0, #11
        lsls    r1, r1, #1
        subs    r0, r1, r0
        lsrs    r0, r3
        bx      lr
        .size   over, . - over
        .p2align 2, 0

        .section .spare.dc24, "ax", %progbits

@ What 0xAE10 does but for its first call, which switches the motor off: it sets
@ the control's state back. 0xAE10 begins with this push, and pops the same.
        .global idle_reset
        .type   idle_reset, %function
        .thumb_func
idle_reset:
        push    {r3, r4, r5, lr}
        ldr     r3, =0xAE16 + 1
        bx      r3
        .size   idle_reset, . - idle_reset

@ In place of the first of the three calls that set the phases while the motor
@ runs: when the control has set them, all three are left out.
        .type   run_sines, %function
        .thumb_func
run_sines:
        push    {r0-r3, r5, lr}
        movs    r0, #0
        bl      regulate
        movs    r5, r0
        pop     {r0-r3}
        bne     1f
        ldr     r5, =0xA480 + 1
        blx     r5
        pop     {r5, pc}                @ on with the second phase
1:      ldr     r5, =0xB072 + 1
        str     r5, [sp, #4]            @ after the third
        pop     {r5, pc}
        .size   run_sines, . - run_sines
        .p2align 2, 0
        .ltorg

        .section .patch, "ax", %progbits
        .p2align 2, 0

@ The rotor's angle, 0-399 to a period, where each of the six states of the three
@ Hall sensors (PTA13, 14 and 15 in bits 0-2) begins as the platter turns
@ forwards: the angles that the firmware sets TIMERS+0xA to at the sensors' edges
@ (0xA160). No sensors read 0 or 7.
        .global hall_angle
hall_angle:
        .hword  0, 200, 67, 133, 333, 267, 0, 0

@ How fast the platter turns in a calibration, by `run` in serve() (motor.c),
@ 2-17: the time between two of the encoder's edges in 512 clocks of the
@ processor, 10.7 microseconds. It turns forwards, but in reverse where bit 1 of
@ `run` is set. Each time within 1%, that is, from the last one back:
@ - 17 and 16, forwards, and 15, in reverse: 80 rpm, for the encoder's error;
@ - 14, in reverse, and 13, forwards: 16 2/3 rpm, for the motor's uneven pull,
@   which ends with the first stop;
@ - before the other stops: 12 33 1/3 rpm, 11 117 and 10 16 2/3 in reverse, 9
@   8 1/3 and 8 117, 7 8 1/3 and 6 33 1/3 in reverse, 5 16 2/3 and 4 45, 3
@   16 2/3 and 2 80 in reverse. So the slowest and the fastest speed come both
@   ways, and so do stops from below 25 rpm, for after so short a brake the
@   platter goes on differently.
        .global stop_periods
stop_periods:
        .byte   22, 105, 39, 105, 53, 211, 15, 211, 105, 15, 53, 105, 105, 22, 22, 22
