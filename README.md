# Advanced control for the Reloop RP-8000 MK2

A patch for firmware 1.13 of the Reloop RP-8000 MK2 turntable. It lets MIDI
start and stop the platter, turn it to and fro, playing or stopped, as for
scratching, and set the torque, the brake time, the speed, the pitch fader's
range and the pitch; the turntable reports its settings back over MIDI. It also
adds:

- a platter lock, with which the motor holds the stopped platter in its place;
- auto start, with which a turn of the stopped platter by hand starts it;
- a quicker brake at a brake time of 0.0 s, a quicker start at a torque of 100,
  and a steadier speed at every torque;
- a fourth speed, 16⅔ rpm;
- a second page in the turntable's options menu, for the platter lock, auto
  start, 16⅔ rpm, a calibration of the motor, and showing the speed on the
  display when it changes;
- a shortcut to the platter lock and auto start: SHIFT + START/STOP, with the
  scroll dial;
- a SysEx message that sets a pad's color from its red, green and blue, in 128
  steps each;
- a SysEx message that asks for what the calibration has measured and how the
  platter has moved in its last stops.

This project is not affiliated with or endorsed by Reloop. Installing modified
firmware is at your own risk.

## MIDI

Every message is on the deck's channel, the one the Platter Play manual gives
an external MIDI device: 12 for deck 1, 13 for deck 2, 14 for deck 3 and 15 for
deck 4. Only Platter Play, the pads' colors and the calibration's data, at the
end of this section, differ. Messages work from the computer's USB port and
through TT LINK alike.

What the turntable takes:

| MIDI message                                       | Effect                                                                  |
|----------------------------------------------------|-------------------------------------------------------------------------|
| Note On, note 1, velocity 1-127                    | Starts the platter                                                      |
| Note On, note 1, velocity 0, or Note Off, note 1   | Stops the platter                                                       |
| Note On, note 8, velocity 1-127                    | Sets the pitch fader's range to ±8%                                     |
| Note On, note 9, velocity 1-127                    | Sets the pitch fader's range to ±16%                                    |
| Note On, note 10, velocity 1-127                   | Sets the pitch fader's range to ±50%                                    |
| Note On, note 15, velocity 1-127                   | Switches auto start on                                                  |
| Note On, note 15, velocity 0, or Note Off, note 15 | Switches auto start off                                                 |
| Note On, note 16, velocity 1-127                   | Holds the platter, playing or stopped, for Control Change 90 to turn it |
| Note On, note 16, velocity 0, or Note Off, note 16 | Lets go of it: it plays on from where it is, or stays there             |
| Control Change 85, value 0-127                     | Sets the torque                                                         |
| Control Change 86, value 0-127                     | Sets the brake time (0.0-6.0 s)                                         |
| Control Change 87, any value                       | Asks for all settings: the Control Changes, note 15 and the pitch       |
| Control Change 88, value 0-127                     | Sets the speed: 0-31 16⅔, 32-63 33⅓, 64-95 45, 96-127 78 rpm            |
| Control Change 89, value 0-127                     | Sets the platter lock: 0-31 off, 32-63 soft, 64-95 medium, 96-127 firm  |
| Control Change 90, value 0-127                     | Turns the platter that note 16 holds, or a stopped one, to a place      |
| Control Change 91, value 0-127                     | Sets the arc from place 0 to place 127 of Control Change 90: 0-180°     |
| Pitch bend, value 0-16383                          | Sets the pitch: 8192-16383 up, 8191-0 down                              |

What it sends:

| MIDI message                           | Meaning                                                              |
|----------------------------------------|----------------------------------------------------------------------|
| Note On, note 1, velocity 127 or 0     | The platter has started or stopped                                   |
| Note On, note 3, 4 or 5, velocity 127  | The speed: 33⅓, 45 or 78 rpm                                         |
| Note On, note 3, velocity 63           | The speed: 16⅔ rpm                                                   |
| Note On, note 8, 9 or 10, velocity 127 | The pitch fader's range: ±8%, ±16% or ±50%                           |
| Note On, note 15, velocity 127 or 0    | Auto start is on or off                                              |
| Control Change 85 and 86               | The torque and the brake time, 0-127 as above                        |
| Control Change 88                      | The speed: 0 for 16⅔, 32 for 33⅓, 64 for 45, 96 for 78 rpm           |
| Control Change 89                      | The platter lock: 0 for off, 32 for soft, 64 for medium, 96 for firm |
| Control Change 90                      | 64: the turntable has let go of the platter by itself                |
| Control Change 91                      | The arc, 0-127 as above                                              |
| Pitch bend                             | The pitch                                                            |
| SysEx message                          | The calibration's data, when it is asked for: see below              |

- The stock firmware already sends notes 1, 3 to 5 and 8 to 10 and the pitch
  bend. The patch adds note 15, the Control Changes, velocity 63 for 16⅔ and
  the SysEx message.
- When the speed or the range changes, the turntable sends the old note with
  velocity 0, then the new note. Between 33⅓ and 16⅔ that is note 3 both
  times, with the new velocity.
- The turntable sends CC 85, 86, 88, 89 or 91 or note 15 when the setting
  changes, whether by the dial, the buttons, the options menu or MIDI. It does
  not send a CC 90 back that it takes, and nothing for note 16.
- It sends all of these, CC 90 too, when a computer connects and after CC 87.
  Send CC 87 after changing the deck number, or if they do not arrive after you
  plug the USB cable in again. CC 87 also has the turntable send its pitch bend
  again.
- Asked for what it does not do, such as a platter lock that is off in the
  options menu, the turntable sends the setting as it is.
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

### The calibration's data

A SysEx message asks for what the calibration of the motor (see below) has
measured and for a list of how the platter has moved in its last stops, those of
the calibration and any others. It is the pads' message with note 0, these nine
bytes, in hex:

```
F0 7D 01 dd 00 00 00 00 F7
```

- `dd`: the deck, `01` to `04`. Only the turntable set to that deck answers,
  whatever its options are.

The answer is one SysEx message of 4168 bytes, which takes about 3 seconds:
`F0 7D 06`, 1388 numbers of 16 bits, and `F7`. Each number is three bytes: its
bits 14 and 15, its bits 7 to 13, and its bits 0 to 6. The numbers in a row, the
low byte of each one first, make 2776 bytes. These are the ones with a meaning
of their own; of a number with more than one byte, the lowest comes first:

