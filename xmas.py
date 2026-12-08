#!/usr/bin/env python3
"""xmas-terminal – a Christmas scene in your Linux terminal.

A tree with blinking lights and a shining star, presents underneath, snow that
falls and piles up on the ground, Santa's sleigh flying past now and then, and a
countdown to Christmas (and after Christmas to New Year, with fireworks at midnight).

Keys:  l  other lights      + / -  more or less snow      s  send Santa now
       f  fireworks         q      quit

Only needs Python 3 (curses is part of it on Linux and macOS). Speaks Dutch when
your system language is Dutch (LANG=nl_...), English otherwise; --nl / --en force it.
"""

import curses
import datetime
import locale
import math
import os
import random
import sys
import time

FPS = 12

# ---------------------------------------------------------------------------
# Texts in both languages
# ---------------------------------------------------------------------------

TEXT = {
    "en": {
        "merry": "Merry Christmas!",
        "days": "{n} days until Christmas",
        "day": "1 day until Christmas",
        "eve": "It's Christmas Eve!",
        "newyear_days": "{n} days until New Year",
        "newyear_day": "1 day until New Year",
        "newyear_eve": "{h:02d}:{m:02d}:{s:02d} until New Year",
        "happy_newyear": "Happy New Year {y}!",
        "keys": "l lights  +/- snow  s Santa  f fireworks  q quit",
        "small": "Make the window a bit bigger",
    },
    "nl": {
        "merry": "Vrolijk kerstfeest!",
        "days": "Nog {n} dagen tot Kerst",
        "day": "Nog 1 dag tot Kerst",
        "eve": "Het is kerstavond!",
        "newyear_days": "Nog {n} dagen tot Nieuwjaar",
        "newyear_day": "Nog 1 dag tot Nieuwjaar",
        "newyear_eve": "Nog {h:02d}:{m:02d}:{s:02d} tot Nieuwjaar",
        "happy_newyear": "Gelukkig nieuwjaar {y}!",
        "keys": "l lichtjes  +/- sneeuw  s Kerstman  f vuurwerk  q stoppen",
        "small": "Maak het venster iets groter",
    },
}


def language(argv):
    """'nl' or 'en': from --nl / --en, else from the system language."""
    if "--nl" in argv:
        return "nl"
    if "--en" in argv:
        return "en"
    for var in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE"):
        value = os.environ.get(var, "")
        if value:
            return "nl" if value.lower().startswith("nl") else "en"
    return "en"


