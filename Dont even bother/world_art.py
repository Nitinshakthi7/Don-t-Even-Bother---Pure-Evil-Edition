"""Procedural cut paper artwork shared by the world and editor."""
import math
import random
from functools import lru_cache

import pygame

from settings import BLOOD, GOLD, TILE, VIRTUAL_H, VIRTUAL_W
from utils import lerp_colour

EDGE = (21, 16, 29)
SNOW = (255, 248, 223)
PLUM = (115, 99, 121)
STEEL = (190, 191, 202)

SKY_DISCS = {"ruins": (255, 207, 132), "grove": (187, 234, 168), "foundry": (223, 135, 72),
             "neon": (255, 114, 205), "frost": (236, 246, 255), "summit": (255, 213, 172),
             "abyss": (242, 75, 71)}


def polygon(surface, color, points, edge=EDGE, width=2):
    pygame.draw.polygon(surface, color, points)
    if edge and width:
        pygame.draw.polygon(surface, edge, points, width)


def warning(surface, x, y):
    polygon(surface, EDGE, [(x, y - 9), (x - 9, y + 7), (x + 9, y + 7)], GOLD)
    pygame.draw.line(surface, SNOW, (x, y - 3), (x, y + 1), 2)
    surface.fill(SNOW, (int(x) - 1, int(y) + 3, 2, 2))


def rock(surface, x, y, theme, neighbours, seed, cracked=False):
    up, down, left, right = neighbours
    cut = 7 + (seed % 17)
    pygame.draw.rect(surface, theme["block_dark"], (x, y, TILE, TILE))
    polygon(surface, theme["block"],
            [(x + 1, y + 1), (x + 39, y + 1), (x + 37, y + 30),
             (x + cut, y + 38), (x + 2, y + 33)], None)
    polygon(surface, theme["block_detail"],
            [(x + cut, y + 4), (x + 39, y + 2), (x + 37, y + 30),
             (x + cut, y + 38), (x + cut + 5, y + 19)], None)
    shade = lerp_colour(theme["block"], EDGE, 0.43)
    polygon(surface, shade, [(x + 2, y + 28), (x + cut, y + 36), (x + 37, y + 29),
                             (x + cut, y + 39), (x + 2, y + 34)], None)
    fleck = lerp_colour(theme["block"], SNOW, 0.19)
    for i in range(5):
        fx, fy = x + 3 + (i * 17 + cut) % 32, y + 11 + i * 5
        pygame.draw.line(surface, fleck, (fx, fy), (fx + 2, fy - 1))
    if not up:
        pygame.draw.rect(surface, theme["block_top"], (x, y, TILE, 5))
        polygon(surface, theme["block_top"], [(x + 3, y + 4), (x + cut, y + 9), (x + 36, y + 4)], None)
        pygame.draw.line(surface, SNOW, (x + 1, y + 1), (x + 28, y + 1))
        polygon(surface, theme["block_dark"], [(x + cut, y + 2), (x + cut + 4, y + 5),
                                               (x + cut + 2, y + 10)], None)
    if not left:
        pygame.draw.line(surface, EDGE, (x, y), (x, y + 39), 2)
    if not right:
        pygame.draw.line(surface, EDGE, (x + 39, y), (x + 39, y + 39), 2)
    if not down:
        pygame.draw.line(surface, EDGE, (x, y + 39), (x + 39, y + 39), 2)
    if cracked:
        pygame.draw.lines(surface, EDGE, False, [(x + 15, y), (x + 20, y + 12),
                          (x + 12, y + 21), (x + 21, y + 27), (x + 18, y + 39)], 3)
        pygame.draw.lines(surface, EDGE, False, [(x + 12, y + 21), (x + 27, y + 17), (x + 33, y + 9)], 2)


def teeth(surface):
    for x in (1, 20):
        polygon(surface, SNOW, [(x, 38), (x + 10, 14), (x + 19, 38)])
        polygon(surface, PLUM, [(x + 10, 18), (x + 17, 37), (x + 9, 37)], None)
        polygon(surface, BLOOD, [(x + 10, 14), (x + 13, 23), (x + 7, 21)], None)
    surface.fill(EDGE, (0, 37, 40, 3))
    for x in (2, 22):
        surface.fill(BLOOD, (x, 38, 15, 1))


@lru_cache(maxsize=96)
def saw_frame(radius, pose):
    size = radius * 2 + 8
    surface = pygame.Surface((size, size), pygame.SRCALPHA)
    c = size // 2
    def point(turn, depth):
        a = (turn + pose / 3) * math.tau / 12
        return (c + math.cos(a) * radius * depth, c + math.sin(a) * radius * depth)
    polygon(surface, SNOW, [point(i + phase, depth) for i in range(12)
                            for phase, depth in ((0, .71), (.62, 1), (.82, .76))])
    pygame.draw.circle(surface, EDGE, (c, c), max(2, int(radius * .66)))
    pygame.draw.circle(surface, PLUM, (c, c), max(1, int(radius * .59)))
    for i in range(0, 12, 2):
        polygon(surface, EDGE, [point(i, .29), point(i - .45, .57),
                               point(i + .35, .53), point(i + .7, .31)], None)
    hub = max(2, int(radius * .23))
    pygame.draw.circle(surface, EDGE, (c, c), hub + 1)
    pygame.draw.circle(surface, BLOOD, (c, c), hub - 1)
    pygame.draw.line(surface, EDGE, point(0, .15), point(6, .15), 2)
    return surface


