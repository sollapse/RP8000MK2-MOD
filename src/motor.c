/* The motor's control, in place of the firmware's:
   - the brake, while the brake time is 0.0 s: the platter stops as fast as the motor can stop it;
   - the start and the speed: at a torque of 100, the dial's right stop, with all that the motor can do; below that the firmware
     starts the platter, and its command stays the measure of how hard the motor pulls, but the platter runs as evenly;
   - the platter lock, while it is on: the motor holds the stopped platter in its place;
   - auto start, while it is on: the stopped platter, held or free, starts when a hand turns it forwards, or in reverse
     either way, by the press event of START/STOP, so that the firmware does and reports what it does for the button;
   - note 16 and Control Change 90: the motor takes the platter, stopped or playing, to the place that they ask for and holds
     it there, until the note ends, the value is 64 again or START/STOP has the platter.
   The firmware does the rest, and has the motor whenever none of these applies. settings.c says which of them are on.

   How it works: the encoder says where the platter is, 3200 edges a turn, 0.11 degrees each. Between two edges estimate()
   works out its place, its speed and what else pulls at it, such as a hand, from what the motor's force does. serve() asks
   for a force from these, and for the drive that gives it. set_phases() sets the motor's three phases, whose angle follows
   from the encoder and the Hall sensors.

   The motor pulls a little unevenly over a turn, and the encoder's edges are a little out of place. While the platter runs,
   learn() finds out how much, by the platter's angle, and the control makes up for both. In reverse the motor does not pull as
   it does forwards, so each way has its own table. At power-on all that is unknown. The calibration in the options menu
   (settings.c) measures it to be stored, forwards and in reverse, with how far each change of the Hall sensors is from its
   place: from those mark() tells the platter's angle after power-on, in the first turn. Then it stops the platter twelve
   times, six times each way and four times with each strength of the lock, from speeds between the slowest, 8 1/3 rpm, and the
   fastest, 117 rpm, to measure what the brake and the lock have to know for the first stop after power-on, and what differs
   from turntable to turntable: how fast the motor's current follows the drive, how strong the motor is with what lies on the
   platter, how much friction the standing platter has, how the rotor stands to the Hall sensors, in the mean and by the
   platter's angle, and how hard the motor has to push against that friction for the platter to stay where the brake has
   stopped it, forwards and in reverse. Every later stop goes on correcting that last. For the friction and the rotor the field
   draws the platter slowly over a quarter of a turn and back after the first stop.
   The calibration is made with nothing on the platter but the slipmat. What a record adds, `weight` tells: serve() measures it
   whenever the motor gives all that it can in a stop or a start.

   To hold the platter, the phases also make a field that stands still. It draws the magnets of the rotor to one place, as
   the earth draws a compass needle, so the platter comes to rest without swinging about its place by the control. The brake
   ends gently, for what the platter still moves when it lets go has it swing on and back. The drive helps only when a hand
   pulls at the platter or it still moves: the lock's strength says how hard.

   Times count the processor's clock, 48 a microsecond (SysTick, which the firmware does not use). Positions count edges,
   forwards up. The drive is the amplitude of the phases, 12000 at full drive, negative backwards; above that it flattens
   the phases' tops. Forces are given as what they do to the platter with a record, in edges per second squared: 1 kgf cm
   at the platter is about 2100. */

typedef unsigned char u8; typedef unsigned short u16; typedef unsigned int u32; typedef signed char s8; typedef signed short s16;
typedef int s32;

#define CODE static __attribute__((section(".patch"), noinline))
#define ONCE static inline __attribute__((always_inline))       /* a part of the only function that calls it */
#define SPARE(at) static __attribute__((section(".spare." at), noinline)) /* the place of a function that nothing calls */
#define CALLED_AS(type) __attribute__((section(".patch"), used)) type
#define CALLED CALLED_AS(void)
#define CALLED_AT(at) __attribute__((section(".spare." at), used)) void
#define BYTE(a) (*(volatile u8 *)(a))
#define HALF(a) (*(volatile u16 *)(a))
#define WORD(a) (*(volatile u32 *)(a))

enum {
  ADC = 0x20000448,       /* +0x22 the motor's torque limit, 16 bits; +0x25 the brake time in tenths */
  MOTION = 0x200004A4,    /* +0 bit 7 the motor has no power; +4 the command, 0x8000 none, above it forwards; +0x4C the
                             target period */
  OWN = 0x1FFFF400,       /* the settings (settings.c), bit 4 the motor has been calibrated: */
  MEASURED = 16, KIND = 3, /* the kind of its calibration: those of earlier versions have another number in `kind`, or none */
  LOCK = OWN + 5,         /* the platter lock, 0 off, 32 soft, 64 medium, 96 firm; */
  ARC = OWN + 7,          /* Control Change 91, how far Control Change 90 moves the platter, 127 for 180 degrees; */
  AUTO = OWN + 8,         /* not 0: a hand starts the platter; */
  GUIDE = OWN + 17,       /* how many steps of 90 the platter is to be ahead of `center`, a signed number, or NOWHERE; */
  GUIDED = OWN + 18,      /* 1 the motor has it so, 2 it is to take it anew, where it is; */
  HELD = OWN + 19,        /* 1 note 16 is held */
  LEFT = OWN + 25,        /* the turns, and after them the stops, until the calibration is done, 0 for none, TURNS at first */
  STOPS = 12, TURNS = 72 + STOPS,
  SWEEP = 32, LEG = 53, /* after the first stop the field moves the platter: so many edges a second, over so many
                                     times 16 edges each way */
  NOWHERE = 128,
  RECORD = 0x1FFFF7FC,    /* what the held platter has done, for the computer (settings.c): how many words note() has written,
                             modulo 256; the last 256 of them; and what the calibration's sweep has shown, 2 * LEG halfwords */
  PANEL20 = 0x20000BE8,   /* +0 bit 0 the platter is to turn backwards; +1 bit 0 the motor runs, bit 3 it brakes; +2 bit 2
                             the brake's ramp has ended; +4 bit 0 START/STOP drives the motor; +9 bit 0 START/STOP was
                             pressed */
  SINE = 0x106FC,         /* the firmware's table: half a sine in 200 steps, 0-10000, 16 bits */
  PHASES = 0x40038010,    /* TPM0's channel values, one every 8 bytes, two for each phase */
  HALLS = 0x400FF010,     /* port A's inputs: bits 13-15 the Hall sensors */

  EDGE = 48000000,        /* the way from one edge to the next, as estimate() counts it */
  HYSTERESIS = EDGE / 100 * 35, /* how much later the encoder gives an edge backwards than forwards */
  FULL_DRIVE = 12000,
  /* The motor, measured on the turntable: its force for each 100 of the drive up to KNEE; above that it grows faster, up to
     MOST at TOP, where the motor's electronics limit the current. After 0.8 ms the current follows the drive gradually, LAG
     tenths of a millisecond later in the mean: estimate(). */
  GAIN = 86, KNEE = 2000, TOP = 4480, MOST = 8900, LAG = 103,
  KEEP = 6000,            /* the drive for all that the motor can do; */
  COOL = 2688,            /* that which it can keep up, about the firmware's at the torque dial's left stop */
  FRICTION = 120,         /* that of the turning platter; */
  GRIP = 1024,            /* the stopped one's, 1/16, and `glide` and `creep` as well, unless a calibration has measured others */
  GLIDE = 32, CREEP = 26, CREEP_BACK = -50,
  PERIOD = 800, PART = 16,  /* the motor's own pull comes round four times in a turn; it is kept for every 16 edges */
  /* The control's force while the platter runs: for each edge a second that the speed is off by, and for each edge that the
     platter is behind; and the brake's last force, and what of that counts for each edge a second below 2. */
  RUN = 35, BEHIND = 110, LAST = 800, STOP = 400,
  /* The hold: the field, as a drive; how far the platter may be from its place, and how fast (edges a second), before the drive
     acts; then its force for each edge, times lock + 32: 704, 1056 or 1408 for soft, medium and firm; and for each edge a
     second; how hard a hand may pull before the drive answers that; and what the friction's spring takes for each edge, 1/16.
     No phase gets more of the field than 1875. Up to that the current of each phase grows evenly with its drive, beyond it more
     than twice as fast: a field of 2688 points up to 3 edges beside its place, by the rotor's angle, and one of 4480 as well. */
  FIELD = 1840, ZONE = 2 * EDGE, SLOW = 6, STIFF = 11, DAMP = 129, HAND = 200, SPRING = 352,
  /* A hand starts the platter: how many edges it has to turn it, the held one and the free one, and how fast, 10 rpm; and the
     force with which the motor brakes a platter that the hand has made too fast, until the hand has let go. */
  TURN = 44, FREE = 178, FAST = 533, GENTLE = 2500,
  /* Below a torque of 100: how far from the firmware's own command the drive may be, and how much farther below 13.7 rpm,
     where that command does not settle. */
  NEAR = 100, FARTHER = 200
};
#define SYSTICK 0xE000E010u /* +0 control, +4 reload, +8 the counter */

/* The firmware's functions; firmware.s says where they are. */
u32 UDIV(u32 a, u32 b);                /* the library's division, some 150 cycles */
void MOTOR_TASK(void);                 /* the motor's routine, what the bl at 0x61EA called */
void REGULATION(void);                 /* in it, the regulation, which works out the command, */
s32 DRIVE_LIMIT(u32 limit);            /* the most that it gives a phase: by the torque limit, or less */
void BRAKE_TASK(void);                 /* in it, a pass of the brake, */
void BRAKE_END(void);                  /* its end: the motor off, and the brake's flag cleared, */
void MOTOR_OFF(void);                  /* and a pass with the platter stopped, */
void RAMP(void);                       /* a pass of the ramps: the brake time's, and option 8's start, */
void BLOCKS(void);                     /* and the phases of a start: full drive by the Hall sensors */

