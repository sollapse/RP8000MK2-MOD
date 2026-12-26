# MIDI control for the Reloop RP-8000 MK2

A patch for firmware 1.13 of the Reloop RP-8000 MK2 turntable. It lets MIDI
start and stop the platter and set the torque, the brake time, the speed, the
pitch fader's range and the pitch; the turntable reports these back over MIDI.
It also adds a fourth speed, 16⅔ rpm, and a SysEx message that sets a pad's
color from its red, green and blue, in 128 steps each.

This project is not affiliated with or endorsed by Reloop. Installing modified
firmware is at your own risk.

## MIDI

Every message is on the deck's channel, the one the Platter Play manual gives
an external MIDI device: 12 for deck 1, 13 for deck 2, 14 for deck 3 and 15 for
deck 4. Only Platter Play and the pads' colors, at the end of this section,
differ. Messages work from the computer's USB port and through TT LINK alike.

What the turntable takes:

| MIDI message                                     | Effect                                                       |
|--------------------------------------------------|--------------------------------------------------------------|
| Note On, note 1, velocity 1-127                  | Starts the platter                                           |
| Note On, note 1, velocity 0, or Note Off, note 1 | Stops the platter                                            |
| Note On, note 8, velocity 1-127                  | Sets the pitch fader's range to ±8%                          |
| Note On, note 9, velocity 1-127                  | Sets the pitch fader's range to ±16%                         |
| Note On, note 10, velocity 1-127                 | Sets the pitch fader's range to ±50%                         |
| Control Change 85, value 0-127                   | Sets the torque                                              |
| Control Change 86, value 0-127                   | Sets the brake time (0.0-6.0 s)                              |
| Control Change 87, any value                     | Asks for the torque, the brake time, the speed and the pitch |
| Control Change 88, value 0-127                   | Sets the speed: 0-31 16⅔, 32-63 33⅓, 64-95 45, 96-127 78 rpm |
| Pitch bend, value 0-16383                        | Sets the pitch: 8192-16383 up, 8191-0 down                   |

What it sends:

| MIDI message                           | Meaning                                                    |
|----------------------------------------|------------------------------------------------------------|
| Note On, note 1, velocity 127 or 0     | The platter has started or stopped                         |
| Note On, note 3, 4 or 5, velocity 127  | The speed: 33⅓, 45 or 78 rpm                               |
| Note On, note 3, velocity 63           | The speed: 16⅔ rpm                                         |
| Note On, note 8, 9 or 10, velocity 127 | The pitch fader's range: ±8%, ±16% or ±50%                 |
| Control Change 85 and 86               | The torque and the brake time, 0-127 as above              |
| Control Change 88                      | The speed: 0 for 16⅔, 32 for 33⅓, 64 for 45, 96 for 78 rpm |
| Pitch bend                             | The pitch                                                  |

- The stock firmware already sends the notes and the pitch bend. The patch
  adds the Control Changes and velocity 63 for 16⅔.
- When the speed or the range changes, the turntable sends the old note with
  velocity 0, then the new note. Between 33⅓ and 16⅔ that is note 3 both
  times, with the new velocity.
- The turntable sends CC 85, 86 or 88 when the value changes, whether by the
  dial, the buttons or MIDI. It sends all three when a computer connects and
  after CC 87. Send CC 87 after changing the deck number, or if they do not
  arrive after you plug the USB cable in again. CC 87 also has the turntable
  send its pitch bend again.
- A report waits until the messages already queued have gone out, so a dial
  turned quickly reports its latest value rather than every step.
- Played back to the turntable, its own messages ask for what it already has
  and change nothing, so echoing them cannot start a loop.

The stock firmware already takes notes for Platter Play and for the pads'
colors, on channel 6 for deck 1, 7 for deck 2, 8 for deck 3 and 9 for deck 4.
For the colors the patch adds a SysEx message.

### Platter Play

This is note 127:

| MIDI message            | Sent to the turntable  | Sent by the turntable    |
|-------------------------|------------------------|--------------------------|
| Note On, velocity 1-127 | Turns Platter Play on  | Platter Play has started |
| Note On, velocity 0     | Turns Platter Play off | Platter Play has ended   |

- To turn it off, send Note On with velocity 0. The firmware ignores a Note Off
  message for this note.
- The turntable sends the note whether the buttons or MIDI start or end Platter
  Play, with velocity 127 for the start.

### Pad colors

