# MIDI control for the Reloop RP-8000 MK2

A patch for firmware 1.13 of the Reloop RP-8000 MK2 turntable that lets MIDI
start and stop the platter, set its torque, brake time, speed and pitch and
choose the pitch fader's range, and that adds a fourth speed, 16⅔ rpm. The
turntable already sends note 1 when its START/STOP button is pressed. The
patched firmware also answers that note, takes the range as notes 3 to 5, the
two settings and the speed as Control Changes and the pitch as pitch bend, and
reports the settings and the speed:

| MIDI message on the deck's channel               | Effect                                                       |
|--------------------------------------------------|--------------------------------------------------------------|
| Note On, note 1, velocity 1-127                  | Starts the platter (nothing if it is running)                |
| Note On, note 1, velocity 0, or Note Off, note 1 | Stops the platter (nothing if it is stopped)                 |
| Note On, note 3, velocity 1-127                  | Sets the pitch fader's range to ±8%                          |
| Note On, note 4, velocity 1-127                  | Sets the pitch fader's range to ±16%                         |
| Note On, note 5, velocity 1-127                  | Sets the pitch fader's range to ±50%                         |
| Control Change 85, value 0-127                   | Sets the torque                                              |
| Control Change 86, value 0-127                   | Sets the brake time (0.0-6.0 s)                              |
| Control Change 87, any value                     | Asks for the torque, the brake time, the speed and the pitch |
| Control Change 88, value 0-127                   | Sets the speed: 0-31 16⅔, 32-63 33⅓, 64-95 45, 96-127 78 rpm |
| Pitch bend, value 0-16383                        | Sets the pitch: 8192-16383 up, 8191-0 down                   |

The turntable sends the torque as Control Change 85, the brake time as Control
Change 86 and the speed as Control Change 88 (0, 32, 64 or 96), on the same
channel. As before, it sends the pitch as pitch bend and the range as notes 8
to 10.

- The channel is the one the turntable uses for an external MIDI device on its
  deck: 12 for deck 1, 13 for deck 2, 14 for deck 3 and 15 for deck 4.
- Messages count whether they come from the computer's USB port or through
  TT LINK.

START/STOP:

- A request works like a press of START/STOP. The turntable reports the
  platter with the same note (velocity 127 when it starts, 0 when it stops),
  so its own messages played back to it change nothing.
- While START/STOP does not drive the motor, requests are ignored. The
  firmware reads this state from a hardware input, and the button then only
  sends note 1.

Torque and brake time:

- A value works like turning the dial to the matching position, from its left
  stop (0) to its right stop (127). For the torque the display shows 80 at the
  left stop and 100 at the right stop, which means no limit. For the brake it
  shows the brake time, 0.0 to 6.0 seconds, in 61 steps, so neighbouring
  values can give the same time. The turntable sets the motor, shows the value
  on its display and updates what it sends over MIDI for the dial, as when the
  dial is turned.
- The dial takes over again as soon as it is turned. Noise does not count: its
  reading has to move by more than 2 of 1023 steps, as the firmware's own
  filter requires.
- The turntable does not store either setting: at power-on the dials apply.

Speed:

- A value selects the speed of its quarter of the range, as the 33 and 45
  buttons select theirs: the turntable sets the motor, the display, the strobe
  and the brake ramp for the speed. A value for the speed the deck already has
  changes nothing.
- 78 rpm needs the turntable's setting that lets the two speed buttons
  together select 78. Without it, values 96-127 are ignored.
- Requests are ignored wherever the firmware ignores the speed buttons: in
  Platter Play, where the buttons bend the pitch; while START/STOP does not
  drive the motor; and while the firmware ignores every button (its display
  mode 3).

Range:

- A note selects its range as the 8% and 16% buttons do (the two together
  select ±50%): the turntable sets the target speed for the pitch fader's
  position, the motor and the display. A note for the range the deck already
  has changes nothing, and so do Note Off and velocity 0.
- Requests are ignored wherever the firmware ignores those buttons: in Platter
  Play, where they choose the scale; while START/STOP does not drive the
  motor; and in display mode 3.
- The turntable reports the speed with notes 3 to 5 on the same channel (Note
  On, velocity 127, for 33⅓, also at 16⅔, 45 or 78). Played back to it, that
  report sets the range, so leave notes 3 to 5 out of anything that echoes the
  turntable's messages back to it.

Pitch:

- A value takes the pitch fader's place until the fader moves: the turntable
  sets the target speed, the motor and the display from it, as from the
  fader. 8192 to 16383 raise the speed by 0 to the whole range (8, 16 or 50%),
  and 8191 down to 0 lower it by 0 to the whole range, so 8191 and 8192 are
  both 0%. A step is 1/8191 of the range, at most 0.006% (at ±50%).
