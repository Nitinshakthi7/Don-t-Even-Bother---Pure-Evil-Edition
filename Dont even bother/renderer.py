# I am adding comments for me to easily understand the codes
# renderer.py - draws a World.
#
# Ground tiles and plain spikes never change, so they are drawn once into
# "pages" (1024x1024 images) the first time the camera sees them. Long
# levels therefore cost no more per frame than short ones. Stains use smaller
# sparse tiles on a separate layer.

import math
from collections import OrderedDict

import pygame

from settings import TILE, VIRTUAL_W, VIRTUAL_H, THEMES, BLOOD, GOLD, INK, LOW_FX
from graphics import TileArt, make_light_mask, draw_text, fast
from particles import AmbientField
from traps import CrumbleBlock
from utils import spot_cells
from world_art import EDGE, SNOW, WorldBackdrop, polygon

PAGE = 1024


class LevelArt(TileArt):
    """TileArt plus a cache of block images for this level's dynamic blocks."""

    def __init__(self, theme, world):
        super().__init__(theme)
        self.world = world
        self._block_cache = OrderedDict()
        self.group_cells = {}
        self.reduce_motion = False

    def neighbours(self, col, row):
        w = self.world
        return (w.looks_solid(col, row - 1), w.looks_solid(col, row + 1),
                w.looks_solid(col - 1, row), w.looks_solid(col + 1, row))

    def block_image(self, block):
        cracked = isinstance(block, CrumbleBlock) and block.cracked
        neighbours = self.neighbours(block.col, block.row)
        if block.group and (block.group.ox or block.group.oy):
            cells = self.group_cells.get(block.group, ())
            x, y = block.rect.topleft
            neighbours = tuple((x + dx, y + dy) in cells
                               for dx, dy in ((0, -TILE), (0, TILE), (-TILE, 0), (TILE, 0)))
        if isinstance(block, CrumbleBlock) and block.falling:
            neighbours = (False,) * 4
        key = (block.col, block.row, neighbours, cracked)
        img = self._block_cache.get(key)
        if img is None:
            img = self.make_block_surface(neighbours, block.col * 7919 + block.row * 104729,
                                          cracked)
            self._block_cache[key] = img
            if len(self._block_cache) > 256:
                self._block_cache.popitem(last=False)
        self._block_cache.move_to_end(key)
        return img


