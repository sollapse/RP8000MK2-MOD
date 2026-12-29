/* The settings: what Control Change 85 to 91 and notes 15 and 16 set, the reports of it, and the patch's own options, which
   the turntable stores with the firmware's.

   Each message is on the deck's channel (midi_mod.s); a value above 127 counts as 127.
     Control Change 85  the torque, and
     Control Change 86  the brake time, both as the dial's position from the left stop (0) to the right stop (127).
     Control Change 87  any value: all settings are to be reported.
     Control Change 88  the speed, by the value's quarter: 0-31 16 2/3 rpm, 32-63 33 1/3, 64-95 45, 96-127 78.
     Control Change 89  the platter lock, likewise: 0-31 off, 32-63 soft, 64-95 medium, 96-127 firm.
     Control Change 90  the platter's place. While note 16 is held, the first value stands for where the platter is, and the
                        later ones move it from there. Without the note it moves the stopped platter only: 64 leaves the
                        platter alone, 0-63 is behind it and 65-127 ahead of it.
     Control Change 91  how far 90 moves the platter from 0 to 127: 0 to 180 degrees.
     Note 15            auto start, a hand starts the platter: a Note On with a velocity above 0 switches it on, one with
                        velocity 0 or a Note Off switches it off.
     Note 16            held, likewise: the motor takes the platter, playing or stopped, for 90 to move it. When the note ends,
                        the platter plays on from where it is, or stays there.
   motor.c does what 89 to 91 and the notes say, and the calibration.

   The dials. A dial's position is its reading (0-1023) as the firmware's scale function puts it on 0-127: (reading - 5) *
   127 / 1010 rounded down, a reading below 5 counting as 5 and one above 1015 as 1015. A message writes the lowest reading
   whose position is the value where the ADC task's filter leaves the dial's reading, and calls the dial's own handler. That
   does what it does when the dial is turned there: it sets the motor's torque limit (ADC+0x22), or the brake time (ADC+0x25,
   in tenths) and its ramp, shows the value on the display for as long as for the dial, and sets the firmware's own Control
   Change 0 or 1. The filter keeps the dial's own smoothed reading (ADC+0xC, ADC+0x10), so the dial takes over again once
   that moves, which takes a reading more than 2 away from it. Neither setting is stored: at power-on the dials apply.

   The reports go out on the same channel: Control Change 85, 86 and 88 to 91, the quarters as 0, 32, 64 or 96, and note 15
   as a Note On with velocity 127 or 0. All go out when a computer connects to the USB MIDI port and after Control Change 87,
   and each one whenever its setting changes, by MIDI or on the turntable. Only a Control Change 90 is not sent back, and note
   16 not at all, but the turntable sends 64 when it lets go by itself of a platter that 90 has without the note. When a
   message asks for what the turntable does not do, it reports the setting as it is. A message that changes nothing sends
   nothing, so the reports played back to the turntable cannot start a loop. With the firmware's option 1 off there are no
   reports.
   - Like the firmware's own Control Change 0 and 1, a report waits until the USB-MIDI output queue is empty, so a dial that
     is turned quickly reports its latest value rather than every step. Only every eighth pass of the main loop, each
     millisecond or so, looks for changes, which leaves more time for the motor's control.
   - The torque's is the value that its handler sets for the firmware's Control Change 0 (PKT+0x607). The brake time's is
     worked out from the reading, as the value that its handler sets for Control Change 1 (PKT+0x609) is 0 when the dial last
     moved while the platter ran.
   - Until a computer connects (PKT+0xE bit 1, which the firmware sets on the USB driver's packet 30 00 00 02 and clears on
     30 01 00 01), the firmware drops what is queued. On 30 01 00 02 the driver starts again and the bit stays: then Control
     Change 87 asks for the reports.
   - Control Change 87 also has the firmware send its pitch bend again, as it does when the deck changes: the value last sent
     (PKT+0x60E) is made to differ from the one to send (PKT+0x60C). The firmware sends it, as its other reports, only while
     PKT+0x10 & 0x180 enables them, and not in Platter Play.

   The control's memory goes out when the pads' SysEx message comes with note 0 and this turntable's deck (midi_mod.s), so that
   a program can show what the calibration has measured and how the platter has moved in the last stops. It is one SysEx
   message: F0 7D 06, the 1388 halfwords from MEMORY on, each in three bytes, its bits 14 and 15, 7 to 13 and 0 to 6, and F7.
   In them are struct learned, struct own from byte 0x1DC on, what the turntable stores from 0x294, struct motor from 0x400 and
   its RECORD from 0x5D8. Whatever the options are, a packet goes out in each pass of the main loop that finds the output queue
   empty; the reports wait until the last one has gone.

   The options menu is the firmware's (Custom Firmware Modes: SHIFT and LOOP held down at power-on). The pads show its eight
   options, green for on, red for off, and a pad changes its option. The dial turned clockwise shows the patch's, turned back
   the firmware's again:
     pad 1, option 9:  the platter lock. Each press goes on from off to soft, medium, firm and off again: red, green, blue,
                       white.
     pad 2, option 10: auto start.
     pad 3, option 11: 16 2/3 rpm.
     pad 4, option 12: the motor's calibration, green once it is done. A press starts the platter; it turns 24 times at 80
                       rpm and 16 times in reverse, then 16 times at 16 2/3 in reverse and 16 times forwards. Then it stops
                       twelve times, six times each way, with each strength of the lock, from 8 1/3 to 117 rpm; after the first
                       stop the motor turns it slowly over a quarter of a turn and back. Another press, START/STOP or LOOP ends
                       that early; before the first stop, what the last calibration has measured stays. It is made with
                       nothing on the platter but the slipmat, and not while the motor is switched off: then a press only
                       makes the display say OFF.
     pad 5, option 13: whenever the speed changes, by the buttons or by MIDI, the display shows it for 2 s: 16, 33, 45 or 78.
   The display says which options the pads show, 1-8 or 9-13, for 1.5 s what a press has set - LOFF, SOFt, MEd or FIr the
   lock, AOFF or A On auto start, OFF or On the others - and during a calibration how many turns, and after them stops, are
   left. A change takes effect at once. LOOP leaves the menu, and the firmware stores its options and, through
   store_options(), these and what the calibration has measured.

   Outside the menu SHIFT + START/STOP is a shortcut to options 9 and 10 (button_task and menu_dial in settings.s). A press of
   START/STOP while SHIFT is down does not start or stop the platter: the display says the lock's strength for 1.5 s. While
   START/STOP is down, the dial changes that, a strength for each of its steps, on or back. When START/STOP comes up without
   that and the display still says it, auto start goes on or off. This changes the options as a pad does, but not what the
   turntable stores.

   Outside the menu the display says CAL, in place of the pitch, while the platter first plays forwards after power-on and
   motor.c finds its angle again, which it needs for what the calibration has measured.

   An option that is off stays off for MIDI and the speed buttons too: Control Change 89, note 15, and 16 2/3 rpm by Control
   Change 88 or those buttons. While it is on, MIDI changes the lock and auto start until the turntable is switched off;
   at power-on both are as the menu has set them. */