def exit_print(surface, rect, accent, opening=0):
    x, y, w, h = rect
    face = rect.inflate(-4, -2).move(0, 1)
    pygame.draw.rect(surface, EDGE, rect, border_top_left_radius=7, border_top_right_radius=7)
    pygame.draw.rect(surface, lerp_colour(accent, (103, 56, 49), .72), face,
                     border_top_left_radius=5, border_top_right_radius=5)
    gap = 4 + int((w - 13) * opening)
    pygame.draw.rect(surface, SNOW, (rect.right - gap - 4, y + 15, gap, h - 18))
    pygame.draw.line(surface, (202, 114, 68), (x + 5, y + 17), (x + 5, rect.bottom - 4), 2)
    for i in range(2):
        xx = x + 9 + i * 8
        pygame.draw.line(surface, (95, 46, 47), (xx, y + 17), (xx + 1, rect.bottom - 5))
    pygame.draw.circle(surface, EDGE, (x + 10, y + h // 2 + 5), 4)
    pygame.draw.circle(surface, GOLD, (x + 10, y + h // 2 + 5), 2)
    return pygame.Rect(x + 3, y + 3, w - 6, 11)


class WorldBackdrop:
    """Two horizontally repeating silhouette strips, built once per renderer."""
    def __init__(self, key, theme, seed):
        from graphics import vertical_gradient
        w, h = VIRTUAL_W, VIRTUAL_H
        rng = random.Random(seed)
        glow = SKY_DISCS[key]
        self.sky = vertical_gradient(w, h, theme["sky_top"], theme["sky_bottom"])
        center = (int(w * .72), int(h * .27))
        radius = int(h * .124)
        pygame.draw.circle(self.sky, lerp_colour(glow, theme["sky_top"], .86), center, radius + 13)
        pygame.draw.circle(self.sky, lerp_colour(glow, theme["sky_top"], .18), center, radius)
        if key == "abyss":
            pygame.draw.circle(self.sky, theme["sky_top"], (center[0] - 4, center[1] - 3), radius - 8)
        for _ in range(38):
            x, y, length = rng.randrange(w), rng.randrange(h // 2), rng.randrange(24, 163)
            col = lerp_colour(self.sky.get_at((x, y))[:3], glow, .12)
            polygon(self.sky, col, [(x, y), (x + length * .6, y - 4),
                                    (x + length, y), (x + length * .34, y + 3)], None)
        if theme.get("stars"):
            for i in range(140):
                self.sky.fill(lerp_colour(theme["sky_top"], SNOW, .43),
                              (rng.randrange(w), rng.randrange(h // 2), 1 + (i % 8 == 0), 1))
        if key in ("ruins", "summit"):
            for _ in range(8):
                x, y = rng.randrange(int(w * .47), int(w * .62)), rng.randrange(72, 174)
                pygame.draw.lines(self.sky, theme["far"], False, [(x - 5, y - 2), (x, y + 1), (x + 5, y - 3)], 2)
        self.far = self._layer(key, theme["far"], glow, .50, 18, rng)
        self.near = self._layer(key, theme["near"], glow, .67, 11, rng)

    @staticmethod
    def _layer(key, color, glow, level, count, rng):
        w, h = VIRTUAL_W, VIRTUAL_H
        surf = pygame.Surface((w, h), pygame.SRCALPHA)
        step, base = w / count, int(h * level)
        trim = lerp_colour(color, glow, .22)
        pale = lerp_colour(color, glow, .37)
        for i in range(count):
            y = base - rng.randrange(55, 185)
            d = int(step * rng.uniform(.52, .94))
            for offset in (-w, 0, w):
                x = int(i * step) + offset
                if key in ("frost", "summit", "abyss"):
                    points = [(x - d * 2, h), (x, y), (x + d * .24, y + 24), (x + d * 2.6, h)]
                    polygon(surf, color, points, None)
                    polygon(surf, trim, [(x, y), points[2], points[3], (x + d * .5, h)], None)
                    if key != "abyss":
                        polygon(surf, pale, [(x - d * .37, y + 55), (x, y), points[2],
                                             (x + d * .59, y + 63), (x + 4, y + 40)], None)
                    if key == "summit" and i % 4 == 1:
                        pygame.draw.rect(surf, color, (x - d, y - 15, 20, h - y + 15))
                        pygame.draw.rect(surf, color, (x - d - 3, y - 18, 26, 7))
                        pygame.draw.rect(surf, pale, (x - d + 8, y - 8, 3, 9))
                elif key == "grove":
                    polygon(surf, color, [(x - d, h), (x - 8, y), (x + 9, y),
                                           (x + d, h)], None)
                    for j in range(5):
                        u, v = x + (j - 2) * d * .49, y + (j * 23 + i * 11) % 57
                        polygon(surf, color, [(u - d * .65, v), (u, v - 38),
                                              (u + d * .61, v - 8), (u + d * .4, v + 25),
                                              (u - d * .42, v + 24)], None)
                        pygame.draw.line(surf, trim, (u - d * .65, v), (u, v - 38), 2)
                        pygame.draw.line(surf, color, (u + 8, v + 14), (u + 5, v + 61), 2)
                else:
                    width = max(9, int(d * (.8 if key == "neon" else .43)))
                    pygame.draw.rect(surf, color, (x, y, width, h - y))
                    pygame.draw.rect(surf, color, (x - 3, y - 4, width + 6, 8))
                    pygame.draw.line(surf, trim, (x - 3, y - 4), (x + width + 2, y - 4), 2)
                    if key == "ruins":
                        bridge = pygame.Rect(x, base - 12, int(step) + 2, int(step))
                        pygame.draw.arc(surf, color, bridge, 0, math.pi, 10)
                        for dy in range(24, 155, 31):
                            pygame.draw.line(surf, trim, (x, y + dy), (x + width - 1, y + dy))
                    elif key == "foundry":
                        pygame.draw.rect(surf, color, (x - 5, y + 54, d, h - y - 54))
                        for dx in range(1, d - 5, 9):
                            pygame.draw.rect(surf, pale, (x + dx, y + 65, 3, 11))
                    else:
                        pygame.draw.rect(surf, color, (x + 4, y - 16, width // 2, 13))
                        pygame.draw.line(surf, trim, (x + 8, y - 40), (x + 8, y - 14), 2)
                        for dy in range(10, 70, 9):
                            slit = lerp_colour(color, (114, 235, 255), .32) if dy % 2 else trim
                            pygame.draw.rect(surf, slit, (x + 5, y + dy, width // 2, 2))
        if key in ("foundry", "abyss"):
            for i in range(7):
                x = int((i + .38) * w / 7)
                for y in range(-6, int(h * (.12 + (i * 13 % 24) / 100)), 13):
                    pygame.draw.ellipse(surf, color, (x, y, 8, 16), 2)
        return surf

    def draw(self, surface, cam_x, sink=0):
        surface.blit(self.sky, (0, 0))
        for layer, speed, depth in ((self.far, .15, .6), (self.near, .35, 1)):
            x, y = int(cam_x * speed) % VIRTUAL_W, int(sink * depth)
            if y < VIRTUAL_H:
                surface.blit(layer, (-x, y))
                surface.blit(layer, (VIRTUAL_W - x, y))


@lru_cache(maxsize=12)
def _pace_image(size):
    image = pygame.Surface(size, pygame.SRCALPHA)
    w, h = size
    pygame.draw.rect(image, (82, 188, 206, 116), image.get_rect(), border_radius=7)
    mint = (143, 247, 232)
    for x in range(3, w - 3, 7):
        for y in (1, h - 2):
            pygame.draw.line(image, mint, (x,y), (min(x+3,w-3),y), 2)
    for y in range(4, h - 2, 7):
        for x in (1,w-2):
            pygame.draw.line(image, mint, (x,y), (x,min(y+3,h-3)), 2)
    pygame.draw.line(image, mint, (w//2-4,h//3), (w//2+4,h//3))
    return image


def pace_ghost(surface, rect):
    surface.blit(_pace_image(rect.size), rect.topleft)


def impact(surface, center, scale=1, still=False):
    """The local impact mark used by gameplay and replay export."""
    x, y = center
    for i in range(0 if still else 15):
        angle = i * math.tau / 15
        r = (19 + i * 11 % 21) * scale
        px, py = x + math.cos(angle) * r, y + math.sin(angle) * r
        polygon(surface, BLOOD if i % 3 else SNOW,
                [(px-2,py-2),(px+4,py-1),(px+1,py+3),(px-3,py+2)], EDGE, 1)
    body = pygame.Rect(0, 0, 26, 34)
    body.center = (int(x), int(y))
    pygame.draw.rect(surface, EDGE, body, border_radius=8)
    pygame.draw.rect(surface, SNOW, body.inflate(-4,-4), border_radius=6)
    for d in (-1, 1):
        ex = x + d * 5
        pygame.draw.line(surface, EDGE, (ex-2,y-7), (ex+2,y-3), 2)
        pygame.draw.line(surface, EDGE, (ex+2,y-7), (ex-2,y-3), 2)
    pygame.draw.line(surface, BLOOD, (x-9,y+4), (x+9,y+2), 4)
