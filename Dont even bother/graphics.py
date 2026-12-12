# I am adding comments for me to easily understand the codes
# graphics.py - fonts, cached text, gradients and every procedurally drawn
# piece of art (tiles, spikes, saws, doors, backgrounds, icons).
# Nothing here needs an image file, so the game looks crisp at any size.

import math
import os
import random
import sys
from collections import OrderedDict

import pygame

from settings import (TILE, VIRTUAL_W, VIRTUAL_H, STEEL, STEEL_DARK, INK, PAPER, WHITE,
                      BLOOD, GOLD)
from utils import lerp_colour
import world_art

# ------------------------------------------------------------------ fonts & text
def _faces():
    """Installed-system families only, in the design system's per-OS order (nothing is bundled).
    pygame uses the first one that exists; its own default face is the last resort."""
    if sys.platform == "darwin":
        return {"body": "arial,helveticaneue,helvetica",
                "display": "impact,helveticaneuecondensed,helvetica",
                "mono": "menlo,monaco,couriernew"}
    if sys.platform.startswith("win"):
        return {"body": "arial,segoeui,tahoma",
                "display": "impact,arialnarrow,arial",
                "mono": "consolas,couriernew"}
    return {"body": "liberationsans,dejavusans,notosans,arial",
            "display": "dejavusanscondensed,liberationsansnarrow,dejavusans",
            "mono": "dejavusansmono,liberationmono,couriernew"}


FONT_FACES = _faces()

_fonts = {}
_text_cache = OrderedDict()


# pygame's name lookup on Windows can return Arial Narrow for "arial", so installed Windows faces are
# opened by their system file names first. Nothing is bundled: these are the files Windows already has.
_WIN_FILES = {"arial": ("arial.ttf", "arialbd.ttf"), "segoeui": ("segoeui.ttf", "segoeuib.ttf"),
              "tahoma": ("tahoma.ttf", "tahomabd.ttf"), "impact": ("impact.ttf", "impact.ttf"),
              "arialnarrow": ("arialn.ttf", "arialnb.ttf"), "consolas": ("consola.ttf", "consolab.ttf"),
              "couriernew": ("cour.ttf", "courbd.ttf")}


def _system_file(names, bold):
    if not sys.platform.startswith("win"):
        return None
    base = os.path.join((os.environ.get("WINDIR") or "C:/Windows"), "Fonts")
    for name in names.split(","):
        pair = _WIN_FILES.get(name)
        if pair:
            path = os.path.join(base, pair[1 if bold else 0])
            if os.path.exists(path):
                return path
    return None


def font(size, kind="body", bold=False):
    key = (size, kind, bold)
    if key not in _fonts:
        try:
            path = _system_file(FONT_FACES[kind], bold)
            _fonts[key] = pygame.font.Font(path, size) if path else pygame.font.SysFont(FONT_FACES[kind], size, bold=bold)
        except Exception:
            _fonts[key] = pygame.font.Font(None, int(size * 1.3))
    return _fonts[key]


def render_text(text, size, color, kind="body", bold=False):
    """Rendered text is cached, because rendering fonts every frame is slow."""
    key = (text, size, color, kind, bold)
    surf = _text_cache.get(key)
    if surf is None:
        surf = font(size, kind, bold).render(text, True, color)
        _text_cache[key] = surf
        if len(_text_cache) > 600:
            _text_cache.popitem(last=False)
    else:
        _text_cache.move_to_end(key)
    return surf


def draw_text(surface, text, pos, size, color, kind="body", anchor="center", bold=False,
              shadow=None, alpha=255, scale=1.0):
    surf = render_text(text, size, color, kind, bold)
    if scale != 1.0:
        surf = pygame.transform.smoothscale(
            surf, (max(1, int(surf.get_width() * scale)), max(1, int(surf.get_height() * scale))))
    rect = surf.get_rect(**{anchor: (int(pos[0]), int(pos[1]))})
    if shadow:
        sh = render_text(text, size, shadow, kind, bold)
        if scale != 1.0:
            sh = pygame.transform.smoothscale(sh, surf.get_size())
        if alpha < 255:
            sh = sh.copy()
            sh.set_alpha(alpha)
        surface.blit(sh, rect.move(3, 3))
    if alpha < 255:
        surf = surf.copy()
        surf.set_alpha(alpha)
    surface.blit(surf, rect)
    return rect


# ------------------------------------------------------------------ basic shapes
def vertical_gradient(width, height, top, bottom):
    surf = pygame.Surface((width, height)).convert()
    for y in range(height):
        pygame.draw.line(surf, lerp_colour(top, bottom, y / max(1, height - 1)), (0, y), (width, y))
    return surf


