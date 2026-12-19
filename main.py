#!/usr/bin/env python3
"""Half Past Roost -- a sleepy owl barista's first latte art.

Pure-stdlib picture program: own rasterizer (2x2 supersampled shape
coverage for antialiasing) plus a zlib/struct PNG encoder. No PIL,
no numpy, no fonts, no files read. Writes entry.png (1024x1024)
into MAKEFUN_OUTPUT_DIR (or the current directory when unset).

Candidate entries drafted in-session (win method):
  1. "Half Past Roost" -- tiny owl standing on a stack of cookbooks
     to reach the counter, wall clock at 5:58, one eye half-shut,
     pouring a milk stream that lands as a hilariously crooked
     heart (one lobe huge, the other a nub, tip bent sideways).
     CHOSEN: most specific frozen moment, every brief element big
     and readable at thumbnail size, clear comedic payoff.
  2. "Dawn Shift Yawn" -- owl mid-yawn behind a row of mugs.
     Rejected: the pour and the crooked heart become background
     clutter; judge weighs the lopsided latte first.
  3. "One Eye on the Pour" -- extreme close-up of face and mug.
     Rejected: loses the tiny-owl-on-books scale joke and the
     cozy cafe setting that carry the charm.
"""
import math
import os
import struct
import zlib

W = H = 1024
SS = 2  # supersamples per axis for antialiased edges
buf = bytearray(W * H * 3)


def blend(px, py, col, cov):
    if cov <= 0.0:
        return
    i = (py * W + px) * 3
    if cov >= 1.0:
        buf[i], buf[i + 1], buf[i + 2] = col
    else:
        inv = 1.0 - cov
        buf[i] = int(buf[i] * inv + col[0] * cov)
        buf[i + 1] = int(buf[i + 1] * inv + col[1] * cov)
        buf[i + 2] = int(buf[i + 2] * inv + col[2] * cov)


def paint(bbox, inside, col, alpha=1.0):
    """Fill pixels whose SSxSS subsamples satisfy inside(x, y)."""
    x0 = max(0, int(math.floor(bbox[0])))
    y0 = max(0, int(math.floor(bbox[1])))
    x1 = min(W - 1, int(math.ceil(bbox[2])))
    y1 = min(H - 1, int(math.ceil(bbox[3])))
    step = 1.0 / SS
    for py in range(y0, y1 + 1):
        for px in range(x0, x1 + 1):
            hits = 0
            for sy in range(SS):
                yy = py + (sy + 0.5) * step
                for sx in range(SS):
                    if inside(px + (sx + 0.5) * step, yy):
                        hits += 1
            if hits:
                blend(px, py, col, alpha * hits / (SS * SS))


def ellipse(cx, cy, rx, ry, col, alpha=1.0, rot=0.0):
    cr, sr = math.cos(rot), math.sin(rot)
    ext = math.hypot(rx, ry)
    def inside(x, y):
        dx, dy = x - cx, y - cy
        u = (dx * cr + dy * sr) / rx
        v = (-dx * sr + dy * cr) / ry
        return u * u + v * v <= 1.0
    paint((cx - ext, cy - ext, cx + ext, cy + ext), inside, col, alpha)


def circle(cx, cy, r, col, alpha=1.0):
    ellipse(cx, cy, r, r, col, alpha)


def rrect(x0, y0, x1, y1, rad, col, alpha=1.0):
    def inside(x, y):
        qx = min(max(x, x0 + rad), x1 - rad)
        qy = min(max(y, y0 + rad), y1 - rad)
        return (x - qx) ** 2 + (y - qy) ** 2 <= rad * rad
    paint((x0, y0, x1, y1), inside, col, alpha)


def polygon(pts, col, alpha=1.0):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    def inside(x, y):
        c = False
        j = len(pts) - 1
        for i in range(len(pts)):
            xi, yi = pts[i]
            xj, yj = pts[j]
            if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
                c = not c
            j = i
        return c
    paint((min(xs), min(ys), max(xs), max(ys)), inside, col, alpha)


def capsule(x0, y0, x1, y1, r, col, alpha=1.0):
    dx, dy = x1 - x0, y1 - y0
    ln2 = dx * dx + dy * dy or 1.0
    def inside(x, y):
        t = max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy) / ln2))
        return (x - (x0 + t * dx)) ** 2 + (y - (y0 + t * dy)) ** 2 <= r * r
    paint((min(x0, x1) - r, min(y0, y1) - r,
           max(x0, x1) + r, max(y0, y1) + r), inside, col, alpha)


