"""Asks the RP-8000 MK2 for its calibration's data and saves the answer, raw and in words.

read_calibration.py             asks every RP-8000 MK2 on USB; works on Windows
read_calibration.py FILE.syx    puts a saved answer into words again, on any system

It sends one SysEx message, which moves nothing: F0 7D 01 dd 00 00 00 00 F7, dd being the deck. The answer is F0 7D 06, 1388
numbers of 16 bits, each in three bytes (bits 14-15, 7-13 and 0-6), and F7: README.md says what they mean. The answers of
older versions of the patch begin with F0 7D 02 to F0 7D 05 and mean something else: the readers that came with those
understand them.
"""
import collections
import ctypes as C
import os
import struct
import sys
import time
from ctypes import wintypes as W

NAME = "RP8000mk2"
BEGIN, OLDER, NUMBERS = b"\xF0\x7D\x06", tuple(bytes((0xF0, 0x7D, n)) for n in (2, 3, 4, 5)), 1388
LENGTH = 3 + 3 * NUMBERS + 1
SHORTER = 3454                  # the length of the answers of the oldest
EDGE = 360 / 3200               # the encoder's step in degrees
SPEEDS = "16 2/3", "33 1/3", "45", "78"
# The speeds from which a calibration stops the platter, in order, and which way it turns before
STOPS = (("16 2/3", 0), ("33 1/3", 0), ("117", 1), ("16 2/3", 1), ("8 1/3", 0), ("117", 0),
         ("8 1/3", 1), ("33 1/3", 1), ("16 2/3", 0), ("45", 0), ("16 2/3", 1), ("80", 1))
WAYS = "forwards", "in reverse"
LOCKS = "off", "soft", "medium", "firm"
CHECK, MEAN = "Check", "The stops, on average"
REPEATS = 16                    # so many stops a calibration repeats at most
MOST = 1.5                      # so many edges the platter should move over after a stop, on average


# The answer's bytes ------------------------------------------------------------------------------------------------------

def unpack(message):
    """The 2776 bytes in an answer, or None if it is not a whole one."""
    data = message[3:-1]
    if (len(message) != LENGTH or message[:3] != BEGIN or message[-1] != 0xF7 or max(data) > 127
            or max(data[::3]) > 3):
        return None
    return b"".join(struct.pack("<H", a << 14 | b << 7 | c) for a, b, c in zip(data[::3], data[1::3], data[2::3]))


def older(message):
    """Whether it is a whole answer of an older firmware."""
    return message[:3] in OLDER and len(message) in (LENGTH, SHORTER) and message[-1] == 0xF7


Stop = collections.namedtuple("Stop", "angle left lock braked moves back counts")


def stops(memory):
    """The list of the last stops, oldest first, and how many movements are left of a stop that has been overwritten. `left` is
    how many stops the calibration had yet to make, or 0 outside one; `braked` seconds; `moves` [(seconds after the brake, +1
    or -1), ...]; `back` 1 if in reverse; `counts` 0 for what is no stop from playing: the calibration's first one, after which
    the motor turns the platter slowly; and the first entry since power-on, when the lock takes hold of the platter. That one
    is still in the list as long as this has empty places."""
    oldest, words = memory[1496], struct.unpack_from("<256I", memory, 1500)
    result, before = [], 0
    for word in words[oldest:] + words[:oldest]:
        if word & 2:
            left = word >> 14 & 15
            lock = (16 - left) >> 2 if left else word >> 19 & 3     # a calibration goes through the strengths by itself
            result.append(Stop(word >> 2 & 4095, left, lock, (word >> 21) * 65536 / 48e6, [], word >> 18 & 1,
                               left != 12 and bool(result or all(words))))
        elif word and result:
            result[-1].moves.append(((word >> 2) / 12e6, 1 if word & 1 else -1))
        elif word:
            before += 1
    return result, before


def path(moves):
    """Where the platter was after each movement: (seconds, edges from where the brake let go)."""
    at, result = 0, []
    for when, way in moves:
        at += way
        result.append((when, at))
    return result


def place(way, when):
    """Where it was at a time."""
    return ([0] + [at for t, at in way if t <= when])[-1]