def countdown(now, t):
    """The line under the tree: how long until Christmas or New Year, or a greeting."""
    year = now.year
    if now.month == 12 and now.day == 24:
        return t["eve"]
    if now.month == 12 and now.day in (25, 26):
        return t["merry"]
    if now.month == 1 and now.day == 1:
        return t["happy_newyear"].format(y=year)
    if now.month == 12 and now.day >= 27:
        new_year = datetime.datetime(year + 1, 1, 1)
        if now.day == 31:
            left = int((new_year - now).total_seconds())
            return t["newyear_eve"].format(h=left // 3600, m=left // 60 % 60, s=left % 60)
        days = (new_year.date() - now.date()).days
        return t["newyear_day"] if days == 1 else t["newyear_days"].format(n=days)
    christmas = datetime.date(year if now.date() <= datetime.date(year, 12, 25) else year + 1, 12, 25)
    days = (christmas - now.date()).days
    return t["day"] if days == 1 else t["days"].format(n=days)


# ---------------------------------------------------------------------------
# The scene, drawn into a simple grid so it can be tested without a terminal
# ---------------------------------------------------------------------------

# Colour names used by the scene; the curses part turns them into colour pairs
GREEN, DARKGREEN, RED, YELLOW, BLUE, MAGENTA, CYAN, WHITE, BROWN, GREY, SNOWBANK = range(1, 12)
LIGHT_COLORS = [RED, YELLOW, BLUE, MAGENTA, CYAN]
LIGHT_MODES = ["twinkle", "chase", "steady", "rainbow"]

SLEIGH = [
    r"  \_/      \_/        o     ",
    r" (o_)~~~~ (o_)~~~~~__/|\__  ",
    r"  /\/\     /\/\   \_______/ ",
]


class Grid:
    """A screen-sized grid of (character, colour, bold) cells."""

    def __init__(self, w, h):
        self.w, self.h = w, h
        self.cells = [[(" ", 0, False) for _ in range(w)] for _ in range(h)]

    def put(self, x, y, ch, color=0, bold=False):
        if 0 <= x < self.w and 0 <= y < self.h:
            self.cells[y][x] = (ch, color, bold)

    def text(self, x, y, s, color=0, bold=False):
        for i, ch in enumerate(s):
            if ch != " ":
                self.put(x + i, y, ch, color, bold)

    def get(self, x, y):
        return self.cells[y][x][0] if 0 <= x < self.w and 0 <= y < self.h else None


class Scene:
    def __init__(self, w, h, lang, seed=None):
        self.rand = random.Random(seed)
        self.t = TEXT[lang]
        self.tick = 0
        self.mode = 0
        self.snow_rate = 0.35
        self.flakes = []          # [x, y, speed, char]
        self.sleigh = None        # x position while Santa flies past
        self.next_sleigh = self.rand.randint(FPS * 20, FPS * 45)
        self.rockets = []         # fireworks: [x, y, vy, colour, fuse]
        self.sparks = []          # [x, y, vx, vy, colour, life]
        self.resize(w, h)

    # -- layout ----------------------------------------------------------------
    def resize(self, w, h):
        self.w, self.h = w, h
        self.ground = [0] * w      # snow piled up per column (0-3 rows)
        self.stars = [(self.rand.randrange(w), self.rand.randrange(max(1, h // 2)), self.rand.random())
                      for _ in range(max(1, w * h // 60))]
        # Tree: as tall as fits, centred, standing on the ground
        self.tree_h = max(6, min(22, h - 8))
        self.cx = w // 2
        self.base = h - 2          # the row the trunk stands on, just above the snow
        self.top = self.base - 2 - self.tree_h
        r = random.Random(7)       # same lights and needles every time
        self.needles = {}
        self.lights = []
        for row in range(self.tree_h):
            y = self.top + 1 + row
            half = 1 + row - (row // 6) * 2   # every 6 rows the tree steps in a little: layers
            for x in range(self.cx - half, self.cx + half + 1):
                self.needles[(x, y)] = r.choice("^^^^*")
            for _ in range(max(1, half // 3)):
                x = r.randint(self.cx - half + 1, self.cx + half - 1)
                self.lights.append((x, y, r.choice(LIGHT_COLORS), r.random()))
        self.lights.sort(key=lambda l: (l[1], l[0]))

    # -- moving parts ----------------------------------------------------------
    def next_lights(self):
        self.mode = (self.mode + 1) % len(LIGHT_MODES)

    def more_snow(self, d):
        self.snow_rate = max(0.0, min(2.0, self.snow_rate + d))

    def send_santa(self):
        if self.sleigh is None:
            self.sleigh = self.w

    def fireworks(self, n=4):
        for _ in range(n):
            self.rockets.append([self.rand.randint(4, max(5, self.w - 5)), float(self.base),
                                 -self.rand.uniform(0.9, 1.4), self.rand.choice(LIGHT_COLORS),
                                 self.rand.randint(4, max(5, self.h // 2))])

    def step(self, now=None):
        self.tick += 1
        # Snow: new flakes at the top, they drift and pile up on the ground and the tree
        n = self.snow_rate * self.w / 40
        while n > 0:
            if self.rand.random() < n:
                self.flakes.append([self.rand.uniform(0, self.w), 0.0, self.rand.uniform(0.15, 0.5),
                                    self.rand.choice("*.+.")])
            n -= 1
        keep = []
        for f in self.flakes:
            f[1] += f[2]
            f[0] += math.sin((self.tick + f[1] * 7) / 9) * 0.15
            x, y = int(f[0]), int(f[1])
            floor = self.h - 1 - self.ground[x] if 0 <= x < self.w else self.h
            if y >= floor:
                if 0 <= x < self.w and self.rand.random() < 0.06:
                    # Snow slides into the lowest spot next to where it lands, so drifts grow wide, not tall
                    spot = min((c for c in (x - 1, x, x + 1) if 0 <= c < self.w), key=lambda c: self.ground[c])
                    if self.ground[spot] < 2:
                        self.ground[spot] += 1
                continue
            if (x, y) in self.needles and self.rand.random() < 0.5:
                continue   # landed on a branch
            if 0 <= x < self.w:
                keep.append(f)
        self.flakes = keep
        # Some snow melts again, so the ground never fills up completely
        if self.tick % (FPS // 3) == 0:
            x = self.rand.randrange(self.w)
            self.ground[x] = max(0, self.ground[x] - 1)
        # Santa
        if self.sleigh is not None:
            self.sleigh -= 0.6
            if self.sleigh < -len(SLEIGH[0]) - 2:
                self.sleigh = None
                self.next_sleigh = self.tick + self.rand.randint(FPS * 40, FPS * 90)
        elif self.tick >= self.next_sleigh:
            self.send_santa()
        # Fireworks: rockets climb and burst into sparks
        for r in self.rockets:
            r[1] += r[2]
            r[4] -= 1
        for r in [r for r in self.rockets if r[4] <= 0 or r[1] < 2]:
            self.rockets.remove(r)
            for i in range(28):
                a = i / 28 * 2 * math.pi
                sp = self.rand.uniform(0.6, 1.2)
                self.sparks.append([r[0], r[1], math.cos(a) * sp * 1.8, math.sin(a) * sp, r[3], self.rand.randint(8, 14)])
        for s in self.sparks:
            s[0] += s[2]
            s[1] += s[3]
            s[3] += 0.06
            s[2] *= 0.95
            s[5] -= 1
        self.sparks = [s for s in self.sparks if s[5] > 0]
        # At midnight on New Year's Eve: fireworks for a minute
        if now and now.month == 1 and now.day == 1 and now.hour == 0 and now.minute == 0 and self.tick % FPS == 0:
            self.fireworks(2)

    # -- drawing -----------------------------------------------------------------
    def light_on(self, i, x, y, color, phase):
        mode = LIGHT_MODES[self.mode]
        if mode == "twinkle":
            return (math.sin(self.tick / 4 + phase * 20) > -0.2), color
        if mode == "chase":
            lit = (self.tick // 2) % (len(self.lights) + 6)
            return lit - 6 <= i <= lit, color
        if mode == "steady":
            return True, color
        return True, LIGHT_COLORS[(i + self.tick // 4) % len(LIGHT_COLORS)]

    def draw(self, now):
        g = Grid(self.w, self.h)
        # Night sky
        for x, y, p in self.stars:
            if math.sin(self.tick / 7 + p * 30) > -0.6:
                g.put(x, y, "." if p < 0.8 else "+", GREY)
        # Santa's sleigh with a trail of sparkles
        if self.sleigh is not None:
            sx, sy = int(self.sleigh), 2
            for i, line in enumerate(SLEIGH):
                g.text(sx, sy + i, line, RED if i else YELLOW, True)
            for k in range(1, 6):
                if (self.tick + k) % 3:
                    g.put(sx + len(SLEIGH[0]) + k * 2, sy + 1 + (k % 2), "*", YELLOW)
        # Snow on the ground: a white layer on the bottom row, with drifts on top of it
        for x in range(self.w):
            for k in range(1 + self.ground[x]):
                g.put(x, self.h - 1 - k, " ", SNOWBANK)
        # Tree
        for (x, y), ch in self.needles.items():
            g.put(x, y, ch, GREEN if ch == "^" else DARKGREEN)
        for i, (x, y, color, phase) in enumerate(self.lights):
            on, c = self.light_on(i, x, y, color, phase)
            g.put(x, y, "o" if on else ".", c if on else DARKGREEN, on)
        # Star: shines, and now and then it sparkles
        star = "*" if self.tick % 24 < 20 else "+"
        g.put(self.cx, self.top, star, YELLOW, True)
        if self.tick % 24 >= 20:
            g.put(self.cx - 1, self.top, "-", YELLOW, True)
            g.put(self.cx + 1, self.top, "-", YELLOW, True)
        # Trunk and presents
        for y in (self.base - 1, self.base):
            g.text(self.cx - 1, y, "| |", BROWN, True)
        presents = [(-9, RED, YELLOW), (-5, BLUE, WHITE), (4, MAGENTA, YELLOW), (8, GREEN, RED)]
        for dx, box, ribbon in presents:
            x = self.cx + dx
            g.text(x, self.base - 1, "_+_", ribbon, True)
            g.text(x, self.base, "[", box, True)
            g.text(x + 1, self.base, "+", ribbon, True)
            g.text(x + 2, self.base, "]", box, True)
        # Falling snow
        for x, y, _, ch in self.flakes:
            g.put(int(x), int(y), ch, WHITE)
        # Fireworks
        for x, y, _, color, _ in self.rockets:
            g.put(int(x), int(y), "|", YELLOW, True)
        for x, y, _, _, color, life in self.sparks:
            g.put(int(round(x)), int(round(y)), "*" if life > 5 else ".", color, life > 5)
        # Countdown to Christmas or New Year, at the top
        msg = countdown(now, self.t)
        g.text(max(0, (self.w - len(msg)) // 2), 1, msg, RED, True)
        return g


# ---------------------------------------------------------------------------
# The terminal part
# ---------------------------------------------------------------------------

def setup_colors():
    curses.start_color()
    try:
        curses.use_default_colors()
        bg = -1
    except curses.error:
        bg = curses.COLOR_BLACK
    pairs = {
        GREEN: curses.COLOR_GREEN, DARKGREEN: curses.COLOR_GREEN, RED: curses.COLOR_RED,
        YELLOW: curses.COLOR_YELLOW, BLUE: curses.COLOR_BLUE, MAGENTA: curses.COLOR_MAGENTA,
        CYAN: curses.COLOR_CYAN, WHITE: curses.COLOR_WHITE, BROWN: curses.COLOR_YELLOW,
        GREY: curses.COLOR_WHITE, SNOWBANK: curses.COLOR_WHITE,
    }
    for pair, fg in pairs.items():
        curses.init_pair(pair, fg, curses.COLOR_WHITE if pair == SNOWBANK else bg)


def attr(color, bold):
    a = curses.color_pair(color) if color else 0
    if bold:
        a |= curses.A_BOLD
    if color == SNOWBANK:
        a |= curses.A_REVERSE   # a white block, also on terminals without background colours
    if color in (DARKGREEN, GREY, BROWN) and not bold:
        a |= curses.A_DIM
    return a


def run(stdscr, lang):
    curses.curs_set(0)
    stdscr.nodelay(True)
    if curses.has_colors():
        setup_colors()
    h, w = stdscr.getmaxyx()
    scene = Scene(w, h, lang)
    next_frame = time.monotonic()
    while True:
        key = stdscr.getch()
        while key != -1:
            if key in (ord("q"), ord("Q"), 27):
                return
            if key == curses.KEY_RESIZE:
                h, w = stdscr.getmaxyx()
                scene.resize(w, h)
            elif key in (ord("l"), ord("L"), ord(" ")):
                scene.next_lights()
            elif key in (ord("+"), ord("=")):
                scene.more_snow(0.15)
            elif key in (ord("-"), ord("_")):
                scene.more_snow(-0.15)
            elif key in (ord("s"), ord("S")):
                scene.send_santa()
            elif key in (ord("f"), ord("F")):
                scene.fireworks()
            key = stdscr.getch()
        stdscr.erase()
        if w < 30 or h < 14:
            msg = TEXT[lang]["small"]
            stdscr.addstr(h // 2, max(0, (w - len(msg)) // 2), msg[:max(0, w - 1)])
        else:
            now = datetime.datetime.now()
            scene.step(now)
            grid = scene.draw(now)
            for y, row in enumerate(grid.cells):
                for x, (ch, color, bold) in enumerate(row):
                    if (ch != " " or color == SNOWBANK) and not (y == h - 1 and x == w - 1):   # curses can't write the last cell
                        stdscr.addstr(y, x, ch, attr(color, bold))
            keys = TEXT[lang]["keys"]
            if len(keys) < w:
                stdscr.addstr(0, max(0, w - len(keys) - 1), keys, attr(GREY, False))
        stdscr.refresh()
        next_frame += 1 / FPS
        delay = next_frame - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        else:
            next_frame = time.monotonic()


def main():
    if "-h" in sys.argv or "--help" in sys.argv:
        print(__doc__)
        return
    try:
        locale.setlocale(locale.LC_ALL, "")
    except locale.Error:
        pass   # A language that isn't installed on this system: carry on with the default
    lang = language(sys.argv[1:])
    try:
        curses.wrapper(run, lang)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
