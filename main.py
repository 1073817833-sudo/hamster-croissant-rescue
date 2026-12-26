#!/usr/bin/env python3
"""Hamster vs. Croissant: The Wordless Rescue.

A wordless comedy picture rendered with the Python standard library only:
a tiny determined hamster leans back with all its weight, hauling a giant
bakery croissant across a cozy kitchen counter toward its little teacup
house, where a friend peeks out of the doorway.

No image libraries: shapes are rasterised by scanline span fills on a
2x supersampled buffer, box-downsampled for antialiasing, and encoded as
PNG with zlib + struct. Deterministic; no text anywhere in the picture.
"""
import math
import os
import struct
import zlib

W = H = 1024
SS = 2                      # supersampling factor
SW, SH = W * SS, H * SS

# ---- palette -------------------------------------------------------------
INK = (91, 52, 35)          # warm brown outline
WALL_TOP = (253, 238, 214)
WALL_BOT = (247, 214, 176)
TILE = (238, 199, 158)
WOOD_TOP = (196, 138, 86)
WOOD_BOT = (160, 102, 58)
WOOD_LINE = (140, 86, 47)
CABINET = (122, 76, 48)
WINDOW_SKY = (186, 226, 238)
WINDOW_SUN = (255, 214, 110)
FRAME = (150, 96, 58)
CROISSANT = (232, 154, 62)
CROISSANT_DARK = (196, 110, 38)
CROISSANT_LIGHT = (250, 196, 105)
CROISSANT_PALE = (253, 222, 150)
FUR = (238, 166, 82)
FUR_DARK = (214, 132, 56)
CREAM = (255, 240, 214)
PINK = (244, 150, 150)
BLUSH = (250, 170, 150)
ROPE = (176, 64, 58)
ROPE_DARK = (140, 44, 42)
SWEAT = (110, 190, 230)
HOUSE = (255, 243, 222)
ROOF = (198, 84, 66)
DOOR = (110, 66, 44)
PLATE = (250, 248, 240)
PLATE_RIM = (140, 180, 205)
SHADOW = (146, 92, 54)
LEAF = (110, 170, 96)


class Canvas:
    def __init__(self):
        self.rows = [bytearray(SW * 3) for _ in range(SH)]
        self._span_cache = {}
        self.ox = 0  # supersampled x offset, for shifting a whole character

    def _span_bytes(self, color, n):
        key = (color, n)
        b = self._span_cache.get(key)
        if b is None:
            b = bytes(color) * n
            if len(self._span_cache) < 4096:
                self._span_cache[key] = b
        return b

    def span(self, y, x0, x1, color):
        """Fill pixels x0..x1 inclusive on supersampled row y."""
        if y < 0 or y >= SH:
            return
        x0 += self.ox
        x1 += self.ox
        if x0 < 0:
            x0 = 0
        if x1 >= SW:
            x1 = SW - 1
        if x1 < x0:
            return
        row = self.rows[y]
        row[x0 * 3:(x1 + 1) * 3] = self._span_bytes(color, x1 - x0 + 1)

    # -- primitives (coordinates in final 1024 space) ----------------------
    def rect(self, x, y, w, h, color):
        x0, x1 = int(x * SS), int((x + w) * SS) - 1
        for yy in range(int(y * SS), int((y + h) * SS)):
            self.span(yy, x0, x1, color)

    def gradient(self, y0, y1, top, bot):
        for yy in range(int(y0 * SS), int(y1 * SS)):
            t = (yy / SS - y0) / max(1.0, (y1 - y0))
            color = tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3))
            self.span(yy, 0, SW - 1, color)

    def ellipse(self, cx, cy, rx, ry, color, rot=0.0):
        """Filled ellipse, optionally rotated by rot degrees."""
        a = math.radians(rot)
        ca, sa = math.cos(a), math.sin(a)
        # vertical extent of rotated ellipse
        ext_y = math.sqrt((rx * sa) ** 2 + (ry * ca) ** 2)
        y_lo = int((cy - ext_y) * SS)
        y_hi = int((cy + ext_y) * SS)
        # Solve ((dx*ca+dy*sa)/rx)^2 + ((-dx*sa+dy*ca)/ry)^2 = 1 for dx.
        A = (ca / rx) ** 2 + (sa / ry) ** 2
        for yy in range(y_lo, y_hi + 1):
            dy = (yy + 0.5) / SS - cy
            B = 2.0 * dy * sa * ca * (1.0 / rx ** 2 - 1.0 / ry ** 2)
            C = (dy * sa / rx) ** 2 + (dy * ca / ry) ** 2 - 1.0
            disc = B * B - 4.0 * A * C
            if disc < 0:
                continue
            root = math.sqrt(disc)
            dx0 = (-B - root) / (2.0 * A)
            dx1 = (-B + root) / (2.0 * A)
            self.span(yy, int((cx + dx0) * SS), int((cx + dx1) * SS), color)

    def polygon(self, pts, color):
        ys = [p[1] for p in pts]
        y_lo, y_hi = int(min(ys) * SS), int(max(ys) * SS)
        n = len(pts)
        for yy in range(y_lo, y_hi + 1):
            y = (yy + 0.5) / SS
            xs = []
            for i in range(n):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % n]
                if (y1 <= y < y2) or (y2 <= y < y1):
                    xs.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self.span(yy, int(xs[i] * SS), int(xs[i + 1] * SS), color)

    def circle(self, cx, cy, r, color):
        self.ellipse(cx, cy, r, r, color)

    def thick_line(self, x1, y1, x2, y2, width, color):
        dist = math.hypot(x2 - x1, y2 - y1)
        steps = max(2, int(dist / max(1.0, width * 0.35)))
        for i in range(steps + 1):
            t = i / steps
            self.circle(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, width / 2.0, color)

    def polyline(self, pts, width, color):
        for i in range(len(pts) - 1):
            self.thick_line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1],
                            width, color)

    def arc(self, cx, cy, rx, ry, a0, a1, width, color):
        steps = max(8, int(abs(a1 - a0) / 4))
        pts = []
        for i in range(steps + 1):
            a = math.radians(a0 + (a1 - a0) * i / steps)
            pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
        self.polyline(pts, width, color)

    def bezier(self, p0, p1, p2, width, color):
        pts = []
        for i in range(33):
            t = i / 32.0
            mt = 1.0 - t
            pts.append((mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0],
                        mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1]))
        self.polyline(pts, width, color)

    def outlined_ellipse(self, cx, cy, rx, ry, color, rot=0.0, ow=5.0):
        self.ellipse(cx, cy, rx + ow, ry + ow, INK, rot)
        self.ellipse(cx, cy, rx, ry, color, rot)

    def rounded_rect(self, x, y, w, h, r, color):
        self.rect(x + r, y, w - 2 * r, h, color)
        self.rect(x, y + r, w, h - 2 * r, color)
        for cx, cy in ((x + r, y + r), (x + w - r, y + r),
                       (x + r, y + h - r), (x + w - r, y + h - r)):
            self.circle(cx, cy, r, color)