def within(stop, seconds=1.0):
    """How the platter moved in the time after a stop, seen the way that it has turned, in edges: how far on at most, how far
    back at most, and where it was then."""
    to = -1 if stop.back else 1
    way = [0] + [at * to for when, at in path(stop.moves) if when <= seconds]
    return max(way), min(way), way[-1]


def still(stop):
    """Whether it has moved over one step of the encoder at most, the least that can be seen."""
    on, back, _ = within(stop)
    return on - back <= 1


def pushes(seen):
    """What has pushed the held platter later than a second after a stop, as a finger does: how far it gave way, in edges, and
    for how many seconds it moved. The platter has come back each time: it has not been started or turned by hand."""
    found = []
    for stop in seen:
        parts, at, last = [], 0, 0
        for when, step in stop.moves:
            if when > 1 and not stop.left:
                if not parts or when - last > 0.6:
                    parts.append((when, at, []))
                parts[-1][2].append((when, at + step))
            at, last = at + step, when
        for begin, rest, way in parts:
            far = max(abs(at - rest) for _, at in way)
            if far > 1 and abs(way[-1][1] - rest) <= 2:
                found.append((far, way[-1][0] - begin))
    return found


# In words ----------------------------------------------------------------------------------------------------------------

def check(memory):
    """What a calibration has to have measured, and how the platter has stopped since: a line for each, which begins with
    "ok" or "LOOK"."""
    lines = []
    def point(good, text):
        lines.append("%-6s%s" % ("ok" if good else "LOOK", text))

    calibrated = memory[476] & 16
    weight, at, grip, glide, *push = struct.unpack_from("<Hhhh2b", memory, 1024)
    point(calibrated, "Calibrated." if calibrated else "Not calibrated, or the calibration has been ended early.")
    point(30 <= grip / 16 < 250, "Friction: %.0f (usually 50 to 200)." % (grip / 16))
    point(150 <= weight <= 600, "Effect of the motor's force: %d (256 with a record, more without one)." % weight)
    point(abs(glide) < 240, "End of the brake: the platter still turns at %.1f steps a second (15 is the limit)." % (glide / 16))
    point(0 < 3 * grip / 128 + push[0] and 0 < 3 * grip / 128 - push[1] and max(map(abs, push)) < 120,
          "Push after a stop: %.0f forwards, %.0f in reverse (more than 0, usually less than the friction)." % (
              3 * grip / 128 + push[0], 3 * grip / 128 - push[1]))

    slow = struct.unpack_from("<100h", memory, 2524)
    if any(slow):
        apart = [back - there for there, back in zip(slow[:50], slow[50:])]
        middle = sorted(apart)[len(apart) // 2]
        off = sum(abs(v - middle) > 40 for v in apart)
        point(off < 8, "Slow turn: something has pushed the platter at %d of %d places." % (off, len(apart)) if off
              else "Slow turn: nothing has pushed the platter.")

    seen, _ = stops(memory)
    first = max((i for i, stop in enumerate(seen) if stop.left == 12), default=None)
    if first is not None:
        counts = collections.Counter(stop.left for stop in seen[first:] if stop.left)
        again = sum(counts.values()) - len(counts)
        whole = len(counts) == 12
        point(whole, "The last calibration in the list: %s." % (
            "all 12 stops" if whole else "only %d of the 12 stops" % len(counts)))
        if whole:
            point(again < REPEATS, "Its check, the firm stops: %s." % (
                "all within 0.1 degrees of their place at the first try" if not again
                else "%d repeated, then all within 0.1 degrees of their place" % again if again < REPEATS
                else "%d repeated, and the platter still has not stayed within 0.1 degrees of its place" % again))

    for lock in 3, 2, 1:
        for back, way in enumerate(WAYS):
            these = [stop for stop in seen if stop.counts and not stop.left and stop.lock == lock and stop.back == back]
            if these:
                good, ends = sum(map(still, these)), [within(stop) for stop in these]
                over = sum(on - low for on, low, _ in ends) / len(ends)
                point(over <= MOST,
                      "Stops with the %s lock, %s: on average the platter moved over %.2f degrees (%.2f is the limit), and was "
                      "%.2f from its place after a second. %d of %d were still." % (
                          LOCKS[lock], way, over * EDGE, MOST * EDGE,
                          sum(abs(end) for _, _, end in ends) / len(ends) * EDGE, good, len(these)))
    pushed = pushes(seen)
    if pushed:
        lines.append("      Pushes on the held platter, later than a second after a stop: %d. It gave way by up to %.2f "
                     "degrees and moved for up to %.1f seconds." % (
                         len(pushed), max(far for far, _ in pushed) * EDGE, max(time for _, time in pushed)))
    wrong = sum(line.startswith("LOOK") for line in lines)
    return lines + ["", "No errors found." if not wrong else "Something is unusual: see LOOK above."]


def describe(memory):
    options, torque, brake, speed = memory[476], memory[485], memory[486], memory[488]
    turn, found = struct.unpack_from("<H", memory, 0)[0], memory[5]
    pull = struct.unpack_from("<50h", memory, 764), struct.unpack_from("<50h", memory, 864)
    error, halls = struct.unpack_from("<6h", memory, 964), struct.unpack_from("<48b", memory, 976)
    places = struct.unpack_from("<50h", memory, 664)
    weight, at, grip, glide, forwards, reverse, behind = struct.unpack_from("<Hhhh2b2xh", memory, 1024)
    slow = struct.unpack_from("<100h", memory, 2524)
    lock, by_hand = LOCKS[memory[481] >> 5 & 3], "on" if memory[484] else "off"
    menu = LOCKS[options & 3], "on" if options & 4 else "off"       # MIDI can have changed both since
    if menu != (lock, by_hand):
        by_hand += " (in the menu: platter lock %s, auto start %s)" % menu
    lines = [CHECK, "", *check(memory), "", "Settings", "",
             "Platter lock: %s. Auto start: %s. 16 2/3 rpm: %s. New speed on the display: %s." % (
                 lock, by_hand, "off" if options & 8 else "on", "on" if options & 64 else "off"),
             "Torque, brake time and speed: not known, because option 1 is off." if 255 in (torque, brake, speed)
             else "Torque: %d of 127. Brake time: %d of 127. Speed: %s rpm." % (torque, brake, SPEEDS[speed >> 5 & 3]),
             "Calibrated: %s." % ("yes" if options & 16 else "no"),
             "The platter is at %.2f degrees%s." % (
                 turn * EDGE, "" if found else ", but not as in the calibration: that angle has not been found yet"),
             "", "What the calibration has measured", "",
             "How much the motor's force moves the platter (256 with a 12-inch record): %d" % weight,
             "Friction of the standing platter (the motor's greatest force is 8900): %.0f" % (grip / 16),
             "How fast the platter still turns when the brake lets go, in steps of the encoder a second (2 without a "
             "calibration): %.1f" % (glide / 16),
             "Push after a stop, three eighths of the friction and what the stops have told (26 forwards and -50 in reverse "
             "without a calibration): %+.0f and %+d, %+.0f and %+d" % (
                 3 * grip / 128, forwards, -3 * grip / 128, reverse),
             "Place of the holding field, in degrees: %+.3f, and at every 1.8 degrees of a quarter of a turn" % (
                 at / 16 * EDGE),
             "  " + " ".join("%+.3f" % (v / 16 * EDGE) for v in places),
             "The encoder's error, in degrees (cosine and sine of once, twice and three times a turn): "
             + " ".join("%+.4f" % (v / 16384 * EDGE) for v in error),
             "The motor's uneven pull, at every 1.8 degrees of a quarter of a turn (greatest force 8900):",
             *("  %s: " % way + " ".join("%.0f" % (v / 256) for v in part) for way, part in zip(WAYS, pull)),
             "The Hall sensors' 48 changes, in degrees from their places: "
             + " ".join("%+.2f" % (v / 8 * EDGE) for v in halls),
             "How much later they change in reverse, in degrees: %.2f" % (behind / 48 / 8 * EDGE), ""]

    if any(slow):
        lines += ["The calibration's slow turn, in degrees from the holding field, at every 1.8 degrees of a quarter of a turn",
                  "",
                  "Mean of both ways %+.3f, half the difference %.3f." % (
                      sum(slow) / 100 / 16 * EDGE, (sum(slow[50:]) - sum(slow[:50])) / 100 / 16 * EDGE),
                  "Forwards: " + " ".join("%+.3f" % (v / 16 * EDGE) for v in slow[:50]),
                  "Back, at the same places: " + " ".join("%+.3f" % (v / 16 * EDGE) for v in slow[50:]), ""]

    seen, before = stops(memory)
    lines += ["The last stops, oldest first", "",
              "Movements in degrees from where the brake let go, + forwards. The encoder sees steps of 0.11 degrees.", ""]
    if not seen:
        return lines + ["None since the turntable was switched on, or none with the platter lock on."]
    if before:
        lines += ["(%d movements before these belong to a stop that is no longer in the list.)" % before, ""]
    row = "%-43s %8s %8s %8s %8s %8s %8s   %s"
    lines += [row % ("stop", "angle", "braked", "furthest", "furthest", "after", "at last",
                     "movements: seconds after the brake:place"),
              (row % ("", "", "seconds", "+", "-", "1 second", "", "")).rstrip()]
    groups = collections.defaultdict(list)
    for stop in seen:
        way = path(stop.moves)
        all_at = [0] + [at for _, at in way]
        kind = "%s lock" % LOCKS[stop.lock] if stop.lock else "no lock"
        name = "calibration, %s rpm, %s" % (STOPS[12 - stop.left][0], LOCKS[stop.lock]) if 1 <= stop.left <= 12 else kind
        if stop.left:
            kind = "calibration, " + LOCKS[stop.lock]
        elif not stop.counts:
            name = "no stop: the lock takes hold (power-on)"
        if stop.counts:
            groups[kind + ", " + WAYS[stop.back]].append(within(stop))
        lines.append(row % (
            name + (", " + WAYS[1] if stop.back else ""), "%.2f" % (stop.angle * EDGE), "%.3f" % stop.braked,
            *("%.2f" % (v * EDGE) for v in (max(all_at), min(all_at), place(way, 1), all_at[-1])),
            " ".join("%.3f:%+.2f" % (when, at * EDGE) for when, at in way)))
    if groups:
        lines += ["", MEAN]
        for name in sorted(groups):
            on, low, end = zip(*groups[name])
            lines.append("%-32s %2d: moved over %.2f degrees in the first second, %.2f degrees away after it" % (
                name, len(on), (sum(on) - sum(low)) / len(on) * EDGE, sum(map(abs, end)) / len(on) * EDGE))
    return lines


# Windows' MIDI functions (winmm) -----------------------------------------------------------------------------------------

class Header(C.Structure):
    _fields_ = [("data", C.c_void_p), ("size", W.DWORD), ("used", W.DWORD), ("user", C.c_size_t), ("flags", W.DWORD),
                ("next", C.c_void_p), ("reserved", C.c_size_t), ("offset", W.DWORD), ("more", C.c_size_t * 8)]


class InCaps(C.Structure):
    _fields_ = [("mid", W.WORD), ("pid", W.WORD), ("version", W.UINT), ("name", W.WCHAR * 32), ("support", W.DWORD)]


class OutCaps(C.Structure):
    _fields_ = [("mid", W.WORD), ("pid", W.WORD), ("version", W.UINT), ("name", W.WCHAR * 32), ("tech", W.WORD),
                ("voices", W.WORD), ("notes", W.WORD), ("mask", W.WORD), ("support", W.DWORD)]


CAME = getattr(C, "WINFUNCTYPE", C.CFUNCTYPE)(None, C.c_void_p, W.UINT, C.c_size_t, C.c_size_t, C.c_size_t)
LONG, LONG_ERROR = 0x3C4, 0x3C6  # a buffer with a SysEx message or a part of one; one that Windows has found broken


def ports(name):
    """The turntables' MIDI inputs and outputs, as pairs of numbers."""
    w = C.WinDLL("winmm")
    def find(count, caps, kind):
        found = []
        for i in range(count()):
            c = kind()
            if not caps(C.c_size_t(i), C.byref(c), C.sizeof(c)) and name.lower() in c.name.lower():
                found.append(i)
        return found
    return list(zip(find(w.midiInGetNumDevs, w.midiInGetDevCapsW, InCaps),
                    find(w.midiOutGetNumDevs, w.midiOutGetDevCapsW, OutCaps)))


class Midi:
    """A turntable's MIDI input and output. received: parts of SysEx messages in the order in which they came, each with
    whether Windows has found it in order."""

    def __init__(self, i, o):
        self.w = w = C.WinDLL("winmm")
        w.midiInOpen.argtypes = [C.POINTER(C.c_void_p), W.UINT, CAME, C.c_size_t, W.DWORD]
        w.midiOutOpen.argtypes = [C.POINTER(C.c_void_p), W.UINT, C.c_void_p, C.c_size_t, W.DWORD]
        for f in (w.midiInPrepareHeader, w.midiInAddBuffer, w.midiInUnprepareHeader,
                  w.midiOutPrepareHeader, w.midiOutLongMsg, w.midiOutUnprepareHeader):
            f.argtypes = [C.c_void_p, C.POINTER(Header), W.UINT]
        for f in (w.midiInStart, w.midiInStop, w.midiInReset, w.midiInClose, w.midiOutReset, w.midiOutClose):
            f.argtypes = [C.c_void_p]
        self.input = self.output = None
        self.received, self.back, self.buffers = collections.deque(), collections.deque(), []
        self.call = CAME(self.came)
        try:
            h = C.c_void_p()
            self.check(w.midiInOpen(C.byref(h), i, self.call, 0, 0x30000), "open the MIDI input")
            self.input = h
            for _ in range(32):
                room = C.create_string_buffer(512)
                head = Header(data=C.addressof(room), size=512)
                self.check(w.midiInPrepareHeader(h, C.byref(head), C.sizeof(Header)), "prepare the MIDI input")
                self.buffers.append((head, room))
                self.check(w.midiInAddBuffer(h, C.byref(head), C.sizeof(Header)), "prepare the MIDI input")
            self.where = {C.addressof(head): head for head, _ in self.buffers}
            self.check(w.midiInStart(h), "start the MIDI input")
            h = C.c_void_p()
            self.check(w.midiOutOpen(C.byref(h), o, None, 0, 0), "open the MIDI output")
            self.output = h
        except OSError:
            self.close()
            raise

    @staticmethod
    def check(result, what):
        if result:
            raise OSError("Windows could not %s (error %d)%s." % (
                what, result, ": another program is using it" if result == 4 else ""))

    def came(self, handle, message, instance, a, b):    # on a thread of Windows: only notes what came
        if message in (LONG, LONG_ERROR) and a:
            head = Header.from_address(a)
            if head.used or message == LONG_ERROR:      # without either, the input is being closed
                self.received.append((C.string_at(head.data, head.used), message == LONG))
                self.back.append(a)

    def give_back(self):
        """Hands Windows the buffers again that have been read."""
        while self.back and self.input:
            self.w.midiInAddBuffer(self.input, C.byref(self.where[self.back.popleft()]), C.sizeof(Header))

    def send(self, message):
        room, size = C.create_string_buffer(message, len(message)), C.sizeof(Header)
        head = Header(data=C.addressof(room), size=len(message), used=len(message))
        self.check(self.w.midiOutPrepareHeader(self.output, C.byref(head), size), "prepare the request")
        result = self.w.midiOutLongMsg(self.output, C.byref(head), size)
        end = time.monotonic() + 1
        while not result and not head.flags & 1 and time.monotonic() < end:     # Windows has not sent it yet
            time.sleep(0.001)
        if not result and not head.flags & 1:
            self.w.midiOutReset(self.output)
        self.w.midiOutUnprepareHeader(self.output, C.byref(head), size)
        self.check(result, "send the request")

    def close(self):
        if self.input:
            h, self.input = self.input, None
            self.w.midiInStop(h)
            self.w.midiInReset(h)
            for head, _ in self.buffers:
                self.w.midiInUnprepareHeader(h, C.byref(head), C.sizeof(Header))
            self.w.midiInClose(h)
        if self.output:
            self.w.midiOutClose(self.output)
            self.output = None


# Asking ------------------------------------------------------------------------------------------------------------------

def answer(midi, deck, clock=time.monotonic, sleep=time.sleep):
    """Asks for a deck's data. Returns the answer, None if none has come, or False if none has come whole."""
    midi.received.clear()
    midi.give_back()
    midi.send(bytes((0xF0, 0x7D, 1, deck, 0, 0, 0, 0, 0xF7)))
    message, begun, last = b"", False, clock()
    while clock() - last < 3.5:                         # a part comes every 0.4 seconds, the whole answer takes 3
        while midi.received:
            part, good = midi.received.popleft()
            midi.give_back()
            begun = begun or part[:3] in (BEGIN, *OLDER)
            if not good or part[:1] == b"\xF0":         # another SysEx message ends this one
                message = b""
            if good and (message or part[:3] in (BEGIN, *OLDER)):
                message += part
            if unpack(message) or older(message):
                return message
            if begun:                                   # after a broken one wait for the end of it
                last = clock()
        sleep(0.01)
    return False if begun else None


def save(message, deck, folder):
    """Writes the answer, and what it says in words. Returns the name without its end, and the words."""
    os.makedirs(folder, exist_ok=True)
    name = os.path.join(folder, "calibration-%s-deck%d" % (time.strftime("%Y%m%d-%H%M%S"), deck))
    lines = describe(unpack(message))
    with open(name + ".syx", "xb") as file:
        file.write(message)
    with open(name + ".txt", "x", encoding="ascii") as file:
        file.write("RP-8000 MK2, deck %d, %s\n\n%s\n" % (deck, time.strftime("%Y-%m-%d %H:%M:%S"), "\n".join(lines)))
    return name, lines


def ask(midi, folder, say=print, asking=answer):
    """Asks for the four decks in turn until the turntable answers. Returns whether it has."""
    for deck in 1, 2, 3, 4:
        say("Asking deck %d ..." % deck)
        for _ in range(4):
            message = asking(midi, deck)
            if message and not unpack(message):
                say("Deck %d has an older version of the patch: use the reader that came with it." % deck)
                return False
            if message:
                name, lines = save(message, deck, folder)
                say("Deck %d has answered. The data is in" % deck)
                say("  %s.txt, in words, and\n  %s.syx, as sent." % (os.path.abspath(name), os.path.abspath(name)))
                say("\n" + "\n".join(lines[:lines.index("Settings")]))
                return True
            if message is None:
                break
            say("Deck %d was interrupted. Asking again; please do not touch the turntable." % deck)
        else:
            say("Deck %d was interrupted each time. Stop the platter, and then try again." % deck)
            return False
    say("The turntable has not answered. It needs the patch's update file, of the version that this reader came with.")
    return False


def main(arguments, folder):
    if arguments:
        with open(arguments[0], "rb") as file:
            message = file.read()
        memory = unpack(message)
        if memory is None:
            sys.exit("This file holds the answer of an older version of the patch: use the reader that came with that."
                     if older(message) else "This file does not hold a whole answer.")
        print("\n".join(describe(memory)))
        return
    if not hasattr(C, "WinDLL"):
        sys.exit("Asking the turntable works on Windows only. A saved .syx file can be read here: give its name.")
    found = ports(NAME)
    if not found:
        sys.exit("No RP-8000 MK2 is connected by USB, or it is switched off.")
    for number, (i, o) in enumerate(found, 1):
        if len(found) > 1:
            print("Turntable %d of %d:" % (number, len(found)))
        midi = Midi(i, o)
        try:
            ask(midi, folder)
        finally:
            midi.close()


if __name__ == "__main__":
    try:
        main(sys.argv[1:], os.path.join(os.path.dirname(os.path.abspath(__file__)), "captures"))
    except KeyboardInterrupt:
        print("Ended.")
    except OSError as error:
        sys.exit(str(error))