| Bytes         | Numbers                | Meaning                                                                                                                                                                                                                                               |
|---------------|------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| 0-1           | 1 of 16 bits           | The platter's angle now: 0-3199 edges, rising as the platter turns forwards                                                                                                                                                                           |
| 5             | 1 of 8 bits            | 0 until the control has found the platter's angle after power-on; from then on the angle counts from the same place as in the calibration                                                                                                             |
| 52-311        | 130 of 16 bits, signed | What the control goes on learning while the platter turns: in the order of bytes 764-1023                                                                                                                                                             |
| 476           | 1 of 8 bits            | The options: bits 0-1 the platter lock, 0 off, 1 soft, 2 medium, 3 firm; bit 2 auto start; bit 3 16⅔ rpm is off; bit 4 the motor is calibrated; bit 6 option 13                                                                                       |
| 481, 484      | 1 of 8 bits each       | The platter lock and auto start as they are, which MIDI can have changed: 0, 32, 64 or 96, and 0 or 127, as Control Change 89 and note 15 report them                                                                                                 |
| 485, 486, 488 | 1 of 8 bits each       | The torque, the brake time and the speed, as last reported with Control Changes 85, 86 and 88; 255 while the firmware's option 1 is off                                                                                                               |
| 664-763       | 50 of 16 bits, signed  | What the platter's angle adds to bytes 1026-1027, at every 1.8° of a quarter of a turn, in 1/16 of an edge                                                                                                                                            |
| 764-863       | 50 of 16 bits, signed  | The motor's uneven pull while the platter turns forwards, at every 1.8° of a quarter of a turn, after which it comes round, in 1/256 of a unit of which the motor's greatest force has 8900                                                           |
| 864-963       | 50 of 16 bits, signed  | The same in reverse                                                                                                                                                                                                                                   |
| 964-975       | 6 of 16 bits, signed   | How far the encoder's edges are out of place: the cosine and the sine of what repeats once, twice and three times in a turn, in 1/16384 of an edge                                                                                                    |
| 976-1023      | 48 of 8 bits, signed   | How far each change of the Hall sensors in a turn is from its place, in 1/8 of an edge                                                                                                                                                                |
| 1024-1025     | 1 of 16 bits           | How much the motor's force moves the platter: 256 with a 12-inch record, more without one                                                                                                                                                             |
| 1026-1027     | 1 of 16 bits, signed   | How far the field holds the rotor from the place that the Hall sensors and the encoder tell, in 1/16 of an edge                                                                                                                                       |
| 1028-1029     | 1 of 16 bits, signed   | The friction of the standing platter, in 1/16 of that unit                                                                                                                                                                                            |
| 1030-1031     | 1 of 16 bits, signed   | How fast the platter still turns when the brake reckons that it stands, in 1/16 of an edge a second; 32 without a calibration                                                                                                                         |
| 1032, 1033    | 2 of 8 bits, signed    | The force with which the motor pushes the platter after a stop, besides three eighths of the friction, in that unit and + forwards: from playing forwards, and in reverse; 26 and -50 without a calibration                                           |
| 1034-1035     | 1 of 16 bits           | 3 once a calibration of this version of the patch has measured what the control needs for a stop                                                                                                                                                      |
| 1036-1037     | 1 of 16 bits, signed   | How much later the Hall sensors change in reverse than forwards: the sum of all 48 changes in a turn, in 1/8 of an edge                                                                                                                               |
| 1496          | 1 of 8 bits            | The place in the list, 0-255, that is written next. It has the oldest entry                                                                                                                                                                           |
| 1500-2523     | 256 of 32 bits         | The list of the last stops: see below                                                                                                                                                                                                                 |
| 2524-2723     | 100 of 16 bits, signed | From the calibration's slow turn after its first stop: how far the platter was from the place of the field that drew it, in 1/16 of an edge, at every 1.8° of a quarter of a turn: 50 on the way forwards, then 50 at the same places on the way back |

The list has an entry for each time the motor has begun to hold the platter, as
it does with the platter lock and in a calibration, and after it one for each
edge that has passed up to 8 edges from the place that it keeps. An entry that
is 0 is empty:

| Bit 1 | The entry                            | Its other bits                                                                                                                                                                                                                                                                                                                    |
|-------|--------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| 1     | The motor begins to hold the platter | 2-13: the platter's angle, 0-3199. 14-17: in a calibration how many stops were left, 12 in the first one to 1 in the last; otherwise 0. 18: 1 if the platter has turned in reverse. 19-20: the platter lock, 0 off, 1 soft, 2 medium, 3 firm. 21-31: how long the motor braked it before, in 1.365 ms; it comes round after 2.8 s |
| 0     | An edge has passed                   | 0: 1 forwards, 0 backwards. 2-31: the time since the hold began, in 1/12 µs; it comes round after 89 s                                                                                                                                                                                                                            |

- An edge is a step of the encoder, 0.1125°.
- Not every such entry is a stop. With the platter lock on, the motor also takes
  hold of a platter that stands already, as after power-on. Bits 21-31 mean
  nothing then.
- Until the control has found the platter's angle after power-on, the angles in
  the list count from any place.
- A calibration stops the platter twelve times: with the strength of the soft
  lock from 16⅔ and 33⅓ rpm forwards and from 117 and 16⅔ rpm in reverse; with
  that of the medium one from 8⅓ and 117 rpm forwards and from 8⅓ and 33⅓ rpm in
  reverse; and with that of the firm one from 16⅔ and 45 rpm forwards and from
  16⅔ and 80 rpm in reverse. When it repeats a firm stop, the list has another
  entry with the same number. All that takes about 40 of the 256 entries, and
  about 3 more for each stop that is repeated, so all these stops are still in
  the list if the turntable is asked soon after.
- Switching the turntable off clears the list and the slow turn's numbers. What
  the calibration has measured is stored with the options.
- Bytes 1024-1027 and 1030-1033 go on changing after the calibration, with the
  stops and the starts that follow it.
- Ask while the platter stands: the numbers are read as they are sent, so while
  it turns, they are not all of the same moment.
- The answer leaves by the turntable's own USB port, also when it has been asked
  through TT LINK. Its reports wait until the answer is complete. Should the
  turntable send something else in between, such as a button's note, ask again.

#### The reader

`tools/read_calibration.py` asks for the data and puts the answer into words. It
needs Python 3 and nothing else. Another version of the patch may answer in
another way: use the reader that came with it.

1. Close the programs that use the turntable, such as Serato, connect it by USB
   and let the platter stand.
2. On Windows, double-click `tools/read_calibration.cmd`.

It writes two files to `tools/captures`: `.syx`, the answer as the turntable has
sent it, and `.txt`, the same in words. Drop a `.syx` file on
`read_calibration.cmd` to see its words again; `read_calibration.py` with the
file's name does that on any system. The list has room for the last 15 to 40
stops: read it before you make many more.

The words begin with a check. Each of its lines says `ok`, or `LOOK` where
something is unusual:

- The friction, the effect of the motor's force, the end of the brake and the
  push after a stop, with their usual values or limits.
- The slow turn: whether something has pushed the platter during it. If so,
  calibrate again.
- The last calibration in the list, and how many of its firm stops it has
  repeated.