enum { FIRMWARE, BRAKING, HOLDING, RUNNING }; /* who has the motor */
enum { WEIGHING = 2 };

/* In settings.c, and in motor.s. */
void hold(u32 on);
extern const u16 hall_angle[8];
extern const u8 stop_periods[STOPS + 4];
u32 over(u32 t);                       /* 2^22 / t, within 0.6%, for t from 1952 on, in some 20 cycles */
s32 bounded(s32 v, s32 range) __attribute__((pure));  /* v within `range` to both sides of 0 */
void idle_reset(void);

/* In the part of the memory below 0x20000000, of which the firmware uses the first 0x1FC bytes. The bytes come first and the
   long arrays last, because the processor's short instructions reach only the first 32 bytes, halves up to 64 and words up to
   128. */
struct motor {
  u16 weight;                          /* the motor's force by what lies on the platter, 256 with one record; */
  s16 next;                            /* how much further the rotor stands than by `turn` and `lean`, 1/16, for the next hold; */
  s16 grip;                            /* the stopped platter's friction, 1/16, once its spring has given way; */
  s16 glide;                           /* how fast the platter still turns when the brake reckons that it stands, 1/16 edge a
                                          second; */
  s8 creep[2];                         /* the force with which the motor pushes a platter that it has stopped, from playing
                                          forwards and in reverse, besides three eighths of `grip` */
  u16 kind;                            /* KIND: what is meant by these, see settings.c */
  s16 behind;                          /* how much later the Hall sensors change in reverse, the sum of all 48 changes, 1/8.
                                          settings.c stores all these with a calibration, and loads them at power-on, and with
                                          them the next two, which take() sets */
  u8 moves;                            /* the field moves, as Control Change 90 asks or a calibration's sweep */
  u8 shakes;                           /* how often in a row the platter has shaken, or swung */
  /* Then, in the order that makes the code smallest, what the short instructions reach: */
  u8 has;                              /* who has the motor */
  u8 touched;                          /* 1: how the held platter moves tells nothing about the stop. The motor has not given
                                          all that it has in the brake, or there was none; or a hand, a field that moves or a
                                          calibration's sweep has had the platter since */
  u8 soft;                             /* how often the regulation has become softer because the platter shook: at 3 the
                                          firmware has it */
  u8 running;                          /* the motor runs, as last seen */
  u8 side;                             /* 1 when the platter has last run in reverse */
  u8 served_in;                        /* how many of the times in `times` are served, mod 256 */
  u8 loose;                            /* how often the hold has become softer because the platter swung */
  u8 thrown;                           /* a hand has started the platter */
  s8 asked;                            /* GUIDE, as last seen */
  u8 same;                             /* the edges since the platter last turned round, 99 at most */
  u8 strong;                           /* the motor gives all it has, WEIGHING when that tells `weight` */
  u8 learned;                          /* this hold has been measured, for `next`, `glide` and `creep` */
  u8 lock;                             /* LOCK, as last seen */
  u8 forwards;                         /* the last edge's way */
  u8 hall;                             /* the Hall sensors, 0 before they have given a state */
  u8 times_in;                         /* how many edges' times have been written to `times`, mod 256 */
  s16 lean;                            /* how much too far `turn` is by the last changes of the Hall sensors, 1/16. Once they
                                          have told the platter's angle, only what that has beside whole edges; in the
                                          calibration 0 from its first stop on */
  s16 field;                           /* the field that holds the platter */
  u32 edge_at;                         /* the last edge */
  s16 rub[2];                          /* the friction's two springs, 1/16 */
  s32 acting;                          /* the motor's force */
  s32 sum;                             /* RUNNING: how long nothing has pulled at a platter that a hand has started; HOLDING: how
                                          far the platter was from the field's place 87 ms after the hold's begin, 1/16 edge */
  s32 root;                            /* where the field stands: this position, and `seat` */
  s32 seat;                            /* see `root` */
  u16 lead;                            /* how strongly the drive goes ahead of the current, 64 not at all, 256 at most */
  s16 tilt;                            /* how much further than by `turn` and `lean` the rotor stands in this hold, 1/16:
                                          `next`, and with a known angle of the turn what PLACES says for that, until this hold
                                          has measured `next` */
  s32 counted;                         /* the position that `place` goes with */
  s32 go;                              /* the speed of a field that moves, 1/65536 edges a second */
  s32 work;                            /* the motor's work on the held platter since that turned round, its force times the
                                          edges */
  u32 clock;                           /* the time of this pass */
  s32 other;                           /* everything that pulls at the platter besides the motor, 1/256 */
  s32 center;                          /* the place from which GUIDE counts */
  s32 current;                         /* what the motor's current gives as a force with one record, 1/256 */
  s32 position;                        /* the platter's, in edges */
  u32 fixed_at;                        /* the last edge that estimate() has used */
  s32 anchor;                          /* the place to keep: this position, and `spot` */
  s32 speed;                           /* the platter's, 1/65536 edges a second */
  u32 since;                           /* when the control has begun */
  s32 drive;                           /* the control's drive */
  s32 level;                           /* the field without a drive, 1/256 */
  s32 drive_smooth;                    /* 64 times the half of the drive, the mean of the last 3 ms */
  u32 asked_at;                        /* when `asked` has changed */
  /* And what they do not: */
  s32 worked;                          /* `work` before the platter last turned round */
  s32 turned;                          /* where, from `anchor`, the held platter last turned round */
  s8 lacking;                          /* how far the firmware's command is from what the running platter needs, 34 at most */
  u8 eased;                            /* how smoothly the platter follows GUIDE, 5 or 7 */
  u8 pulls;                            /* the last way of the motor's pull */
  u8 known;                            /* the Hall sensors have changed, which tells the rotor's angle */
  u32 strong_at;                       /* when the motor began to give all it has */
  s32 spot;                            /* see `anchor` */
  u32 pulled_at;                       /* when the motor's pull last changed its way, or the held platter turned round */
  s32 late;                            /* `aim` 44 ms later */
  s32 aim;                             /* the way from `center` to the place asked for, eased, 1/65536 edges */
  u32 pushed_at;                       /* when a hand has last pushed the held platter */
  s32 strong_v;                        /* the speed when the motor began to give all it has */
  u32 period;                          /* the time from edge to edge at the target speed */
  u32 light;                           /* 2^24 / `weight` */
  s16 line[4];                         /* the drive, one for each 16384 ticks, 0.34 ms; `slot` is the last */
  s32 smooth;                          /* 64 times the force asked for */
  u32 due;                             /* RUNNING: when the platter should have passed the edge of `anchor` */
  u32 served_at;                       /* estimate()'s last pass */
  u32 target;                          /* the target speed, 1/64 edges a second */
  s32 rest;                            /* where the stopped platter last stood */
  u16 led;                             /* the `lead` for which `soon` is right */
  s16 given;                           /* the last drive */
  u16 weight0;                         /* `weight` before `strong` */
  u8 armed;                            /* the free platter has stood or turned round since the motor ran and AUTO has been
                                          on */
  u8 slot;                             /* the last in `line` */
  s32 place;                           /* the platter's between two edges, 0 to EDGE */
  u32 hot;                             /* how long the drive has been strong */
  s32 soon;                            /* how much of the acceleration `ahead` adds to the speed */
  s32 ahead;                           /* the speed once the drive balances the rest */
  s32 uneven[4];                       /* how far the encoder's edges are out, by their position mod 4 */
  u32 times[8];
  volatile u8 edge_in;                 /* how many edges the interrupt has written (edge_a in motor.s), mod 256; */
  u8 edge_out;                         /* how many are read; */
  u8 flips;                            /* how often in a row, 15 at most, the platter has turned round after one edge */
  volatile u32 edges[32];              /* the last 32: bits 8-31 the time, 0 forwards */
};
_Static_assert(__builtin_offsetof(struct motor, edge_in) == 0x114 && __builtin_offsetof(struct motor, edges) == 0x118,
               "edge_a in motor.s writes elsewhere");

/* What the control learns while the platter runs evenly, in the free memory after the settings. */
struct tables {
  s16 ripple[2][PERIOD / PART];        /* the motor's own pull, by the angle, 1/256: forwards, and in reverse */
  s16 error[6];                        /* the encoder's error, the parts that repeat once, twice and three times in a turn,
                                          each as cosine and sine, 1/16384 edge */
  s8 halls[48];                        /* how far from its place each change of the Hall sensors is, 1/8 edge */
};

struct learned {
  s16 turn;                            /* the platter's angle, 0-3199 edges from one of the eight places in which a period of
                                          the motor begins: modulo 400 the rotor's; */
  u8 part, skip, round;                /* the 16 edges of it where the platter is; so many of them have to pass before it
                                          learns again, or in a calibration's stops, how many it has repeated; and so many it
                                          has learned from in a row, a turn at most */
  u8 found, changes;                   /* 1 or 2 from the same one as in the calibration, 1 if the platter was turning
                                          backwards when that was found; the changes of the Hall sensors that are to tell
                                          that, so far, + 128 if they did not before; the display says CAL up to 24 */
  u8 over;                             /* over how many times 16 edges in a row something has pulled hard */
  s32 out, slope;                      /* that error at the last edge, in 1/EDGE; how `ripple` changes there */
  s32 mean, total;                     /* of `other`; what it differs from that by, summed up over the last 16 edges */
  s32 best;                            /* the highest speed at which it has learned `error`, edges a second */
  s32 sum[6];                          /* the motor's force times the same cosines and sines, over the turn */
  struct tables now;
  struct {
    s32 last, gap, sum;                /* for each of the eight angles that it may be: how far the sensors' last change was from
                                          the calibration's, by how much that has changed from one to the next, and its sum */
  } maybe[8];
};
/* What a calibration has measured, and settings.c stores: how the place at which the field holds the rotor changes with the
   platter's angle, 50 values as those of `ripple`, 1/16 edge (swept()); the tables; and then the first 16 bytes of struct
   motor. */