Each pad has a note for its color in each pad mode (in brackets, the notes in
hex):

| Pad mode                              | Pads 1-8                  | Pads 1-8 while SHIFT is held                                       |
|---------------------------------------|---------------------------|--------------------------------------------------------------------|
| CUE or SAMPLER, first or second layer | Notes 20-27 (`14`-`1B`)   | Notes 28-35 (`1C`-`23`)                                            |
| LOOP, any layer                       | Notes 20-27 (`14`-`1B`)   | Notes 40, 41, 30-33, 42 and 43 (`28`, `29`, `1E`-`21`, `2A`, `2B`) |
| USER, selected with SHIFT + CUE       | Notes 93-100 (`5D`-`64`)  | Notes 101-108 (`65`-`6C`)                                          |
| USER, selected with SHIFT + SAMPLER   | Notes 109-116 (`6D`-`74`) | Notes 117-124 (`75`-`7C`)                                          |

Two messages set the color: a SysEx message with a value each for red, green
and blue, or a Note On whose velocity mixes them, as in the stock firmware. The
last one sent counts.

The SysEx message is these nine bytes, in hex:

```text
F0 7D 01 <deck> <note> <red> <green> <blue> F7
```

- The deck is `01` to `04`; the message has no channel.
- Red, green and blue go from `00` (0, off) to `7F` (127, full). Every value is
  a step of its own.
- `F0 7D 01 01 14 7F 29 00 F7`, for example, makes pad 1 of deck 1 orange: red
  127, green 41 and blue 0.
- The turntable ignores a message of another length, or with another deck or
  note.

The velocity of a Note On has four levels of each color: 0 is off, 1 about a
third, 2 about two thirds and 3 full.

```text
velocity = 16 × red + 4 × green + blue
```

For orange, for example, mix full red with a little green: red 3, green 1 and
blue 0 give 16 × 3 + 4 × 1 + 0 = 52. Note On, channel 6, note 20, velocity 52
(`95 14 34` in hex) then makes pad 1 of deck 1 orange. Some other mixes, with
the same colors for the SysEx message, where `29`, `52` and `7F` are as bright
as levels 1, 2 and 3:

| Color  | Red | Green | Blue | Velocity | SysEx red, green, blue |
|--------|-----|-------|------|----------|------------------------|
| Red    | 3   | 0     | 0    | 48       | `7F 00 00`             |
| Yellow | 3   | 3     | 0    | 60       | `7F 7F 00`             |
| Green  | 0   | 3     | 0    | 12       | `00 7F 00`             |
| Cyan   | 0   | 3     | 3    | 15       | `00 7F 7F`             |
| Blue   | 0   | 0     | 3    | 3        | `00 00 7F`             |
| Purple | 2   | 0     | 3    | 35       | `52 00 7F`             |
| Pink   | 3   | 1     | 2    | 54       | `7F 29 52`             |
| White  | 3   | 3     | 3    | 63       | `7F 7F 7F`             |

- Add 64 to the velocity for the same color at about a tenth of the brightness:
  116 is a dim orange.
- Velocity 0 turns the pad off. The firmware ignores a Note Off message for
  these notes.
- In the USER modes three velocities differ: 52 gives the dim orange, 116 a dim
  white and 127 the full orange.

For both messages:

- The pads show these colors while a computer is connected and Platter Play is
  off. DJ software that sets the pads' colors itself, as Serato DJ Pro does,
  overwrites them.
- The LED brightness set in the turntable's LED CHECK applies, except to
  velocities 64-127.
- The colors are not stored: send them again after switching the turntable off
  or disconnecting the computer.

## Using the controls

START/STOP:

- Note 1 works like a press of the START/STOP button.

Torque and brake time:

- A value works like turning the dial to the matching position, from its left
  stop (0) to its right stop (127): the turntable sets the motor and the
  display as it does for the dial. For the torque the display shows 80 at the
  left stop and 100 at the right stop, which means no limit. The brake time
  runs from 0.0 to 6.0 seconds in 61 steps, so neighbouring values can give the
  same time.
- Turning the dial takes over again. Noise does not count: the dial's reading
  has to move by more than 2 of 1023 steps, as the firmware's own filter
  requires.
- Neither setting is stored: at power-on the dials apply.

Speed:

- A value selects the speed of its quarter of the range, as the 33 and 45
  buttons do: the turntable sets the motor, the display, the strobe and the
  brake ramp for the speed.