- The stops since then, for each strength of the lock and each direction: how
  far the platter has moved to and fro in the second after them. On average that
  should be 0.17° at most, one and a half of the encoder's steps. A stop is
  still if it was one step at most. Do not touch the platter for a few seconds
  after a stop, or the push counts as a movement.
- Pushes, without either word: how far the held platter gave way when something
  pushed it later than a second after a stop.

## The options menu

The turntable has a menu for its options, Custom Firmware Modes in the Platter
Play manual. To open it, switch the turntable off at the back, then on again
while you hold SHIFT and LOOP. The pads show the firmware's eight options. Turn
the scroll dial clockwise for the patch's five, and back for the firmware's;
the display shows `1-8` or `9-13`.

| Pad | Option            | A press                                              | At first |
|-----|-------------------|------------------------------------------------------|----------|
| 1   | 9: platter lock   | Goes on from off to soft, medium, firm and off again | Off      |
| 2   | 10: auto start    | Switches it on or off                                | Off      |
| 3   | 11: 16⅔ rpm       | Switches it on or off                                | On       |
| 4   | 12: calibration   | Starts the calibration below, or ends it early       | Not done |
| 5   | 13: show speed    | Switches it on or off                                | Off      |

- A pad is red while its option is off and green while it is on. The platter
  lock has a color for each strength: green for soft, blue for medium and white
  for firm. Pad 4 is green once the motor has been calibrated.
- For 1.5 s after a press the display shows the setting: `LOFF`, `SOFt`, `MEd`
  or `FIr` for the platter lock, `AOFF` or `A On` for auto start, and `OFF` or
  `On` for the other options.
- With option 13 on, the display shows the speed for 2 s whenever it changes, by
  the buttons or by MIDI: `16`, `33`, `45` or `78`.
- A change applies at once. Press LOOP to store the options and the
  calibration and leave the menu: `SAVE` flashes on the display for about 3 s.
  Without that, the changes are lost when the turntable is switched off.
- What is off here stays off: CC 89 does not switch the platter lock on, note
  15 does not switch auto start on, and neither CC 88 nor the speed buttons
  select 16⅔ rpm.
- The platter lock and auto start are as stored here whenever the turntable is
  switched on. Until it is switched off, the shortcut below changes them, and
  while they are on, MIDI does too.
- The firmware's options apply to MIDI too. With option 5 off, CC 88 does not
  select 78 rpm. With option 1 off, the turntable sends no Control Changes and
  no note 15, but still takes them.
- Setting the turntable back to its factory settings sets these options back
  too, and the motor has to be calibrated again. The same goes for going back to
  an older version of the patch, and to the firmware without it, once that
  stores its settings.

### Calibrating the motor

The motor pulls a little unevenly over a turn, and the encoder that tells the
platter's speed is a little off center. The patch makes up for both. To stop
the platter without a swing and to hold it still, it also has to know how
quickly the motor's force follows, how much friction the standing platter has,
where the motor's magnetic field draws it to at each angle, and how hard the
motor has to push for the platter to stay where the brake has stopped it. These
differ from turntable to turntable. The calibration measures all this on yours,
so that the platter runs evenly at every speed and torque, and the platter lock
holds it, from the first start and stop on:

1. Switch the motor on. Take the record off, but leave the slipmat on the
   platter, and put the tonearm on its rest: the platter is going to turn by
   itself.
2. Press pad 4, and leave the platter alone. It turns 24 times forwards and 16
   times in reverse at 80 rpm, then 16 times each way at 16⅔. Then it stops
   twelve times, six times each way, from speeds between the slowest, 8⅓ rpm,
   and the fastest, 117 rpm: four times with each strength of the platter lock,
   the soft one first and the firm one last. After the first of these stops the
   motor turns the platter slowly over a quarter of a turn forwards and back
   again, which takes about a minute. All this takes about 4¼ minutes; the
   display counts the turns and the stops down from 84, and stays at 12 during
   that minute. If something pushes the platter for a moment during the slow
   turn, the calibration still holds: numbers that do not fit the others do not
   count.
3. The four firm stops at the end are also the calibration's own check. When the
   platter has not stayed within 0.1° of its place, it turns and stops that way
   once more, and the display goes back up by one. Now and then that is normal.
   It happens 16 times at most, which takes up to 1½ minutes more.
4. When pad 4 is green and the platter has stopped, press LOOP to store the
   calibration.

- Once is enough. Calibrate again when the platter has been taken off, and after
  a change to or from an older version of the patch. The calibration of an older
  version has measured less, or something else, and does not count: pad 4 is red
  then. A record, or another slipmat, needs no new calibration: how much lies on
  the platter, the patch measures whenever the platter starts with a torque of
  100 or stops with a brake time of 0.0 s.
- Each calibration measures the friction and the stops anew: what the last one
  has stored does not change the result.
- The calibration holds for playing forwards and in reverse. The motor does not
  pull the same way in both, so its unevenness, the friction and the stops are
  measured each way.
- It also holds for every torque setting, whichever is selected meanwhile: the
  setting only limits how hard the motor may push, and the calibration always
  uses its full force.
- The patch goes on learning from every stop at a brake time of 0.0 s with the
  platter lock on, forwards and in reverse, unless a hand or a Control Change
  moves the platter within a second after it: when the brake has to let go, how
  hard the motor then has to push for the platter to stay in its place, for each
  direction separately, and where exactly the magnetic field has to stand for
  that. LOOP stores that too when it leaves the options menu. Otherwise the
  turntable goes on from the stored calibration when it is switched on again.
- Pad 4, START/STOP or LOOP ends the calibration early. If the platter stands
  just then, START/STOP starts it, as usual. Before the first of the twelve
  stops, what the last calibration measured stays.
- After power-on the patch needs up to 2 s of playing to find the platter's
  angle again. Until then the platter runs as without a calibration. The display
  shows `CAL` meanwhile, unless its greeting is still running. If the platter
  played backwards then, the patch finds the angle once more, and more exactly,
  when it first plays forwards, and the display shows `CAL` again.
- Without a calibration, the patch finds out the motor's and the encoder's
  unevenness while the platter plays, but only over some turns, and again each
  time the turntable has been switched on.
- With the motor switched off, so that START/STOP does not drive it, there is no
  calibration: pad 4 then only shows `OFF`. Switching the motor off during a
  calibration ends it early.

## The shortcut

SHIFT + START/STOP changes the platter lock and auto start without the options
menu:

1. Hold SHIFT and press START/STOP. The platter goes on as before, and the
   display shows the platter lock for 1.5 s: `LOFF` for off, or `SOFt`, `MEd` or
   `FIr`. Keep START/STOP down; SHIFT is no longer needed.
2. Turn the scroll dial to change the platter lock. Each step clockwise goes on
   from off to soft, medium, firm and off again, each step back the other way.
3. To switch auto start on or off instead, let go of START/STOP without turning
   the dial, while the display still shows the platter lock. It then shows
   `A On` or `AOFF`.