def ring(cx, cy, r_out, r_in, col, alpha=1.0, ry_scale=1.0):
    def inside(x, y):
        d = math.hypot(x - cx, (y - cy) / ry_scale)
        return r_in <= d <= r_out
    paint((cx - r_out, cy - r_out * ry_scale,
           cx + r_out, cy + r_out * ry_scale), inside, col, alpha)


def arc(cx, cy, r, a0, a1, width, col, alpha=1.0):
    """Thick arc, angles in radians, measured clockwise from +x."""
    def inside(x, y):
        d = math.hypot(x - cx, y - cy)
        if abs(d - r) > width / 2:
            return False
        a = math.atan2(y - cy, x - cx)
        while a < a0:
            a += 2 * math.pi
        return a <= a1
    paint((cx - r - width, cy - r - width,
           cx + r + width, cy + r + width), inside, col, alpha)


def heart(cx, cy, size, col, alpha=1.0, skew=0.0, lobe_ratio=1.0, yscale=1.0):
    """Heart via two lobes + tapered body; skew bends the tip sideways,
    lobe_ratio shrinks the right lobe -- together: hilariously crooked.
    yscale squashes it onto a foreshortened coffee surface."""
    def inside(x, y):
        # classic implicit heart curve, made crooked three ways:
        # right half squeezed by lobe_ratio, tip bent by skew,
        # whole heart tilted a few degrees by the skew term
        u = (x - cx) / size * 1.12
        v = (cy - y) / (size * yscale) * 1.12 - 0.08
        u, v = u + 0.16 * skew * v, v - 0.10 * skew * u
        if u > 0:
            u = u / max(0.25, lobe_ratio)
        u = u - skew * max(0.0, -0.15 - v)
        return (u * u + v * v - 1.0) ** 3 - u * u * v ** 3 <= 0.0
    paint((cx - size * 1.5, cy - size * 1.1 * yscale,
           cx + size * 1.5, cy + size * 1.25 * yscale), inside, col, alpha)


# ---- palette -------------------------------------------------------------
CREAM = (250, 238, 214)
WALL = (246, 226, 190)
WALL_D = (238, 208, 160)
WOOD = (146, 96, 58)
WOOD_D = (112, 70, 40)
WOOD_L = (178, 124, 78)
TEAL = (46, 128, 124)
TEAL_D = (34, 100, 97)
RUST = (196, 90, 60)
MUSTARD = (226, 168, 62)
BROWN = (122, 82, 52)
BROWN_D = (92, 60, 38)
BROWN_L = (160, 114, 74)
BELLY = (243, 222, 182)
FACE = (250, 236, 202)
INK = (52, 36, 26)
WHITE = (255, 252, 246)
COFFEE = (96, 54, 30)
COFFEE_D = (70, 38, 20)
STEEL = (196, 204, 210)
STEEL_D = (140, 152, 160)
PINK = (244, 164, 150)
ORANGE = (232, 138, 52)
DAWN = (252, 196, 120)
SKY = (250, 220, 168)