def draw_background(c):
    c.gradient(0, 700, WALL_TOP, WALL_BOT)
    # subtle wall tiles
    for x in range(0, 1025, 128):
        c.rect(x, 0, 3, 700, TILE)
    for y in range(0, 701, 128):
        c.rect(0, y, 1024, 3, TILE)
    # window, top-left, morning light
    c.rounded_rect(58, 52, 272, 322, 26, FRAME)
    c.rounded_rect(74, 68, 240, 290, 18, WINDOW_SKY)
    c.circle(140, 138, 40, WINDOW_SUN)
    c.rect(74, 300, 240, 58, (168, 214, 150))         # hills, kept inside frame
    c.ellipse(140, 306, 66, 30, (168, 214, 150))
    c.ellipse(258, 314, 56, 26, (140, 200, 132))
    c.rect(74, 344, 240, 14, (140, 200, 132))
    c.ellipse(238, 128, 52, 20, (255, 255, 255))      # cloud
    c.ellipse(272, 114, 36, 17, (255, 255, 255))
    c.rect(188, 68, 12, 290, FRAME)                    # muntins
    c.rect(74, 204, 240, 12, FRAME)
    # curtain scallops
    for i in range(5):
        c.ellipse(88 + i * 56, 66, 34, 30, (232, 120, 104))
    c.rect(52, 40, 284, 14, FRAME)
    # shelf with jars, top-right (kept minimal)
    c.rect(648, 168, 330, 16, FRAME)
    c.rect(676, 184, 14, 34, FRAME)
    c.rect(928, 184, 14, 34, FRAME)
    for x, w, h, col in ((676, 62, 92, (244, 205, 140)),
                         (756, 52, 72, (206, 226, 200)),
                         (826, 66, 100, (240, 190, 160))):
        c.rounded_rect(x, 168 - h, w, h, 12, col)
        c.rounded_rect(x - 3, 168 - h - 14, w + 6, 18, 8, FRAME)
    # hanging plant
    c.thick_line(958, 0, 958, 78, 5, FRAME)
    c.polygon([(926, 78), (990, 78), (976, 128), (940, 128)], ROOF)
    for dx, dy, r in ((-26, 66, 20), (0, 52, 24), (26, 66, 20), (-12, 84, 17), (14, 86, 17)):
        c.circle(958 + dx, dy, r, LEAF)
    # warm light patch spilling from the window onto the counter
    c.polygon([(90, 700), (430, 700), (560, 880), (60, 880)], (246, 196, 138))