- 78 rpm needs the turntable's setting that lets the two speed buttons together
  select 78. Without it, values 96-127 are ignored.

Pitch range:

- A note selects its range as the 8% and 16% buttons do (the two together
  select ±50%): the turntable works out the speed for the pitch fader's
  position in the new range, and sets the motor and the display. Note Off and
  velocity 0 do nothing.

Pitch:

- A value takes the pitch fader's place until the fader moves: the turntable
  sets the speed, the motor and the display from it, as from the fader. 8192
  to 16383 raise the speed by 0 to the whole range (8, 16 or 50%), and 8191
  down to 0 lower it by 0 to the whole range, so 8191 and 8192 are both 0%. A
  step is 1/8191 of the range, at most 0.006% (at ±50%).
- The value stays through changes of speed and range. As with the fader, the
  quartz lock (Pitch Reset) holds the speed at 0%, and in Platter Play the
  value sets the target speed but not the motor.
- Moving the fader ends the value, with the same allowance for noise as the
  dials.
- The value is not stored: at power-on the fader applies.

When a request does nothing:

- A request for what the deck already has changes nothing.
- While START/STOP does not drive the motor, start, stop, speed and range
  requests are ignored. The firmware reads this state from a hardware input,
  and the button then only sends note 1.
- Speed and range requests are also ignored in Platter Play, where the speed
  buttons bend the pitch and the range buttons choose the scale, and while the
  firmware ignores every button (its display mode 3).

## 16⅔ rpm

- CC 88 selects it, and so do the speed buttons when the setting that lets
  them select 78 is on: pressing both selects 78, as before; pressing both
  again selects 16⅔, and once more 78 again. The speed before either button
  went down decides, since the button pressed first selects its own speed for
  a moment. 33 or 45 alone selects that speed, as before.
- The 33 and 45 LEDs blink together, 0.26 s on and 0.26 s off (at 78 they are
  lit together). In Platter Play they show its bends, as at the other speeds,
  and do not blink.
- The pitch fader keeps its range (8, 16 or 50%), and the display shows the
  pitch as at 33⅓. At 0% the motor runs as at 33⅓ with the pitch at -50%,
  which the firmware is made for. Below 0% the platter turns more slowly
  still, down to 8⅓ rpm at -50%, where the firmware corrects the speed only
  weakly, so it may waver.
- The strobe flashes at 50 Hz instead of 100 Hz, so the row of dots that stands
  still at 33⅓ stands still at 16⅔. The flicker is easier to see at 50 Hz.
- The platter takes as long to start and to stop as at 33⅓.
- Platter Play plays an octave lower: its notes, from the pads or an external
  MIDI device, and its bends turn the platter at half the speed they give at
  33⅓, and the display shows them as at 33⅓. Its lowest note, and a
  continuous bend down to its limit, turn the platter at 8⅓ rpm.

## What you need

- The stock update file `RP8000mk2v113.bin` from Reloop, SHA-256
  `358140aa448d8f6bee4414fd455dd46b3107d282bb073d7455a4aa6ca4dbcd4a`. It is not
  part of this repository. The build overwrites 98 of its bytes and adds the
  patch, 1825 bytes, in flash that the stock file leaves erased.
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
- That each hook replaces the code it was written for: the 4 bytes of the
  firmware's code at each of the twenty-two calls, one instruction, and two
  words of a table, all listed in `cmake/update_file.cmake`.
- That the patch lies in erased flash within the range the update programs,
  0x4000-0x12FFF.
- The checksum: the flash image's bytes sum to 0 mod 256, as in the stock file.
  The byte after the patch's code is set to keep it so.
- The result, byte for byte: the stock file with the hooks and the patch in
  place and nothing else changed.

Finally the build compares the result with the update file last tested on an
RP-8000 MK2 (`TESTED_SHA256` in `CMakeLists.txt`) and warns if they differ,
which they do when the code has changed since or a toolchain assembles it
differently.

## Installing

The result is a complete update file in the format of Reloop's own. Install it
the way you would install the stock 1.13 update. It programs the same flash
range as the stock file, so to go back, install the stock file the same way.

## How it works

`src/midi_mod.s` is the patch, at 0x10C00 in flash that the stock file leaves
erased. The firmware reaches it through twenty-two `bl` instructions, each
written over 4 bytes of its code, and through two entries of one of its
tables. One more of its instructions gets another value. The patch keeps its
state in seven bytes of RAM that the firmware never uses, and part of the
pads' colors in places of the firmware's color table that it only clears.