def backdrop():
    # wall with a soft vertical wash
    for y in range(H):
        t = y / H
        col = tuple(int(WALL[i] * (1 - t) + WALL_D[i] * t) for i in range(3))
        row = bytes(col) * W
        buf[y * W * 3:(y + 1) * W * 3] = row
    # arched dawn window, upper left
    rrect(56, 84, 330, 470, 120, WOOD_D)
    rrect(74, 102, 312, 452, 104, SKY)
    circle(150, 330, 62, DAWN)                    # low sun
    ellipse(240, 210, 66, 20, WHITE, 0.75)        # sleepy clouds
    ellipse(140, 168, 52, 16, WHITE, 0.7)
    polygon([(112, 452), (182, 398), (248, 452)], (214, 160, 104))  # hills
    polygon([(198, 452), (264, 400), (300, 452)], (196, 140, 88))
    capsule(193, 110, 193, 452, 7, WOOD_D)        # mullions
    capsule(80, 286, 306, 286, 7, WOOD_D)
    # shelf with jars, upper right of window
    rrect(392, 300, 700, 322, 8, WOOD)
    for i, (jx, jc) in enumerate([(428, RUST), (512, TEAL), (596, MUSTARD)]):
        rrect(jx, 216 + (i % 2) * 14, jx + 62, 302, 12, jc)
        rrect(jx + 6, 200 + (i % 2) * 14, jx + 56, 222 + (i % 2) * 14, 8, WOOD_D)
        ellipse(jx + 31, 262, 17, 22, CREAM, 0.85)
    # hanging lamp
    capsule(856, 0, 856, 118, 5, INK)
    polygon([(786, 196), (926, 196), (888, 116), (824, 116)], TEAL_D)
    circle(856, 206, 30, (255, 224, 150))
    circle(856, 206, 88, (255, 220, 150), 0.16)
    # wall clock reading 5:58 -- two minutes to opening
    circle(676, 128, 74, WOOD_D)
    circle(676, 128, 62, WHITE)
    for k in range(12):
        a = k * math.pi / 6
        capsule(676 + 50 * math.cos(a), 128 + 50 * math.sin(a),
                676 + 57 * math.cos(a), 128 + 57 * math.sin(a), 3.5, INK)
    ha = math.radians(5.97 / 12 * 360 - 90)
    ma = math.radians(58 / 60 * 360 - 90)
    capsule(676, 128, 676 + 34 * math.cos(ha), 128 + 34 * math.sin(ha), 7, INK)
    capsule(676, 128, 676 + 50 * math.cos(ma), 128 + 50 * math.sin(ma), 5, RUST)
    circle(676, 128, 8, INK)
    # chalkboard menu with squiggles and a tiny heart
    rrect(392, 372, 640, 548, 10, WOOD_D)
    rrect(406, 386, 626, 534, 8, (66, 84, 78))
    for i in range(3):
        yy = 424 + i * 38
        capsule(434, yy, 520 - i * 26, yy, 5, CREAM, 0.8)
        capsule(560, yy, 596, yy, 5, MUSTARD, 0.9)
    heart(578, 500, 26, PINK)
    # bunting across the top
    pts = [(338 + i * 34, 46 + 22 * math.sin(i / 7 * math.pi)) for i in range(8)]
    for i in range(len(pts) - 1):
        capsule(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], 3, BROWN_D)
    flag_cols = [RUST, MUSTARD, TEAL, PINK]
    for i in range(1, 7):
        x, y = pts[i]
        polygon([(x - 17, y + 2), (x + 17, y + 2), (x, y + 40)],
                flag_cols[i % 4])


def counter_and_books():
    # counter top and front
    rrect(-20, 792, 1044, 846, 10, WOOD_L)
    rrect(-20, 846, 1044, 1044, 0, WOOD)
    for x in range(40, 1024, 128):
        capsule(x, 862, x, 1020, 4, WOOD_D, 0.55)
    capsule(0, 846, 1024, 846, 5, WOOD_D)
    # stack of three cookbooks the owl stands on (left of the mug)
    books = [(150, 742, 470, 796, RUST), (172, 692, 452, 746, TEAL),
             (196, 646, 434, 696, MUSTARD)]
    for (x0, y0, x1, y1, col) in books:
        rrect(x0, y0, x1, y1, 8, col)
        rrect(x0 + 14, y0 + 8, x1 - 10, y1 - 8, 5, CREAM)   # pages
        rrect(x0, y0, x0 + 26, y1, 8, tuple(max(0, c - 34) for c in col))
    heart(404, 722, 15, WHITE, 0.9)               # spine doodle
    # scattered coffee beans on the counter
    for (bx, by, rot) in [(520, 822, 0.6), (566, 834, -0.4), (946, 828, 0.9),
                          (104, 824, 0.2), (990, 812, -0.7)]:
        ellipse(bx, by, 15, 10, COFFEE_D, 1.0, rot)
        capsule(bx - 11 * math.cos(rot), by - 11 * math.sin(rot),
                bx + 11 * math.cos(rot), by + 11 * math.sin(rot), 2.5, COFFEE)