typedef unsigned char u8; typedef unsigned short u16; typedef unsigned int u32;

#define CODE static __attribute__((section(".patch"), noinline))
#define SPARE(at) static __attribute__((section(".spare." at), noinline)) /* the place of a function that nothing calls */
#define CALLED __attribute__((section(".patch"), used)) void
#define CALLED_AT(at) __attribute__((section(".spare." at), used)) void
#define BYTE(a) (*(volatile u8 *)(a))
#define HALF(a) (*(volatile u16 *)(a))
#define WORD(a) (*(volatile u32 *)(a))

enum {
  ADC = 0x20000448,       /* the dials' readings, 0-1023, 16 bits: +0xE torque, +0x12 brake time */
  PKT = 0x20000524,       /* +0xE bit 1 a computer is connected, bit 2 the options menu; +0x11 the firmware's options: bit 0 it
                             reports by MIDI, bit 4 the speed buttons select 78; +0x1E9, +0x1EA the USB-MIDI output queue's
                             write and read index; +0x602 the dial, 0x40 + its steps since it was last read, clockwise above
                             0x40; +0x607 the torque's position, 0-127; +0x60C the pitch bend to report, +0x60E the one last
                             sent */
  SPEED = 0x20000B91,     /* the patch's speed state (midi_mod.s) */
  PANEL = 0x20000BC8,     /* +7 the pads that have been pressed: bit 7 pad 1, bits 0 to 3 pads 2 to 5 */
  PANEL20 = 0x20000BE8,   /* +0 the speed: bit 3 33 1/3, bit 2 45, bit 1 78; +1 bit 0 the motor runs; +4 bit 0 START/STOP drives
                             the motor; +9 bit 0 START/STOP was pressed; +0xA the buttons that are down: bit 0 START/STOP, bit
                             2 45, bit 6 33 */
  DISPLAY = 0x20000C1C,   /* +2 the pads' red, green, blue and one more LED, 0-31; +0x2B the four digits; +0x3E bit 0 set
                             while the display does not show the pitch */
  DIGITS = 0xFC54,        /* the segments of 0 to 9 */
  FINDING = 0x1FFFF22A,   /* above 0, signed, while motor.c finds the platter's angle again: `changes` there */
  STORED = 0x1F8E4,       /* in the flash memory: what is KEPT, after the firmware's settings, which it keeps twice, */
  SECOND = 0x400          /* the second time this far behind */
};