#define PLACES ((s16 *)0x1FFFF4BC)
#define CALIBRATED ((struct tables *)0x1FFFF520)
#define MOTOR 0x1FFFF624
#define LEARNED 0x1FFFF224
_Static_assert(sizeof(struct learned) <= 0x1D0 && MOTOR + sizeof(struct motor) <= RECORD, "more memory than set aside");
_Static_assert(LEARNED + __builtin_offsetof(struct learned, changes) == 0x1FFFF22A, "settings.c reads elsewhere");

/* The compiler is not to know the address: it would load it, with an offset, for nearly every value anew. */
static inline __attribute__((always_inline)) struct motor *motor(void) {
  struct motor *d = (struct motor *)MOTOR;
  __asm__("" : "+r"(d));
  return d;
}

static inline __attribute__((always_inline)) struct learned *learned(void) {
  struct learned *l = (struct learned *)LEARNED;
  __asm__("" : "+r"(l));
  return l;
}

SPARE("dfec") s32 within(s32 v, s32 low, s32 high) {
  return v < low ? low : v > high ? high : v;
}

/* How far v is out of a range to both sides of 0: 0 in it. */
SPARE("d3a0") s32 beyond(s32 v, s32 range) {
  if (v > range) return v - range;
  return v < -range ? v + range : 0;
}

SPARE("d6c0") void copy(void *to, const void *from) {
  for (u32 i = 0; i < sizeof(struct tables) / 4; ++i) ((u32 *)to)[i] = ((const u32 *)from)[i];
}

/* A quotient with a sign. */
SPARE("f93c") s32 ratio(s32 a, u32 b) {
  s32 q = UDIV(a < 0 ? -a : a, b);
  return a < 0 ? -q : q;
}

/* The speed at which the platter takes a time from edge to edge, 1/64 edges a second, and that time at a speed. */
SPARE("5554") u32 pace(u32 of) {
  return UDIV(64u * EDGE, of);
}

/* A phase's share of a drive: the sine at i, 0-399 to a period. */
SPARE("6118") s32 wave(s32 i, u32 size) {
  while (i >= 400) {
    i -= 400;
    __asm__(""); /* or the compiler divides */
  }
  u32 second = i >= 200;
  s32 a = (HALF(SINE + 2 * (second ? i - 200 : i)) * size >> 7) * 839 >> 16; /* / 10000 */
  return second ? -a : a;
}

/* The same for a size with a sign: k times the platter's angle, and a quarter of a period more for a cosine. */
SPARE("e66c") s32 round_wave(u32 which, s32 size) {
  u32 i = ((which >> 1) + 1) * learned()->turn / 8 + (which & 1 ? 0 : 100);
  return size < 0 ? wave(i + 200, -size) : wave(i, size);
}

/* How far out the encoder's edge is at the platter's angle, in 1/EDGE. */
SPARE("d960") s32 misplaced(struct learned *l) {
  s32 error = 0;
  for (u32 i = 0; i < 6; ++i) error += round_wave(i, l->now.error[i]);
  return error * (EDGE / 16384);
}

/* An angle, a turn at most, within the quarter of a turn after which the ripple comes round. */
SPARE("7bb8") s32 quarter(s32 at) {
  while (at < 0) {
    at += PERIOD;
    __asm__(""); /* or the compiler divides */
  }
  while (at >= PERIOD) {
    at -= PERIOD;
    __asm__("");
  }
  return at;
}

/* What a table says for the platter's angle so many edges on, between two of its 50 values, and how much it changes from the
   one to the next: `slope`. */
CODE s32 between(const s16 *r, s32 on) {
  struct learned *l = learned();
  s32 at = quarter(l->turn + on), from;
  u32 part = at >> 4;
  from = r[part];
  l->slope = r[part == PERIOD / PART - 1 ? 0 : part + 1] - from;
  return from + (l->slope * (at & (PART - 1)) >> 4);
}

/* The motor's own pull so many edges on, 1/256, as with one record. `weight` says what it does to the platter. */
SPARE("f8b4") s32 ripple(s32 on) {
  struct learned *l = learned();
  const struct motor *d = (const struct motor *)((const u8 *)l + (MOTOR - LEARNED)); /* motor(), from the address at hand */
  /* a platter that is held has the pull of one that turns slowly, the calibration's: at a higher speed the table also takes
     in what only shows there */
  const s16 *r = l->now.ripple[d->side];
  if (l->found && d->has == HOLDING) r += CALIBRATED->ripple[0] - l->now.ripple[0];
  return between(r, on);
}

/* In a turn the Hall sensors change 48 times, each time a few edges from where it should be. A calibration measures that. After
   power-on it tells the platter's angle: of the eight periods it may be in, the right one is that for which 25 changes in a
   row, all on the way forwards or all on the way back, are all as far from the measured ones. From then on, and in the
   calibration from its first stop on, the rotor's angle goes by the platter's, and the sensors no longer count: the mean of
   their last changes moves by an edge or more in a turn. On the way back they change later, by an edge or more in all: a
   calibration measures that too, `behind`, when it goes from reverse to forwards, and what is found on the way back takes it
   into account, until the platter runs forwards and the angle is found anew.
   The motor's field reaches the sensors too: at its greatest force they change 2.16 edges further on the way that it pulls.
   Without that taken off, the changes during a start from rest would put the angle out by an edge. */
ONCE void mark(struct motor *d) {
  struct learned *l = learned();
  u32 i = (l->turn + 33) * 983 >> 16, best = 0; /* / 66.7 */
  s32 least = 0xFFFF, next = 0xFFFF;
  s32 off = bounded(l->turn * 8 - (s32)(i * 8533 >> 4) - (d->current >> 17), 127);
  if (i > 47) i = 0;
  if (BYTE(LEFT)) {
    off = (off - l->now.halls[i] + 2) >> 2;
    l->now.halls[i] += off;
    l->maybe[0].sum += off; /* for `behind` */
    return;
  }
  if (l->found > d->forwards || !(BYTE(OWN) & MEASURED)) return;
  for (u32 n = 0; n < 8; ++n) {
    s32 from = off - CALIBRATED->halls[i], gap = from - l->maybe[n].last;
    l->maybe[n].last = from;
    if (gap < 0) gap = -gap;
    if (!(l->changes & 127)) l->maybe[n].gap = l->maybe[n].sum = gap = 0;
    l->maybe[n].sum += from;
    gap = l->maybe[n].gap += gap;
    if (gap < least) {
      next = least;
      least = gap;
      best = n;
    } else if (gap < next) next = gap;
    if ((i += 6) > 47) i -= 48;
  }
  if ((++l->changes & 127) < 25) return;
  l->changes = 128;
  if (least * 2 > next) return;
  off = ratio(l->maybe[best].sum * 2, 25) + (d->forwards ? 0 : d->behind * 43 >> 10) + 8;
  l->turn += 3200 + best * 400 - (off >> 4); /* the next edges bring it back into its range */
  d->lean = (off & 15) - 8;
  copy(&l->now, CALIBRATED);
  l->best = 4160;
  l->round = 0;
  l->found = 1 + d->forwards;
}

/* What has been learned goes by an angle that is not right any more: a calibration begins anew. */
SPARE("d448") void unlearn(void) {
  for (volatile u32 *p = (u32 *)LEARNED; p < (u32 *)(LEARNED + sizeof(struct learned)); ++p) *p = 0;
  if (BYTE(LEFT)) BYTE(LEFT) = TURNS;
}

/* The rotor's angle counts with the encoder's edges. Where the Hall sensors change, it is known: when it is out by more
   than their own errors, edges have been lost, and it is set. A change can be some 8 edges from its place, 2 more when the
   platter turns back, and while the motor gives all that it has 5 more or beyond, for its field reaches the sensors too. */
ONCE void follow_angle(struct motor *d) {
  u32 hall = WORD(HALLS) >> 13 & 7, was = d->hall;
  if (hall == was || hall == 0 || hall == 7) return;
  s32 to = hall_angle[hall], from = hall_angle[was], step = to - from;
  d->hall = hall;
  if (!was) {
    learned()->turn = to + 33; /* it is within 33 of this until the sensors change */
    return;
  }
  if (step < 0) step += 400;
  if (step > 200) to = from; /* on the way back */
  step = (quarter((learned()->turn - to) * 2 + 400) >> 1) - 200; /* within half a period to either side */
  if (!d->known || beyond(step, 20)) { /* it was not known, or edges have been lost */
    unlearn();
    learned()->turn = to;
    d->known = 1;
  } else if (!learned()->found) d->lean += (step * 16 - d->lean) >> 3; /* the mean of about the last 8 changes */
  if (d->same < 50) learned()->changes = 0; /* it has turned round since the last one */
  mark(d);
}

/* Notes a word about the held platter in RECORD:
   - when the motor takes it to hold it: 2, `turn` from bit 2 on, LEFT from bit 14 on, bit 18 `side`, from bit 19 on LOCK's
     two bits, and from bit 21 on how long the motor has braked it before, in 2^16 ticks of the clock;
   - for each edge after that, unless the field moves: 1 if it went forwards, and how long after that it came, in ticks but for
     the last two bits. But not for one more than 8 edges from the platter's place: a hand that starts it gives more than a
     hundred, which would push the stops before out of the list. */
SPARE("b0e4") void note(u32 what) {
  u32 *to = (u32 *)RECORD, at = *(u8 *)to;
  *(u8 *)to = at + 1;
  to[1 + at] = what;
}

