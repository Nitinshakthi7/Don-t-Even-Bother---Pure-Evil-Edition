# look.py - the printed-ink look shared by every menu screen: palette, paper sheets, the focus rail,
# drawn marks, the action rail, the narrator strip, the wordmark and the "runaway exit" poster.
# It is presentation only. Nothing here reads or changes game state, and every shape is drawn
# with code (no image, font or sound files are loaded). Decoration uses its own fixed seeds so it
# never touches the simulation's random numbers or a replay.

import math
import random

import pygame

from graphics import font, render_text, draw_text

# ------------------------------------------------------------------ palette (DESIGN_SYSTEM "Ink and paper")
BLACK = (12, 11, 13)
INK = (23, 22, 24)
RAISED = (49, 47, 49)
DRY = (101, 95, 90)
EDGE = (149, 140, 129)
MUTED = (193, 185, 170)
PAPER = (255, 241, 213)
STOCK = (237, 223, 193)
RED = (255, 81, 69)
GOLD = (237, 190, 97)
SILVER = (199, 207, 211)
BRONZE = (217, 153, 112)
SHADE = (184, 58, 48)
FOLD = (151, 42, 41)
BODY_SHADE = (204, 191, 167)
GREY_SPINE = (101, 95, 90)

SAFE_X = 48                 # menu inset, horizontal
HEADER_END = 160
CONTENT_TOP, CONTENT_BOTTOM = 180, 632
RAIL_TOP = 652

# the pad names that replace key names in the action rail once a pad was the last thing touched
PAD_NAMES = {"Arrows": "D-pad", "Enter": "A", "Esc": "B", "Space": "A", "Tab": "LB/RB", "R": "Y"}


# ------------------------------------------------------------------ small helpers
def device(game):
    """The last input device the player touched (keyboard, mouse or gamepad). Replay and test controls have none."""
    return getattr(game.controls, "last_device", "keyboard")


def reduced(game):
    """True while Reduce Motion is on: no shake, flash, glitch, pulse, wipe or animated grain."""
    return game.save.settings.get("reduce_motion") is True


def poly(surface, colour, pts):
    pygame.draw.polygon(surface, colour, pts)