- A change applies at once, and the turntable reports it over MIDI. As in the
  options menu, CC 89 does not switch the platter lock on once it is off here,
  nor note 15 auto start.
- The changes are not stored. When the turntable is switched on again, both are
  as stored in the options menu.
- When the display no longer shows the platter lock, letting go of START/STOP
  changes nothing, but the dial still changes the platter lock.
- This works in Platter Play and with the motor switched off, too, but not in
  the options menu. There START/STOP starts and stops the platter, with SHIFT or
  without.
- SHIFT and the scroll dial alone do what they do in the stock firmware.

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
- 78 rpm needs option 5 in the options menu, and 16⅔ rpm option 11. Without
  them, values 96-127 or 0-31 are ignored.

Platter lock:

- While it is on, the motor holds the stopped platter in its place. A hand
  that pushes harder than about 70 g at the platter's rim (soft), 130 g
  (medium) or 250 g (firm) turns it all the same; it then stays where the hand
  leaves it.
- Against a lighter hand, the firmer lock is also the tighter one. In a
  simulation, a push of 120 g at the rim moves the firmly held platter by 0.5°
  and one of 210 g by 1.0°. While the push goes on, the motor brings it back to
  0.2° and 0.4° from its place. Once the motor has been calibrated, it answers
  even a push of 6 g at the rim, and before that one of 13 g.
- It works at every brake time and torque, and goes on without a computer.

Auto start:

- While it is on, a hand starts the stopped platter by turning it forwards,
  faster than 10 rpm: by more than 5° with the platter lock on, by more than 20°
  without it.
- With reverse on, a turn either way starts it, and it plays backwards.
- That works like a press of START/STOP, so the turntable sends note 1 with
  velocity 127.
- Without the platter lock, the platter has to come to rest after a stop before
  a hand can start it.

Platter position:

- While note 16 is held, CC 90 turns the platter, playing or stopped. The first
  value stands for the place where the platter is, whatever it is; each later
  one turns it from there by as many steps as it differs from the first, higher
  ones forwards and lower ones backwards, with reverse on too.
- CC 91 sets the arc, how far the 127 steps from 0 to 127 turn the platter: 0
  is 0°, 32 is 45°, 64 is 91°, 96 is 136° and 127 is 180°. It is 64 at power-on,
  and applies at once.
- A playing platter first stops, as quickly as the motor can stop it: within 8°
  at 16⅔ rpm, 30° at 33⅓, 54° at 45 and 163° at 78 in the simulation. CC 90
  counts from there.
- When the note ends, the platter plays on at once from its last place, at its
  speed and in its direction. With a torque of 100 it is back at its speed
  after 0.13 s at 16⅔ rpm, 0.20 s at 33⅓, 0.27 s at 45 and 0.46 s at 78 in the
  simulation.
- A stopped platter stays there when the note ends: the platter lock, when it is
  on, holds it; without it the motor lets go once the platter stands, and it can
  turn on by 1 to 2.5°.
- Without the note, CC 90 turns only the stopped platter, and 64 is the center,
  where the platter was when the value left 64. 127 turns it forwards by half
  the arc and 0 backwards by as much. Back at 64, it returns to the center and
  the motor lets go of it. After the note this works again once CC 90 has been
  64, so that the platter does not jump.
- START/STOP and note 1 start or stop the platter as usual, which ends the
  control; note 16 then has to be pressed again. Disconnecting the computer ends
  it too. When that lets go of a platter which CC 90 had turned without the
  note, the turntable sends CC 90 with 64.
- The motor's strength limits how quickly the platter follows. In a simulation
  of the motor and a 12-inch record, the platter gets from 0 to 127 in 0.45 s
  with an arc of 45°, in 0.6 s with 90° and in 0.8 s with 180°. It follows a
  movement there and back over 90° in 2 s, or over 45° in 1 s, about 0.1 s
  later; quicker ones come out smaller.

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
- While START/STOP does not drive the motor, start, stop, speed, range, note 16
  and CC 90 requests are ignored, and the platter lock and auto start leave the
  platter alone. The firmware reads this state from a hardware input, and the
  button then only sends note 1.
- Speed and range requests are also ignored in Platter Play, where the speed
  buttons bend the pitch and the range buttons choose the scale, and while the
  firmware ignores every button (its display mode 3).

## Brake, start and speed

The patch controls the motor itself, in place of the firmware:

- At a brake time of 0.0 s the platter stops as quickly as the motor can stop
  it, but the brake ends gently, from about 4 to 5 rpm on, so that the platter
  does not swing. That takes the least time with the firm platter lock, and a
  little more with the medium and the soft one. At every other brake time the
  firmware stops the platter as before.
- At a torque of 100, the dial's right stop (CC 85 with 127), the platter starts
  as quickly as the motor can start it, and the motor answers a hand on the
  platter, or a change of the speed, sooner and more strongly.
- Below a torque of 100 the firmware starts the platter, and its command stays
  the measure of how strongly the motor pulls. So the platter feels as it does
  with the firmware.
- At every torque the patch makes up for the motor's own unevenness and the
  encoder's error, which it learns while the platter turns or knows from the
  calibration.
- The platter's speed is what the pitch says, to within 0.01%. Under the strobe
  the four rows of dots stand still at +7.14%, +3.45%, 0% and -3.23%, going by
  their 168, 174, 180 and 186 dots; the labels beside them, +7.2, +3.3, 0 and
  -3.3, are rounded.
- The strobe's rate fits the platter's speed exactly: at 16⅔, 33⅓, 45 and 78 rpm
  it flashes once for each dot of the 0% row that passes. With the firmware's
  rates that row creeps by 3.3 dots a minute at 78 rpm, and by up to 0.3 at 33⅓
  and 45.

Test versions of this control were measured on one turntable with a 12-inch
record on a rubber slipmat. The starts at a torque of 100 and the stops at a
brake time of 0.0 s, each value the mean of three:

| Speed   | Start to 99%, firmware | Start, patch | Stop, firmware | Stop, patch  |
|---------|------------------------|--------------|----------------|--------------|
| 16⅔ rpm | 0.24 s                 | 0.12 s       | 0.51 s, 15°    | 0.09 s, 5°   |
| 33⅓ rpm | 0.35 s                 | 0.21 s       | 0.74 s, 42°    | 0.18 s, 20°  |
| 45 rpm  | 0.30 s                 | 0.28 s       | 0.71 s, 39°    | 0.25 s, 35°  |
| 78 rpm  | 0.53 s                 | 0.49 s       | 0.75 s, 114°   | 0.44 s, 105° |

In these stops the motor gave all the force that it has almost until the
platter stood, so they cannot get much shorter. Since then the brake ends
gently: in a simulation of that turntable this adds 0.04 s with the firm or the
medium platter lock and 0.05 s with the soft one, in which the platter turns by
0.2 to 0.3° more. With the firm lock and without a record, that turntable then
stopped in 0.12, 0.21, 0.26 and 0.43 s from these four speeds.