MIDI input:

- The hook at 0x8EA2, in the firmware's MIDI packet dispatcher, replaces two
  instructions and calls `midi_in`, which runs them first. `midi_in` then looks
  for notes 1 and 8 to 10, Control Changes 85 to 88 and pitch bend on the
  deck's channel, and for the last packet of the SysEx message.
- Note 1: when the platter is in the other state, it sets the panel's
  START/STOP press event, so the firmware's button task starts or stops the
  motor as it does for the button.
- CC 85 and 86: it writes the dial reading that gives the value where the
  firmware's filter leaves the dial's readings, and calls the dial's own
  handler, which sets the motor, the display and the firmware's MIDI for the
  dial. The filter keeps the dial's own smoothed reading, so the dial takes
  over when that moves.
- CC 88: it sets the speed as the 33 and 45 buttons do, and calls the
  functions they call after it: the target speed and the motor's period, the
  strobe, and the brake ramp.
- Notes 8 to 10: it sets the range in the speed byte as the 8% and 16% buttons
  do, and calls the function they call after it, 0xB44C, which works out the
  target speed, the motor's period and the display.
- Pitch bend: it keeps the value in RAM and calls 0xB44C. The hook at 0xB57A,
  where 0xB44C has worked out the target speed from the pitch fader, takes the
  pitch bend's instead and sets the pitch bend that the firmware reports to
  the value. Entries 2 and 3 of the ADC task's table of handlers, at 0x10A94,
  for the pitch fader's two halves, point to `fader_moved`, which ends the
  pitch bend when the fader moves and then calls 0xB44C, as the firmware's
  handlers do.
- SysEx message: the firmware has collected its first six bytes by the time its
  last packet comes. `midi_in` checks them and stores the color. Red takes the
  place where the firmware keeps the velocity of the pad's Note On, and has bit
  7 set, which no velocity has; green and blue go to two places that the
  firmware only clears.

Pad colors:

- The firmware works out one pad's levels of red, green and blue at a time from
  its velocity (0x5FD8). The hook at 0x604A, where it reads the velocity, calls
  `pad_color`. For a color of the SysEx message, `pad_color` sets the pad's
  levels itself, 0 to 127 at the brightness set in the LED CHECK; a level that
  is not 0 stays at least 1. For a velocity the firmware goes on as before.
- A second microcontroller drives the lights of the pads and of the pad mode
  buttons. The firmware tells it the highest level with a command at power-on:
  31, which the patch makes 127 (at 0x5648).
- The firmware's own colors and lights keep their brightness: the hook at
  0x563C, where a level goes out to that controller, turns the firmware's 0 to
  31 into 0 to 127 and passes on the levels of the SysEx message's colors as
  they are. It knows those by bit 7, which the firmware sets in its dim colors
  too, to leave the brightness out. So the hooks at 0x6076, 0x6090 and 0x609E,
  where the firmware works out a dim color, already turn its levels, 0 to 3,
  into 0 to 12.
- The firmware sends the command only once, less than a millisecond after
  power-on, and does not repeat it if the controller misses it. The hook at
  0x61DE, in the main loop, has it sent again every 64 ms for the first 1.5
  seconds.

Reports:

- The hook at 0x61F2, in the main loop, calls `report_task` in place of the
  ADC task, which `report_task` calls first. It keeps the patch's speed state,
  then compares the dials' positions and the speed with the values last
  reported, and queues CC 85, 86 or 88 for one that changed when the USB-MIDI
  output queue is empty. It takes the torque's position from the value the
  firmware keeps for its own MIDI, and works out the brake's from the dial's
  reading, since the firmware's value for it is 0 when the dial last moved
  while the platter ran. CC 87, and the time before a computer connects, clear
  the values last reported.
- The hooks at 0x7812 and 0x7840, in the firmware's report of the speed
  (0x761C), send note 3 with velocity 63 at 16⅔, where the firmware sends 127.
  A change between 33⅓ and 16⅔ leaves the speed byte as it was, so the
  firmware would send nothing: the hooks end note 3 and have the report send
  it again.

16⅔ rpm:

- 16⅔ is 33⅓ with the motor's periods doubled: the speed byte says 33⅓, and a
  bit of the patch's says 16⅔. The firmware works out each period it sets for
  the motor with a division: the target period from the pitch fader, each
  step of the ramps that start and stop the platter, and a Platter Play note's
  period. The hooks at 0xB582, 0xC73C and 0x5CCA, in place of those divisions,
  double the quotient, and the one at 0xC180, where START/STOP starts a ramp,
  keeps the doubling for the ramp after STOP. Platter Play's bends store
  periods worked out from the note's: the hooks at 0xBE90, 0xBECC and 0xBE00,
  in place of those stores, double them.
- The hooks at 0xC35A and 0xC6B6, where the 45 and 33 buttons have set the
  speed, turn 78 into 16⅔ when the speed before the buttons went down was 78,
  and end 16⅔ otherwise.
- The hook at 0x61DE also calls the firmware's LED update, then makes the 33
  and 45 LEDs blink at 16⅔ outside Platter Play. The one at
  0x4A48, in the LED update, halves the period it compares for the Pitch
  Reset LED, and the one at 0xB8F8, in the strobe's function, sets the strobe
  to 50 Hz.

The other files:

- `src/midi_mod.ld` links the patch alone at its addresses, followed by the
  checksum byte.
- `cmake/update_file.cmake` checks where the hooks and the patch go, works out
  the checksum byte, and writes the stock file in pieces around them, as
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
update, the refresh of the pads, the main loop's call at 0x61F2, and the
functions the other hooks are in. That board's Cortex-M3 runs the Cortex-M0+
code of the turntable's microcontroller. It has neither an ADC nor the strobe's
timer, so in both images one stand-in takes the ADC task's place and only
counts its calls, and another takes the strobe timer's.

A small harness (`harness.c`, `harness_asm.S`), built with the same toolchain,
feeds the firmware 2080 USB-MIDI packets, button presses, dial and fader
readings and main loop calls in 2827 steps, and reports the firmware's state
after each. Where the patched firmware does by MIDI what the stock firmware
does with the 33 and 45 buttons or the 8% and 16% buttons, the stock firmware
gets the press of the buttons. Where the patched firmware takes the pitch from
a pitch bend, both get the pitch fader's readings at a position that gives the
same target speed, and the stock firmware works out the speed from them.
`run_tests.py` checks every step against a model of each firmware:

- start and stop requests on each deck's channel;
- torque and brake time across their range: the dial readings written, the
  motor's torque limit, brake time and ramp, the display and its timeout, and
  the values the firmware sends for the dials;
- the dials taking over again, values set while the firmware's startup timer
  runs, and the 33 and 45 buttons, which apply the brake time again;
- the speed by CC 88, against the stock firmware's buttons, and where it is
  ignored;
- 78 and 16⅔ by the two speed buttons, pressed together or one after the
  other;
- at 16⅔: the target period and the ramps' periods, twice the stock
  firmware's at 33⅓, and the motor's drive that the firmware works out from
  the period; the blinking LEDs and the Pitch Reset LED; the strobe's rate;
  Platter Play's notes and bends, an octave below 33⅓'s;
- the range by notes 8 to 10, against the stock firmware's 8% and 16% buttons,
  and where it is ignored;
- the pitch by pitch bend in each range, against the stock firmware's pitch
  fader: the target speed, the motor's period, the pitch bend reported, the
  quartz lock, Platter Play, changes of range and speed, the fader taking
  over and the startup timer; and, in the patched firmware alone, the value
  in each direction at ±8% that rounds down from just under half a step,
  whose target speed the fader cannot give;
- the pads' colors by the SysEx message and by Note On, and what the firmware
  then sends to the pads: every value of each color, every velocity, every note
  on all four decks and in every pad mode, with and without SHIFT, every
  setting of the brightness, the message and Note On replacing each other,
  other packets between the message's own, and the colors cleared when the
  computer disconnects;
- the lights of the pad mode buttons and the LED CHECK, as bright as in the
  stock firmware, and the command with the highest level, repeated at power-on
  only;
- the reports: none before a computer connects, all three when it connects and
  after CC 87, each one when it changes, none while the output queue is busy,
  and the queue wrapping round;
- the firmware's report of the speed: note 3's velocity at 33⅓ and 16⅔, and
  note 3 sent again between them, after note 1, with the reports off and on
  again, and on another deck;
- what has to be ignored: other channels, notes, controllers, message types,
  SysEx messages and USB-MIDI cables, and pitch bends equal to the one the
  turntable reports;
- requests while START/STOP does not drive the motor;
- registers the patch has to preserve;
- the rest of the patched firmware's RAM, which has to match the stock
  firmware's at every step except the two with those rounded-down values.