- The value stays through changes of speed and range. As for the fader, the
  quartz lock (Pitch Reset) holds the speed at 0%, and in Platter Play the
  value sets the target speed but not the motor.
- Moving the fader ends the value, and the fader sets the pitch again. Noise
  does not count: as for the dials, a reading has to move by more than 2 of
  1023 steps.
- The turntable reports the value as its pitch bend, so its own report played
  back to it changes nothing. CC 87 has it sent again.
- The turntable does not store the value: at power-on the fader applies.

16⅔ rpm:

- With the setting that lets the two speed buttons select 78: pressing both
  selects 78, as before; pressing both again selects 16⅔, and once more 78
  again. The speed before either button went down decides, since the button
  pressed first selects its own speed for a moment. 33 or 45 alone selects
  that speed, as before.
- At 16⅔ the 33 and 45 LEDs blink together, 0.26 s on and 0.26 s off. At 78
  they are lit together.
- The pitch fader keeps its range (8, 16 or 50%), and the display shows the
  pitch as at 33⅓. At 0% the motor runs as at 33⅓ with the pitch at -50%,
  which the firmware is made for. With the pitch below 0% the platter turns
  more slowly still, down to 8⅓ rpm at -50%, where the firmware corrects the
  speed only weakly, so it may waver.
- The strobe flashes at 50 Hz instead of 100 Hz, so the row of dots that stands
  still at 33⅓ stands still at 16⅔. The flicker is easier to see at 50 Hz.
- The platter takes as long to start and to stop as at 33⅓.
- The firmware's own MIDI for the speed (notes 3 to 5) says 33⅓; CC 88 says
  16⅔.
- Platter Play plays an octave lower: its notes, from the pads or an external
  MIDI device, and its bends turn the platter at half the speed they give at
  33⅓, and the display shows them as at 33⅓. Its lowest note, and a
  continuous bend down to its limit, turn the platter at 8⅓ rpm.
- In Platter Play the 33 and 45 LEDs show its bends, as at the other speeds,
  and do not blink.

Reports:

- The turntable reports the torque, the brake time and the speed when each
  changes, by the dial, the buttons or MIDI, and all three after CC 87 and when
  a computer first connects after power-on. After plugging the USB cable in
  again, or after changing the deck number, send CC 87 to have all three sent.
  CC 87 also has the turntable send its pitch bend again.
- A report waits until the turntable has sent the MIDI messages it has queued,
  so a dial turned quickly reports its latest value rather than every step. A
  message that changes nothing sends nothing, so the turntable's reports
  played back to it cannot start a loop.

This project is not affiliated with or endorsed by Reloop. Installing modified
firmware is at your own risk.

## What you need

- The stock update file `RP8000mk2v113.bin` from Reloop, SHA-256
  `358140aa448d8f6bee4414fd455dd46b3107d282bb073d7455a4aa6ca4dbcd4a`. It is not
  part of this repository. The build reads it, replaces 68 of its bytes and
  writes 1385 bytes into flash that it leaves erased.
- CMake 3.20 or later (3.21 for the presets), and Ninja or Make.
- One Arm toolchain:
  - GNU: `arm-none-eabi-gcc` and its binutils, such as the `gcc-arm-none-eabi`
    package on Debian and Ubuntu, or the Arm GNU Toolchain;
  - LLVM: `clang`, `ld.lld` and `llvm-objcopy`.
- For the emulator test, which is optional: Python 3 and `qemu-system-arm`.

## Building

Put the stock file in this directory or the one above it, or give its path
with `-DSTOCK_FIRMWARE=`. With the presets:

```sh
cmake --preset gcc          # or: cmake --preset clang
cmake --build --preset gcc
ctest --preset gcc          # the emulator test, when Python 3 and QEMU were found
```

The update file is `build/gcc/RP8000mk2v113_midi-mod.bin`, or
`build/clang/...` for the clang preset.

Without the presets, use Ninja or a Makefile generator. The Visual Studio and
Xcode generators cannot use an Arm toolchain:

```sh
cmake -S . -B build -G Ninja -DCMAKE_TOOLCHAIN_FILE=cmake/toolchain-gcc.cmake
cmake --build build
```