class PagedLayer:
    """A huge transparent image split into pages that are only created when needed."""

    def __init__(self, width, height, painter):
        self.width, self.height = width, height
        self.painter = painter            # fills a fresh page (for baked tiles)
        self.pages = OrderedDict()

    # A tile page is ~95% empty and has no partially transparent pixels, so on
    # the web it is stored with a colour key instead of per-pixel alpha: SDL
    # then runs the blit RLE-encoded and skips the empty runs outright, rather
    # than blending a screenful of mostly-nothing every frame.
    KEY = (255, 0, 255)

    def _pack(self, surf):
        packed = pygame.Surface((PAGE, PAGE))
        packed.fill(self.KEY)
        packed.blit(surf, (0, 0))
        packed = fast(packed, alpha=False)
        packed.set_colorkey(self.KEY, pygame.RLEACCEL)
        return packed

    def page(self, px, py):
        key = (px, py)
        surf = self.pages.get(key)
        if surf is None:
            surf = fast(pygame.Surface((PAGE, PAGE), pygame.SRCALPHA))
            self.painter(surf, px * PAGE, py * PAGE)
            if LOW_FX:
                surf = self._pack(surf)
            self.pages[key] = surf
            if len(self.pages) > 16:
                self.pages.popitem(last=False)
        if surf is not None:
            self.pages.move_to_end(key)
        return surf

    def draw(self, surface, cam):
        cx, cy = cam
        for py in range(max(0, cy // PAGE), (cy + VIRTUAL_H) // PAGE + 1):
            for px in range(max(0, cx // PAGE), (cx + VIRTUAL_W) // PAGE + 1):
                if px * PAGE >= self.width or py * PAGE >= self.height:
                    continue
                surf = self.page(px, py)
                if surf is not None:
                    surface.blit(surf, (px * PAGE - cx, py * PAGE - cy))


class StainLayer:
    """Sparse local impact tiles. A mark can cross a tile seam without being cut off."""
    SIZE = 32

    def __init__(self):
        self.tiles = OrderedDict()

    def splat(self, x, y, dark, color, radius):
        size = self.SIZE
        for ty in range(max(0, (y-radius)//size), (y+radius)//size+1):
            for tx in range(max(0, (x-radius)//size), (x+radius)//size+1):
                key = tx, ty
                tile = self.tiles.get(key)
                if tile is None:
                    tile = self.tiles[key] = pygame.Surface((size, size), pygame.SRCALPHA)
                    if len(self.tiles) > 4096:
                        self.tiles.popitem(last=False)
                self.tiles.move_to_end(key)
                lx, ly = x-tx*size, y-ty*size
                r = radius
                polygon(tile, (*dark, 185), [(lx-r,ly),(lx,ly-r),(lx+r,ly-1),(lx+r//3,ly+r)], None)
                pygame.draw.line(tile, (*color, 175), (lx-r//2,ly-1), (lx+r//2,ly+1), 2)

    def draw(self, surface, cam):
        size = self.SIZE
        cx, cy = cam
        area = surface.get_rect()
        for ty in range(max(0, cy//size), (cy+area.h)//size+1):
            for tx in range(max(0, cx//size), (cx+area.w)//size+1):
                tile = self.tiles.get((tx, ty))
                if tile is not None:
                    surface.blit(tile, (tx*size-cx, ty*size-cy))


class WorldRenderer:
    def __init__(self, world):
        self.world = world
        self.heat = []                # saved deaths as (col, row, deaths), see set_heat
        self.heat_top = 0
        self.heat_tiles = {}          # alpha -> a red tile, built once rather than every frame
        self.revealed = set()         # (col, row, char) troll tiles the narrator gave away, see draw_revealed
        self.force_dark = False       # the lights-out mutator: dark whatever the level says
        self.theme = THEMES[world.defn.theme]
        self.art = LevelArt(self.theme, world)
        self.background = WorldBackdrop(world.defn.theme, self.theme, seed=world.defn.number * 17)
        self.ambient = AmbientField(VIRTUAL_W, VIRTUAL_H, self.theme["ambient"], count=45,
                                    rising=world.defn.theme in ("ruins", "abyss", "foundry", "neon"),
                                    seed=world.defn.number)
        self.static = PagedLayer(world.width, world.height, self._paint_static)
        self.stains = StainLayer()
        self.light_mask = make_light_mask(190)
        self.darkness = pygame.Surface((VIRTUAL_W, VIRTUAL_H), pygame.SRCALPHA)
        self._lit_patch = None        # LOW_FX: the lit square, cached per fade step
        self._lit_key = None
        self.dark_amount = 1.0 if world.dark else 0.0

    def _paint_static(self, surf, ox, oy):
        """Draw every ground tile, fake wall and plain spike that falls on this page."""
        w = self.world
        c0, c1 = max(0, ox // TILE - 1), min(w.cols - 1, (ox + PAGE) // TILE + 1)
        r0, r1 = max(0, oy // TILE - 1), min(w.nrows - 1, (oy + PAGE) // TILE + 1)
        ghosts = set(w.ghosts)
        for spike in w.static_spikes:
            if c0 <= spike.col <= c1 and r0 <= spike.row <= r1:
                spike.draw(surf, (ox, oy), self.art, 0)
        for r in range(r0, r1 + 1):
            row = w.grid[r]
            for c in range(c0, c1 + 1):
                if row[c] or (c, r) in ghosts:
                    self.art.draw_block(surf, c * TILE - ox, r * TILE - oy, self.art.neighbours(c, r),
                                        c * 7919 + r * 104729)

    def add_stain(self, x, y, color, size):
        """Blood splat that stays on the level (drawn slightly darker than the particle)."""
        if not (0 <= x < self.world.width and 0 <= y < self.world.height):
            return
        dark = tuple(int(ch * 0.75) for ch in color)
        r = max(2, int(size * 1.4))
        self.stains.splat(int(x), int(y), dark, color, r)

    def update(self, dt):
        self.ambient.update(dt)
        target = 1.0 if self.world.dark or self.force_dark else 0.0
        self.dark_amount += (target - self.dark_amount) * min(1.0, dt * 6)

    # ------------------------------------------------------------ drawing
    def draw_back(self, surface, cam, t):
        # in tall levels the hills sink away as you climb
        climb = max(0, (self.world.height - VIRTUAL_H) - cam[1])
        self.background.draw(surface, cam[0], climb * 0.15)
        if not getattr(self.art, "reduce_motion", False):
            self.ambient.draw(surface, cam[0], 0.25)

    def draw_world(self, surface, cam, t, ground_feedback=None):
        """Everything in the level except the player and particles."""
        w = self.world
        art = self.art
        view = pygame.Rect(cam[0] - 80, cam[1] - 80, VIRTUAL_W + 160, VIRTUAL_H + 160)

        # saw tracks and saws sit behind the ground (so hidden saws really hide)
        for saw in w.saws:
            xs = [p[0] for p in saw.points]
            ys = [p[1] for p in saw.points]
            if saw.show_track and view.colliderect(pygame.Rect(min(xs), min(ys), max(xs) - min(xs) + 1,
                                                               max(ys) - min(ys) + 1)):
                saw.draw_track(surface, cam)
        for saw in w.saws:
            if view.colliderect(saw.rect):
                saw.draw(surface, cam, art, t)

        # changeable spikes are drawn before blocks so they slide out of the surface
        for s in w.spikes:
            if view.colliderect(s.rect):
                s.draw(surface, cam, art, t)

        self.static.draw(surface, cam)
        # fake walls get a faint shimmer every few seconds - the only hint you get
        pulse = 0.28 if getattr(art, "reduce_motion", False) else max(0.0, math.sin(t * 1.3)) ** 12
        if pulse > 0.05:
            shimmer = pygame.Surface((TILE, TILE), pygame.SRCALPHA)
            shimmer.fill((255, 255, 255, int(28 * pulse)))
            for c, r in w.ghosts:
                if view.collidepoint(c * TILE, r * TILE):
                    surface.blit(shimmer, (c * TILE - cam[0], r * TILE - cam[1]))

        # a group that has risen from the bottom of the level (like a rising spike floor)
        # drags solid rock up with it instead of floating on thin air
        for g in w.groups.values():
            if g.present and g.oy < 0 and g.box.bottom - g.oy >= w.height and g.box.bottom < w.height:
                fill = pygame.Rect(g.box.left - cam[0], g.box.bottom - cam[1], g.box.width, w.height - g.box.bottom)
                clip = surface.get_clip()
                surface.set_clip(clip.clip(fill))
                left = max(0, (-fill.left) // TILE)
                top = max(0, (-fill.top) // TILE)
                for iy in range(top, min((fill.h + TILE - 1) // TILE, top + VIRTUAL_H // TILE + 2)):
                    for ix in range(left, min((fill.w + TILE - 1) // TILE, left + VIRTUAL_W // TILE + 2)):
                        art.draw_block(surface, fill.x + ix * TILE, fill.y + iy * TILE,
                                       (True, True, ix > 0, (ix + 1) * TILE < fill.w), ix * 7919 + iy * 104729)
                surface.set_clip(clip)
        art.group_cells = {group: {member.rect.topleft for member in group.blocks if member.solid}
                           for group in w.groups.values() if group.present and (group.ox or group.oy)}
        for b in w.blocks:
            if view.colliderect(b.rect) or isinstance(b, CrumbleBlock):
                b.draw(surface, cam, art, t)
        self.stains.draw(surface, cam)
        if ground_feedback is not None:
            ground_feedback(surface, cam)
        self._draw_wind(surface, cam, 0 if art.reduce_motion else t)
        for obj in (*w.springs, *w.checkpoints, *w.doors, *w.arrows, *w.cannons, *w.lasers):
            if view.colliderect(obj.rect) or getattr(obj, "beam", None) is not None:
                obj.draw(surface, cam, art, t)
        if w.key is not None:
            w.key.draw(surface, cam, art, t)
            real = w.real_door
            if real is not None and not w.has_key and view.colliderect(real.rect):
                self._draw_padlock(surface, real.rect.move(-cam[0], -cam[1]))
        for e in w.enemies:
            if view.colliderect(e.rect):
                e.draw(surface, cam, art, t)
        for o in w.orbs:
            o.draw(surface, cam, art, t)
        if w.echo is not None:
            w.echo.draw(surface, cam, art, t)

    def _draw_padlock(self, surface, door):
        cx, cy = door.centerx, door.centery + 7
        shackle = pygame.Rect(cx - 8, cy - 15, 16, 19)
        pygame.draw.arc(surface, EDGE, shackle.inflate(4, 4), 0, math.pi, 5)
        pygame.draw.arc(surface, SNOW, shackle, 0, math.pi, 3)
        body = pygame.Rect(cx - 11, cy - 4, 22, 17)
        pygame.draw.rect(surface, EDGE, body, border_radius=3)
        pygame.draw.rect(surface, GOLD, body.inflate(-4,-4), border_radius=2)
        pygame.draw.circle(surface, EDGE, (cx, cy + 3), 2)
        pygame.draw.line(surface, EDGE, (cx,cy+3), (cx,cy+8), 2)

    def _draw_wind(self, surface, cam, t):
        """Wind zones show drifting streaks in the direction they push."""
        for area, fx, fy in self.world.winds:
            r = area.move(-cam[0], -cam[1])
            if not r.colliderect(surface.get_rect()):
                continue
            mag = max(1.0, (fx * fx + fy * fy) ** 0.5)
            ux, uy = fx / mag, fy / mag
            clip = surface.get_clip()
            surface.set_clip(clip.clip(r))
            for i in range(max(4, r.w * r.h // 9000)):
                seed = (i * 7919) % 997
                px = r.x + (seed * 37 + t * ux * 260) % max(1, r.w)
                py = r.y + (seed * 53 + t * uy * 260) % max(1, r.h)
                tail = (px - ux * 18, py - uy * 18)
                pygame.draw.line(surface, (127, 165, 177), tail, (px, py), 2)
                pygame.draw.lines(surface, SNOW, False,
                                  [(px - ux * 5 - uy * 4, py - uy * 5 + ux * 4), (px, py),
                                   (px - ux * 5 + uy * 4, py - uy * 5 - ux * 4)])
            surface.set_clip(clip)

    def draw_revealed(self, surface, cam, t):
        """Troll tiles the narrator gave away after you kept dying beside them: a pulsing gold
        outline and a "!" - the same gold as every other reveal. The trap itself is unchanged."""
        width = 2 if self.art.reduce_motion else 2 + int(max(0.0, math.sin(t * 5)) * 2)
        for c, r, _ in self.revealed:
            sx, sy = c * TILE - cam[0], r * TILE - cam[1]
            if -TILE < sx < VIRTUAL_W and -TILE < sy < VIRTUAL_H:
                for x, y, dx, dy in ((sx+2, sy+2, 1, 1), (sx+37, sy+2, -1, 1),
                                     (sx+2, sy+37, 1, -1), (sx+37, sy+37, -1, -1)):
                    pts = [(x + dx * 8, y), (x, y), (x, y + dy * 8)]
                    pygame.draw.lines(surface, EDGE, False, pts, width + 2)
                    pygame.draw.lines(surface, GOLD, False, pts, width)
                draw_text(surface, "!", (sx + TILE // 2, sy + TILE // 2), 26, GOLD, "display", shadow=INK)

    def set_heat(self, spots):
        """Read the level's saved deaths per tile. Only a death changes them, so this runs then
        (and on entering the level), not every frame."""
        self.heat = spot_cells(spots)
        self.heat_top = max((d for _, _, d in self.heat), default=0)

    def draw_heat(self, surface, cam):
        """Deaths from every session as faint red tiles - the redder, the more you died there."""
        for c, r, deaths in self.heat:
            sx, sy = c * TILE - cam[0], r * TILE - cam[1]
            if -TILE < sx < VIRTUAL_W and -TILE < sy < VIRTUAL_H:
                alpha = 20 + int(60 * deaths / self.heat_top) // 10 * 10
                tile = self.heat_tiles.get(alpha)
                if tile is None:
                    tile = self.heat_tiles[alpha] = pygame.Surface((TILE, TILE), pygame.SRCALPHA)
                    tile.fill((*BLOOD, alpha))
                surface.blit(tile, (sx, sy))

    def draw_death_markers(self, surface, cam, markers, t):
        for i, (x, y) in enumerate(markers):
            sx, sy = int(x - cam[0]), int(y - cam[1])
            if -20 < sx < VIRTUAL_W + 20 and -20 < sy < VIRTUAL_H + 20:
                fresh = i == len(markers) - 1
                size = 7 if fresh else 5
                col = BLOOD if fresh else (150, 30, 44)
                for d in (-1, 1):
                    a, b = (sx - size, sy - size * d), (sx + size, sy + size * d)
                    pygame.draw.line(surface, EDGE, a, b, 5)
                    pygame.draw.line(surface, col, a, b, 2)

    @staticmethod
    def _outside(box, area):
        """The parts of `area` that `box` does not cover, as up to four rects."""
        box = box.clip(area)
        if not box.width or not box.height:
            return [area]
        out = []
        if box.top > area.top:
            out.append(pygame.Rect(area.left, area.top, area.width, box.top - area.top))
        if box.bottom < area.bottom:
            out.append(pygame.Rect(area.left, box.bottom, area.width, area.bottom - box.bottom))
        if box.left > area.left:
            out.append(pygame.Rect(area.left, box.top, box.left - area.left, box.height))
        if box.right < area.right:
            out.append(pygame.Rect(box.right, box.top, area.right - box.right, box.height))
        return out

    def _draw_darkness_cheap(self, surface, cam, focus):
        """Lights-out without washing the whole screen in one translucent blit.

        That wash is 96% opaque anyway, so everywhere the lamp does not reach
        can simply be filled solid; only the lit square pays for blending, and
        it is a sixth of the screen.
        """
        area = surface.get_rect()
        if focus is None:
            surface.fill((0, 0, 0))
            return
        size = self.light_mask.get_width()
        r = size // 2
        box = pygame.Rect(int(focus[0] - cam[0]) - r, int(focus[1] - cam[1]) - r, size, size)
        for rect in self._outside(box, area):
            surface.fill((0, 0, 0), rect)
        if not box.colliderect(area):
            return
        key = int(self.dark_amount * 32)          # the fade only has so many steps
        if self._lit_key != key:
            patch = self._lit_patch
            if patch is None:
                patch = self._lit_patch = pygame.Surface((size, size), pygame.SRCALPHA)
            patch.fill((0, 0, 0, int(246 * self.dark_amount)))
            patch.blit(self.light_mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
            self._lit_key = key
        surface.blit(self._lit_patch, box.topleft)

    def draw_darkness(self, surface, cam, focus):
        if self.dark_amount < 0.01:
            return
        if LOW_FX:
            self._draw_darkness_cheap(surface, cam, focus)
            return
        self.darkness.fill((0, 0, 0, int(246 * self.dark_amount)))
        if focus is not None:
            fx, fy = int(focus[0] - cam[0]), int(focus[1] - cam[1])
            r = self.light_mask.get_width() // 2
            self.darkness.blit(self.light_mask, (fx - r, fy - r), special_flags=pygame.BLEND_RGBA_MIN)
        surface.blit(self.darkness, (0, 0))
