@ The settings (settings.c), where the firmware calls them:
@ - 0x4C54, in the LED update (0x48D8), where it begins with what the display
@   shows: bl menu_text in place of adds r7, r4, #0; adds r7, #0x31.
@ - 0x53C8, there: bne 0x5440, a branch to the update's end, in place of bne
@   0x5442, its part for the display modes 10 to 17, which nothing sets. In that
@   part, from 0x5444 on, lie menu_digits (settings.c) and two small functions
@   of motor.c.
@ - 0x61E6, in the main loop: bl button_task in place of bl 0xBEF0, the button
@   task.
@ - 0x63C6, at power-on: bl load_options in place of bl 0x6590, which loads the
@   firmware's settings.
@ - 0x674E and 0x676C, where the firmware stores them (0x6674): bl store_options
@   in place of the second of two bl 0x1C74 for each of the two sectors at
@   0x1F800 and 0x1FC00. The firmware has erased the sector, and its settings end
@   at +0xE3.
@ - 0x89B4, in 0x894C: bl menu_colors in place of bl 0x732C, the pads' colors in
@   the options menu. Nothing else calls 0x732C, so menu_colors (settings.c) and
@   what the dial does here lie in its place.
@ - 0x9DDA, in 0x921E: bl menu_dial in place of adds r1, r0, #0; cmp r0, #0,
@   where the firmware asks whether the options menu is on. If it is, the
@   firmware drops what the dial has done. An interrupt counts the dial's steps.
@ - 0xBD3A, in 0xBBA4: bl reset_options in place of bl 0x6544, the settings of a
@   new turntable.

        .syntax unified
        .cpu    cortex-m0plus
        .thumb

        .section .hook.4c54, "ax", %progbits
        bl      menu_text               @ at 0x4C54, in place of: adds r7, r4, #0; adds r7, #0x31

        .section .hook.53c8, "ax", %progbits
        .equ    NO_MODE, . + 0x5440 - 0x53C8
        bne     NO_MODE                 @ at 0x53C8, in place of: bne 0x5442 (the display modes that nothing sets)

        .section .hook.61e6, "ax", %progbits
        bl      button_task             @ at 0x61E6, in the main loop, in place of: bl 0xBEF0 (the buttons)

        .section .hook.63c6, "ax", %progbits
        bl      load_options            @ at 0x63C6, in place of: bl 0x6590 (loads the settings)

        .section .hook.674e, "ax", %progbits
        bl      store_options           @ at 0x674E, in place of: bl 0x1C74 (programs the flash memory)

        .section .hook.676c, "ax", %progbits
        bl      store_options           @ at 0x676C, likewise

        .section .hook.89b4, "ax", %progbits
        bl      menu_colors             @ at 0x89B4, in place of: bl 0x732C (the menu's pads)

        .section .hook.9dda, "ax", %progbits
        bl      menu_dial               @ at 0x9DDA, in place of: adds r1, r0, #0; cmp r0, #0

        .section .hook.bd3a, "ax", %progbits
        bl      reset_options           @ at 0xBD3A, in place of: bl 0x6544 (the settings of a new turntable)

        .section .spare.dc24, "ax", %progbits

@ Where the LED update begins with the display: r7 = the display mode's address,
@ r4 being DISPLAY, as the two instructions the bl replaced set it. While the
@ mode is 0, the pitch or the track's time, menu_digits can show something else
@ instead, and the update goes on to its end. Keeps r4-r6, and in the other
@ modes r0-r2.
        .type   menu_text, %function
        .thumb_func
menu_text:
        adds    r7, r4, #0
        adds    r7, #0x31
        ldrb    r3, [r7]
        cmp     r3, #0
        bne     1f
        push    {r3, lr}
        subs    r0, r7, #0x31 - 0x2B    @ the digits,
        adds    r1, r4, #0
        subs    r1, #0x33
        ldrb    r1, [r1]                @ and 0x20000BE9, bit 0 the motor runs
        bl      menu_digits
        pop     {r1, r3}
        cmp     r0, #0
        beq     2f
        bl      LED_UPDATE_END          @ does not come back here
1:      bx      lr
2:      bx      r3
        .size   menu_text, . - menu_text

        .section .patch, "ax", %progbits

        .equ    OWN, 0x1FFFF400         @ struct own in settings.c: +0 the options, and of it
        .equ    NOW_LOCK, 5             @ the platter lock and
        .equ    NOW_START, 8            @ auto start as they are now, also by MIDI: 0, 32, 64 or 96, and 0 or 127;
        .equ    PAGE, 22                @ the menu's page;
        .equ    TEXT, 23                @ what the display shows for a while,
        .equ    TEXT_TIME, 24           @ and for how much longer, in 10 ms;
        .equ    KEYS, 27                @ not 0 while START/STOP is down that was pressed with SHIFT: 1, or 2 once
                                        @ the dial has been turned
        .equ    PRESSED, 0x20000BF1     @ bit 0 START/STOP was pressed; +1 bit 0 it is down
        .equ    SHIFT, 0x20000BCA       @ bit 2 SHIFT is down
        .equ    MENU, 0x20000532        @ bit 2 the options menu is on
        .equ    SHOWN, 0x20000C4C       @ +1 what the display shows, 5 the torque, 6 the brake time; +6, 16 bits, for
                                        @ how much longer, in 10 ms

@ In the main loop, in place of the button task: that, but a press of START/STOP
@ while SHIFT is down, outside the options menu, does not start or stop the
@ platter. It shows the platter lock, and until START/STOP comes up, the dial
@ changes that (menu_dial). If START/STOP comes up without that and while the
@ display still shows the lock, auto start changes. What only acts as a press, a
@ note 1 or a hand on the platter, does not count: START/STOP is not down then.
        .global button_task
        .type   button_task, %function
        .thumb_func
button_task:
        push    {r4, lr}
        ldr     r0, =OWN
        ldr     r3, =PRESSED
        ldrb    r1, [r0, #KEYS]
        ldrb    r2, [r3, #1]
        lsls    r2, r2, #31
        bne     1f
        strb    r2, [r0, #KEYS]         @ START/STOP is up:
        cmp     r1, #1
        bne     2f
        ldrb    r1, [r0, #TEXT_TIME]    @ it has just come up
        cmp     r1, #0
        beq     2f
        bl      next_start
        b       2f
1:      cmp     r1, #0
        bne     2f                      @ it is still down,
        ldrb    r4, [r3]
        lsrs    r4, r4, #1
        bcc     2f                      @ or not from a press just now,
        ldr     r2, =MENU
        ldrb    r2, [r2]
        lsls    r2, r2, #29
        bmi     2f                      @ or in the menu,
        subs    r3, #PRESSED - SHIFT
        ldrb    r2, [r3]
        lsls    r2, r2, #29
        bpl     2f                      @ or without SHIFT
        adds    r3, #PRESSED - SHIFT
        lsls    r4, r4, #1
        strb    r4, [r3]                @ the firmware is not to know of this press
        movs    r2, #1
        strb    r2, [r0, #KEYS]
        bl      next_lock               @ r1 = 0: shows it only
2:      bl      BUTTON_TASK
        pop     {r4, pc}
        .size   button_task, . - button_task

        .p2align 2, 0
        .ltorg

        .section .spare.732c, "ax", %progbits

@ The dial, before the firmware looks at it: r0 not 0 in the options menu, r5 + r6
@ where it is, 0x40 + its steps since it was last read. In the menu it turns the
@ page, and after a press of SHIFT + START/STOP it changes the platter lock.
@ Returns with Z clear then, for the firmware to set it back; or with Z set, r0 =
@ r1 = 0 and r2 as it was, for the firmware to do what it does with the dial. If
@ the dial has not been turned in the menu or after that press, it goes to the
@ end of 0x921E instead, so that a step that comes just then is not lost.
        .global menu_dial
        .type   menu_dial, %function
        .thumb_func
menu_dial:
        ldr     r3, =OWN
        ldrb    r1, [r3, #KEYS]
        orrs    r1, r0
        beq     2f
        ldrb    r1, [r6, r5]
        subs    r1, #0x40
        beq     3f
        cmp     r0, #0
        beq     4f
        mvns    r1, r1
        lsrs    r1, r1, #31             @ 1, or for back 0, the first page
        strb    r1, [r3, #PAGE]
        movs    r1, #0
        strb    r1, [r3, #TEXT_TIME]
        movs    r0, #1
2:      bx      lr
3:      bl      DIAL_END
4:      movs    r0, #2
        strb    r0, [r3, #KEYS]
        mov     r0, r3
        @ goes on with next_lock
        .size   menu_dial, . - menu_dial

@ The platter lock goes on by r1 strengths, after firm to off again, or back; 0
@ only shows it. r0 = OWN. Returns with Z clear.
        .global next_lock
        .type   next_lock, %function
        .thumb_func
next_lock:
        ldrb    r3, [r0, #NOW_LOCK]     @ from what MIDI has set, if it has
        lsrs    r3, r3, #5
        adds    r3, r3, r1
        movs    r2, #3
        ands    r3, r2
        cmp     r1, #0
        beq     1f
        ldrb    r1, [r0]
        bics    r1, r2
        orrs    r1, r3
        strb    r1, [r0]
1:      lsls    r1, r3, #5
        strb    r1, [r0, #NOW_LOCK]
        adds    r1, r3, #2              @ in menu_texts
        @ goes on with show
        .size   next_lock, . - next_lock

@ The display shows r1, one of menu_texts or a number above them, for 1.5 s. A
@ dial's value there ends, as the firmware's speed buttons end it. r0 = OWN.
@ Returns with Z clear.
        .global show
        .type   show, %function
        .thumb_func
show:
        strb    r1, [r0, #TEXT]
        ldr     r2, =SHOWN
        ldrb    r1, [r2, #1]
        subs    r1, #5
        cmp     r1, #1
        bhi     1f
        movs    r1, #0
        strb    r1, [r2, #1]
        strh    r1, [r2, #6]
1:      movs    r1, #150
        strb    r1, [r0, #TEXT_TIME]
        bx      lr
        .size   show, . - show

@ Auto start on, or off again. r0 = OWN.
        .global next_start
        .type   next_start, %function
        .thumb_func
next_start:
        ldrb    r1, [r0, #NOW_START]
        movs    r2, #127
        eors    r1, r2
        strb    r1, [r0, #NOW_START]
        lsrs    r1, r1, #6              @ 1 on, 0 off
        ldrb    r2, [r0]
        movs    r3, #4
        bics    r2, r3
        lsls    r3, r1, #2
        orrs    r2, r3
        strb    r2, [r0]
        adds    r1, r1, #6              @ in menu_texts
        b       show
        .size   next_start, . - next_start

        .p2align 2, 0
        .ltorg

        .section .patch, "ax", %progbits

@ What the display shows in place of the pitch, a byte for each of the four digits:
@ bit 0 the segment b, 1 g, 2 a, 3 c, 4 f, 5 the dot, 6 e, 7 d.
        .global menu_texts
menu_texts:
        .byte   0x00, 0x09, 0x02, 0xDF  @ " 1-8", the first page,
        .byte   0x9F, 0x02, 0x09, 0x8F  @ "9-13", the second,
        .byte   0xD0, 0xDD, 0x56, 0x56  @ "LOFF", the platter lock,
        .byte   0x9E, 0xDD, 0x56, 0xD2  @ "SOFt",
        .byte   0x5D, 0x0D, 0xD6, 0xCB  @ "MEd", the M being two digits,
        .byte   0x56, 0x50, 0x42, 0x00  @ "FIr ",
        .byte   0x5F, 0xDD, 0x56, 0x56  @ "AOFF", auto start,
        .byte   0x5F, 0x00, 0xDD, 0x4A  @ "A On",
        .byte   0xDD, 0x56, 0x56, 0x00  @ "OFF ", the other options,
        .byte   0xDD, 0x4A, 0x00, 0x00  @ "On  ",
        .byte   0xD4, 0x5F, 0xD0, 0x00  @ "CAL "