/* The edges that the interrupt has written since the last pass, and the clock. */
CODE void edges(struct motor *d) {
  u8 in;
  u32 now;
  do { /* anew when an edge has come between the two: its interrupt takes 14 microseconds at most, in which the platter goes on */
    in = d->edge_in;
    now = d->clock;
    now += (0 - WORD(SYSTICK + 8) - now) & 0xFFFFFF;
  } while (in != d->edge_in);
  d->clock = now;
  while (d->edge_out != in) {
    u32 e = d->edges[d->edge_out++ & 31], at = now - ((now - (e >> 8)) & 0xFFFFFF);
    u8 forwards = e & 1;
    s32 to = forwards * 2 - 1;
    d->position += to;
    if (forwards != d->forwards) {
      if (d->same != 1) d->flips = 0;
      else if (d->flips < 15) ++d->flips;
      d->same = 0;
      if (d->has == HOLDING) { /* how often in a row has it swung by 2 edges or more past its place, each time within 45 ms, which
                                  no hand does, or within 0.4 s by the motor's work? When a hand rocks the platter, the motor
                                  takes work from it */
        s32 here = d->position - to - d->anchor, way = here - d->turned;
        u32 took = at - d->pulled_at;
        d->shakes = beyond(way, 1) && here * d->turned <= 0
                        && (took < 33 << 16 || (took < 73 << 18 && d->work + d->worked > 0)) ? d->shakes + 1 : 0;
        d->pulled_at = at;
        d->turned = here;
        d->worked = d->work;
        d->work = 0;
      }
    }
    d->work += d->acting * to;
    if (d->same < 99) ++d->same;
    d->times[d->times_in++ & 7] = at;
    if (d->has == HOLDING && !(d->moves | ((d->position - forwards - d->anchor + 8) >> 4)))
      note(((at - d->since) & ~3) | forwards);
    /* The springs bend with the platter until they give way. The push against them keeps it from swinging back after a stop;
       once they give way, that push would only help a platter that creeps on, so each edge takes from it instead. */
    s32 bent = d->rub[0] + SPRING * to;
    d->rub[0] = bounded(bent, d->grip);
    d->rub[1] -= bent - d->rub[0];
    struct learned *l = learned();
    l->turn += to;
    if (l->turn > 3199) l->turn -= 3200;
    if (l->turn < 0) l->turn += 3200;
    d->forwards = forwards;
    d->edge_at = at;
  }
  follow_angle(d);
}

/* The motor's three phases, sines a third of a period apart. A drive, positive forwards, is a quarter of a period ahead of the
   rotor, and by LAG more, because the motor's current follows the phases late; above 12000 the sines' tops are cut. In a hold
   the field is added, which stands still and points to where the rotor belongs; its place within an edge, which the angle leaves
   out, comes to it as a small drive. No phase gets a pulse of 1 to 3 counts, some 60 ns at most, as the firmware gives none of
   1 or 2: the lowest two bits are left out. */
CODE void set_phases(struct motor *d, s32 force) {
  s32 field = d->field;
  force += field * ((d->tilt & 15) + ((d->seat >> 14) * 179 >> 15)) >> 10;
  u32 size = force < 0 ? -force : force;
  s32 at = learned()->turn + 400 - ((d->lean + 8) >> 4);
  s32 i = at + (force < 0 ? 167 : 367) + ((d->speed >> 16) * LAG * 839 >> 23); /* / 10000 */
  s32 j = at + 267 + (d->tilt >> 4) - bounded(d->position - d->root, 99);
  volatile u32 *c = (volatile u32 *)PHASES;
  for (u32 n = 0; n < 3; ++n, c += 4, i += 133, j += 133) {
    s32 a = wave(i, size);
    if (field) a += wave(j, field);
    a = bounded(a, FULL_DRIVE);
    c[a < 0 ? 0 : 2] = 0;
    c[a < 0 ? 2 : 0] = (u32)(a < 0 ? -a : a) >> 2 << 2;
  }
}

/* What an acceleration, 25000 edges per second squared at most, adds to a speed in 1/65536 edges a second in 48000 ticks at
   most. */
SPARE("e66c") s32 change(s32 acceleration, u32 time) {
  return (acceleration * (s32)time >> 8) * 179 >> 9; /* * 65536 / 48000000 */
}

/* The motor's force once its current has followed a drive, given times 256: with one record on the platter, */
SPARE("e370") s32 force(s32 drive) {
  s32 size = drive < 0 ? -drive : drive, more;
  if (size > TOP << 8) size = TOP << 8;
  more = within(size - (KNEE << 8), 0, TOP << 8);
  size = (((size - more) * GAIN >> 8) + (more * 290 >> 8)) * 655 >> 16; /* / 256 / 100 */
  return drive < 0 ? -size : size;
}

/* and with what lies on it. */
SPARE("b640") s32 pull(s32 drive, struct motor *d) {
  return force(drive) * d->weight >> 8;
}

/* The drive for a force with one record: the other way round. Of the two straight lines, up to KNEE and above it, the lower
   one counts. */
SPARE("f9a0") s32 drive_for(s32 force) {
  s32 size = force < 0 ? -force : force, drive = size * 19052 >> 14, more = (size * 353 >> 10) + 1408; /* / 0.86, / 2.9 */
  if (drive > more) drive = more;
  return force < 0 ? -drive : drive;
}

/* What the running platter tells, once in every 16 edges, while it runs evenly and no hand is at it; `ahead` is how far off its
   speed is.
   - The motor pulls unevenly by its angle: what `other` differs from its mean by. That comes about 7 ms late. The neighbours
     get half as much, because finer changes than that time is known for would build up. What a calibration has measured is the
     better known: there it returns to, slowly.
   - Where the encoder is out, the motor moves the platter to and fro to follow it, and the force for that tells how far. The
     faster the platter, the more so, compared with what else pulls at it as often: so this counts by the square of the speed,
     and what has been learned at a higher speed stays.
   - Above 96 rpm nothing is learned: there the motor is close to its limit, and its force does not follow the drive as below.
   - A calibration runs 24 turns at 80 rpm and 16 in reverse, which tell the encoder's error, then 16 at 16 2/3 in reverse and
     16 forwards for the motor's pull, of which it takes over less and less each time. Then it stops the platter twelve times,
     twice forwards, twice in reverse, and so on. It holds it as the lock does, soft in the first four stops, then medium, then
     firm, and lets it turn once before the next stop. Each way has stops from 8 1/3 and 117 rpm, the slowest and the fastest
     speed. Between the stops nothing is learned, and the turns are only counted, whatever the speed, so that this ends on a
     turntable that does not reach 117 rpm too. serve() starts the platter again, and ends the calibration. */
ONCE void learn(struct motor *d, s32 ahead) {
  struct learned *l = learned();
  s32 v = d->speed >> 16, off = l->total >> 4, size = v < 0 ? -v : v;
  u8 part = l->turn >> 4;
  if (part == l->part) return;
  l->part = part;
  s32 left = BYTE(LEFT), turns = left - STOPS, cut = bounded(off, 300 * 256);
  /* A hand pulls harder than that for more than twice 16 edges in a row: what only the edges' times do is over in the next 16.
     A calibration waits for one only when it pulls much longer. Nothing has been learned when it begins, and on a turntable
     with more friction that alone goes beyond 300 again and again: it would never end. */
  l->over = cut != off ? l->over + 1 : 0;
  l->total = 0;
  if ((u32)(left - 1) >= STOPS) { /* not between a calibration's stops */
    if (d->thrown || d->soft || size >> 8 > 19 || l->over > left + 2 || beyond(ahead, 16 << 16)) l->skip = 60;
    if (l->skip) {
      --l->skip;
      l->round = 0;
      l->mean += off >> 4;
      return;
    }
    l->mean += off >> 6;
    off = cut;
    s32 more = turns > 0 ? 2 << (((turns - 1) & 15) >> 2) : 4;
    s32 at = l->turn - (v * 7 >> 10) + (v < 0 ? PART / 2 : -PART - PART / 2);
    at = quarter(at) >> 4;
    for (u32 n = 0; n < 3; ++n) {
      s16 *r = &l->now.ripple[d->side][at];
      s32 back = turns > 0 ? 0 : *r - (l->found ? r[CALIBRATED->ripple[0] - l->now.ripple[0]] : 0);
      *r = bounded(*r + (off * more >> (n == 1 ? 7 : 8)) - (back >> 8), 25000);
      if (++at == PERIOD / PART) at = 0;
    }
    for (u32 i = 0; i < 6; ++i) {
      if (!l->round) l->sum[i] = 0;
      l->sum[i] += round_wave(i, d->acting * 8);
    }
  }
  if (++l->round < 200) return;
  l->round = 0;
  if (left) {
    BYTE(LEFT) = --left;
    if (left == STOPS + 16) l->maybe[0].sum = 0; /* from here on it turns forwards */
    if (left == STOPS) {
      d->behind = l->maybe[0].sum;
      copy(CALIBRATED, &l->now);
      d->lean = 0;
      l->found = 2;
    }
    if (left <= STOPS) { /* the platter stops, as with START/STOP */
      BYTE(PANEL20 + 1) ^= 9;
      d->running = 0;
      return;
    }
  }
  if (size < l->best - (l->best >> 3)) return;
  if (size > l->best) l->best = size;
  for (u32 i = 0; i < 6; ++i) l->now.error[i] = bounded(l->now.error[i] + ratio(l->sum[i], (i / 2 + 1) * (i / 2 + 1) * 32), 16000);
  d->place += l->out; /* the platter is where it was */
  l->out = misplaced(l);
  d->place -= l->out;
}

/* The platter's place between two edges, its speed, and what else pulls at it: `other`, a hand and, unless the motor holds the
   platter, the friction, without the part of it that grows with the speed.
   - The motor's current would go on to a drive above TOP, but its force does not grow there.
   - Between two edges the place and the speed go on as the motor's force and the rest should change them. The held platter is
     drawn to its place by the field, and pulled back by the friction, a spring that gives way after 6 edges: `rub` follows it.
   - At an edge the place is known. What it is off by, over the time since the edge before, corrects the speed and `other`, but
     not while a start or a stop measures `weight`.
   - When an edge is overdue, by an eighth of the way, the platter is at most as fast as that allows.
   - `ahead` is the speed that the platter will have once the drive has come to balance the rest: what a new command can still
     change. That takes the shorter, the more serve() overdrives the current: `lead`. */