| Setting (`-D`)                            | Meaning                                                                                                   |
|-------------------------------------------|-----------------------------------------------------------------------------------------------------------|
| `STOCK_FIRMWARE`                          | The stock update file (default: `RP8000mk2v113.bin` in this directory or the one above it)                |
| `ARM_TOOLCHAIN_DIR`, `LLVM_TOOLCHAIN_DIR` | The toolchain's `bin` directory, when it is not on `PATH`; also read from the environment                 |
| `CMAKE_ASM_COMPILER`                      | Another compiler driver, by a name on `PATH` or by its path, such as `arm-none-eabi-gcc-13.2.1` or `clang-18`; the toolchain files find its objcopy |
| `CMAKE_OBJCOPY`                           | Another objcopy                                                                                           |
| `QEMU_SYSTEM_ARM`                         | `qemu-system-arm` for the test, when it is not on `PATH`                                                  |
| `BUILD_TESTING`                           | `OFF` leaves the test out                                                                                 |

Another GNU-compatible toolchain works without a toolchain file. Set:

- `CMAKE_SYSTEM_NAME=Generic`;
- `CMAKE_ASM_COMPILER`, the compiler driver, which also links;
- `CMAKE_OBJCOPY`;
- for clang, also `CMAKE_ASM_FLAGS=--target=arm-none-eabi` and
  `CMAKE_EXE_LINKER_FLAGS=-fuse-ld=lld`.

Configuring checks that the toolchain can assemble and link for the
Cortex-M0+.

## What the build checks

- The stock file's SHA-256.
- That each hook replaces the code it was written for: fifteen `bl`
  instructions, each in place of 4 bytes of the firmware's code, and two
  words of one of its tables, listed with those bytes in
  `cmake/update_file.cmake`.
- That the patch lies in erased flash within the range the update programs,
  0x4000-0x12FFF.
- The checksum. The flash image's bytes sum to 0 mod 256, as in the stock file,
  and the byte after the patch's code is set to keep it so.
- The result, byte for byte: it must be the stock file with the hooks and the
  patch in place and nothing else changed.

Finally the build compares the result with the update file last tested on an
RP-8000 MK2 (`TESTED_SHA256` in `CMakeLists.txt`), and warns if they differ:
when the code has changed since, or a toolchain assembles it differently.

## Installing

The result is a complete update file in the format of Reloop's own. Install it
the way you would install the stock 1.13 update. It programs the same flash
range as the stock file, so to go back, install the stock file the same way.

## How it works

- `src/midi_mod.s` is the patch, at 0x10C00 in erased flash. Fifteen `bl`
  instructions in the firmware call it, each in place of 4 bytes of its code,
  and two entries of a table of the firmware's point to it.
  - The one at 0x8EA2, in the firmware's MIDI packet dispatcher, replaces two
    instructions and calls `midi_in`, which runs them first. `midi_in` looks
    for notes 1 and 3 to 5, Control Changes 85 to 88 and pitch bend on the
    deck's channel.
  - For note 1, when the platter is in the other state, it sets the panel's
    START/STOP press event, so the firmware's button task starts or stops the
    motor as it does for the button.
  - For CC 85 and 86, it writes the dial reading that gives the value where
    the firmware's filter leaves the dial's readings, and calls the dial's own
    handler. The handler sets the motor, the display and the firmware's MIDI
    for the dial, as when the dial is turned. The filter keeps the dial's own
    smoothed reading, so the dial takes over when that moves.
  - For CC 88, it sets the speed as the 33 and 45 buttons do, and calls the
    firmware's functions that they call after it: the target speed and the
    motor's period, the strobe, and the brake ramp.
  - For notes 3 to 5, it sets the range in the speed byte as the 8% and 16%
    buttons do, and calls the function they call after it, which works out the
    target speed, the motor's period and the display.
  - For pitch bend, it keeps the value in RAM and calls that function. The
    hook at 0xB57A, in it, where it has worked out the target speed from the
    pitch fader, takes the pitch bend's instead, and sets the pitch bend that
    the firmware reports to the value. Entries 2 and 3 of the ADC task's table
    of handlers, at 0x10A94, for the pitch fader's two halves, point to the
    patch's `fader_moved`, which ends the pitch bend when the fader moves and
    calls that function, as the firmware's handlers do.
  - The one at 0x61F2, in the main loop, calls `report_task` in place of the
    ADC task, which `report_task` calls first. It keeps the patch's speed
    state, then compares the dials' positions and the speed with the values
    last reported, and queues CC 85, 86 or 88 for one that changed when the
    USB-MIDI output queue is empty. It takes the torque's position from the
    value the firmware keeps for its own MIDI, and works out the brake's from
    the dial's reading, since the firmware's value for it is 0 when the dial
    last moved while the platter ran. CC 87, and the time before a computer
    connects, clear the values last reported.
  - 16⅔ is 33⅓ with the motor's periods doubled: the speed byte says 33⅓, and
    a bit of the patch's says 16⅔. The firmware works out each period it sets
    for the motor with a division: the target period from the pitch fader,
    each step of the ramps that start and stop the platter, and a Platter
    Play note's period. The hooks at 0xB582, 0xC73C and 0x5CCA, in place of
    those divisions, double the quotient, and the one at 0xC180, where
    START/STOP starts a ramp, keeps the doubling for the ramp after STOP.
    Platter Play's bends store periods worked out from the note's: the hooks
    at 0xBE90, 0xBECC and 0xBE00, in place of those stores, double them.
  - The hooks at 0xC35A and 0xC6B6, where the 45 and 33 buttons have set the
    speed, turn 78 into 16⅔ when the speed before the buttons went down was 78,
    and end 16⅔ otherwise.
  - The hook at 0x61DE, in the main loop, calls the firmware's LED update, then
    makes the 33 and 45 LEDs blink at 16⅔ outside Platter Play. The one at
    0x4A48, in the LED update, halves the period it compares for the Pitch
    Reset LED, and the one at 0xB8F8, in the strobe's function, sets the strobe
    to 50 Hz.
  - The patch keeps its state in seven bytes of RAM that the firmware never
    uses.