/* The firmware's functions; firmware.s says where they are. */
#define DIAL(i) ((void (*)(void))((i) * (0xB31C - 0xB264) + 0xB264 + 1)) /* the dials' handlers, 0 the torque's, 1 the brake's, */
void ADC_TASK(void);                   /* what calls them, */
u32 SCALE(u32 reading, u32 to);        /* and the scale of a reading */
void SET_SPEED(void);                  /* the motor's speed and the display, from the speed byte */
void MIDI_OUT(u32 message, u32 value); /* sends the status and data 1, and data 2 */
void QUEUE(u32 header, u32 a, u32 b, u32 c); /* sends a USB MIDI packet */
void LOAD(void);                       /* the stored settings, */
void DEFAULTS(void);                   /* or those of a new turntable */
void PROGRAM(u32 to, const void *from, u32 bytes); /* the flash memory */
void PADS_OFF(void);                   /* the pads' colors */

/* In midi_mod.s and settings.s. */
u32 speed_index(void);                 /* the speed: 0 16 2/3, 1 33 1/3, 2 45, 3 78 */
void select_speed(u32 index);
void speed_state(void);
extern const u8 menu_texts[][4];
void unmeasured(void); /* in motor.c */

/* In memory that the firmware does not use, nor clears. motor.c uses it too. */
struct own {
  u8 options;                          /* bits 0-1 the platter lock, 0 off, 1 soft, 2 medium, 3 firm; bit 2 a hand starts the
                                          platter; bit 3 16 2/3 rpm is off; bit 4 the motor has been calibrated; bit 6 the
                                          display shows a new speed; bits 5 and 7 (OLD) said what 4 says in earlier versions,
                                          whose calibration does not do */
  u8 now[8];                           /* the settings as they are now, in the form in which they are reported: Control Change 85
                                          to 91, by their number - 85, 87 being none, and note 15 */
  u8 told[8];                          /* as they were last reported, 0xFF for not yet */
  u8 guide;                            /* how many steps of Control Change 90 the platter is to be ahead of where it was taken, a
                                          signed number, or NOWHERE: the motor does not take it, or lets go of it */
  u8 guided;                           /* 1 while the motor has it so; 2 the motor is to take it anew, where it is */
  u8 held;                             /* note 16 is held */
  u8 from;                             /* the value of Control Change 90 for the place where the platter was taken: 64, or the first
                                          one since note 16, + 128; 0 while that is still to come */
  u8 connected;                        /* not 0 while a computer is connected, as last seen */
  u8 page, text, text_time;            /* the menu's page, 0 or 1; what the display shows for a while, one of menu_texts or a
                                          number above CAL; for how much longer, in 10 ms */
  u8 left;                             /* the turns, and after them the stops, until the calibration is done, 0 for none */
  u8 pass;                             /* counts the main loop's passes: the reports are due in every eighth */
  u8 keys;                             /* not 0 while START/STOP is down that was pressed with SHIFT: 1, or 2 once the dial has
                                          been turned */
  u16 dump;                            /* the packet of the control's memory that is due, 1 to SENT, 0 for none */
  u8 to_store;                         /* the options as they were at power-on, or as the menu has left them: the turntable stores
                                          those, not what the shortcut has changed */
  u8 row;                              /* what the rows of LEDs show, for next_row in motor.s: the first, */
  u32 rows[5];                         /* the next four; byte 4 the row that is lit; byte 18 the sixth */
};
#define OWN ((volatile struct own *)0x1FFFF400)
#define KEPT ((u32 *)0x1FFFF4B8)       /* what is stored: a word for the options, then what motor.c has measured, 95 in all;
                                          motor.c goes on from there */