/* What pulls at the platter besides the motor: `other`, and the friction against its way. A platter that runs loses 0.25/s of its
   speed to that. One that is held creeps less, as the recordings of a turntable's stops show: its bearing resists with some 15
   for each edge a second, up to 30. Only 4 of that is reckoned with: where a bearing resists less, the platter swings to and
   fro after a stop, and `calm` can only act against a swing that is not taken to have ended. */
CODE s32 rest(struct motor *d, s32 v) {
  return (d->other >> 8) - (d->has == HOLDING ? bounded(v >> 14, 32) : v >> 18);
}

ONCE void estimate(struct motor *d) {
  struct learned *l = learned();
  u32 now = d->clock, time = now - d->served_at, idle = now - d->edge_at;
  s32 v = d->speed, x = d->place, a, held = 0, acting, has = drive_for(d->current >> 8);
  u8 slot = now >> 14;
  while (d->slot != slot) d->line[++d->slot & 3] = d->given;
  d->served_at = now;
  if (time > 188 << 8) time = 188 << 8; /* 1 ms */
  a = (d->line[(slot - 2) & 3] - has) * (s32)(time >> 3) >> 10;
  /* The current goes on from the drive that it `has` followed so far to the given one: within 15 ms below KNEE, and within
     13 above it, as a turntable's recordings have shown. The brake has to know that well, for it lets go by it; what is left
     of its error `glide` makes up for. In a hold 5 ms are taken below KNEE: with these the platter comes to rest soonest
     after a knock; with 15 it would often go on trembling over one edge. */
  d->current = bounded(d->current + (a * (d->has == HOLDING ? 116 : beyond(has, KNEE) ? 150 : 41) >> 4), MOST << 8);
  acting = d->acting = (d->current >> 8) * d->weight >> 8;
  s32 own = ripple(0); /* the motor's own pull, and in a hold the friction: forces, which move a heavier platter less */
  if (d->has == HOLDING) {
    held = bounded(bounded(d->counted - d->root, 30) * EDGE + x - d->seat, 183 << 21) >> 12; /* 8 edges */
    held = (held * (pull(d->field << 8, d) >> 6) >> 5) * 179 >> 16; /* 2 pi / 400 of the field's force for each edge */
    /* In the first second after a stop the friction is taken to balance the push, for the platter stays where the two do, and
       to be a spring about that place, as stiff as the field. What was left over would have the platter seem to creep, and `by`
       and `calm` would go by that. Later, or once a hand has touched it, something else may move the platter, and then the
       friction is what `rub` tells. */
    s16 *rub = d->rub;
    if (!(d->learned | d->touched)) {
      ++rub;
      held *= 2;
    }
    own -= *rub * 16;
  }
  acting -= held;
  if (d->has != BRAKING) acting += own * d->weight >> 16;
  a = acting + rest(d, v);
  if (d->served_in != d->times_in) {
    u32 before = time > idle ? time - idle : 0;
    u32 took = d->edge_at - d->fixed_at + (d->has == RUNNING ? 61 << 12 << d->soft : 187 << 11); /* + 5.2 or 8 ms */
    s32 *uneven = &d->uneven[(d->position + !d->forwards) & 3], line = (d->forwards ? 0 : EDGE - HYSTERESIS) + *uneven, off;
    line -= l->out += (misplaced(l) - l->out) >> 3; /* the sine has steps, of 8 edges */
    s32 more = change(a, before);
    x += ((v + more / 2) >> 12) * (s32)((before + 8) >> 4);
    v += more;
    off = bounded(bounded(d->position - d->counted, 30) * EDGE + line - x, 183 << 20); /* 4 edges */
    x = line;
    if (d->has == RUNNING && !beyond(off, EDGE / 8 - 1)) { /* a fifth of that is the edge's own error */
      x -= (off >> 8) * 51;
      *uneven = bounded(*uneven - (off >> 6), EDGE / 8);
    }
    s32 per = over(took >> 7), size = (off >> 10) * per >> 11; /* edges a second, * 256 */
    /* 1.8 or 1.6 times that, and 1.4 or 1.1 times that over the time */
    s32 faster, stronger = size * per >> 9;
    if (d->has == RUNNING) {
      faster = size * 459;
      stronger *= 65;
    } else {
      faster = size * 410;
      stronger *= 50;
    }
    v += faster;
    if (d->has != BRAKING && d->strong != WEIGHING) d->other = bounded(d->other + stronger, 10240 * 256);
    if (d->has == RUNNING) l->total += d->other - l->mean;
    a = acting + rest(d, v);
    d->served_in = d->times_in;
    d->counted = d->position;
    d->fixed_at = d->edge_at;
    if (time > idle) time = idle;
  }
  s32 out = l->out, more = change(a, time), low = -(EDGE / 8) - HYSTERESIS;
  x += ((v + more / 2) >> 12) * (s32)((time + 8) >> 4); /* rounded: what is cut off in each pass would add up */
  v += more;
  x += out; /* the encoder gives the next edge as much earlier */
  if (x > 103 << 19 || x < low) { /* 1 1/8 edges */
    x = within(x, low, 103 << 19);
    s32 most = UDIV(229 << 18, within((now - d->fixed_at) >> 8, 32, 1 << 20)) << 8;
    v = bounded(v, most);
    if (d->has == HOLDING) d->other -= (a * (s32)(time >> 4) >> 4) * 140 >> 12; /* within about 40 ms */
  }
  d->place = x - out;
  d->speed = v = bounded(v, 7168 * 65536);
  /* what the current goes on doing after this pass, by `lead`: * 6.55, as a tenth of a millisecond adds to the speed */
  if (d->lead != d->led) {
    d->led = d->lead;
    d->soon = (over(d->lead << 5) * 91 >> 8) - 52; /* ((LAG + 8) * 64 / lead - 8) * 6.55 */
  }
  d->ahead = v + a * d->soon;
}

/* The control takes the motor; from the firmware, with the platter's speed over the last four edges and the motor's force of
   the last 3 ms. */
CODE void take(struct motor *d, u32 as) {
  u32 now = d->clock, idle = now - d->edge_at, took = d->edge_at - d->times[(d->times_in - 5) & 7];
  if (d->has == as) return;
  if (!d->has) {
    s32 speed = d->same > 4 && took > 31999 && idle < took ? UDIV(183 << 20, took) : 0; /* 4 edges */
    d->served_at = now;
    d->served_in = d->times_in;
    d->counted = d->position;
    if (!d->forwards) speed = -speed;
    d->place = 183 << 17; /* half an edge */
    d->speed = speed * 65536;
    d->fixed_at = speed ? d->edge_at : now;
    d->current = force(d->drive_smooth * 8) << 8;
    d->given = d->drive_smooth >> 5;
    d->acting = pull(d->drive_smooth * 8, d);
    d->smooth = d->acting * 64;
    d->slot = now >> 14;
    for (u32 i = 0; i < 4; ++i) d->line[i] = d->given;
  }
  if (as == HOLDING) note((now - d->since) >> 16 << 21 | (BYTE(LOCK) + BYTE(LEFT)) << 14 | d->side << 18 | learned()->turn << 2 | 2);
  d->other = as == HOLDING ? 0 : -bounded(d->speed >> 2, FRICTION * 256); /* all of it from 2 edges a second on */
  /* Against the friction's spring, which would swing a stopped platter back. The push that keeps it where it is goes only partly
     with the friction. */
  d->rub[1] = d->rub[0] * 3 >> 3;
  if (d->has == BRAKING) d->rub[1] += d->creep[d->side] * 16;
  else d->touched = 1; /* the brake has set it to 0 */
  d->has = as;
  d->since = now;
  d->root = d->anchor = d->rest = d->position;
  d->seat = d->spot = within(d->place, 0, EDGE);
  d->due = now;
  d->pushed_at = now - (1 << 24);
  d->shakes = d->strong = d->learned = d->moves = 0;
  d->tilt = d->next;
  d->sum = d->level = 0;
  if (as != RUNNING) d->thrown = 0;
}

/* The motor is not to give all that it can: the torque is below 100, and no calibration runs. */
SPARE("d920") u32 yields(void) {
  return HALF(ADC + 0x22) != FULL_DRIVE && !BYTE(LEFT);
}

/* The platter is to be held when it stands. */
SPARE("e304") u32 holds(void) {
  return (BYTE(LOCK) || BYTE(LEFT)) && BYTE(PANEL20 + 4) & 1;
}

/* Whether note 16 or Control Change 90 has the platter. They take it where it is, or can stop at the earliest; the motor
   holds it from then on, at a place that moves. */
CODE u32 guide(struct motor *d) {
  u32 was = BYTE(GUIDED), is = BYTE(GUIDE) != NOWHERE;
  BYTE(GUIDED) = is;
  if (is && was != 1) {
    s32 v;
    take(d, HOLDING);
    d->touched = 1;
    d->aim = d->late = 0;
    d->go = d->speed;
    v = d->go >> 16;
    v = d->root + ratio(v * (v < 0 ? -v : v), 12000);
    if (was) d->asked_at = d->clock;
    if (was || beyond(v - d->center, 30)) d->center = v; /* without the note, a platter that has only settled goes back there */
  }
  return is;
}

/* The field goes on, at the speed `go`, and with it the place to keep. */
CODE void slide(struct motor *d, s32 time) {
  d->seat += (d->go >> 10) * time;
  for (; d->seat >= EDGE; d->seat -= EDGE, ++d->root) __asm__(""); /* or the compiler divides */
  for (; d->seat < 0; d->seat += EDGE, --d->root) __asm__("");
  if (d->moves) {
    d->anchor = d->root;
    d->spot = d->seat;
    d->shakes = 0;
    d->pushed_at = d->clock;
  }
}