def thick(surface, colour, pts, width):
    """A polyline with round joints, drawn as segments plus discs (pygame's own joins are ragged)."""
    r = max(1, int(width) // 2)
    for a, b in zip(pts, pts[1:]):
        pygame.draw.line(surface, colour, a, b, max(1, int(width)))
    for p in pts:
        pygame.draw.circle(surface, colour, (int(p[0]), int(p[1])), r)


_cache = {}


def cached(key, build):
    if key not in _cache:
        _cache[key] = build()
        if len(_cache) > 120:                       # decoration only: rebuilding is cheap
            _cache.pop(next(iter(_cache)))
    return _cache[key]


def wrap_text(text, size, width, kind="body", bold=True):
    """Greedy word wrap. A single word wider than the line is split between letters (never an ellipsis)."""
    f = font(size, kind, bold)
    lines = []
    for para in str(text).split("\n"):
        words = para.split(" ")
        line = ""
        for w in words:
            trial = w if not line else line + " " + w
            if f.size(trial)[0] <= width:
                line = trial
                continue
            if line:
                lines.append(line)
            line = ""
            while f.size(w)[0] > width and len(w) > 1:       # break an unspaced name at a letter boundary
                cut = len(w) - 1
                while cut > 1 and f.size(w[:cut])[0] > width:
                    cut -= 1
                lines.append(w[:cut])
                w = w[cut:]
            line = w
        lines.append(line)
    return lines


# ------------------------------------------------------------------ surfaces: sheets, panels, focus
def sheet(surface, rect, fill=PAPER, shadow=True, drift=True):
    """One paper sheet: 2 px ink edge, the lower right corner cut by 6, a hard +6,+7 black shadow."""
    r = pygame.Rect(rect)
    j = (r.x * 7 + r.y * 13 + r.w * 3) % 3 if drift else 0          # corner drift of at most 2 px, fixed per place
    cut = 6
    pts = [(r.left + j % 2, r.top), (r.right, r.top + (j // 2)), (r.right, r.bottom - cut),
           (r.right - cut, r.bottom), (r.left, r.bottom)]
    if shadow:
        poly(surface, BLACK, [(x + 6, y + 7) for x, y in pts])
    poly(surface, fill, pts)
    pygame.draw.polygon(surface, INK, pts, 2)
    return r


def slab(surface, rect, fill=BLACK, radius=3, edge=None, alpha=255):
    """Opaque backing for HUD labels and rows: square, or radius 3 on the HUD."""
    r = pygame.Rect(rect)
    if alpha >= 255:
        pygame.draw.rect(surface, fill, r, border_radius=radius)
        if edge:
            pygame.draw.rect(surface, edge, r, 2, border_radius=radius)
        return r
    tmp = pygame.Surface(r.size, pygame.SRCALPHA)
    pygame.draw.rect(tmp, (*fill, alpha), tmp.get_rect(), border_radius=radius)
    surface.blit(tmp, r.topleft)
    return r


def focus_rail(surface, rect, on_paper=False, wedge=True, wedge_colour=None):
    """Double outline: a 3 px black gap, then a 3 px paper line outside it (plus a black edge on paper),
    and a wedge at the left. It never moves the hit area: everything is drawn outside the rect."""
    r = pygame.Rect(rect)
    pygame.draw.rect(surface, BLACK, r.inflate(12, 12), 3)
    pygame.draw.rect(surface, PAPER if not on_paper else INK, r.inflate(18, 18), 3)
    if on_paper:
        pygame.draw.rect(surface, BLACK, r.inflate(24, 24), 2)
    if wedge:
        draw_mark(surface, "wedge", r.left + 22, r.centery, 18, wedge_colour or BLACK, keyline=None)


def hatch(surface, rect, colour=DRY, step=10):
    """Diagonal hatching clipped to a rect (unknown / unavailable areas)."""
    r = pygame.Rect(rect)
    old = surface.get_clip()
    surface.set_clip(r)
    for x in range(r.left - r.height, r.right, step):
        pygame.draw.line(surface, colour, (x, r.bottom), (x + r.height, r.top), 1)
    surface.set_clip(old)


def scratch_field(size=(1280, 720), ridge=True):
    """The canvas: ink with sparse slanted scratches (about 2 per 1000 sq px) from one fixed seed, and a
    barely-there hill silhouette. Cached; independent of the game's random numbers."""
    def build():
        w, h = size
        surf = pygame.Surface(size).convert()
        surf.fill(INK)
        rng = random.Random(20260)
        if ridge:
            pts = [(0, h)]
            for x in range(0, w + 1, 40):
                pts.append((x, h - 70 - 46 * math.sin(x / 260.0 + 1.1) - 26 * math.sin(x / 97.0)))
            pts.append((w, h))
            poly(surf, (20, 19, 21), pts)
        for _ in range(int(w * h / 1000 * 2)):
            x, y = rng.randint(0, w), rng.randint(0, h)
            ln = rng.randint(1, 6)
            col = rng.choice(((54, 51, 50), (62, 58, 55), (44, 42, 42)))
            pygame.draw.line(surf, col, (x, y), (x + ln, y - max(0, ln // 3)), 1)
        return surf
    return cached(("scratch", size, ridge), build)


# ------------------------------------------------------------------ drawn marks (24 grid, 2.5 stroke, ink keyline)
def draw_mark(surface, name, cx, cy, size, colour=PAPER, keyline=BLACK, text=None):
    s = size / 24.0
    ox, oy = cx - 12 * s, cy - 12 * s

    def P(x, y):
        return (ox + x * s, oy + y * s)

    def stroke(pts, c, w):
        thick(surface, c, [P(*p) for p in pts], w * s)

    def passes(fn):
        if keyline:
            fn(keyline, 1.6)
        fn(colour, 0)

    if name == "wedge":
        pts = [P(6, 4), P(19, 12), P(6, 20)]
        if keyline:
            pygame.draw.polygon(surface, keyline, [P(5, 2), P(21.5, 12), P(5, 22)])
        poly(surface, colour, pts)
    elif name == "check":
        passes(lambda c, e: stroke([(4, 13), (10, 19), (21, 5)], c, 2.5 + e * 2))
    elif name == "lock":
        if keyline:
            pygame.draw.rect(surface, keyline, pygame.Rect(*P(4, 9), 16 * s, 13 * s))
            pygame.draw.arc(surface, keyline, pygame.Rect(*P(6, 2), 12 * s, 16 * s), 0, math.pi, max(1, int(4.4 * s)))
        pygame.draw.rect(surface, colour, pygame.Rect(*P(5, 10), 14 * s, 11 * s))
        pygame.draw.arc(surface, colour, pygame.Rect(*P(7, 3), 10 * s, 14 * s), 0, math.pi, max(1, int(2.5 * s)))
        pygame.draw.circle(surface, keyline or INK, P(12, 15.5), max(1, int(1.8 * s)))
    elif name == "flag":
        def f(c, e):
            stroke([(6, 3), (6, 20)], c, 2.5 + e)
            poly(surface, c, [P(6 - e / 2, 3 - e / 2), P(19 + e, 7.5), P(6 - e / 2, 12 + e / 2)])
        passes(f)
    elif name == "watch":
        def f(c, e):
            pygame.draw.circle(surface, c, P(12, 13.5), int((8 + e / 2) * s), max(1, int((2.5 + e) * s)))
            pygame.draw.rect(surface, c, pygame.Rect(*P(9.5 - e / 2, 1.5 - e / 2), (5 + e) * s, (3 + e) * s))
            stroke([(12, 13.5), (12, 8.5)], c, 2 + e / 2)
        passes(f)
    elif name == "death":
        def f(c, e):
            for ex in (7.5, 16.5):
                stroke([(ex - 3, 9 - 3), (ex + 3, 9 + 3)], c, 2.5 + e)
                stroke([(ex + 3, 9 - 3), (ex - 3, 9 + 3)], c, 2.5 + e)
            stroke([(7, 18), (17, 18)], c, 2.5 + e)
        passes(f)
    elif name == "warn":
        pygame.draw.polygon(surface, keyline or BLACK, [P(12, 1), P(23.5, 22), P(0.5, 22)])
        poly(surface, colour, [P(12, 4.5), P(20.6, 20), P(3.4, 20)])
        stroke([(12, 9), (12, 14.5)], keyline or BLACK, 2.4)
        pygame.draw.circle(surface, keyline or BLACK, P(12, 17.4), max(1, int(1.4 * s)))
    elif name == "bars":
        for bx in (6, 14):
            pygame.draw.rect(surface, keyline or BLACK, pygame.Rect(*P(bx - 1, 3), 6 * s, 18 * s))
            pygame.draw.rect(surface, colour, pygame.Rect(*P(bx, 4), 4 * s, 16 * s))
    elif name == "coin":
        pts = []
        for i in range(24):
            r = 11 if i % 2 == 0 else 9.6
            a = i / 24 * math.tau
            pts.append(P(12 + math.cos(a) * r, 12 + math.sin(a) * r))
        poly(surface, keyline or BLACK, pts)
        pygame.draw.circle(surface, colour, P(12, 12), int(8.6 * s))
        draw_text(surface, "S", (cx, cy), max(8, int(13 * s)), keyline or BLACK, "display")
    elif name == "x":
        passes(lambda c, e: (stroke([(5, 5), (19, 19)], c, 2.5 + e), stroke([(19, 5), (5, 19)], c, 2.5 + e)))
    if text is not None:
        draw_text(surface, text, (cx + size * 0.85, cy), max(12, int(size * 0.8)), colour, "mono", bold=True,
                  anchor="midleft")


def draw_medal(surface, cx, cy, radius, place, sealed=True, label=None, colour=None):
    """20-tooth seal over two ribbon tails. place 1/2/3, anything else is a dash. Always paired with words.
    `label` and `colour` make it a numbered rosette (awards: gold earned, grey locked, "?" hidden)."""
    col = colour or {1: GOLD, 2: SILVER, 3: BRONZE}.get(place)
    if col is None:
        pygame.draw.line(surface, MUTED, (cx - radius * 0.5, cy), (cx + radius * 0.5, cy), max(2, int(radius * 0.14)))
        return
    rb = max(2, int(radius * 0.5))
    for sx in (-1, 1):                                              # ribbon tails behind the seal
        poly(surface, BLACK, [(cx + sx * rb * 0.2, cy), (cx + sx * rb * 1.35, cy), (cx + sx * rb * 1.1, cy + radius * 1.7),
                              (cx + sx * rb * 0.75, cy + radius * 1.4), (cx + sx * rb * 0.35, cy + radius * 1.7)])
        poly(surface, RED if (place == 1 or colour == GOLD) else EDGE, [(cx + sx * rb * 0.3, cy), (cx + sx * rb * 1.2, cy),
                                                      (cx + sx * rb * 1.0, cy + radius * 1.55),
                                                      (cx + sx * rb * 0.75, cy + radius * 1.3),
                                                      (cx + sx * rb * 0.45, cy + radius * 1.55)])
    pts = []
    for i in range(40):
        a = i / 40 * math.tau
        pts.append((cx + math.cos(a) * radius * (1.12 if i % 2 == 0 else 1.0), cy + math.sin(a) * radius * (1.12 if i % 2 == 0 else 1.0)))
    poly(surface, col, pts)
    pygame.draw.circle(surface, BLACK, (cx, cy), int(radius * 0.88), max(1, int(radius * 0.09)))
    pygame.draw.circle(surface, col, (cx, cy), int(radius * 0.79))
    draw_text(surface, label or str(place), (cx, cy), max(10, int(radius * 1.1)), BLACK, "display")


def stamp(surface, rect, label, sub=None, fg=INK):
    """The rectangular check stamp for PROVEN (dark ink for paper sheets). It never means the player cleared the map."""
    r = pygame.Rect(rect)
    pygame.draw.rect(surface, fg, r, 2)
    draw_mark(surface, "check", r.left + 20, r.centery, 20, fg, None)
    draw_text(surface, label, (r.left + 42, r.centery), 17, fg, "mono", bold=True, anchor="midleft")
    if sub:
        draw_text(surface, sub, (r.right - 10, r.centery), 14, fg, "mono", anchor="midright", bold=True)


# ------------------------------------------------------------------ rails, headers and the narrator strip
def action_rail(surface, hints, right=None, device="keyboard"):
    """Black rail at y652..720: key name then action, in mono. Hints swap to pad names after the pad was used."""
    pygame.draw.rect(surface, BLACK, (0, RAIL_TOP, 1280, 720 - RAIL_TOP))
    x = SAFE_X
    for key, label in hints:
        if device == "gamepad":
            key = PAD_NAMES.get(key, key)
        k = render_text(key, 18, PAPER, "mono", True)
        a = render_text(label, 18, MUTED, "mono", True)
        surface.blit(k, (x, 686 - k.get_height() // 2))
        x += k.get_width() + 12
        surface.blit(a, (x, 686 - a.get_height() // 2))
        x += a.get_width() + 40
    if right:
        t = render_text(right, 18, PAPER, "mono", True)
        surface.blit(t, (1280 - SAFE_X - t.get_width(), 686 - t.get_height() // 2))


def page(surface, kicker, title, hints, right=None, device="keyboard", status=None):
    """Whole-screen chrome: scratched ink canvas, mono kicker over a 70 px title with a rule under it (header ends
    y160), and the action rail at the bottom. Content lives in y180..632."""
    surface.blit(scratch_field(), (0, 0))
    if kicker:
        draw_text(surface, kicker.upper(), (SAFE_X, 32), 18, RED, "mono", anchor="topleft", bold=True)
    if status:
        draw_text(surface, status.upper(), (1280 - SAFE_X, 32), 18, MUTED, "mono", anchor="topright", bold=True)
    draw_text(surface, title.upper(), (SAFE_X, 58), 70, PAPER, "display", anchor="topleft")
    pygame.draw.line(surface, DRY, (SAFE_X, HEADER_END), (1280 - SAFE_X, HEADER_END), 2)
    action_rail(surface, hints, right, device)


def backdrop(surface, veil=205, side="right"):
    """Dark canvas with the poster showing through a heavy veil: behind dialogs and act cards."""
    def build():
        img = poster(760).copy()
        shade = pygame.Surface(img.get_size(), pygame.SRCALPHA)
        shade.fill((*BLACK, veil))
        img.blit(shade, (0, 0))
        return img
    surface.fill(BLACK)
    surface.blit(scratch_field(), (0, 0))
    img = cached(("backdrop", veil), build)
    surface.blit(img, (1280 - img.get_width() + 60, 720 - img.get_height() - 20) if side == "right" else (-60, 20))
    shade = pygame.Surface((1280, 720), pygame.SRCALPHA)
    shade.fill((*BLACK, 90))
    surface.blit(shade, (0, 0))


def dialog(surface, rect, title, lines=(), kicker="DON'T EVEN BOTHER", size=44):
    """A paper dialog: mono kicker, 44 px Impact title, body lines. Returns the y just under the body."""
    r = sheet(surface, rect)
    draw_text(surface, kicker, (r.x + 34, r.y + 34), 14, INK, "mono", anchor="midleft", bold=True)
    draw_text(surface, title.upper(), (r.x + 34, r.y + 84), fit_size_to(title.upper(), size, "display", r.w - 68), INK,
              "display", anchor="midleft")
    y = r.y + 140
    for line in lines:
        for row in wrap_text(line, 20, r.w - 68, "body", False):
            draw_text(surface, row, (r.x + 34, y), 20, INK, "body", anchor="midleft")
            y += 28
        y += 4
    return y


def fit_size_to(text, size, kind, width, bold=False):
    while size > 16 and font(size, kind, bold).size(text)[0] > width:
        size -= 2
    return size


def header(surface, kicker, title, top=32):
    """Shared page header: a small mono kicker over a 70 px display title. Ends by y160."""
    if kicker:
        draw_text(surface, kicker.upper(), (SAFE_X, top), 18, RED, "mono", anchor="topleft", bold=True)
    draw_text(surface, title.upper(), (SAFE_X, top + 26), 70, PAPER, "display", anchor="topleft")


def narrator_strip(surface, text, brutal=False, pos=(30, 601), width=590, size=24, anchor="topleft", label="THE NARRATOR",
                   reveal=None, draw=True):
    """Paper strip, 8 px grey spine on Normal, red spine plus a double notch and a BRUTAL label on Brutal.
    Grows downward from pos (anchor "bottomleft" grows upward). The text is substituted before it arrives and is
    measured whole, so a typed reveal (reveal = characters shown) never reflows. draw=False only measures."""
    lh = {24: 32, 30: 40, 36: 48}.get(size, int(size * 1.34))
    inner = width - 24 - 24 - 8
    lines = wrap_text(text, size, inner, "body", True)
    h = max(90, 24 + 24 + 6 + len(lines) * lh + 16)
    r = pygame.Rect(0, 0, width, h)
    setattr(r, anchor, pos)
    if not draw:
        return r
    sheet(surface, r, PAPER, shadow=False, drift=False)
    pygame.draw.rect(surface, RED if brutal else GREY_SPINE, pygame.Rect(r.left, r.top, 8, r.height))
    if brutal:
        for dy in (r.height // 2 - 10, r.height // 2 + 4):
            poly(surface, BLACK, [(r.left + 8, r.top + dy), (r.left + 20, r.top + dy + 6), (r.left + 8, r.top + dy + 12)])
    draw_text(surface, label + ("  /  BRUTAL" if brutal else ""), (r.left + 32, r.top + 14), 18, INK, "mono", anchor="topleft", bold=True)
    left = len(text) + 1 if reveal is None else reveal
    for i, line in enumerate(lines):
        if left <= 0:
            break
        draw_text(surface, line[:left], (r.left + 32, r.top + 44 + i * lh), size, INK, "body", anchor="topleft", bold=True)
        left -= len(line) + 1
    return r


# ------------------------------------------------------------------ the wordmark
def wordmark(width=478, edition=True):
    """DON'T EVEN / BOTHER, two lines fitted to one width, tilted +3 degrees counterclockwise, lightly distressed,
    with the red PURE EVIL EDITION strip. The distress is sparse knockouts from a fixed seed."""
    def build():
        big = width * 2
        f = font(240, "display", False)
        lines = ["DON’T EVEN", "BOTHER"]
        heights = [int(big * 0.205), int(big * 0.27)]
        parts = []
        for text, hh in zip(lines, heights):
            raw = f.render(text, True, PAPER)
            parts.append(pygame.transform.smoothscale(raw.subsurface(raw.get_bounding_rect()), (big, hh)))
        total = sum(heights) + int(big * 0.02)
        surf = pygame.Surface((big, total), pygame.SRCALPHA)
        y = 0
        for p in parts:
            surf.blit(p, (0, y))
            y += p.get_height() + int(big * 0.02)
        rng = random.Random(7)
        for _ in range(int(big * total / 1100)):                     # knockouts: tiny diagonal slivers
            a, b, z = rng.randint(0, big), rng.randint(0, total), rng.uniform(1.0, 4.0) * big / 860
            pygame.draw.polygon(surf, (0, 0, 0, 0), [(a, b), (a + z * 1.9, b - z * 0.4), (a + z * 0.3, b + z * 0.7)])
        surf = pygame.transform.rotate(surf, 3)
        surf = pygame.transform.smoothscale(surf, (surf.get_width() // 2, surf.get_height() // 2))
        if edition:
            strip = pygame.Surface((int(width * 0.87), 57), pygame.SRCALPHA)
            poly(strip, RED, [(0, 3), (strip.get_width(), 0), (strip.get_width() - 4, 55), (4, 57)])
            t = font(22, "mono", True).render(" ".join("PURE EVIL EDITION").replace("   ", "   "), True, BLACK)
            if t.get_width() > strip.get_width() - 40:
                t = pygame.transform.smoothscale(t, (strip.get_width() - 40, t.get_height()))
            strip.blit(t, ((strip.get_width() - t.get_width()) // 2, (57 - t.get_height()) // 2))
            strip = pygame.transform.rotate(strip, -2)
            out = pygame.Surface((surf.get_width(), surf.get_height() + 24), pygame.SRCALPHA)
            out.blit(surf, (0, 0))
            out.blit(strip, (int(width * 0.1), surf.get_height() - 30))
            return out
        return surf
    return cached(("wordmark", width, edition), build)


# ------------------------------------------------------------------ the runaway exit poster
def poster(width=700, skin=None):
    """A marshmallow halfway through a jump while the exit gets up and leaves: red disc with a halftone lower half,
    two ledges with seven teeth between them, the door on bent legs, scarf tails. Built from plain shapes (the
    coordinates come from the construction notes, not from any image file) at 2x and reduced once, then cached."""
    def build():
        S = 2.0
        W, H = 760, 670
        sf = pygame.Surface((int(W * S), int(H * S)), pygame.SRCALPHA)
        body = skin.body if skin else PAPER
        sole = skin.sole if skin else BODY_SHADE
        scarf = skin.scarf if skin else RED
        eyes = skin.eyes if skin else BLACK

        def p(pts):
            return [(x * S, y * S) for x, y in pts]

        def st(pts, col, w):
            thick(sf, col, p(pts), w * S)

        def fill(pts, col):
            poly(sf, col, p(pts))

        # disc
        pygame.draw.circle(sf, RED, (int(405 * S), int(322 * S)), int(268 * S))
        # halftone: dots grow toward the bottom, clipped to the disc
        disc = pygame.Surface(sf.get_size(), pygame.SRCALPHA)
        for row, y in enumerate(range(358, 592, 8)):
            rad = 0.3 + (y - 358) / 232 * 2.7
            for x in range(140 + (row % 2) * 4, 680, 8):
                if math.hypot(x - 405, y - 322) < 268 - rad:
                    pygame.draw.circle(disc, BLACK, (int(x * S), int(y * S)), max(1, int(rad * S)))
        sf.blit(disc, (0, 0))
        rng = random.Random(11)
        for i in range(70):                                         # flecks and speed strokes outside the disc
            fx, fy = rng.uniform(120, 690), rng.uniform(110, 360)
            if math.hypot(fx - 405, fy - 322) > 262:
                pygame.draw.rect(sf, RED if i % 2 else BLACK, (fx * S, fy * S, 2 * S, 2 * S))
            elif i % 3 == 0:
                st([(fx, fy), (fx + rng.uniform(10, 30), fy - rng.uniform(2, 8))], BLACK, 1.2)
        # ledges with paper ridge lines
        fill([(28, 555), (222, 494), (293, 655), (24, 636)], BLACK)
        st([(28, 555), (222, 494)], PAPER, 8)
        fill([(464, 612), (544, 478), (744, 442), (737, 626)], BLACK)
        st([(544, 478), (744, 442)], PAPER, 8)
        for i in range(46):
            lx = rng.uniform(40, 250) if i < 23 else rng.uniform(500, 730)
            ly = rng.uniform(570, 635) if i < 23 else rng.uniform(500, 615)
            st([(lx, ly), (lx + rng.uniform(14, 44), ly - rng.uniform(0, 6))], DRY, 1.6)
        for tx, ty in ((220, 651), (265, 671), (310, 682), (355, 678), (400, 661), (445, 640), (490, 624)):
            fill([(tx, ty), (tx + 28, ty - 100), (tx + 54, ty)], BLACK)
            fill([(tx + 28, ty - 100), (tx + 4, ty - 4), (tx + 15, ty - 4)], PAPER)
        # door legs, frame, opening, red door, EXIT lintel
        st([(520, 403), (492, 452), (445, 430)], BLACK, 31)
        st([(520, 403), (492, 452), (445, 430)], PAPER, 13)
        st([(564, 393), (610, 409), (637, 365)], BLACK, 31)
        st([(564, 393), (610, 409), (637, 365)], PAPER, 13)
        fill([(429, 443), (425, 403), (459, 391), (472, 399), (464, 412), (450, 418), (452, 437)], BLACK)
        fill([(631, 377), (627, 337), (661, 325), (674, 333), (666, 346), (652, 352), (654, 371)], BLACK)
        fill([(441, 408), (491, 134), (687, 114), (629, 406)], BLACK)
        fill([(454, 392), (504, 146), (671, 127), (614, 390)], PAPER)
        fill([(470, 386), (513, 165), (651, 151), (603, 386)], BLACK)
        fill([(483, 379), (522, 173), (592, 194), (556, 411)], SHADE)
        st([(484, 378), (523, 174), (592, 194), (554, 407)], PAPER, 5)
        for ex, ey in ((528, 224), (549, 221)):
            pygame.draw.ellipse(sf, PAPER, ((ex - 9) * S, (ey - 10) * S, 18 * S, 20 * S))
            pygame.draw.circle(sf, BLACK, ((ex - 3) * S, (ey + 1) * S), int(4.5 * S))
        st([(514, 203), (541, 214)], BLACK, 7)
        st([(551, 214), (578, 199)], BLACK, 7)
        st([(523, 248), (540, 255), (559, 240)], BLACK, 5)
        pygame.draw.circle(sf, BLACK, (int(551 * S), int(303 * S)), int(11 * S))
        pygame.draw.circle(sf, GOLD, (int(551 * S), int(303 * S)), int(8 * S))
        fill([(526, 80), (559, 78), (645, 80), (646, 122), (640, 131), (576, 129), (527, 131)], PAPER)
        t = font(int(46 * S), "display", False).render("EXIT", True, BLACK)
        sf.blit(t, (586 * S - t.get_width() / 2, 124 * S - t.get_height() * 0.86))
        # scarf tails
        fill([(323, 368), (192, 334), (136, 358), (42, 326), (75, 372), (43, 395), (140, 414), (203, 387), (315, 436)], BLACK)
        fill([(292, 375), (191, 345), (138, 370), (65, 343), (88, 373), (68, 389), (138, 403), (202, 375), (295, 418)], scarf)
        st([(90, 385), (137, 392), (189, 364)], FOLD, 5)
        fill([(270, 405), (211, 455), (158, 434), (180, 462), (164, 477), (220, 483), (302, 425)], BLACK)
        fill([(268, 416), (215, 466), (181, 451), (191, 464), (184, 470), (217, 473), (279, 425)], scarf)
        st([(260, 487), (296, 485)], PAPER, 5)
        st([(373, 453), (409, 451)], PAPER, 5)
        # the leaping marshmallow
        fill([(202, 287), (206, 258), (227, 243), (346, 213), (373, 218), (388, 240), (430, 407), (418, 434), (265, 476), (242, 462)], BLACK)
        fill([(215, 281), (220, 262), (235, 254), (348, 226), (366, 231), (376, 247), (414, 404), (406, 423), (269, 461), (254, 451)], body)
        fill([(219, 291), (263, 403), (293, 440), (405, 418), (270, 457), (257, 448)], sole)
        st([(289, 286), (328, 294)], eyes, 8)
        st([(345, 287), (371, 271)], eyes, 8)
        st([(316, 303), (320, 322)], eyes, 12)
        st([(361, 294), (365, 310)], eyes, 12)
        st([(335, 340), (349, 334), (358, 335)], BLACK, 5)
        fill([(220, 379), (397, 335), (420, 349), (423, 394), (242, 438), (222, 428)], BLACK)
        fill([(231, 387), (395, 346), (409, 355), (411, 385), (244, 425), (234, 419)], scarf)
        st([(247, 414), (399, 375)], (157, 40, 40), 6)
        st([(422, 283), (452, 265)], PAPER, 6)
        st([(418, 309), (452, 307)], PAPER, 6)
        st([(411, 257), (425, 228)], PAPER, 6)
        for i in range(4):
            st([(70 + i * 12, 300 - i * 11), (190 + i * 6, 276 - i * 6)], PAPER, 1.6)
        return pygame.transform.smoothscale(sf, (width, int(width * H / W)))
    return cached(("poster", width, skin), build)


def act_art(act):
    if act == 1:
        return poster(660)

    def build():
        surface = pygame.Surface((600, 600), pygame.SRCALPHA)
        pygame.draw.circle(surface, RED, (310, 304), 253)
        rng = random.Random(77 + act)
        for _ in range(1600):
            x, y = rng.randrange(58, 563), rng.randrange(51, 558)
            if (x - 310) ** 2 + (y - 304) ** 2 < 252 ** 2:
                pygame.draw.line(surface, rng.choice((INK, SHADE, PAPER)), (x, y),
                                 (x + rng.randrange(1, 7), y - 1))
        if act == 2:
            for x, y, radius, turn in ((190, 254, 126, .1), (470, 130, 66, .25), (392, 495, 145, .4)):
                points = []
                for i in range(60):
                    angle = turn + i * math.tau / 60
                    edge = radius if i % 3 == 0 else radius * .79
                    points.append((x + edge * math.cos(angle), y + edge * math.sin(angle)))
                pygame.draw.polygon(surface, BLACK, points)
                pygame.draw.circle(surface, PAPER, (x, y), round(radius * .51), 6)
                pygame.draw.circle(surface, PAPER, (x, y), round(radius * .12))
        else:
            for x, y, w in ((60, 519, 184), (344, 431, 190), (114, 340, 162),
                            (350, 253, 166), (83, 161, 184), (371, 79, 173)):
                pygame.draw.rect(surface, BLACK, (x, y, w - 9, 52))
                poly(surface, PAPER, [(x, y), (x + w, y - 4), (x + w - 6, y + 13), (x + 3, y + 13)])
        return surface

    return cached(("act-art", act), build)


# ------------------------------------------------------------------ rows used by lists and settings screens
def card(surface, rect, focused=False, enabled=True):
    """A raised card (red and black-lettered when focused). Returns the text colour to use on it."""
    r = pygame.Rect(rect)
    if focused:
        pygame.draw.rect(surface, RED, r)
        focus_rail(surface, r, wedge=False)
        return BLACK
    pygame.draw.rect(surface, BLACK, r.move(4, 5))
    pygame.draw.rect(surface, RAISED if enabled else INK, r)
    pygame.draw.rect(surface, EDGE if enabled else DRY, r, 2)
    return PAPER if enabled else MUTED


def row(surface, rect, label, value=None, focused=False, selected=False, enabled=True, size=24):
    """A 52-60 high list row: paper label on ink, red fill with a black label when focused. Value column at the right."""
    r = pygame.Rect(rect)
    if focused:
        pygame.draw.rect(surface, RED, r)
        focus_rail(surface, r)
        fg = BLACK
    else:
        pygame.draw.rect(surface, RAISED if enabled else INK, r)
        pygame.draw.rect(surface, EDGE if enabled else DRY, r, 2)
        fg = PAPER if enabled else MUTED
    if selected:
        draw_mark(surface, "check", r.left + 38 if focused else r.left + 20, r.centery, 18, fg, None)
    tx = r.left + (62 if selected or focused else 24)
    draw_text(surface, label, (tx, r.centery), size, fg, "body", anchor="midleft", bold=True)
    if value is not None:
        draw_text(surface, str(value), (r.right - 20, r.centery), size - 2, fg, "mono", anchor="midright", bold=True)
    if not enabled:
        draw_mark(surface, "lock", r.right - 28, r.centery, 18, MUTED, BLACK)
    return r