def draw_counter(c):
    c.gradient(692, 1024, WOOD_TOP, WOOD_BOT)
    c.rect(0, 686, 1024, 12, WOOD_LINE)               # backsplash edge
    for y, wdt in ((742, 3), (806, 3), (866, 4)):
        c.rect(0, y, 1024, wdt, WOOD_LINE)            # grain lines
    for x0, y0, ln in ((60, 770, 180), (520, 772, 220), (820, 836, 160),
                       (140, 838, 200), (420, 724, 150)):
        c.rect(x0, y0, ln, 3, WOOD_LINE)
    c.rect(0, 892, 1024, 132, CABINET)                # cabinet front
    c.rect(0, 892, 1024, 10, WOOD_LINE)
    for x in (150, 470, 790):
        c.rounded_rect(x, 918, 190, 84, 12, (134, 84, 54))
        c.circle(x + 95, 938, 9, (226, 186, 120))


def draw_house(c):
    """Tiny teacup house at far left: the destination of the rescue."""
    c.ellipse(118, 806, 108, 20, SHADOW)
    # saucer base
    c.ellipse(118, 792, 104, 26, PLATE_RIM)
    c.ellipse(118, 786, 104, 24, PLATE)
    # cup body
    c.polygon([(52, 640), (184, 640), (172, 782), (64, 782)], HOUSE)
    c.ellipse(118, 640, 66, 16, HOUSE)
    c.arc(196, 706, 34, 44, -80, 80, 13, HOUSE)       # cup handle
    c.arc(196, 706, 34, 44, -80, 80, 5, PLATE_RIM)
    # roof
    c.polygon([(36, 648), (118, 560), (200, 648)], ROOF)
    c.thick_line(36, 648, 118, 560, 10, INK)
    c.thick_line(118, 560, 200, 648, 10, INK)
    c.thick_line(200, 648, 36, 648, 8, INK)
    # flag on the roof (no letters, just a heart-ish pennant)
    c.thick_line(118, 562, 118, 516, 6, INK)
    c.polygon([(118, 516), (156, 528), (118, 542)], ROPE)
    # round window with warm light
    c.outlined_ellipse(76, 692, 17, 17, WINDOW_SUN, ow=4)
    # arched doorway
    c.rounded_rect(104, 688, 58, 96, 28, DOOR)
    c.rounded_rect(110, 694, 46, 90, 22, (84, 50, 36))
    # friend peeking out, cheering
    c.circle(118, 716, 13, FUR)                       # ears
    c.circle(150, 716, 13, FUR)
    c.circle(118, 716, 7, PINK)
    c.circle(150, 716, 7, PINK)
    c.outlined_ellipse(134, 744, 27, 25, FUR, ow=4)   # head
    c.ellipse(134, 756, 17, 12, CREAM)
    c.circle(124, 740, 4, INK)
    c.circle(144, 740, 4, INK)
    c.ellipse(134, 750, 5, 4, PINK)
    c.arc(134, 752, 10, 8, 15, 165, 4, INK)           # open happy mouth
    c.thick_line(110, 752, 92, 724, 11, FUR)          # waving paws
    c.thick_line(158, 752, 178, 722, 11, FUR)
    c.circle(92, 722, 9, PINK)
    c.circle(178, 720, 9, PINK)
    # welcome mat + crumb trail leading away to the right
    c.ellipse(150, 800, 62, 13, (206, 120, 96))
    for x, y, r in ((238, 812, 7), (282, 822, 6), (330, 830, 7), (386, 838, 6)):
        c.ellipse(x, y, r, r * 0.7, CROISSANT_DARK)