After the stop the platter went on to swing by 2 to 4° with the firmware. With
the platter lock on and the motor calibrated, it comes to rest where the brake
lets go, within a step or two of the encoder, which are 0.11° each. A recording
of 16 stops on that turntable, with the firm lock, from these four speeds
forwards and in reverse, shows the platter no more than one step away from there
in 15 of them, and two steps in the other one; a second after the brake it was
0.02° away on average. Forwards it took 1.1 steps on average, the last one
within 0.5 s. In reverse it took 2.4, usually one on and one back, and in two of
the eight stops a step came more than a second after the brake. In a simulation
with that turntable's bearing, the platter moves over 0.06° on average while it
settles, and over less than 0.12° in nine stops out of ten, with every strength
of the lock.

The platter's wow and flutter at a torque of 100, as the turntable's own encoder
shows it (weighted, rms, without the encoder's own error and what the record
adds):

| Speed        | Wow and flutter |
|--------------|-----------------|
| 8⅓ rpm       | 0.05%           |
| 16⅔ rpm      | 0.02 to 0.03%   |
| 33⅓-117 rpm  | 0.01 to 0.02%   |

Below a torque of 100 it has only been simulated so far, with a model of that
turntable that has been calibrated:

| Speed   | Firmware | Patch |
|---------|----------|-------|
| 8⅓ rpm  | 0.28%    | 0.04% |
| 16⅔ rpm | 0.12%    | 0.02% |
| 33⅓ rpm | 0.04%    | 0.01% |
| 45 rpm  | 0.03%    | 0.01% |
| 78 rpm  | 0.03%    | 0.01% |
| 117 rpm | 0.03%    | 0.02% |

In reverse the simulation gives the same figures for the patch, at every torque.

## 16⅔ rpm

- CC 88 selects it, and so do the speed buttons. Pressing both selects 78, as
  before; pressing both again selects 16⅔, and once more 78 again. The speed
  before either button went down decides, since the button pressed first selects
  its own speed for a moment. With option 5 off, which takes 78 away, pressing
  both always selects 16⅔. 33 or 45 alone selects that speed, as before.
- With option 11 off, there is no 16⅔ rpm, and the buttons work as in the stock
  firmware.
- The 33 and 45 LEDs blink together, 0.26 s on and 0.26 s off (at 78 they are
  lit together). In Platter Play they show its bends, as at the other speeds,
  and do not blink.
- The pitch fader keeps its range (8, 16 or 50%), and the display shows the
  pitch as at 33⅓. At 0% the motor runs as at 33⅓ with the pitch at -50%,
  which the firmware is made for. Below 0% the platter turns more slowly
  still, down to 8⅓ rpm at -50%.
- The strobe flashes at 50 Hz instead of 100 Hz, in Platter Play too, so the row
  of dots that stands still at 33⅓ stands still at 16⅔. The flicker is easier to
  see at 50 Hz.
- Where the firmware starts and stops the platter, it takes as long as at 33⅓.
- Platter Play plays an octave lower: its notes, from the pads or an external
  MIDI device, and its bends turn the platter at half the speed they give at
  33⅓, and the display shows them as at 33⅓. Its lowest note, and a
  continuous bend down to its limit, turn the platter at 8⅓ rpm.

## What you need

- The stock update file `RP8000mk2v113.bin` from Reloop, SHA-256
  `358140aa448d8f6bee4414fd455dd46b3107d282bb073d7455a4aa6ca4dbcd4a`. It is not
  part of this repository. The build overwrites 206 bytes of its code and 2684
  bytes of functions that nothing in it uses, and adds 9381 bytes in flash that
  the stock file leaves erased.
- CMake 3.20 or later (3.21 for the presets), and Ninja or Make.
- One Arm toolchain, with its C compiler but without a C library:
  - GNU: `arm-none-eabi-gcc` and its binutils, such as the `gcc-arm-none-eabi`
    package on Debian and Ubuntu, or the Arm GNU Toolchain;
  - LLVM: `clang`, `ld.lld` and `llvm-objcopy`.

  The C code has been built with LLVM only so far. The patch leaves 11 bytes of
  the range that the update programs; should a compiler make more code of it
  than fits, the build stops and says so.
- For the emulator test, which is optional: Python 3 and `qemu-system-arm`.
- For the reader of the calibration's data, also optional: Python 3, on Windows.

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
  firmware's code at each of the forty-three calls, one more call, three
  instructions, an address, three numbers and two words of a table, all listed
  in `cmake/update_file.cmake`.
- That each part of the patch in the place of an unused function fits there;
  the places are listed in the same file.
- That the rest of the patch lies in erased flash within the range the update
  programs, 0x4000-0x12FFF.
- The checksum: the flash image's bytes sum to 0 mod 256, as in the stock file.
  The byte after the patch's code is set to keep it so.
- The result, byte for byte: the stock file with the hooks and the patch's parts
  in place and nothing else changed.

Finally the build compares the result with the update file last tested on an
RP-8000 MK2 (`TESTED_SHA256` in `CMakeLists.txt`) and warns if they differ,
which they do when the code has changed since or a toolchain assembles it
differently.

## Installing

The result is a complete update file in the format of Reloop's own. Install it
the way you would install the stock 1.13 update. It programs the same flash
range as the stock file, so to go back, install the stock file the same way.

## How it works

The patch lies at 0x10B50, in flash that the stock file leaves erased:
`src/midi_mod.s` has what MIDI does, `src/settings.c` and `src/settings.s` the
settings, their reports, the options menu and the shortcut, and `src/motor.c`
and `src/motor.s` the motor's control. `src/firmware.s` names the firmware's
functions that these call. The firmware reaches the patch through forty-three
`bl` instructions, each written over 4 bytes of its code, through two entries of
one of its tables and through an address that one of its functions loads. Two
more of its instructions get another value, as do three numbers that its
function for the strobe loads, and one of its functions ends earlier and makes
two calls less. Some of the patch's functions lie in thirty-one places of the
firmware's code: where it has functions that nothing calls or points to, or that
only something calls which the patch replaces, and in a part of the LED update
for display modes that nothing sets, and its constants.

The patch keeps its state in RAM that the firmware never uses: four bytes
between the firmware's variables, 408 bytes from 0x1FFFF224 on for what the
control learns, 52 from 0x1FFFF400 on for the settings and what the rows of LEDs
are to show, 772 from 0x1FFFF4B8 on for the motor's control, of which the first
380 are stored, and 1240 from 0x1FFFF7FC on for the list of the last stops and
what the calibration's slow turn has shown. Part of the pads' colors is in
places of the firmware's color table that it only clears.

MIDI input:

- The hook at 0x8EA2, in the firmware's MIDI packet dispatcher, replaces two
  instructions and calls `midi_in`, which runs them first. `midi_in` then looks
  for notes 1, 8 to 10, 15 and 16, Control Changes 85 to 91 and pitch bend on
  the deck's channel, and for the last packet of the SysEx message.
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
- CC 89 to 91 and notes 15 and 16: it stores the setting, which the motor's
  control reads; the platter lock's and auto start's only while they are on in
  the options menu, and for CC 90 how far the platter is to be from where it was
  taken.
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
  firmware only clears. With note 0, which no pad has, and the turntable's own
  deck, `midi_in` notes that the calibration's data is asked for.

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

- The hook at 0x61F2, in the main loop, calls `report_task` in place of the ADC
  task, which `report_task` calls first. It keeps the patch's speed state and
  looks at the options menu's pads. In every eighth pass, about once in a
  millisecond, it then compares the settings with the values last reported, and
  queues a message for each one that changed when the USB-MIDI output queue is
  empty. It takes the torque's position from the value the firmware keeps for
  its own MIDI, and works out the brake's from the dial's reading, since the
  firmware's value for it is 0 when the dial last moved while the platter ran.
  CC 87, and the time before a computer connects, clear the values last
  reported; a request that the turntable does not follow clears that setting's.
- When the calibration's data has been asked for, `report_task` queues the next
  packet of the answer in each pass that finds the output queue empty. It reads
  the numbers straight from the RAM, from 0x1FFFF224 on, and compares no
  settings until the last packet has gone.
- The hooks at 0x7812 and 0x7840, in the firmware's report of the speed
  (0x761C), send note 3 with velocity 63 at 16⅔, where the firmware sends 127.
  A change between 33⅓ and 16⅔ leaves the speed byte as it was, so the
  firmware would send nothing: the hooks end note 3 and have the report send
  it again.

The options menu:

- The firmware keeps its settings twice in the flash memory, at 0x1F800 and
  0x1FC00, which no update programs. The patch keeps its options in the word
  after them, at 0x1F8E4 and 0x1FCE4, once as they are and once inverted, so
  that erased memory does not count as options, and then the calibration's 376
  bytes. The hook at 0x63C6 loads both at power-on, the ones at 0x674E and
  0x676C store them with the firmware's, and the one at 0xBD3A sets the options
  back when the firmware sets its own back. Earlier versions of the patch have
  stored less, or something else: where two of these bytes, at 0x1FA5A and
  0x1FE5A, are not 2, the options count, but there is no calibration.
- The hook at 0x9DDA, where the firmware asks whether the menu is on before it
  looks at the dial, calls `menu_dial`, which chooses the page. The one at
  0x89B4 calls the patch's own function for the pads' colors, for both pages. On
  the second page `report_task` takes the pads that have been pressed before the
  firmware sees them.
- The hook at 0x4C54, in the LED update, sets the display in place of the pitch
  or the track's time: in the menu, for a new speed, which `report_task`
  notices, and for `CAL`. The function for that lies in the LED update's part
  for display modes that nothing sets, and the instruction at 0x53C8, which
  branched there, goes past it.
- The panel's START/STOP press event starts the calibration, and what ends it
  early sets the same event. Between its stops the motor's control starts and
  stops the platter itself. While it runs, the control also sets the speed, the
  direction and the platter lock's strength, whatever the speed, the pitch, the
  torque, the brake time, reverse and the lock are set to.

The shortcut:

- The hook at 0x61E6, in the main loop, calls `button_task` in place of the
  firmware's button task (0xBEF0), which `button_task` calls last. When
  START/STOP goes down with SHIFT, it clears the press before the firmware's
  task sees it, so the platter goes on as before. When START/STOP comes up
  again, it changes auto start, unless the dial has been turned or the display
  shows the platter lock no more.
- Until then `menu_dial` changes the platter lock with the dial's steps, and the
  firmware does not see them.
- The firmware stores its settings not only when the menu ends, but also when
  the deck has been changed. So the patch keeps the options as the menu has left
  them in a byte of their own, and stores that.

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
- The target period and that of a Platter Play note are rounded to the nearest
  1/48 µs, at every speed. The firmware rounds them down, which lets the platter
  run faster than the pitch says, by up to 0.009% at 78 rpm and 0.013% at 78 rpm
  with +50%.
- The hooks at 0xC35A and 0xC6B6, where the 45 and 33 buttons have set the
  speed, select 16⅔ when both are down and the speed before was 78, or 78 is
  off in the options menu, and end 16⅔ otherwise.
- The hook at 0x61DE also calls the firmware's LED update, then makes the 33
  and 45 LEDs blink at 16⅔ outside Platter Play. The one at
  0x4A48, in the LED update, halves the period it compares for the Pitch
  Reset LED, and those at 0xB8F8 and 0xB8BE, in the strobe's function, set the
  strobe to 50 Hz, the second for Platter Play's notes.

The strobe:

- Timer TPM1 flashes it every MOD + 1 counts, at three million counts a second.
  With the motor's periods for 0%, a dot of the 0% row passes every 60000 counts
  at 16⅔, 30000 at 33⅓, 22222.2 at 45 and 12820 at 78 rpm. The firmware's MODs of
  30000, 22222 and 12816 make 30001, 22223 and 12817 counts.
- The patch sets 59999 at 16⅔, and 29999, 22221 and 12819 in place of the
  firmware's numbers, at 0xB960, 0xB968 and 0xB970. At 45 the hook at 0xB908
  makes it 22222 for two ninths of the time, so that the mean fits.

The LEDs of the display and the buttons:

- The firmware lights them in six rows, one after the other, for 250 µs each. It
  goes on to the next row in the main loop, in the first pass after each 250 µs,
  so the longer passes with the motor's control would make them flicker. The hook
  at 0xCBE6, in the interrupt of the 250 µs, calls `next_row`, which goes on to
  the next row in time. At 0x42A2 and 0x42EA the main loop's part for the rows
  (0x4294) no longer does. The pads' lights are not among them.
- What a row shows can change more than once in a pass of the main loop: in a
  calibration first the menu's text is written, then the countdown over it. So
  the rows show a copy, which `publish`, called at 0x42A2, makes when all is in
  place: the word at 0x428C leads the firmware's function for a row's segments
  (0x4204) to it.

The motor's control:

- The hook at 0x61EA, in the main loop, calls `motor_task`, which calls the
  firmware's routine for the motor (0xAE6C). Five hooks in that routine give the
  motor to the patch where its control applies: at 0xAF0A while the platter is
  braked, at 0xAF10 while it is stopped, at 0xAF60 while a ramp starts or stops
  it, and at 0xAFEC and 0xB04C while the motor runs. Elsewhere they call what
  they replaced.