#define MEMORY ((volatile u16 *)0x1FFFF224) /* where what goes out by SysEx begins: with struct learned in motor.c */
enum { MAY_START = 4, NO_16 = 8, MEASURED = 16, SHOW_SPEED = 64, OLD = 160, NEW = 0 };
enum { TORQUE, BRAKE, ALL, RPM, LOCK, PLACE, ARC, BY_HAND, HOLD }; /* what setting() sets; up to BY_HAND, the places in `now` */
enum { NOWHERE = 128, TURNS = 84, SENT = 1390 }; /* SENT: the packets of the control's memory */
enum { OFF = 8, ON, CAL };             /* in menu_texts, after the pages, the lock's four strengths, and auto start off and on */
void next_lock(volatile struct own *own, u32 steps);
void next_start(volatile struct own *own);
void show(volatile struct own *own, u32 text);
/* settings.s and motor.c have some of the places in it as numbers. */
#define AT(member, at) _Static_assert(__builtin_offsetof(struct own, member) == (at), #member)
AT(now[LOCK], 5); AT(now[BY_HAND], 8); AT(page, 22); AT(text, 23); AT(text_time, 24); AT(keys, 27); AT(dump, 28); AT(row, 31);

SPARE("d784") void apply(u32 options) {
  OWN->options = OWN->to_store = options;
  OWN->now[LOCK] = options << 5 & 0x60;
  OWN->now[BY_HAND] = options & MAY_START ? 127 : 0;
  if (options & NO_16 && speed_index() == 0) select_speed(1);
}

/* All settings are to be reported. */
CODE void forget(void) {
  for (u32 i = 0; i < 8; ++i) OWN->told[i] = 0xFF;
}

/* How the options are stored: so that neither erased memory nor anything else passes for them. */
SPARE("e2ac") u32 stored(u32 options) {
  return 0x5AA50000 | (options ^ 0xFF) << 8 | options;
}

/* At power-on, in place of the firmware's loading of its settings. */
CALLED load_options(void) {
  const u32 *from = (const u32 *)STORED;
  u32 *to = KEPT, options;
  LOAD();
  if (*from != stored((u8)*from)) from += SECOND / 4;
  while (to < KEPT + 95) *to++ = *from++;
  options = *KEPT;
  if (options != stored((u8)options)) options = NEW;
  speed_state(); /* the speed at power-on is no change */
  forget();
  OWN->now[ALL] = 0xFF; /* never reported */
  OWN->now[ARC] = OWN->from = 64;
  OWN->guide = NOWHERE;
  OWN->guided = OWN->held = OWN->connected = OWN->page = OWN->text_time = OWN->left = OWN->keys = OWN->dump = 0;
  OWN->row = OWN->rows[0] = OWN->rows[4] = 0;
  if (((u16 *)to)[-3] != 2) options &= ~MEASURED; /* `kind` in motor.c: not this version's, whose calibration has measured less
                                                     or something else */
  apply(options & 255 & ~OLD);
}

/* In place of the second of the two parts that the firmware stores, both times: that, and what is KEPT after it. It stores its
   settings when LOOP leaves the menu, and also whenever the deck has been changed. */
CALLED store_options(u32 to, const u8 *from, u32 bytes) {
  *KEPT = stored(OWN->to_store);
  OWN->text_time = 0; /* what the last press has set is not shown outside the menu */
  PROGRAM(to, from, bytes);
  PROGRAM(to + (STORED & 0x7F), KEPT, 95 * 4);
}

/* When the firmware sets its settings back, with two buttons held down at power-on. */
CALLED_AT("6924") reset_options(void) {
  DEFAULTS();
  KEPT[91] = 256; /* as motor.c has it without a calibration, */
  unmeasured(); /* and the next two */
  apply(NEW);
}

/* Starts a calibration, or ends it: with START/STOP, unless the platter runs already, or stands. */
CODE void calibrate(u32 turns) {
  if ((turns == 0) == (BYTE(PANEL20 + 1) & 1)) BYTE(PANEL20 + 9) |= 1;
  OWN->left = turns;
}

