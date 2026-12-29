@ The functions of the RP-8000 MK2's firmware 1.13 that the patch calls, for its
@ assembly and its C. They are Thumb code: with a function's type and bit 0 set,
@ both linkers leave a bl to them as it is.

        .syntax unified
        .cpu    cortex-m0plus
        .thumb

        .macro  firmware name, address
        .global \name
        .type   \name, %function
        .set    \name, \address + 1
        .endm

        firmware UDIV, 0x2664           @ r0 = r0 / r1, unsigned (the library's, in the bootloader)

        firmware MIDI_OUT, 0x75F6       @ queues r0 = status << 8 | data 1 (the deck, 0-3, is added to the
                                        @ status), r1 = data 2 for USB MIDI
        firmware QUEUE, 0x80AC          @ queues a USB MIDI packet: r0 its header, r1 to r3 its three bytes
        firmware NOTE_OFF, 0x748C       @ the Note On with velocity 0 for entry r0 of the firmware's table of the
                                        @ notes it has sent and not yet ended (PKT+0x16 + 2 * r0), if it holds one
        firmware LED_UPDATE, 0x48D8     @ the LEDs, when PANEL20+2 bit 6 asks
        firmware LED_UPDATE_END, 0x4D84 @ in it, the end when the display has shown something else than the track's time,
                                        @ which it can show with Serato: the time is shown anew then even if it stands

        firmware SET_SPEED, 0xB44C      @ the target speed, the motor's period and the display, from the speed
                                        @ byte and the pitch fader
        firmware SET_STROBE, 0xB890     @ the strobe's rate
        firmware BRAKE_DIAL, 0xB31C     @ the brake time dial's handler
        firmware BRAKE_RAMP, 0xB2E0     @ the brake ramp's step
        firmware ADC_TASK, 0xB650       @ the dials and the fader, by their readings
        firmware BUTTON_TASK, 0xBEF0    @ what START/STOP, the speed buttons and the others by them do
        firmware SCALE, 0xB1AC          @ r0, a dial's reading, on a scale from 0 to r1

        firmware MOTOR_TASK, 0xAE6C     @ the motor's routine, what the bl at 0x61EA called
        firmware REGULATION, 0xAB48     @ in it, the regulation, which works out the command
        firmware DRIVE_LIMIT, 0xA2C4    @ the most that it gives a phase: r0, the torque limit, or less
        firmware BLOCKS, 0xA520         @ the phases of a start: full drive by the Hall sensors
        firmware BRAKE_TASK, 0xAD70     @ a pass of the brake
        firmware BRAKE_END, 0xAC8C      @ its end: the motor off, and the brake's flag cleared
        firmware MOTOR_OFF, 0xAE10      @ a pass with the platter stopped
        firmware RAMP, 0xC88C           @ a pass of the ramps: the brake time's, and option 8's start
        firmware EDGE, 0xCC38           @ an edge of the encoder: r0 the period, r1 1 forwards, 0 backwards

        firmware LOAD, 0x6590           @ loads the stored settings
        firmware DEFAULTS, 0x6544       @ those of a new turntable
        firmware PROGRAM, 0x1C74        @ programs the flash memory: r0 where to, r1 from where, r2 how many bytes
        firmware PADS_OFF, 0x6FA0       @ the pads' LEDs, all of them off
        firmware DIAL_END, 0xA052       @ the end of 0x921E, which does what the pads and the dial do