/* `grip`, `glide` and `creep` as they are without a calibration, and in one until it measures them. */
__attribute__((noinline)) CALLED unmeasured(void) {
  u32 *d = (u32 *)motor();
  d[1] = GLIDE << 16 | GRIP;
  d[2] = KIND << 16 | (CREEP_BACK & 255) << 8 | CREEP;
}

/* A calibration measures all that in its first stop, and the friction. 1.4 s after it the field goes forwards over 53 parts of
   the turn, 16 edges each, 32 edges a second, and then back over the same ones. The friction keeps the platter behind the
   field, by as much each way. At each new part `by`, the platter's way from the field's place, is written to RECORD. The field
   waits for a platter that is held: until that has followed over all parts, the calibration does not go on. On the first three
   parts of each way the friction has yet to bend its springs: forwards the last three, which are the same ones a quarter of a
   turn on, take their place, and back they do not count.
   So there are two numbers for each of the 50 parts of a quarter of a turn, after which the motor's magnets come round. What is
   between the two is the friction's doing, `lag`, 1/512 edge, and as good as the same for all; and their mean, `off`, is how far
   the rotor stands there from where `next` has placed it in this hold: PLACES. `lag` follows the numbers over 16 rounds, and
   takes 8 edges at most for true at first, and half an edge at last; `off` changes by 1.5 edges at most from one part to the
   next. So a jolt that the platter gets on the way changes little.
   The field is the one that holds the platter after a stop, so whatever else pulls at the platter is in these places. Half of
   `lag` is the friction: the field's force for each edge is 25, and 24 counts for a platter that stands, which has a little
   less.
   Returns 0 before the field goes, 1 while it does, and 2 after that. */
CODE u32 swept(struct motor *d, s32 by, s32 time) {
  struct learned *l = learned();
  s16 *seen = (s16 *)(RECORD + 4 + 1024);
  s32 n = l->round, to = n < LEG ? 1 : -1, part = quarter(l->turn) >> 4, gone = (part - l->part) * to;
  if ((d->clock - d->since) >> 24 < 4) { /* 1.4 s */
    l->round = 0;
    l->part = part;
    d->touched = 1;
    /* Until this is measured, the field's place is `next` alone, and the friction GRIP, whatever the last calibration has
       measured: up to that serve() does not help the platter along, which would make the friction seem less than it is. And
       the stops that follow find `glide` and `creep` anew. */
    unmeasured();
    return 0;
  }
  d->moves = 1;
  d->go = to * (SWEEP << 16);
  slide(d, time);
  /* serve() gives way to a platter that is further from its anchor than the hold's greatest drive reaches, some 16 edges: the
     field's place then goes with the platter, and so waits for one that is held. Here that is too close, for where the Hall
     sensors place the rotor, which is not known yet, and the friction keep the platter from the field's place as well. With
     the anchor a quarter of the way from the platter to the field's place, it is four times as far. */
  d->anchor = d->position - ((d->position - d->root) >> 2);
  d->rub[1] = 0;
  if (gone != 1 && gone != 1 - PERIOD / PART) return 1;
  l->part = part;
  if ((u32)(n - LEG) > 2) seen[n < LEG ? part : part + PERIOD / PART] = by;
  l->round = ++n;
  if (n < 2 * LEG) return 1;
  l->round = 0;
  s32 lag = 0, off = 0;
  for (s32 most = 128; most; most -= 8) {
    for (n = 0; n < PERIOD / PART; ++n) {
      s32 there = seen[n], back = seen[n + PERIOD / PART];
      lag += bounded(back - there - (lag >> 5), most);
      off += (bounded(there + (lag >> 6) - off, 24) + bounded(back - (lag >> 6) - off, 24)) >> 1;
      PLACES[n] = -off;
    }
  }
  d->grip = within(lag * 3 >> 3, 256, 4000);
  return 2;
}

/* The way of that place, the field's, to where the platter is asked for: `most` is the motor's force. Returns the
   acceleration.
   - GUIDE is its way from `center`: 127 steps for the whole arc.
   - A value that follows soon after another, or is far from it, is taken over within 11 ms; single steps within 44 ms, so
     that the platter does not jerk.
   - The field's speed grows by seven eighths of what the motor can do, and in time falls by as much: the platter comes to
     rest where it is to be. While the value goes on changing, the way is shorter: as if the field had to slow down only to
     0.7 of the speed at which the place asked for moves. */
ONCE s32 move(struct motor *d, s32 time, s32 most) {
  u32 gap = d->clock - d->asked_at;
  s32 value = (s8)BYTE(GUIDE), to = value * BYTE(ARC) * 6501, step = value - d->asked, v = d->go >> 16, f, way, a; /* 1600 edges / 127 / 127 */
  if (step) {
    d->eased = gap < 1200000 || beyond(step, 3) ? 5 : 7;
    d->asked = value;
    d->asked_at = d->clock;
  }
  d->aim += ((to - d->aim) >> 8) * time >> d->eased;
  d->late += ((d->aim - d->late) >> 8) * time >> 7;
  f = bounded((d->aim - d->late) >> 12, 2000);
  way = ((d->center - d->root) << 8) + (d->aim >> 8) - ((d->seat >> 8) * 179 >> 17); /* 1/256 edges */
  d->moves = beyond(way, 128) || beyond(d->go, 65536);
  most -= most >> 3;
  a = bounded((way - ((v - f) << 3) - ratio((v * (v < 0 ? -v : v) - f * (f < 0 ? -f : f)) * 16, most >> 3)) * 16, most);
  d->go = bounded(d->go + change(a, time * 64), 7168 * 65536);
  slide(d, time);
  return a;
}

/* A hand has started the platter: a press of START/STOP. */
SPARE("d638") void start(struct motor *d) {
  BYTE(PANEL20 + 9) |= 1;
  d->has = FIRMWARE;
  d->armed = 0;
  d->thrown = 1;
}