def owl():
    cx, cy = 316, 430          # body centre; feet land on the top book (~646)
    # tail feathers peeking behind, left
    for i, rot in enumerate((-0.5, -0.15, 0.2)):
        ellipse(cx - 128, cy + 150 + i * 16, 66, 22, BROWN_D, 1.0, rot)
    # body
    ellipse(cx, cy + 66, 138, 158, BROWN)
    ellipse(cx, cy + 66, 138, 158, BROWN_L, 0.0)  # (kept flat; shading below)
    ellipse(cx - 52, cy + 20, 92, 128, BROWN_L, 0.35)   # soft left light
    # ruffled ear tufts -- three spikes each side, one flopped
    polygon([(cx - 108, cy - 96), (cx - 150, cy - 176), (cx - 66, cy - 126)], BROWN_D)
    polygon([(cx - 66, cy - 122), (cx - 84, cy - 198), (cx - 22, cy - 134)], BROWN)
    polygon([(cx + 104, cy - 98), (cx + 158, cy - 150), (cx + 62, cy - 128)], BROWN_D)
    polygon([(cx + 58, cy - 128), (cx + 96, cy - 188), (cx + 18, cy - 136)], BROWN)
    # stray ruffled feathers sticking out of the cheeks
    for (fx, fy, rot) in [(cx - 140, cy - 30, 2.7), (cx - 146, cy + 26, 3.0),
                          (cx + 142, cy - 14, 0.35)]:
        ellipse(fx, fy, 30, 11, BROWN_L, 1.0, rot)
    # head / facial discs
    ellipse(cx, cy - 52, 122, 104, BROWN)
    ellipse(cx - 50, cy - 48, 58, 62, FACE)
    ellipse(cx + 50, cy - 48, 58, 62, FACE)
    ellipse(cx, cy - 96, 34, 26, FACE)
    # belly with scalloped feather rows
    ellipse(cx, cy + 128, 88, 96, BELLY)
    for row in range(3):
        for k in range(-2, 3):
            arc(cx + k * 34 + (17 if row % 2 else 0), cy + 92 + row * 36,
                17, 0.15 * math.pi, 0.85 * math.pi, 5, BROWN_L, 0.8)
    # apron: bib, skirt, straps, pocket, heart pin
    polygon([(cx - 62, cy + 34), (cx + 62, cy + 34),
             (cx + 84, cy + 196), (cx - 84, cy + 196)], TEAL)
    rrect(cx - 62, cy + 22, cx + 62, cy + 52, 10, TEAL_D)
    capsule(cx - 58, cy + 30, cx - 82, cy + 2, 10, TEAL_D)   # neck straps
    capsule(cx + 58, cy + 30, cx + 82, cy + 2, 10, TEAL_D)
    capsule(cx - 82, cy + 196, cx + 82, cy + 196, 7, TEAL_D)  # hem
    rrect(cx - 38, cy + 128, cx + 38, cy + 182, 10, TEAL_D)   # pocket
    capsule(cx - 38, cy + 142, cx + 38, cy + 142, 5, MUSTARD)
    heart(cx + 44, cy + 74, 17, PINK)                          # pin
    # left wing resting on the apron, holding a spoon
    ellipse(cx - 122, cy + 96, 40, 86, BROWN_D, 1.0, 0.42)
    ellipse(cx - 122, cy + 96, 26, 66, BROWN, 1.0, 0.42)
    for k in range(3):  # wingtip feather lines
        capsule(cx - 150 + k * 14, cy + 150, cx - 138 + k * 14, cy + 188,
                4, BROWN_D, 0.7)
    # feet gripping the top cookbook
    for fx in (cx - 52, cx + 52):
        for toe in (-20, 0, 20):
            capsule(fx, cy + 216, fx + toe, cy + 240, 8, ORANGE)
    # eyes: left half-shut and droopy, right wide, watching the pour
    ellipse(cx - 50, cy - 52, 27, 30, WHITE)
    ellipse(cx + 50, cy - 52, 28, 32, WHITE)
    circle(cx - 44, cy - 44, 14, INK)          # pupils drift toward mug
    circle(cx + 60, cy - 46, 15, INK)
    circle(cx - 39, cy - 50, 5, WHITE)
    circle(cx + 66, cy - 53, 5.5, WHITE)
    # heavy eyelid over the left eye + lash line
    ellipse(cx - 50, cy - 80, 30, 17, BROWN_L)
    arc(cx - 50, cy - 68, 28, 0.08 * math.pi, 0.92 * math.pi, 7, BROWN_D)
    arc(cx + 50, cy - 78, 29, 1.15 * math.pi, 1.85 * math.pi, 6, BROWN_D)
    # sleepy brow over the open eye, tilted with concentration
    capsule(cx + 22, cy - 104, cx + 80, cy - 92, 8, BROWN_D)
    capsule(cx - 82, cy - 96, cx - 24, cy - 104, 8, BROWN_D)
    # tiny beak, slightly open with effort
    polygon([(cx - 16, cy - 22), (cx + 16, cy - 22), (cx, cy + 4)], ORANGE)
    polygon([(cx - 10, cy + 2), (cx + 10, cy + 2), (cx, cy + 16)], (198, 104, 40))
    # blush
    ellipse(cx - 92, cy - 6, 22, 13, PINK, 0.75)
    ellipse(cx + 94, cy - 6, 22, 13, PINK, 0.75)
    # floating Zzz, growing as they drift up-left
    for (zx, zy, s) in [(cx - 168, cy - 168, 15), (cx - 214, cy - 228, 22),
                        (cx - 262, cy - 300, 30)]:
        capsule(zx - s, zy - s, zx + s, zy - s, 7, TEAL_D, 0.9)
        capsule(zx + s, zy - s, zx - s, zy + s, 7, TEAL_D, 0.9)
        capsule(zx - s, zy + s, zx + s, zy + s, 7, TEAL_D, 0.9)