- `src/midi_mod.ld` links the patch alone at its addresses, followed by
  the checksum byte.
- `cmake/update_file.cmake` checks where the hooks and the patch go and works
  out the checksum byte. It writes the stock file in pieces around them, as
  assembly (`.incbin`). After the second link it checks the result.
- `src/update_file.ld` links the pieces, the hooks and the patch into the whole
  update file: the 0x30-byte header, then the 128 KiB flash image.
  `objcopy -O binary` writes it out.
- `cmake/toolchain-gcc.cmake` and `cmake/toolchain-clang.cmake` choose the
  toolchain. `CMakePresets.json` holds the presets.

## The emulator test

`test/` runs the firmware's own code, from the stock and from the patched
image, on QEMU's `mps2-an385` machine: the MIDI packet dispatcher, the filter
and handlers of the dials and of the pitch fader, the button task, the LED
update, the main loop's call at 0x61F2, and the functions the other hooks are
in. That board has a Cortex-M3, which runs the Cortex-M0+ code of the
turntable's microcontroller. It has no ADC, so in both images a stand-in
replaces the ADC task and counts its calls; nor the strobe's timer, so the
strobe's step runs with a stand-in for it.

A small harness (`harness.c`, `harness_asm.S`), built with the same toolchain,
feeds the firmware 564 USB-MIDI packets, button presses, dial and fader
readings and main loop calls in 1486 steps. After each step it reports the
firmware's state. Where the patched firmware is to do by MIDI what the stock
firmware does with the 33 and 45 buttons or the 8% and 16% buttons, the stock
firmware gets the press of the buttons; where it takes the pitch from a pitch
bend, both get the pitch fader's readings at a position that gives the same
target speed, and the stock firmware works out the speed from them.
`run_tests.py` checks every step against a model of each firmware:

- start and stop requests on each deck's channel;
- torque and brake time across their range: the dial readings written, the
  motor's torque limit, brake time and ramp, the display and its timeout, and
  the values the firmware sends for the dials;
- the dials taking over again, values set while the firmware's startup timer
  runs, and the 33/45 buttons, which apply the brake time again;
- the speed by CC 88, against the stock firmware's buttons, and where it is
  ignored;
- 78 and 16⅔ by the two speed buttons, pressed together or one after the
  other;
- at 16⅔: the target period and the ramps' periods, twice the stock
  firmware's at 33⅓, and the motor's drive that the firmware works out from
  the period; the blinking LEDs and the Pitch Reset LED; the strobe's rate;
  Platter Play's notes and bends, an octave below 33⅓'s;
- the range by notes 3 to 5, against the stock firmware's 8% and 16% buttons,
  and where it is ignored;
- the pitch by pitch bend in each range, against the stock firmware's pitch
  fader: the target speed, the motor's period, the pitch bend reported, the
  quartz lock, Platter Play, changes of range and speed, the fader taking
  over and the startup timer; and in the patched firmware alone, the value
  in each direction at ±8% that rounds down from just under half a step,
  whose target speed the fader cannot give;
- the reports: none before a computer connects, all three when it connects and
  after CC 87, each one when it changes, none while the output queue is busy,
  and the queue wrapping round;
- what has to be ignored: other channels, notes, controllers, message types
  and USB-MIDI cables, and pitch bends equal to the one the turntable reports;
- requests while START/STOP does not drive the motor;
- registers the patch has to preserve;
- the rest of the patched firmware's RAM, which has to match the stock
  firmware's at every step but the two for those values.