def draw_croissant(c):
    """Giant croissant, right of centre, on a sliding plate."""
    c.ellipse(700, 812, 330, 34, SHADOW)
    # plate
    c.ellipse(706, 786, 308, 48, PLATE_RIM)
    c.ellipse(706, 779, 308, 46, PLATE)
    c.ellipse(706, 781, 248, 33, (238, 242, 244))
    # slide / scrape marks trailing to the right (where it came from)
    for y in (824, 842):
        c.thick_line(880, y, 1006, y - 6, 5, WOOD_LINE)
    # segments along a shallow crescent arc, fat in the middle
    segments = [  # cx, cy, rx, ry, rot, colour; seated on the plate
        (460, 742, 54, 42, 38, CROISSANT_DARK),
        (522, 688, 86, 70, 28, CROISSANT),
        (606, 634, 114, 96, 16, CROISSANT_LIGHT),
        (708, 614, 130, 114, 0, CROISSANT),
        (810, 634, 114, 96, -16, CROISSANT_LIGHT),
        (894, 688, 86, 70, -28, CROISSANT),
        (952, 742, 54, 42, -38, CROISSANT_DARK),
    ]
    # pointed tips curling down onto the plate
    c.polygon([(460, 714), (418, 792), (488, 782)], CROISSANT_DARK)
    c.polygon([(952, 714), (994, 792), (924, 782)], CROISSANT_DARK)
    for cx, cy, rx, ry, rot, col in segments:
        c.outlined_ellipse(cx, cy, rx, ry, col, rot=rot, ow=6)
    # baked ridges + highlights on each segment
    for cx, cy, rx, ry, rot, _col in segments[1:-1]:
        c.arc(cx, cy - ry * 0.18, rx * 0.72, ry * 0.66, 195, 345, 7, CROISSANT_DARK)
        c.ellipse(cx - rx * 0.34, cy - ry * 0.42, rx * 0.34, ry * 0.20,
                  CROISSANT_PALE, rot=rot - 18)
    # flaky layers on the fat centre
    c.arc(708, 622, 90, 80, 200, 340, 8, CROISSANT_DARK)
    c.arc(708, 634, 60, 52, 205, 335, 7, CROISSANT_DARK)
    c.ellipse(664, 552, 46, 22, CROISSANT_PALE, rot=-16)
    # crumbs shaken loose around the plate
    for x, y, r in ((420, 800, 9), (468, 826, 7), (540, 842, 8), (640, 850, 6),
                    (760, 848, 8), (880, 834, 7), (958, 806, 9), (500, 770, 6)):
        c.ellipse(x, y, r, r * 0.68, CROISSANT)
        c.ellipse(x - r * 0.3, y - r * 0.3, r * 0.4, r * 0.28, CROISSANT_PALE)
    # delicious smell swirls + sparkles
    for x, y in ((610, 392), (712, 362), (812, 392)):
        c.bezier((x, y + 52), (x - 26, y + 26), (x + 4, y), 8, (255, 252, 244))
        c.bezier((x + 4, y), (x + 30, y - 22), (x + 2, y - 44), 8, (255, 252, 244))
    for x, y, s in ((520, 430, 16), (900, 452, 14), (700, 300, 13)):
        c.polygon([(x, y - s), (x + s * 0.28, y - s * 0.28), (x + s, y),
                   (x + s * 0.28, y + s * 0.28), (x, y + s),
                   (x - s * 0.28, y + s * 0.28), (x - s, y),
                   (x - s * 0.28, y - s * 0.28)], WINDOW_SUN)


def draw_rope(c):
    """Taut red ribbon from the hamster's paws, looped round the croissant."""
    # ribbon band wrapped across the left-centre segment (front face only,
    # so it reads as tied round the pastry, not as a hoop floating over it)
    c.bezier((552, 552), (498, 636), (556, 716), 19, ROPE_DARK)
    c.bezier((552, 552), (498, 636), (556, 716), 12, ROPE)
    # two taut strands from the band to the hamster's paws
    c.thick_line(435, 594, 540, 562, 11, ROPE_DARK)
    c.thick_line(435, 594, 540, 562, 6, ROPE)
    c.thick_line(441, 622, 546, 696, 11, ROPE_DARK)
    c.thick_line(441, 622, 546, 696, 6, ROPE)
    # bow where the ribbon is tied
    c.ellipse(516, 540, 30, 17, ROPE, rot=-32)
    c.ellipse(562, 526, 30, 17, ROPE, rot=28)
    c.circle(540, 540, 13, ROPE_DARK)
    c.circle(540, 540, 9, ROPE)