def make_vignette(width, height, strength=170):
    """Dark edges, clear centre. Built once and reused every frame."""
    small_w, small_h = width // 8, height // 8
    small = pygame.Surface((small_w, small_h), pygame.SRCALPHA)
    cx, cy = small_w / 2, small_h / 2
    max_d = math.hypot(cx, cy)
    for y in range(small_h):
        for x in range(small_w):
            d = math.hypot((x - cx) * 0.9, y - cy) / max_d
            a = int(strength * max(0.0, d - 0.45) / 0.55 * 1.2)
            small.set_at((x, y), (0, 0, 0, min(255, a)))
    return pygame.transform.smoothscale(small, (width, height))


def make_light_mask(radius, darkness=246):
    """Alpha mask used for the 'lights out' levels: transparent circle, dark edge."""
    size = radius * 2
    mask = pygame.Surface((size, size), pygame.SRCALPHA)
    mask.fill((0, 0, 0, darkness))
    for r in range(radius, 0, -2):
        t = r / radius
        a = int(darkness * (t ** 2.2))
        pygame.draw.circle(mask, (0, 0, 0, a), (radius, radius), r)
    return mask


def make_grain_frames(count=4, w=VIRTUAL_W // 2, h=VIRTUAL_H // 2, alpha=15):
    frames = []
    try:
        import numpy as np
        for _ in range(count):
            surf = pygame.Surface((w, h), pygame.SRCALPHA)
            noise = np.random.randint(0, 255, (w, h), dtype=np.uint8)
            rgb = pygame.surfarray.pixels3d(surf)
            rgb[:, :, 0] = noise
            rgb[:, :, 1] = noise
            rgb[:, :, 2] = noise
            del rgb
            alpha_arr = pygame.surfarray.pixels_alpha(surf)
            alpha_arr[:, :] = alpha
            del alpha_arr
            frames.append(pygame.transform.scale(surf, (w * 2, h * 2)))
    except ImportError:
        pass
    return frames


def panel(surface, rect, fill=(12, 11, 13, 240), border=(149, 140, 129), radius=0, width=2):
    """Opaque backing in the ink palette. Callers pass their old translucent tints; they are mapped onto the
    design's two surfaces (black, raised ink) so every screen inherits the look: text over scenery always gets
    an opaque backing, rows and sheets have no radius (HUD backing keeps 3), and an accent border keeps its
    colour while faint white edges become the control edge."""
    fa = fill[3] if len(fill) > 3 else 255
    base = (49, 47, 49) if sum(fill[:3]) / 3 > 28 else (12, 11, 13)
    if sum(fill[:3]) > 40 and fill[0] > fill[1] + 25:       # a red-tinted fill (danger / Brutal) stays a dark red
        base = (58, 22, 24)
    shape = pygame.Surface(rect.size, pygame.SRCALPHA)
    pygame.draw.rect(shape, (*base, 255 if fa >= 150 else fa), shape.get_rect(), border_radius=3 if 10 <= radius <= 12 else 0)
    if border:
        rgb = tuple(border[:3])
        ba = border[3] if len(border) > 3 else 255
        if ba < 100 or min(rgb) > 200:
            rgb = (149, 140, 129)
        pygame.draw.rect(shape, rgb, shape.get_rect(), width, border_radius=3 if 10 <= radius <= 12 else 0)
    surface.blit(shape, rect.topleft)


def dim(surface, alpha=150, color=(0, 0, 0)):
    shade = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
    shade.fill((*color, alpha))
    surface.blit(shade, (0, 0))


def glow_circle(radius, color, intensity=120):
    surf = pygame.Surface((radius * 2, radius * 2), pygame.SRCALPHA)
    for r in range(radius, 0, -2):
        a = int(intensity * (1 - r / radius) ** 1.6)
        pygame.draw.circle(surf, (*color, a), (radius, radius), r)
    return surf


# ------------------------------------------------------------------ icons
def draw_skull(surface, center, size, color=PAPER, eye=INK):
    x, y = center
    r = size // 2
    pygame.draw.circle(surface, color, (x, y - r // 5), r)
    pygame.draw.rect(surface, color, (x - r * 0.62, y + r * 0.2, r * 1.24, r * 0.75), border_radius=max(1, r // 4))
    er = max(2, r // 3)
    pygame.draw.circle(surface, eye, (x - r * 0.4, y - r * 0.1), er)
    pygame.draw.circle(surface, eye, (x + r * 0.4, y - r * 0.1), er)
    pygame.draw.polygon(surface, eye, [(x, y + r * 0.15), (x - r * 0.15, y + r * 0.4), (x + r * 0.15, y + r * 0.4)])
    for i in (-1, 0, 1):
        pygame.draw.line(surface, eye, (x + i * r * 0.28, y + r * 0.62), (x + i * r * 0.28, y + r * 0.92), max(1, r // 8))


def draw_lock(surface, center, size, color):
    x, y = center
    w = size
    pygame.draw.rect(surface, color, (x - w // 2, y - w // 6, w, int(w * 0.75)), border_radius=w // 8)
    pygame.draw.arc(surface, color, (x - w // 3, y - w * 0.62, w * 2 // 3, w * 0.9), 0, math.pi, max(3, w // 7))
    pygame.draw.circle(surface, INK, (x, y + w // 6), max(2, w // 9))


def draw_clock(surface, center, size, color):
    x, y = center
    pygame.draw.circle(surface, color, center, size // 2, max(2, size // 9))
    pygame.draw.line(surface, color, center, (x, y - size * 0.3), 2)
    pygame.draw.line(surface, color, center, (x + size * 0.22, y), 2)


# ------------------------------------------------------------------ tile art
class TileArt:
    """Pre-renders all level art for one theme."""

    def __init__(self, theme):
        self.theme = theme
        self.spikes = {d: self._make_spike(d) for d in ("up", "down", "left", "right")}

    # blocks ---------------------------------------------------------------
    def draw_block(self, surface, x, y, neighbours, seed, cracked=False):
        """Draw one 40x40 block. neighbours = (up, down, left, right) solid flags."""
        world_art.rock(surface, x, y, self.theme, neighbours, seed, cracked)

    def make_block_surface(self, neighbours, seed, cracked=False):
        surf = pygame.Surface((TILE, TILE), pygame.SRCALPHA)
        self.draw_block(surf, 0, 0, neighbours, seed, cracked)
        return surf

    # spikes ---------------------------------------------------------------
    def _make_spike(self, direction):
        surf = pygame.Surface((TILE, TILE), pygame.SRCALPHA)
        world_art.teeth(surf)
        angle = {"up": 0, "down": 180, "left": 90, "right": -90}[direction]
        return pygame.transform.rotate(surf, angle)

    # saws -----------------------------------------------------------------
    def saw_frame(self, radius, angle):
        return world_art.saw_frame(radius, int(angle % 360) // 10)


def draw_door(surface, rect, t, accent, open_amount=0.0):
    """The same cut paper print for a real or false exit."""
    sign = world_art.exit_print(surface, rect, accent, open_amount)
    pygame.draw.rect(surface, world_art.SNOW, sign, border_radius=2)
    draw_text(surface, "EXIT", sign.center, max(8, sign.h - 1), world_art.EDGE, "mono", bold=True)


# ------------------------------------------------------------------ backgrounds
class Background:
    """Gradient sky, stars, two layers of parallax hills. Built once per theme."""

    def __init__(self, theme, seed=11):
        self.theme = theme
        rng = random.Random(seed)
        self.sky = vertical_gradient(VIRTUAL_W, VIRTUAL_H, theme["sky_top"], theme["sky_bottom"])
        if theme.get("stars"):
            for _ in range(140):
                x, y = rng.randint(0, VIRTUAL_W), rng.randint(0, int(VIRTUAL_H * 0.6))
                b = rng.randint(90, 230)
                self.sky.fill((b, b, b), (x, y, rng.choice((1, 1, 2)), rng.choice((1, 1, 2))))
        # a big pale moon / sun
        moon = glow_circle(170, lerp_colour(theme["sky_bottom"], WHITE, 0.5), 90)
        self.sky.blit(moon, (VIRTUAL_W * 0.72 - 170, 120 - 170))
        pygame.draw.circle(self.sky, lerp_colour(theme["sky_bottom"], WHITE, 0.55), (int(VIRTUAL_W * 0.72), 120), 46)
        self.far = self._hills(theme["far"], base=VIRTUAL_H * 0.55, amp=110, rng=rng, jagged=True)
        self.near = self._hills(theme["near"], base=VIRTUAL_H * 0.7, amp=70, rng=rng, jagged=False)

    @staticmethod
    def _hills(color, base, amp, rng, jagged):
        """Tileable silhouette built from sine waves whose periods divide the width."""
        w, h = VIRTUAL_W, VIRTUAL_H
        surf = pygame.Surface((w, h), pygame.SRCALPHA)
        waves = [(rng.choice((1, 2, 3)), rng.uniform(0, 6.28), 1.0),
                 (rng.choice((4, 5, 6)), rng.uniform(0, 6.28), 0.45),
                 (rng.choice((9, 11, 13)), rng.uniform(0, 6.28), 0.2 if not jagged else 0.35)]
        pts = [(0, h)]
        for x in range(0, w + 1, 8):
            y = base
            for freq, phase, weight in waves:
                y -= math.sin(x / w * math.tau * freq + phase) * amp * weight
            pts.append((x, y))
        pts.append((w, h))
        pygame.draw.polygon(surf, color, pts)
        return surf

    def draw(self, surface, cam_x, sink=0):
        """sink pushes the hills down (used while climbing tall levels)."""
        surface.blit(self.sky, (0, 0))
        for layer, factor, depth in ((self.far, 0.15, 0.6), (self.near, 0.35, 1.0)):
            off = int(cam_x * factor) % VIRTUAL_W
            dy = int(sink * depth)
            if dy >= VIRTUAL_H:
                continue
            surface.blit(layer, (-off, dy))
            surface.blit(layer, (VIRTUAL_W - off, dy))