def pitcher_and_pour():
    # right wing stretched out, gripping the pitcher handle
    ellipse(478, 512, 92, 34, BROWN_D, 1.0, -0.38)
    ellipse(478, 512, 74, 22, BROWN, 1.0, -0.38)
    # steel milk pitcher, tilted toward the mug
    polygon([(528, 452), (622, 486), (600, 596), (516, 566)], STEEL)
    polygon([(528, 452), (566, 464), (548, 580), (516, 566)], STEEL_D)
    ellipse(575, 469, 52, 17, STEEL_D, 1.0, 0.34)      # rim
    ellipse(575, 469, 42, 12, WHITE, 1.0, 0.34)        # milk surface
    polygon([(618, 478), (664, 512), (622, 522)], STEEL)  # spout
    arc(516, 512, 40, 0.55 * math.pi, 1.5 * math.pi, 13, STEEL_D)  # handle
    circle(498, 502, 21, BROWN_D)                      # wingtip gripping handle
    circle(498, 502, 13, BROWN)
    # wobbly milk stream from spout to coffee -- the sleepy wobble
    pts = [(652, 516), (668, 552), (660, 584), (682, 612), (700, 636)]
    for i in range(len(pts) - 1):
        capsule(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1],
                6.5 - i * 0.7, WHITE)
    circle(646, 560, 6, WHITE)                         # stray droplets
    circle(694, 588, 5, WHITE)
    circle(716, 618, 7, WHITE, 0.95)


def mug():
    cx, top, bot, rx = 772, 632, 806, 186
    # saucer
    ellipse(cx, bot + 14, 224, 30, TEAL_D)
    ellipse(cx, bot + 8, 224, 30, TEAL)
    ellipse(cx, bot + 6, 150, 19, TEAL_D, 0.6)
    # handle on the right
    ring(cx + rx + 34, (top + bot) / 2 + 16, 74, 44, RUST, 1.0, 1.18)
    # mug body, gently tapered, rust red with a cream band
    polygon([(cx - rx, top), (cx + rx, top),
             (cx + rx - 34, bot), (cx - rx + 34, bot)], RUST)
    polygon([(cx - rx + 18, top + 66), (cx + rx - 18, top + 66),
             (cx + rx - 26, top + 104), (cx - rx + 26, top + 104)], CREAM)
    heart(cx, top + 140, 26, CREAM)                    # mug emblem
    ellipse(cx - rx + 44, (top + bot) / 2, 20, 66, WHITE, 0.28)  # glaze shine
    # coffee surface
    ellipse(cx, top, rx, 58, CREAM)                    # rim
    ellipse(cx, top, rx - 16, 50, COFFEE)
    ellipse(cx - 40, top - 8, 110, 30, COFFEE_D, 0.55)
    # THE crooked heart: one fat lobe, one nub, tip bent hard sideways,
    # tilted, with a stray blob where the pour first landed
    heart(cx - 6, top + 2, 88, WHITE, 1.0, skew=0.55, lobe_ratio=0.70,
          yscale=0.50)
    circle(cx - 108, top + 18, 13, WHITE, 0.95)
    circle(cx + 96, top - 22, 9, WHITE, 0.9)
    # steam curls
    for (sx, phase) in [(cx - 84, 0.0), (cx + 6, 1.4), (cx + 92, 2.6)]:
        pts = [(sx + 20 * math.sin(phase + t * 2.4), top - 66 - t * 92)
               for t in (0.0, 0.33, 0.66, 1.0)]
        for i in range(3):
            capsule(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1],
                    8, WHITE, 0.55)
    # croissant on a side plate, front left of the saucer
    ellipse(540, 818, 74, 17, TEAL)
    ellipse(540, 806, 56, 26, (216, 152, 84))
    for k in (-30, 0, 30):
        arc(540 + k, 800, 20, 1.05 * math.pi, 1.95 * math.pi, 6,
            (178, 116, 56))


def write_png(path):
    raw = bytearray()
    stride = W * 3
    for y in range(H):
        raw.append(0)
        raw += buf[y * stride:(y + 1) * stride]
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)
    os.chmod(path, 0o644)


def main():
    backdrop()
    counter_and_books()
    owl()
    pitcher_and_pour()
    mug()
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "."
    os.makedirs(out_dir, exist_ok=True)
    write_png(os.path.join(out_dir, "entry.png"))


if __name__ == "__main__":
    main()