def draw_hamster(c):
    """Tiny hamster leaning back ~40 degrees, hauling for dear life."""
    c.ellipse(302, 812, 118, 20, SHADOW)
    # skid marks behind the braced feet
    for y in (800, 818):
        c.thick_line(330, y, 448, y - 4, 5, WOOD_LINE)
    # short strain ticks behind the heels (kept clear of the little house)
    for x, y in ((196, 828), (238, 838), (282, 844)):
        c.thick_line(x, y, x + 34, y - 3, 5, WOOD_LINE)
    # tail
    c.outlined_ellipse(232, 742, 22, 18, CREAM, ow=4)
    # far leg braced forward, near leg dug in behind
    c.thick_line(322, 742, 392, 786, 30, FUR_DARK)
    c.ellipse(404, 792, 30, 13, PINK)                 # front foot, toes dug in
    c.thick_line(272, 756, 228, 792, 30, FUR)
    c.ellipse(216, 796, 30, 13, PINK)                 # back foot sliding
    for fx in (196, 216, 236, 384, 404, 424):         # toe lines
        c.thick_line(fx, 786, fx, 798, 4, INK)
    # body leaning back (top toward the house, i.e. to the left)
    c.outlined_ellipse(302, 664, 82, 102, FUR, rot=42, ow=6)
    c.ellipse(280, 692, 52, 72, CREAM, rot=42)        # belly
    c.ellipse(332, 604, 30, 52, FUR_DARK, rot=42)     # back shading
    # arms stretched forward, gripping the ribbon
    c.thick_line(338, 622, 398, 596, 26, FUR_DARK)
    c.thick_line(344, 652, 404, 624, 26, FUR)
    c.outlined_ellipse(400, 594, 19, 16, PINK, ow=4)  # paws clamped on rope
    c.outlined_ellipse(406, 622, 19, 16, PINK, ow=4)
    # head, cheeks puffed with effort
    c.circle(196, 492, 30, FUR)                       # ears
    c.circle(292, 470, 30, FUR)
    c.circle(196, 492, 17, PINK)
    c.circle(292, 470, 17, PINK)
    c.outlined_ellipse(248, 552, 80, 74, FUR, ow=6)
    c.ellipse(196, 588, 42, 36, CREAM)                 # cheek pouches
    c.ellipse(300, 582, 42, 36, CREAM)
    c.ellipse(248, 600, 40, 30, CREAM)                 # muzzle
    c.ellipse(178, 566, 20, 13, BLUSH)                 # blush
    c.ellipse(320, 558, 20, 13, BLUSH)
    # determined brows, squeezed-shut effort eyes
    c.thick_line(196, 522, 238, 540, 11, INK)
    c.thick_line(300, 514, 262, 534, 11, INK)
    c.arc(218, 552, 17, 13, 200, 340, 8, INK)          # shut eye (arc)
    c.arc(282, 546, 17, 13, 200, 340, 8, INK)
    # nose + gritted teeth
    c.ellipse(248, 586, 11, 8, PINK)
    c.rounded_rect(220, 604, 56, 28, 9, (255, 255, 255))
    c.rect(246, 604, 4, 28, INK)
    c.rect(220, 616, 56, 4, INK)
    c.arc(248, 604, 30, 20, 20, 160, 5, INK)
    # whiskers swept back by effort
    for dy in (-8, 2, 12):
        c.thick_line(196, 588 + dy, 140, 580 + dy * 2, 4, INK)
        c.thick_line(300, 582 + dy, 352, 572 + dy * 2, 4, INK)
    # sweat drops flying off
    for x, y, s, tilt in ((150, 470, 20, -18), (330, 436, 17, 16),
                          (112, 540, 15, -26), (356, 512, 14, 24)):
        c.polygon([(x, y - s), (x + s * 0.62, y + s * 0.5),
                   (x - s * 0.62, y + s * 0.5)], SWEAT)
        c.circle(x, y + s * 0.42, s * 0.6, SWEAT)
        c.circle(x - s * 0.2, y + s * 0.3, s * 0.2, (255, 255, 255))


def render():
    c = Canvas()
    draw_background(c)
    draw_counter(c)
    draw_house(c)
    draw_croissant(c)
    draw_rope(c)
    c.ox = 35 * SS  # shift the hamster right so the house reads clearly
    draw_hamster(c)
    c.ox = 0
    return c


def downsample(c):
    """Box-downsample the 2x buffer to 1024x1024 RGB rows."""
    out = []
    for y in range(H):
        r0 = c.rows[2 * y]
        r1 = c.rows[2 * y + 1]
        row = bytearray(W * 3)
        for x in range(W):
            i = x * 6
            j = x * 3
            row[j] = (r0[i] + r0[i + 3] + r1[i] + r1[i + 3]) >> 2
            row[j + 1] = (r0[i + 1] + r0[i + 4] + r1[i + 1] + r1[i + 4]) >> 2
            row[j + 2] = (r0[i + 2] + r0[i + 5] + r1[i + 2] + r1[i + 5]) >> 2
        out.append(bytes(row))
    return out


def write_png(path, rows):
    raw = b"".join(b"\x00" + r for r in rows)

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    rows = downsample(render())
    size = write_png(os.path.join(out_dir, "entry.png"), rows)
    print(f"wrote entry.png {W}x{H} {size} bytes")


if __name__ == "__main__":
    main()
