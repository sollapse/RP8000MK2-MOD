@ The settings (settings.c), where the firmware calls them:
@ - 0x4C54, in the LED update (0x48D8), where it begins with what the display
@   shows: bl menu_text in place of adds r7, r4, #0; adds r7, #0x31.
@ - 0x53C8, there: bne 0x5440, a branch to the update's end, in place of bne
@   0x5442, its part for the display modes 10 to 17, which nothing sets. In that
@   part, from 0x5444 on, lies menu_digits (settings.c).
@ - 0x63C6, at power-on: bl load_options in place of bl 0x6590, which loads the
@   firmware's settings.
@ - 0x674E and 0x676C, where the firmware stores them (0x6674): bl store_options
@   in place of the second of two bl 0x1C74 for each of the two sectors at
@   0x1F800 and 0x1FC00. The firmware has erased the sector, and its settings end
@   at +0xE3.
@ - 0x89B4, in 0x894C: bl menu_colors in place of bl 0x732C, the pads' colors in
@   the options menu.
@ - 0x9DE0, in 0x921E: bl menu_dial in place of movs r3, #0x40; strb r3, [r6,
@   r5], where the options menu drops what the dial has done. An interrupt counts
@   the dial's steps.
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

        .section .hook.63c6, "ax", %progbits
        bl      load_options            @ at 0x63C6, in place of: bl 0x6590 (loads the settings)

        .section .hook.674e, "ax", %progbits
        bl      store_options           @ at 0x674E, in place of: bl 0x1C74 (programs the flash memory)

        .section .hook.676c, "ax", %progbits
        bl      store_options           @ at 0x676C, likewise

        .section .hook.89b4, "ax", %progbits
        bl      menu_colors             @ at 0x89B4, in place of: bl 0x732C (the menu's pads)

        .section .hook.9de0, "ax", %progbits
        bl      menu_dial               @ at 0x9DE0, in place of: movs r3, #0x40; strb r3, [r6, r5]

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

@ What the display shows in place of the pitch, a byte for each of the four digits:
@ bit 0 the segment b, 1 g, 2 a, 3 c, 4 f, 5 the dot, 6 e, 7 d.
        .global menu_texts
menu_texts:
        .byte   0x00, 0x09, 0x02, 0xDF  @ " 1-8", the first page,
        .byte   0x9F, 0x02, 0x09, 0x8F  @ "9-13", the second,
        .byte   0xDD, 0x56, 0x56, 0x00  @ "OFF ",
        .byte   0x9E, 0xDD, 0x56, 0xD2  @ "SOFt", the lock,
        .byte   0x5D, 0x0D, 0xD6, 0xCB  @ "MEd", the M being two digits,
        .byte   0x56, 0x50, 0x42, 0x00  @ "FIr ",
        .byte   0xDD, 0x4A, 0x00, 0x00  @ "On  ",
        .byte   0xD4, 0x5F, 0xD0, 0x00  @ "CAL "