/* The pads of the menu's second page, before the firmware looks at them. */
CODE void menu_pads(void) {
  u32 pads = BYTE(PANEL + 7), options = OWN->options, text = OFF;
  if (!pads || !OWN->page) return;
  BYTE(PANEL + 7) = 0; /* not the firmware's options */
  if (pads & 0x80) {
    next_lock(OWN, 1);
    return;
  }
  if (pads & 1) {
    next_start(OWN);
    return;
  }
  if (pads & 2) {
    options ^= NO_16;
    if (!(options & NO_16)) text = ON;
  } else if (pads & 8) {
    options ^= SHOW_SPEED;
    if (options & SHOW_SPEED) text = ON;
  } else if (!(pads & 4)) return;
  else if (BYTE(PANEL20 + 4) & 1) {
    calibrate(OWN->left ? 0 : TURNS);
    return;
  } /* or the motor is switched off: no calibration, and the display says OFF */
  show(OWN, text);
  if (options != OWN->options) apply(options);
}

/* The menu's pads, in the place of the firmware's own routine for them, which this does all of: red for an option that is off,
   green for one that is on. On the second page the first pad has a color for each strength of the lock, and three stay dark. */
CALLED_AT("732c") menu_colors(void) {
  volatile u8 *led = (volatile u8 *)DISPLAY + 2;
  u32 options = OWN->options, lock = options & 3, on = BYTE(PKT + 0x11) | 256; /* bit 0 for the first pad to come, one above */
  PADS_OFF();                          /* them all */
  BYTE(PKT + 0x612) = 0;
  if (BYTE(PANEL20 + 3) & 16) led[3] = 31;
  if (OWN->page) {
    if (lock == 3) led[0] = led[1] = 31, lock = 2; /* white */
    led[lock] = 31;                    /* red, green or blue */
    led += 4;
    /* options 10, 11, 12 and 13: auto start; 16 2/3 rpm, which is on without its bit; the calibration; and the speed in the
       display, bit 6 */
    on = ((options >> 2 & 7) | (options >> 3 & 8) | 16) ^ 2;
  }
  do {
    led[on & 1] = 31;
    led += 4;
    on >>= 1;
  } while (on > 1);
}

/* What the display shows instead of the pitch or the track's time, every 10 ms, 0 for nothing: for a while what a press in
   the menu has set, or the speed that has been selected; the menu; or CAL, while the platter runs and the control is still
   finding its angle. */
__attribute__((section(".spare.5444"), used)) u32 menu_digits(volatile u8 *digits, u32 motor) {
  u32 text = CAL, number = OWN->left, i = 4;
  if (OWN->text_time) {
    --OWN->text_time;
    text = OWN->text;
  } else if (BYTE(PKT + 0xE) & 4) text = OWN->page;
  else if (!(motor & 1) || (signed char)BYTE(FINDING) <= 0) return 0;
  if (text > CAL && !number) number = text;
  if (number) {
    text = number * 103 >> 10; /* / 10 */
    digits[0] = digits[1] = 0;
    digits[2] = BYTE(DIGITS + text);
    digits[3] = BYTE(DIGITS + number - text * 10);
  } else do --i, digits[i] = menu_texts[text][i];
    while (i);
  digits[0x3E - 0x2B] &= ~1;
  return 1;
}

/* Note 16, 1 on, 0 off. That, START/STOP and the computer going also end what Control Change 90 does: the platter plays on, or
   stops where it is. */
__attribute__((noinline)) CALLED hold(u32 on) {
  volatile struct own *own = OWN;
  own->held = on;
  if (on) own->from = 0;
  else if (own->guide == NOWHERE) return;
  own->guide = !on && BYTE(PANEL20 + 1) & 1 ? NOWHERE : 0;
  own->guided = 2;
}

/* Control Change 90. The first value since note 16 only says from where the later ones count. Without the note it moves the
   stopped platter only, and after the note not before it has been 64 again, so that the platter does not jump. */
SPARE("f8b4") void place(u32 value) {
  volatile struct own *own = OWN;
  u32 from = own->from;
  if (own->held) {
    if (!from) own->from = from = value + 128;
  } else {
    if (value == 64) {
      own->from = from = 64;
      if (own->guide == NOWHERE) return;
    }
    if (from != 64 || BYTE(PANEL20 + 1) & 1) return;
    own->now[PLACE] = own->told[PLACE] = value; /* not sent back */
  }
  own->guide = value - (from & 127);
}

/* A Control Change on the deck's channel, `which` being its number - 85, or, as BY_HAND and HOLD, notes 15 and 16. A dial is
   set by the reading that has the value as its position, where the firmware filters the readings, and by the dial's handler. */