/* One pass of the control: sets the phases, or gives the motor back, whose phases the caller then switches off. */
CODE void serve(struct motor *d) {
  edges(d);
  u32 now = d->clock, idle = now - d->edge_at, time = (now - d->served_at) >> 6, left = BYTE(LEFT);
  u32 run = left > STOPS ? STOPS + ((left + 3) >> 4) : left, back = (left ? run >> 1 : BYTE(PANEL20)) & 1;
  estimate(d);
  s32 v = d->speed, p = d->position, x = d->has == RUNNING ? d->place : within(d->place, 0, EDGE), damp = DAMP >> d->loose;
  u32 weak = d->has == RUNNING && yields();
  s32 most = MOST * d->weight >> 8, limit = KEEP, to = 0, out = 0, stiff = 100, want, drive, ahead = d->ahead, lead = 256;
  s32 calm = 0, near;
  /* the lock's strength; in a calibration `stage` is 1, 2 and 3 for the soft, the medium and the firm stops, else 4 */
  u32 lock = BYTE(LOCK), stage = (16 - left) >> 2;
  if (left) lock = stage << 5;

  if (d->has == BRAKING) {
    s32 more = (d->side ? -d->glide : d->glide) * 4096;
    ahead += more;
    if (!(beyond(ahead, 5 * 65536) || beyond(d->current, 516 * 256)) || idle >> 22 || (now - d->since) >> 27) { /* 0.09 s, 2.8 s */
      if (holds()) { /* it stands; without `more` the hold would take it for one that turns back, and push it on */
        d->speed += more;
        take(d, HOLDING);
      } else d->has = FIRMWARE;
    }
  }

  if (d->has == RUNNING) {
    u32 period = left ? stop_periods[run - 2] << 9 : within(WORD(MOTION + 0x4C), 2000, 1 << 20);
    s32 spot;
    if (period != d->period) {
      d->period = period;
      d->target = pace(period);
    }
    d->side = back;
    near = NEAR + (period >> 16) * FARTHER;
    for (; now - d->due >= period; d->due += period) { /* once, but after a long pass */
      d->anchor += back ? -1 : 1;
      __asm__(""); /* or the compiler divides */
    }
    out = bounded(p - d->anchor, 1);
    d->anchor = p - out;
    spot = (now - d->due) * (d->target >> 6);
    to = d->target << 10;
    if (back) {
      spot = EDGE - spot;
      to = -to;
    }
    out = out * EDGE + x - spot;
    damp = RUN >> d->soft;
    stiff = BEHIND >> d->soft;
    ahead = bounded(ahead - to, 3000 * 65536);
    /* The motor's force follows the drive in 10 ms. To be faster serve() overdrives the current, by `lead` / 64 of what it is off
       by, which makes noise of the encoder's errors: a third more than needed, and from 4 edges a second the more, the further
       off the speed is. */
    lead = within(86 + (((ahead < 0 ? -ahead : ahead) >> 16) - 4) * 12, 86, weak ? 86 : 256);
    s32 far = beyond(ahead, 16 * 65536);
    if (beyond(d->other, 1000 * 256)) d->sum = 0;
    else if ((d->sum += time) >> 14 || !far) d->thrown = 0; /* 22 ms */
    ahead += far * 2;
  }

  if (d->has == HOLDING) {
    u32 guided = BYTE(GUIDED);
    if (guided) lock = 96;
    s32 far, step = within(time, 0, 750), push = 0, by, sweep = 0;
    stiff = STIFF * (lock + 32) >> 2 * d->loose;
    limit = (lock * lock + 2976) >> 1; /* the hold's greatest drive: 2000 for soft, 3536 for medium, and for firm all */
    if (d->hot >> 24) limit = bounded(limit, COOL); /* after 22 s */
    most = pull(limit << 8, d);
    if (guided) {
      push = move(d, step, most);
      ahead -= d->go + push * d->soon;
      push += v >> 18;
      /* at `center`, and without the note, that ends 1.4 s after the value has changed */
      if (!BYTE(HELD) && !d->asked && (now - d->asked_at) >> 26) BYTE(GUIDE) = NOWHERE;
    }
    by = bounded(p - d->root, 60) * 16 + (((x - d->seat) >> 14) * 179 >> 15); /* the platter's way from the field's place, 1/16 edge */
    if (!((now - d->since) >> 22 | d->learned)) { /* what moves the platter in the first 87 ms: how the brake let go, no hand */
      d->sum = bounded(by, 32);
      d->other = 0;
    }
    /* until the field's place is known, what it is off by may pull as hard as a light hand */
    s32 least = left ? 1 << 20 : HAND << !(BYTE(OWN) & MEASURED), hand = beyond(d->other >> 8, least);
    /* The field's place by the platter's angle: see swept(). Once this hold has measured `next`, the field stays as it is.
       While a calibration's first stop measures all that, the platter is only calmed, and more so where it differs by 48
       edges a second from the field: after a push it is to swing out soon, but what holds it otherwise would have it follow
       too closely. */
    if (left == STOPS) {
      if ((sweep = swept(d, by, step))) ahead -= d->go;
    } else if (learned()->found && !d->learned) d->tilt = d->next - d->lean + between(PLACES, -PART / 2);
    if (idle >> 22) { /* it stands: unless a hand is at it, this is the place to keep */
      if (!beyond(d->other >> 8, least - 80)) d->anchor = p;
      d->rest = p;
    } else if (d->same == 1) d->rest = p; /* it has just turned round */
    /* beyond the greatest drive the platter gives way, and stays where the hand leaves it */
    out = p - d->anchor;
    far = beyond(out, within((most * 94 >> (16 - 2 * d->loose)) + 3, 1, 30));
    if (far) {
      d->root += far;
      d->anchor += far;
      out -= far;
      d->shakes = 0;
      d->go = v + bounded(d->go - v, 200 * 65536);
    }
    /* Near its place the field alone holds the platter: the encoder's edges are too far apart to see it move there. This free
       zone goes along with a platter that has come to rest, for at the zone's end the drive could push it to and fro over an
       edge. The field stays where it is. While a hand is on the platter, and for 0.35 s after that, there is less of
       the zone, or it would feel like play: half an edge to either side when the lock is firm, 1 or 2 when it is medium or
       soft. */
    out = out * EDGE + x - d->spot;
    if (hand) {
      d->pushed_at = now;
      d->touched = 1;
    }
    else if ((now - d->pushed_at) >> 27) d->pushed_at += 1 << 26; /* or in 89 s the clock would come round to it */
    out = sweep ? 0 : beyond(out, now - d->pushed_at < 1 << 24 ? 2 * ZONE >> (lock >> 5) : ZONE);
    /* To answer a hand at once serve() overdrives the current, but not for the single edges of a platter that hardly moves,
       which would become kicks: from 16 edges a second on. */
    /* A platter that goes back and forth over one edge may turn by next to nothing: the time between tells its speed badly, and
       to act on that would push it over the edge again. So what is done about its speed is halved with each time; but not
       while a hand pulls at the platter. */
    if (d->same == 1 && !hand) ahead >>= d->flips;
    lead = within((((ahead < 0 ? -ahead : ahead) >> 16) - 5) * 6, 64, 256);
    /* 8 for each edge a second: too weak to move a platter that stands. But on top of the push after a stop it can, so the hold
       has to begin with the right speed. */
    calm = bounded(ahead, SLOW << 16) >> 13;
    ahead = beyond(ahead, SLOW << 16 << sweep * 3);
    /* The field comes on within 20 ms, but not until the Hall sensors have changed after power-on, for before that nothing tells
       the rotor's angle.
       A platter that is only held rests within 2.3 edges of the field's place wherever the friction has left it. After a
       second, the last one without a hand, what it is off by beyond that corrects `next`, by two edges at most: that says how
       far the rotor stands from where the Hall sensors and the encoder place it. But not in a calibration, whose first stop
       has measured it better.
       After a stop that second also tells two things:
       - `sum`, how far the platter had gone on after 87 ms: the brake has let go too early, or too late if it had gone back.
         That corrects `glide`: by 8 edges a second for each edge after the calibration's soft stops, which come first, by 4
         after its medium ones, by 2 after its firm ones, and by 1 after those that follow a calibration. 3/16 of an edge are
         right there, for the encoder shows it later when the platter goes back: with less than that the brake would let go too
         late, and throw the platter back.
       - `by`, where the platter is now: it is to be where the brake has let go. If it is not, the motor has pushed too hard
         against the friction, or not hard enough. That corrects the `creep` for that way: by 16 for each edge after the soft
         stops, by 8 after the medium and the firm ones, and by 4 after those that follow a calibration.
       One stop tells little, for the platter still turns a little when the brake lets go, once faster and once slower. But the
       first ones have to find what this turntable needs, which may be far from what the calibration begins with, and the later
       ones should only follow what changes. No stop counts for more than two edges, for something may have pushed the platter.
       The calibration's first stop does not count: in that the field's place is not known yet, and draws the platter away. Nor
       do its stops 10, 7 and 6, the bits of 0x4C0: from 117 rpm, and from 8 1/3 in reverse. After these longest and shortest
       brakes the platter goes on differently, by up to two edges, and a `glide` that suits them would be wrong for all the
       others. The list of the stops shows whether the lock holds then too.
       The calibration's firm stops, after a short and a long brake each way, are its check as well: when the platter has not
       stayed within 0.1 degrees of its place, it turns and stops that way once more, 16 times in all at most: `skip`.
       All this is for the next hold: this one leaves the platter where it is. */
    if (d->known && (d->level += step * 32) > FIELD << 8) d->level = FIELD << 8;
    if (sweep ? sweep > 1 : !d->learned && (now - d->pushed_at) >> 24 > 3) { /* 1.05 s, or 1.4 after a hand */
      d->rub[0] = d->rub[1]; /* the friction balances the push: estimate() goes on from there */
      if (!sweep && d->known) {
        if (!left) d->next = bounded(d->next - bounded(beyond(by, 37), 32), 60 * 16);
        if (!((0x4C0 >> left | d->touched) & 1)) {
          s32 to = 1 - d->side * 2, few = stage >> 1;
          s8 *c = &d->creep[d->side];
          *c = bounded(*c - ((bounded(by, 32) + few) >> few), 120);
          d->glide = bounded(((d->sum * to - 3) * 16 >> stage) + d->glide, 240);
        }
      }
      d->learned = 1;
      if (left < STOPS || sweep) {
        if (stage == 3 && d->sum * d->sum + by * by > 200 && learned()->skip++ < 16) BYTE(LEFT) = ++left; /* once more */
        if (left > 1) BYTE(PANEL20 + 1) |= d->running = 1; /* a calibration goes on, */
        else if (left) {                                   /* or is done */
          BYTE(LEFT) = 0;
          BYTE(OWN) |= MEASURED;
        }
      }
    }

    s32 fast = v;
    far = p - d->rest;
    if (back && far < 0) { /* in reverse, a hand may turn it either way */
      fast = -fast;
      far = -far;
    }
    if (BYTE(AUTO) && !d->running && !guided && fast > FAST << 16 && far > TURN) start(d);
    /* against the friction's spring, but for what a swing of 3 edges to either side changes of it, the motor's own pull, and
       three quarters of a hand that pushes with more than HAND */
    d->rub[1] += beyond(d->rub[0] - d->rub[1], 3 * SPRING);
    want = ((d->rub[1] * 16 - ripple(0)) * d->weight >> 16) - (hand * 3 >> 2) + push;
  } else
    want = (v >> 18) - (d->other >> 8);

  d->lead = lead > d->lead ? lead : d->lead + ((lead - d->lead) * (s32)time >> 13); /* back within 10 ms */
  if (d->has == BRAKING) {
    /* The brake gives all that the motor has, but ends gently: with a force that falls with the speed from some 200 edges a
       second on, 4 rpm, to LAST. With all of it up to the end the platter would still move by up to 13 edges a second when the
       brake lets go, for the last edges tell its speed no better. The firmer the lock, the later that begins, and the sooner
       the platter stands: 32, 36 and 40 for soft, medium and firm. Without the lock it is 44. */
    damp = 29 + (((lock - 1) & 127) >> 3);
    want -= bounded((ahead >> 8) * STOP >> 8, LAST);
  }
  want -= calm + ((ahead >> 8) * damp >> 8) + (((out >> 12) * stiff >> 8) * 179 >> 13);
  if (d->has == RUNNING && d->thrown) { /* a hand has started it: until that has let go, the motor brakes only gently */
    if (back ? want > GENTLE : want < -GENTLE) want = back ? GENTLE : -GENTLE;
  }
  s32 has = drive_for(d->current >> 8), current = has < 0 ? -has : has, target, even = 0;
  if (d->has == RUNNING) { /* against the motor's own pull: `even`, the drive for where the platter will be once the
                              current has followed it, 0.9 ms on and by what changes in 9.5 ms; and what `has` has of that now */
    learn(d, ahead);
    has += drive_for(ripple(0) >> 8);
    even = ripple((v >> 16) * 60 >> 16);
    even = drive_for((even + (((v >> 16) * learned()->slope >> 8) * 622 >> 12)) >> 8);
  }
  want = bounded(want, 30000);
  if (d->lead > 250) d->smooth = want * 64;
  else d->smooth += (want - (d->smooth >> 6)) * (d->has == RUNNING ? 83 : d->lead * d->lead >> 6) >> 5; /* within 3 ms, or faster */
  want = d->smooth >> 6;
  /* the processor cannot divide, and the library takes some 150 cycles for it: so only when `weight` has changed */
  if ((1u << 24) - d->light * d->weight >= d->weight) d->light = UDIV(1 << 24, d->weight);
  target = bounded(want >= most ? KEEP : want <= -most ? -KEEP : drive_for(want * (s32)d->light >> 16), limit);
  if (weak) { /* close to the firmware's command, whose sines without their tops are worth an eighth more; when that is a strong
                 one, any drive between it and none, so that the platter does not become too fast */
    s32 own = bounded(HALF(MOTION + 4) - 0x8000, (DRIVE_LIMIT(HALF(ADC + 0x22)) * 9 >> 3) - near);
    d->lacking = bounded(back ? own - target : target - own, 34);
    target = within(target, (own > 2200 ? 0 : own) - near, (own < -2200 ? 0 : own) + near);
  }
  drive = bounded(has + ((target - has) * d->lead >> 6) - even, 2 * FULL_DRIVE);

  /* What lies on the platter: how much its speed changes while the motor gives all it has, in a stop and in a start from rest,
     by an eighth at most each time, for a hand may be in it. In a hold one always is: only against a hand does the motor give
     so much there. */
  if (beyond(d->current, MOST * 248)) {
    u32 took = now - d->strong_at;
    if (!d->strong) {
      d->strong = 1;
      if (d->has == BRAKING) {
        d->strong = WEIGHING;
        d->touched = 0; /* this stop is going to tell what `creep` has to be */
      } else if (d->has == RUNNING && !beyond(v, 200 * 65536)) d->strong = WEIGHING;
      d->strong_at = now;
      d->strong_v = v;
      d->weight0 = d->weight;
    } else if (took >> 21 && !(took >> 26) && d->strong == WEIGHING) { /* from 44 ms to 1.4 s */
      s32 by = (v - d->strong_v) >> 12, rub = (v >> 16) + (d->strong_v >> 16);
      rub = FRICTION + (rub < 0 ? -rub : rub) / 8;
      if (d->has == BRAKING) rub = -rub;
      by = (UDIV((by < 0 ? -by : by) * 11719, took >> 8) + rub) * 1885 >> 16; /* * 256 / MOST */
      d->weight = within(within(by, d->weight0 - 32, d->weight0 + 32), 128, 350);
    }
  } else d->strong = 0;

  /* does it shake? The running platter: the motor pulls hard one way, then the other, 12 times, each within 50 ms: a hand that
     scratches is slower. The held one: it swings to and fro, counted in edges(). Either control then becomes softer, two times
     at most; after that the firmware has the running platter. The next start takes one back. */
  if (d->has == RUNNING && beyond(d->current, 1290 * 256) && d->pulls != (d->current > 0)) {
    d->pulls = d->current > 0;
    d->shakes = (now - d->pulled_at) >> 21 ? 0 : d->shakes + 1;
    d->pulled_at = now;
  }
  if (d->has == HOLDING) {
    if (d->shakes > 5 && d->loose < 2) {
      d->shakes = 0;
      ++d->loose;
    }
  } else if (d->shakes > 11) {
    d->shakes = 0;
    if (++d->soft > 2) d->has = FIRMWARE;
  }

  if (!d->has) drive = 0;
  d->drive = drive;
  s32 size = drive < 0 ? -drive : drive;
  if (size > FULL_DRIVE) size = FULL_DRIVE + ((size - FULL_DRIVE) * 223 >> 10); /* what the sines without their tops are worth */
  d->given = drive < 0 ? -size : size;
  size = (d->level >> 8) - beyond(current, 2000); /* less of it when the drive is strong */
  d->field = size < 0 ? 0 : size;
  if (current <= COOL) d->hot -= d->hot > time ? time : d->hot;
  else if (!(d->hot >> 25)) d->hot += time;
  if (d->has) set_phases(d, drive);
}