- Below a torque of 100 the firmware goes on working out how strongly it would
  drive the motor. The control keeps close to that and corrects the rest. A sixth
  hook in the motor's routine, at 0xAF66, calls `regulation`, which gives the
  firmware's regulation the speed that the control has worked out, so that both
  go by the same.
- The hooks at 0xCDCE and 0xCDFC, in the encoder's interrupt handler, store the
  time and the direction of each of the encoder's 3200 edges a turn.
- From these the control works out the platter's place, its speed and what else
  pulls at it, also between two edges, and asks for the force that corrects
  them. It sets the motor's three phases itself, by the rotor's angle, which
  follows from the edges and the three Hall sensors. Like the firmware, it leaves
  out pulses of only a few counts of the timer, which last 60 ns at most.
- The firmware does not measure the motor's current: the analog inputs that it
  reads are the two dials and the pitch fader. So the control works out the
  current from what it has asked for. In recordings of one turntable's stops the
  motor's force faded with a time constant of 13 to 15 ms at the end of the
  brake. The control takes 15 ms up to a fifth of the motor's greatest force,
  and 13 above it. The brake goes by that, for it has to let go at the right
  moment. What remains of the error, the control learns in the turntable that it
  runs in: how far the platter goes on after a stop tells how fast it still
  turned when the brake let go, up to 1.7° a second. The next brake goes on for
  that much longer, and the platter lock starts from that speed. Otherwise it
  would take the platter for one that swings back, push it on, and pull it back
  at the encoder's next edge. While the control holds the platter it counts on
  5 ms up to that fifth: with these, a simulated platter comes to rest soonest
  after a knock, and with 15 it often went on trembling over one of the
  encoder's edges.
- The processor cannot divide, and the library's division takes some 150 cycles.
  What the control works out most often, at each of the encoder's edges and in
  each pass of the main loop, does without it: it multiplies by a reciprocal
  that it has kept, or works one out with `over` in `src/motor.s`, in some 20
  cycles and within 0.6%.
- For the platter lock, the phases also make a magnetic field that stands still
  and draws the rotor to one place, as the earth draws a compass needle. So the
  platter comes to rest there, though the encoder does not see a movement
  smaller than 0.11°. After a stop that place is where the platter is when the
  brake lets go.
- That field has 18% of the motor's greatest force, with every strength of the
  lock. Up to about there the current in each of the motor's phases grows evenly
  with its drive, and beyond it more than twice as fast: a stronger field would
  point up to 0.3° beside its place, depending on the rotor's angle, and draw the
  platter there.
- The friction that stops the platter is like a spring and would swing it back,
  so the motor pushes against that. In the first second after a stop, unless a
  hand touches the platter, the control takes the two to balance where the
  platter stands, and the friction to be a spring about that place. The
  recordings also show that the bearing resists a held platter that creeps. The
  control reckons with a quarter of that: where a bearing resists less, the
  platter swings to and fro after a stop, and the control can only act against a
  swing that it does not take to have ended.
- The brake uses all of the motor's force, and from about 4 rpm on (firm,
  medium) or 5 (soft) one that falls with the speed. With all of it up to the
  end the platter would still turn by up to 0.25 rpm, on or back, when the brake
  lets go, for the encoder's last edges tell its speed no better, and it would
  swing about its place.
- When the held platter goes back and forth over one of the encoder's edges, it
  may turn by next to nothing, and the time between tells its speed badly. So
  unless a hand pulls at the platter, the control halves what it does about that
  speed with each further time. Otherwise it could go on pushing the platter over
  that edge for seconds. What moves the platter in the first 0.09 s after the
  brake has let go is the brake's doing, and is not taken for a hand.
- Once the platter is more than 0.2° off its place, the control pushes it back
  as well, the harder the firmer the lock is, and with the firm one with all the
  force that the motor has. While a hand is on the platter, and for 0.35 s after
  that, it already does so from 0.11° (medium) or 0.06° (firm) on.
- While the platter runs evenly, the control learns how the motor's pull changes
  with the platter's angle, in steps of 1.8°, forwards and in reverse each by
  itself, and how far the encoder's edges are out of place, as a sum of three
  sines that repeat once, twice and three times in a turn. It makes up for both
  at every speed and torque, but learns only up to 96 rpm, for above that the
  motor is close to its limit, and its force follows the drive differently.
  While something else pulls at the platter, such as a hand, it learns nothing.
  A calibration waits for that only when it pulls for much longer: with more
  friction, what has yet to be learned looks like a hand again and again, and the
  calibration would never end. A calibration stores all this, and also how far
  each of the 48 changes of the Hall sensors in a turn is from its place: from 25
  of these in a row, half a turn, the control finds the platter's angle again
  after power-on. From then on the rotor's angle follows from the platter's, and
  the sensors, which change a little too early or too late, only tell whether
  edges have been lost: when a change is more than 20 edges from its place.
  Backwards they change later than forwards. How much, the calibration
  measures when it goes over from reverse to forwards; an angle found on the way
  back takes that into account, and is found anew on the way forwards. The
  motor's own field shifts them as well, by up to 0.24° when it pulls with all
  its force, as in a start: the control takes that off.
- From the calibration's twelve stops the control learns what it needs for a
  stop and for the platter lock. How quickly the motor stops and starts the
  platter tells how strong it is with the platter and the slipmat. After the
  first stop it moves the field that holds the platter slowly over 95° and back.
  The friction keeps the platter behind the field both ways: half the difference
  is the friction, and the middle is where the field draws the rotor to. That is
  a little off the place that the Hall sensors and the encoder tell, and differs
  from angle to angle, because the rotor's magnets are not evenly spaced: the
  control keeps it for every 1.8° of a quarter of a turn, after which it comes
  round. The field is the one that holds the platter later, so what the slow
  turn shows is right for that. But the motor does not push against the friction
  during it, as it does otherwise when it holds the platter, for that would hide
  a part of it.
- Each of the other stops tells two more things. How far the platter has gone
  on 0.09 s after the brake has let go shows whether that was too early or too
  late: for each edge too far, a soft stop changes the speed at which the brake
  lets go by 8 edges a second, a medium one by 4, and a firm one by 2. 3/16 of
  an edge are right, for the encoder shows it later when the platter goes back.
  Where the platter is after a second shows whether the motor pushes too hard
  against the friction or not hard enough, for it is to be where the brake has
  let go: for each edge that it is off by, a soft stop changes the push by 16
  of the units of which the friction has about 100, and a medium or a firm one,
  which come later, by 8. One stop tells little: the encoder cannot tell the
  platter's last speed any better, so it goes on a little further once and a
  little less the next time. The first ones find what this turntable needs, and
  the later ones make it more exact. The firm ones also show whether all this
  is right, and are repeated otherwise. Nothing is taken over from the stops at
  117 rpm and from the one at 8⅓ rpm in reverse: after the longest and the
  shortest brakes the platter goes on a little differently, and what suits
  these would make all the others worse.