CALLED setting(u32 which, u32 value) {
  volatile struct own *own = OWN;
  u32 options = own->options, is;
  if (value > 127) value = 127;
  if (which <= BRAKE) {
    HALF(ADC + 0xE + 4 * which) = value * 8 - (value * 97 >> 11) + 5; /* * 1010 / 127: the position is (reading - 5) * 127 / 1010,
                                                                         rounded down */
    DIAL(which)();
  } else if (which == ALL) { /* everything is to be reported, the pitch bend too: the one last sent made to differ */
    forget();
    HALF(PKT + 0x60E) = ~HALF(PKT + 0x60C);
  } else if (which == PLACE) place(value);
  else if (which == HOLD) hold(value);
  else {
    if (which == BY_HAND) {
      if (value) value = 127;
      is = options & MAY_START ? value : 0;
    } else if (which == ARC) is = value;
    else {
      value &= 0x60;
      if (which == LOCK) is = options & 3 ? value : 0;
      else {
        if (value ? value < 0x60 || BYTE(PKT + 0x11) & 16 : !(options & NO_16)) select_speed(value >> 5);
        is = speed_index() << 5;
      }
    }
    own->now[which] = is;
    if (is != value) own->told[which] = 0xFF; /* the turntable does not do it: to be reported as it is */
  }
}

/* The 33 and 45 buttons' call of SET_SPEED, once they have set the speed: any speed ends 16 2/3 rpm, bit 0 of SPEED. The two
   together, for which the firmware has selected 78, select 16 2/3 when it was 78 before (bits 2-3). While the firmware's
   option 5 is off, for which it has selected 45, they always select 16 2/3; and when the 45 button then comes up first, the
   firmware selects 33 1/3, which does not count (bit 5: neither has come up since). */
CALLED speed_button(void) {
  u32 state = BYTE(SPEED), speed = BYTE(PANEL20), down = BYTE(PANEL20 + 0xA) & 0x44, half;
  if ((speed & 14) == 2) half = (state & 12) == 12;
  else half = !(BYTE(PKT + 0x11) & 16) && (down == 0x44 || (down == 0x40 && state & 0x20));
  state &= ~0x21;
  if (half && !(OWN->options & NO_16)) {
    BYTE(PANEL20) = (speed & ~14) | 8;
    state |= 0x21;
  }
  BYTE(SPEED) = state;
  SET_SPEED();
}

/* In the main loop, in place of the ADC task: that, the control's memory for the computer, and the reports. Both wait until the
   USB-MIDI output queue is empty. */
CALLED report_task(void) {
  volatile struct own *own = OWN;
  u32 i, value, state = BYTE(PKT + 0xE), connected = state & 2, was = BYTE(SPEED) & 12;
  ADC_TASK();
  speed_state();
  i = BYTE(SPEED) & 12;
  if (i != was && own->options & SHOW_SPEED) {
    show(own, 0x4E2D2110 >> i * 2 & 0xFF); /* 16, 33, 45 or 78 */
    own->text_time = 200;
  }
  if (state & 4) { /* in the options menu */
    menu_pads();
    own->to_store = own->options;
  } else if (own->left) calibrate(0); /* without the menu there is no calibration */
  if (connected < own->connected) { /* the computer has gone */
    hold(0);
    own->from = 64;
  }
  own->connected = connected;
  if (BYTE(PKT + 0x1E9) != BYTE(PKT + 0x1EA)) return;
  if ((i = own->dump)) {
    own->dump = i + 1;
    if (i == 1) QUEUE(4, 0xF0, 0x7D, 6); /* a SysEx message begins or goes on */
    else if (i == SENT) {
      own->dump = 0;
      QUEUE(5, 0xF7, 0, 0); /* and ends */
    } else {
      value = MEMORY[i - 2];
      QUEUE(4, value >> 14, value >> 7 & 127, value & 127);
    }
    return;
  }
  if (!connected || !(BYTE(PKT + 0x11) & 1)) {
    forget();
    return;
  }
  if (own->pass++ & 7) return;
  own->now[TORQUE] = BYTE(PKT + 0x607);
  own->now[BRAKE] = SCALE(HALF(ADC + 0x12), 127);
  own->now[RPM] = speed_index() << 5;
  if (own->guide == NOWHERE) own->now[PLACE] = 64;
  for (i = 0; i < 8; ++i) {
    value = own->now[i];
    if (value == own->told[i]) continue;
    own->told[i] = value;
    MIDI_OUT(i == BY_HAND ? 0x9B00 + 15 : 0xBB00 + 85 + i, value); /* on channel 12 + deck */
  }
}