/* The drive / 2 that the motor's routine has just set. One channel of a phase's two is 0, and the six together are 1.73 to 2
   times the amplitude. */
SPARE("5444") s32 drive_now(void) {
  s32 sum = 0;
  for (u32 a = PHASES; a < PHASES + 48; a += 8) sum += WORD(a);
  sum = sum * 67 >> 8;
  return HALF(MOTION + 4) < 0x8000 ? -sum : sum;
}

/* In place of the firmware's brake, a pass of which the motor's routine calls while the brake's flag is set. */
CALLED_AT("f0a8") brake_task(void) {
  struct motor *d = motor();
  if (d->hall && guide(d)) {
    serve(d);
    BRAKE_END();
    set_phases(d, d->drive);
    return;
  }
  if (!d->hall || (!BYTE(LEFT) && (BYTE(ADC + 0x25) || BYTE(PANEL20 + 2) & 4))) {
    d->has = FIRMWARE;
    BRAKE_TASK();
    if (d->hall && holds() && !(BYTE(PANEL20 + 1) & 9)) take(d, BRAKING); /* it has ended: idle_task() stops the platter for good */
    return;
  }
  take(d, BRAKING);
  serve(d);
  if (d->has != BRAKING) {
    BRAKE_END();
    if (d->has) set_phases(d, d->drive);
  }
}

/* In place of the ramps, with which the platter stops within the brake time and, with the firmware's option 8, starts. */
CALLED_AT("6c1c") run_ramp(void) {
  struct motor *d = motor();
  if (!d->hall || !guide(d)) {
    RAMP();
    return;
  }
  BYTE(PANEL20 + 1) &= 0x7F; /* the ramp has ended */
  if (!d->running) brake_task();
}

/* In place of the function that the motor's routine calls in every pass while the platter is stopped. */
CALLED idle_task(void) {
  struct motor *d = motor();
  u32 idle = d->clock - d->edge_at, ready = d->hall && !(BYTE(MOTION) & 0x80) && BYTE(PANEL20 + 4) & 1;
  if (!ready) BYTE(GUIDE) = NOWHERE;
  if (guide(d)) ;
  else if (!ready || (d->has == HOLDING && !holds())) d->has = FIRMWARE;
  else if (!d->has && holds() && idle >> 18 > 54) take(d, HOLDING); /* it has stood still for 0.3 s */
  if (d->has) {
    idle_reset();
    serve(d);
    if (d->has) return;
  } else if (idle > 147 << 15 || d->same == 1) { /* the free platter stands, or has just turned round */
    d->rest = d->position;
    d->armed = ready;
  } else if (d->armed && BYTE(AUTO) && d->same > 4 && idle < 11 << 14) { /* does a hand start it? */
    s32 far = d->position - d->rest;
    if (BYTE(PANEL20) & 1 && far < 0) far = -far;
    if (far > FREE && d->edge_at - d->times[(d->times_in - 5) & 7] < 4 * 48000000 / FAST) start(d);
  }
  MOTOR_OFF();
}

/* While the motor runs, where its routine would set the phases: 1 when the control has set them. `blocks`: the firmware gives
   full drive, as it starts the platter while the torque is below 100. */
__attribute__((section(".spare.6fc0"), used)) u32 regulate(u32 blocks) {
  struct motor *d = motor();
  if (!d->hall || !guide(d)) {
    if (!d->hall || (blocks && d->has != RUNNING && yields()) || d->soft > 2) {
      d->has = FIRMWARE;
      return 0;
    }
    take(d, RUNNING);
  }
  serve(d);
  return 1;
}

/* In place of the full drive by the Hall sensors, with which the firmware starts, and answers great differences. */
CALLED_AT("5444") run_blocks(void) {
  if (!regulate(1)) BLOCKS();
}

/* In place of the firmware's regulation, which works out its command from how far two measured periods of the encoder are from
   the target. While the control runs the platter, it gets the control's speed for them instead, and one of them changed by what
   the command lacks: so the command settles where the platter needs it, and stays steady. Only where the two speeds differ, and
   the platter is not near its own, is the firmware's left: that is wrong at times, by 65536, when the platter turns slowly. */
CALLED regulation(void) {
  struct motor *d = motor();
  s32 v = d->speed >> 10;
  u32 period = pace(v < 0 ? -v : v | 1), was = WORD(MOTION + 0x3C), goal = WORD(MOTION + 0x4C);
  if (d->has == RUNNING && was && WORD(MOTION + 0x24)
      && (!beyond(period - was, was >> 3) || !beyond(period - goal, goal >> 3))) {
    WORD(MOTION + 0x3C) = period;
    WORD(MOTION + 0x24) = period + d->lacking;
  }
  REGULATION();
}

/* In every pass of the main loop: the motor's routine, then what the control has to know at any time. */
CALLED motor_task(void) {
  struct motor *d = motor();
  if (!(WORD(SYSTICK) & 1)) { /* after power-on */
    for (volatile u32 *p = (u32 *)d + 4; p < (u32 *)0x20000000; ++p) *p = 0; /* all but the four words that are stored */
    unlearn();
    d->lead = 256;
    if (!(BYTE(OWN) & MEASURED)) { /* no calibration has been stored */
      ((u32 *)d)[0] = 256;
      unmeasured();
    }
    WORD(SYSTICK + 4) = 0xFFFFFF;
    WORD(SYSTICK + 8) = 0;
    WORD(SYSTICK) = 5; /* the processor's clock, no interrupt */
  }
  MOTOR_TASK();
  if (!d->has) edges(d);
  u32 running = BYTE(PANEL20 + 1) & 1, lock = BYTE(LOCK);
  if (BYTE(PANEL20 + 1) & 9 || !BYTE(AUTO)) d->armed = 0;
  if (running != d->running) {
    d->running = running;
    hold(0); /* START/STOP has the platter */
    if (!running || BYTE(LEFT) <= STOPS) BYTE(LEFT) = 0; /* and that ends a calibration, but for the press that begins it */
    if (running) {
      if (d->soft) --d->soft;
      if (d->loose) --d->loose;
    }
  }
  if (running ? d->has != RUNNING && BYTE(GUIDE) == NOWHERE : d->has == RUNNING) d->has = FIRMWARE;
  if (lock != d->lock) {
    d->lock = lock;
    d->loose = 0;
  }
  d->drive_smooth += (d->has ? bounded(d->drive, FULL_DRIVE) / 2 : drive_now()) - (d->drive_smooth >> 6);
}