- The push has two parts: three eighths of the friction, and a force that the
  stops tell, for each direction by itself, because the platter does not settle
  the same way in both. A calibration begins with 26 units more than those three
  eighths forwards, and 50 in reverse, which is between what the turntable needs
  that the patch was made with, and what simulated ones do. All this is stored
  too, and the stops that follow the calibration go on correcting it, by a
  quarter of what the soft ones do: those in which the motor has given its full
  force and nothing else has moved the platter. When the held platter rests more
  than 0.26° from the field's place after a second, which the friction alone
  cannot do, that place was wrong, and is corrected by what goes beyond.
- For note 16 and CC 90, the same control goes to the place asked for, as
  quickly as the motor can and so that it can stop there. For auto start, it
  sets the panel's START/STOP press event.
- Whenever the motor gives all that it can, in a stop at a brake time of 0.0 s
  and in a start at a torque of 100, the control measures how much the platter
  and what lies on it weigh. By that it reckons what the motor's force does, and
  what its unevenness does.
- When the platter shakes, which it should not, the control makes itself
  softer, and gives the motor back to the firmware when that does not help.
- Each time the control begins to hold the platter, and at each edge after that
  up to 8 edges from its place, it adds an entry to the list for the
  calibration's data, but not while CC 90 or the calibration's slow turn moves
  the field.

`src/motor.c` says more.

The other files:

- `src/midi_mod.ld` links the patch alone at its addresses, followed by the
  checksum byte.
- `cmake/update_file.cmake` checks where the hooks and the patch's parts go,
  works out the checksum byte, and writes the stock file in pieces around them,
  as assembly (`.incbin`). After the second link it checks the result.
- `src/update_file.ld` links the pieces, the hooks and the patch's parts into
  the whole update file: the 0x30-byte header, then the 128 KiB flash image.
  `objcopy -O binary` writes it out.
- `cmake/toolchain-gcc.cmake` and `cmake/toolchain-clang.cmake` choose the
  toolchain. `CMakePresets.json` holds the presets.
- `tools/read_calibration.py` is the reader of the calibration's data, and
  `tools/read_calibration.cmd` starts it on Windows.

## The emulator test

`test/` runs the firmware's own code, from the stock and from the patched image,
on QEMU's `mps2-an385` machine: the MIDI packet dispatcher, the filter and
handlers of the dials and of the pitch fader, the button task, the LED update,
the refresh of the pads, the options menu, the loading and storing of the
settings, the main loop's calls at 0x61E6 and 0x61F2, and the functions the
other hooks are in. That board's Cortex-M3 runs the Cortex-M0+ code of the
turntable's microcontroller. Both images are changed for what the board does not
have:

- A stand-in takes the ADC task's place and only counts its calls.
- Two more erase and program the image itself, in the board's RAM, as the
  firmware does its flash memory.
- What the firmware and the patch keep below 0x20000000 is moved to 0x20004000,
  and the pins of the LEDs' rows and the strobe's timer are RAM too.

The test leaves the motor's control out but for its division, as the board has no
motor.

A small harness (`harness.c`, `harness_asm.S`), built with the same toolchain,
feeds the firmware 2364 USB-MIDI packets, button and pad presses, dial and fader
readings and main loop calls in 10339 steps, and reports the firmware's state
after each. Where the patched firmware does by MIDI what the stock firmware does
with the 33 and 45 buttons or the 8% and 16% buttons, the stock firmware gets
the press of the buttons. Where the patched firmware takes the pitch from a
pitch bend, both get the pitch fader's readings at a position that gives the
same target speed, and the stock firmware works out the speed from them. What
the shortcut keeps from the firmware, the stock firmware does not get.
`run_tests.py` checks every step against a model of each firmware:

- start and stop requests on each deck's channel;
- torque and brake time across their range: the dial readings written, the
  motor's torque limit, brake time and ramp, the display and its timeout, and
  the values the firmware sends for the dials;
- the dials taking over again, values set while the firmware's startup timer
  runs, and the 33 and 45 buttons, which apply the brake time again;
- the speed by CC 88, against the stock firmware's buttons, and where it is
  ignored;
- the platter lock's setting by CC 89, auto start's by note 15, and note 16
  and CC 90 and 91, and where they are ignored;
- 78 and 16⅔ by the two speed buttons, pressed together or one after the
  other, with each of the two on and off in the options menu;
- the options menu: the dial, the pads and their colors, the display, what each
  press sets, and how the calibration starts and ends, during its turns and
  during one of its stops, and that there is none with the motor switched off;
- the shortcut, with the platter standing and playing, in Platter Play and with
  the motor switched off: the display, the platter lock, auto start, their
  reports and what is stored; START/STOP, notes, a hand on the platter and the
  dial without it, and START/STOP with SHIFT in the options menu;
- the display outside the menu: a new speed for 2 s, by CC 88 and by the
  buttons, with option 13 on and off, but none at power-on; `CAL` while the
  platter turns and the control is finding its angle; and after either the
  pitch or the track's time again, as the stock firmware shows them;
- the options and the calibration loaded at power-on, from either of their two
  places, stored, and set back, with the firmware's own settings stored as by
  the stock firmware;
- at 16⅔: the target period and the ramps' periods, twice the stock
  firmware's at 33⅓, and the motor's drive that the firmware works out from
  the period; the blinking LEDs and the Pitch Reset LED; Platter Play's notes
  and bends, an octave below 33⅓'s;
- the strobe's rate and flash at every speed, as the buttons and CC 88 change it,
  and for Platter Play's notes;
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
- the rows of LEDs, those of the display and of the buttons: each lit alone and
  in its turn, and with what the display showed at the end of a pass of the main
  loop, whatever its memory holds in between;
- the calibration's data, for two decks: every packet of the answer against the
  RAM, each one only while the output queue is empty, and the reports after the
  last; asked for again in the middle, with the reports off, in the options menu
  and through TT LINK; nothing when another deck or another message asks; and
  none left to send after power-on;
- that the reader takes such an answer and no older one, and finds the settings,
  what the calibration has measured and the stops in it;
- the reports: none before a computer connects or while option 1 is off, all of
  them when it connects and after CC 87, each one when its setting changes or a
  request is not followed, none while the output queue is busy, and the queue
  wrapping round;
- the firmware's report of the speed: note 3's velocity at 33⅓ and 16⅔, and
  note 3 sent again between them, after note 1, with the reports off and on
  again, and on another deck;
- what has to be ignored: other channels, notes, controllers, message types,
  SysEx messages and USB-MIDI cables, and pitch bends equal to the one the
  turntable reports;
- requests while START/STOP does not drive the motor;
- the division in the motor's control, `over`, against the exact quotient;
- registers the patch has to preserve;
- the rest of the patched firmware's RAM, which has to match the stock
  firmware's at every step except the two with those rounded-down values.
