# MIDI control for the Reloop RP-8000 MK2

A patch for firmware 1.13 of the Reloop RP-8000 MK2 turntable that lets MIDI
start and stop the platter and set its torque and brake time. The turntable
already sends note 1 when its START/STOP button is pressed. The patched
firmware also answers that note, takes the two settings as Control Changes and
reports them:

| MIDI message on the deck's channel                 | Effect                                                |
|----------------------------------------------------|-------------------------------------------------------|
| Note On, note 1, velocity 1-127                    | Starts the platter (nothing if it is running)         |
| Note On, note 1, velocity 0, or Note Off, note 1   | Stops the platter (nothing if it is stopped)          |
| Control Change 85, value 0-127                     | Sets the torque                                       |
| Control Change 86, value 0-127                     | Sets the brake time (0.0-6.0 s)                       |
| Control Change 87, any value                       | Asks for the torque and the brake time                |

The turntable sends the torque as Control Change 85 and the brake time as
Control Change 86, on the same channel and with the same values.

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
- The turntable reports each setting when it changes, by the dial or by MIDI,
  and both after CC 87 and when a computer first connects after power-on.
  After plugging the USB cable in again, or after changing the deck number,
  send CC 87 to have both sent.
- A report waits until the turntable has sent the MIDI messages it has queued,
  so a dial turned quickly reports its latest value rather than every step. A
  message that changes nothing sends nothing, so the turntable's reports
  played back to it cannot start a loop.

This project is not affiliated with or endorsed by Reloop. Installing modified
firmware is at your own risk.

## What you need

- The stock update file `RP8000mk2v113.bin` from Reloop, SHA-256
  `358140aa448d8f6bee4414fd455dd46b3107d282bb073d7455a4aa6ca4dbcd4a`. It is not
  part of this repository. The build reads it, replaces 8 of its bytes and
  writes 325 bytes into flash that it leaves erased.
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
- That each hook replaces the instructions it was written for: a `bl` in the
  main loop at 0x61F2, and two instructions of the MIDI packet dispatcher at
  0x8EA2.
- That the patch lies in erased flash within the range the update programs,
  0x4000-0x12FFF.
- The checksum. The flash image's bytes sum to 0 mod 256, as in the stock file,
  and the byte after the patch's code is set to keep it so.
- The result, byte for byte: it must be the stock file with the hooks and the
  patch in place and nothing else changed.

Finally the build says whether the result is the update file that was tested
on an RP-8000 MK2 (SHA-256
`5e34d1b8eb9d0166b617ed5fbb7a82ca3273b9dd522843315a4e0994570b9995`), and warns
if it is not. GCC 13.2 with binutils 2.42 and LLVM 21 both build exactly that
file.

## Installing

The result is a complete update file in the format of Reloop's own. Install it
the way you would install the stock 1.13 update. It programs the same flash
range as the stock file, so to go back, install the stock file the same way.

## How it works

- `src/midi_mod.s` is the patch, at 0x10C00 in erased flash. Two `bl`
  instructions in the firmware call it.
  - The one at 0x8EA2, in the firmware's MIDI packet dispatcher, replaces two
    instructions and calls `midi_in`, which runs them first. `midi_in` looks
    for note 1 and Control Changes 85 to 87 on the deck's channel.
  - For note 1, when the platter is in the other state, it sets the panel's
    START/STOP press event, so the firmware's button task starts or stops the
    motor as it does for the button.
  - For CC 85 and 86, it writes the dial reading that gives the value where
    the firmware's filter leaves the dial's readings, and calls the dial's own
    handler. The handler sets the motor, the display and the firmware's MIDI
    for the dial, as when the dial is turned. The filter keeps the dial's own
    smoothed reading, so the dial takes over when that moves.
  - The one at 0x61F2, in the main loop, calls `report_task` in place of the
    ADC task, which `report_task` calls first. It compares the dials'
    positions with the values last reported, kept in two bytes of RAM that
    the firmware never uses, and queues CC 85 or 86 for one that changed when
    the USB-MIDI output queue is empty. It takes the torque's position from
    the value the firmware keeps for its own MIDI, and works out the brake's
    from the dial's reading, since the firmware's value for it is 0 when the
    dial last moved while the platter ran. CC 87, and the time before a
    computer connects, clear the values last reported.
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
image, on QEMU's `mps2-an385` machine: the MIDI packet dispatcher, the dials'
filter and handlers, and the main loop's call at 0x61F2. That board has a
Cortex-M3, which runs the Cortex-M0+ code of the turntable's microcontroller.
It has no ADC, so in both images a stand-in replaces the ADC task and counts
its calls.

A small harness (`harness.c`, `harness_asm.S`), built with the same toolchain,
feeds the firmware 362 USB-MIDI packets, dial readings and main loop calls in
765 steps. After each step it reports the firmware's state. `run_tests.py`
checks every step against a model of each firmware:

- start and stop requests on each deck's channel;
- torque and brake time across their range: the dial readings written, the
  motor's torque limit, brake time and ramp, the display and its timeout, and
  the values the firmware sends for the dials;
- the dials taking over again, values set while the firmware's startup timer
  runs, and the 33/45 buttons, which apply the brake time again;
- the reports: none before a computer connects, both when it connects and
  after CC 87, each one when it changes, none while the output queue is busy,
  and the queue wrapping round;
- what has to be ignored: other channels, notes, controllers, message types
  and USB-MIDI cables;
- requests while START/STOP does not drive the motor;
- registers the patch has to preserve;
- the rest of the patched firmware's RAM, which has to match the stock
  firmware's at every step.
