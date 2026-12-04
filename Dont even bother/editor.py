# I am adding comments for me to easily understand the codes
# editor.py - the level editor: paint a map, test-play it, prove it, save it or share it.
#
# A level only gets saved with a proof: a clean win (from the start, no Coward Mode) recorded by
# the sandbox while you test-play it. Change one tile afterwards and the proof is gone.
# Group blocks (digits 1-9) need triggers, which this editor doesn't make, so they aren't offered.

import math
import random

import pygame

import packs
import settings
from graphics import draw_text, panel, dim, Background, vertical_gradient
from levels import LevelDef, to_dict
from scenes import Scene, SandboxScene, _share_file, tap_bar
from settings import (VIRTUAL_W, VIRTUAL_H, ROWS, THEMES, PAPER, MUTED, DIM, GOLD, BLOOD, TOXIC, INK, EMBER, ICE, STEEL,
                      STEEL_DARK, DARK_BLOOD, EDITOR_LINES, EDITOR_NAMES, PACK_LINES, PROOF_LINES, PHYSICS_HZ,
                      TOUCH_LINES, WEB_LINES, EDITOR_TAP_LABELS)
from utils import clamp
from world import TILES, LOOKS_SOLID

CELL = 25                           # a tile on the editor's grid, in pixels (the game's are 40)
VIEW_COLS = 48                      # columns on screen at once; the view scrolls to follow the cursor
GRID_TOP = 78
MIN_W, MAX_W, WIDTH_STEP = 32, 120, 4
GROUND = 3                          # solid rows at the bottom of a new map
FOLLOW = 3                          # keyboard cursor keeps this many columns between it and the edge
PALETTE = tuple(ch for ch in TILES if not ch.isdigit())
CHIPS = [pygame.Rect(40 + i * 32, 588, 30, 30) for i in range(len(PALETTE))]   # all end left of the COL / ROW text
BAR, TRAY = pygame.Rect(24, 12, VIRTUAL_W - 48, 46), pygame.Rect(24, 580, VIRTUAL_W - 48, 78)
ARROWS = {pygame.K_LEFT: (-1, 0), pygame.K_RIGHT: (1, 0), pygame.K_UP: (0, -1), pygame.K_DOWN: (0, 1)}
WIDER, NARROWER = (pygame.K_EQUALS, pygame.K_PLUS, pygame.K_KP_PLUS), (pygame.K_MINUS, pygame.K_KP_MINUS)
FOOTER = ("ARROWS  move     SPACE  paint     DEL  erase     Q / E  tile     - / +  width     TAB  theme     "
          "N  name     T  test     S  save     C  copy code     ESC  back")
# on a phone the footer is this row of buttons, and each one presses its key
TAPS = (("back", pygame.K_ESCAPE), ("left", pygame.K_LEFT), ("right", pygame.K_RIGHT), ("up", pygame.K_UP),
        ("down", pygame.K_DOWN), ("paint", pygame.K_SPACE), ("erase", pygame.K_DELETE), ("prev", pygame.K_q),
        ("next", pygame.K_e), ("narrow", pygame.K_MINUS), ("wider", pygame.K_EQUALS), ("theme", pygame.K_TAB),
        ("name", pygame.K_n), ("test", pygame.K_t), ("save", pygame.K_s), ("copy", pygame.K_c))
# what a tile looks like on the grid: by character first, then by kind (TILES), else the theme's block
CHAR_COLOURS = {"R": BLOOD, "U": ICE, "X": DARK_BLOOD}
KIND_COLOURS = {"spawn": TOXIC, "door": GOLD, "checkpoint": ICE, "spring": EMBER, "enemy": BLOOD, "key": GOLD,
                "conveyor": STEEL_DARK, "ice": ICE}
SPIKES = {"^": 0, ">": 1, "v": 2, "<": 3, "h": 0}          # quarter turns clockwise from pointing up


def new_grid(width=48):
    """A fresh map that already works: ground along the bottom, P on the left, G on the right."""
    rows = [["."] * width for _ in range(ROWS - GROUND)] + [["#"] * width for _ in range(GROUND)]
    rows[ROWS - GROUND - 1][2] = "P"
    rows[ROWS - GROUND - 1][width - 3] = "G"
    return ["".join(r) for r in rows]


def grid_to_level(rows, name, theme, number=packs.CUSTOM):
    """The map as a LevelDef (rows may be strings or lists of characters)."""
    return LevelDef(number, name, EDITOR_LINES["tagline"], theme, ["".join(r) for r in rows],
                    intro=EDITOR_LINES["intro"])


def _tile_art(ch, theme):
    """One CELL-sized picture of a map character, drawn simply but in the theme's colours."""
    s = pygame.Surface((CELL, CELL), pygame.SRCALPHA)
    full = s.get_rect()
    if ch in "#~xciM":                                        # things that look like ground
        pygame.draw.rect(s, (*theme["block"], 130 if ch in "~iM" else 255), full)
        pygame.draw.rect(s, theme["block_dark"], full, 1)
        if ch != "#":
            draw_text(s, ch, full.center, 16, PAPER, bold=True)
    elif ch in SPIKES:
        c, top, bottom = CELL / 2, 4, CELL - 2
        points = [(c - 9, bottom), (c, top), (c + 9, bottom)]
        art = pygame.Surface((CELL, CELL), pygame.SRCALPHA)
        if ch == "h":
            pygame.draw.polygon(art, STEEL, points, 2)        # hidden: just an outline
        else:
            pygame.draw.polygon(art, STEEL, points)
            pygame.draw.polygon(art, INK, points, 1)
        s.blit(pygame.transform.rotate(art, -90 * SPIKES[ch]), (0, 0))
    else:
        colour = CHAR_COLOURS.get(ch) or KIND_COLOURS.get(TILES[ch][0]) or theme["accent"]
        pygame.draw.rect(s, colour, full.inflate(-4, -4), border_radius=6)
        draw_text(s, ch, full.center, 16, INK if sum(colour) > 420 else PAPER, bold=True)
    return s


class EditorScene(Scene):
    """Paint a level, test-play it in the sandbox, then save (needs a proof) or copy its share code."""

    music = "menu"
    touch_mode = "none"          # BACK is in the button row: the corner one would sit on the map

    def __init__(self, game, back, folder=packs.PACK_DIR):
        super().__init__(game)
        self.back = back                     # makes the scene to leave to
        self.folder = folder                 # where my_levels.json lives
        self.rows = [list(r) for r in new_grid()]
        self.name = random.choice(EDITOR_NAMES)
        self.theme = "ruins"
        self.tile = "#"
        self.cell = [4, ROWS - GROUND - 1]
        self.view = 0                        # first column on screen
        self.proof = None                    # run code of a clean win on exactly this grid
        self.dirty = False                   # changed since opened or saved: ESC warns first
        self.saved = False                   # exactly this level is already in my_levels.json
        self.warned = False
        self.note = None                     # [text, seconds left, colour]
        self.repeat = None                   # [arrow key, seconds to its next step] while one is held
        self.map = None                      # the grid drawn once per edit (None = draw it again)
        self.chrome = None                   # panels and palette chips, drawn once per theme / width / tile
        self._set_theme("ruins")

    # ------------------------------------------------------------ the map
    @property
    def width(self):
        return len(self.rows[0])

    def level(self):
        return grid_to_level(self.rows, self.name, self.theme)

    def paint(self, col, row, ch):
        """Put a tile on the map. There's one P and one G: painting a new one moves it. True if it changed."""
        if self.rows[row][col] == ch:
            return False
        if ch in "PG":
            for r in self.rows:
                for c, old in enumerate(r):
                    if old == ch:
                        r[c] = "."
        self.rows[row][col] = ch
        self.game.audio.play("ui_move", 0.6)
        self._changed()
        return True

    def resize(self, step):
        """Wider or narrower by `step` columns. New columns are empty, and the ground carries on."""
        width = self.width + step
        if not MIN_W <= width <= MAX_W:
            self._refuse(EDITOR_LINES["width"].format(lo=MIN_W, hi=MAX_W))
            return
        for r, row in enumerate(self.rows):
            if step > 0:
                row.extend(("#" if r >= ROWS - GROUND and row[-1] == "#" else ".") * step)
            else:
                del row[width:]
        self.cell[0] = min(self.cell[0], width - 1)
        self.chrome = None                                    # a narrow map has a narrower frame
        self._follow()
        self.game.audio.play("ui_move")
        self._changed()

    def _changed(self, grid=True):
        """Something about the level changed. A map change throws away its proof."""
        self.dirty, self.saved, self.warned = True, False, False
        if grid:
            self.map = None
            if self.proof is not None:
                self.proof = None
                self._say(EDITOR_LINES["proof_lost"], BLOOD)

    def _set_theme(self, theme):
        self.theme = theme
        t = THEMES[theme]
        self.bg = Background(t, seed=41)
        self.sky = vertical_gradient(VIEW_COLS * CELL, ROWS * CELL, t["sky_top"], t["sky_bottom"])
        dim(self.sky, 120)
        self.art = {ch: _tile_art(ch, t) for ch in PALETTE if ch != "."}
        self.cap = self.art["#"].copy()                       # ground with nothing on top of it
        pygame.draw.rect(self.cap, t["block_top"], (0, 0, CELL, 5))
        self.map = self.chrome = None

    def _draw_map(self):
        """The whole grid as one picture, redrawn only after an edit."""
        surf = pygame.Surface((self.width * CELL, ROWS * CELL), pygame.SRCALPHA)
        line = (255, 255, 255, 16)
        for c in range(self.width + 1):
            pygame.draw.line(surf, line, (c * CELL, 0), (c * CELL, ROWS * CELL))
        for r in range(ROWS + 1):
            pygame.draw.line(surf, line, (0, r * CELL), (self.width * CELL, r * CELL))
        for r, row in enumerate(self.rows):
            for c, ch in enumerate(row):
                if ch == "#" and (r == 0 or self.rows[r - 1][c] not in LOOKS_SOLID):
                    surf.blit(self.cap, (c * CELL, r * CELL))
                elif ch != ".":
                    surf.blit(self.art[ch], (c * CELL, r * CELL))
        return surf

    def grid_rect(self):
        cols = min(self.width, VIEW_COLS)
        return pygame.Rect((VIRTUAL_W - cols * CELL) // 2, GRID_TOP, cols * CELL, ROWS * CELL)

    def _cell_at(self, pos):
        rect = self.grid_rect()
        if not rect.collidepoint(pos):
            return None
        return self.view + (pos[0] - rect.left) // CELL, (pos[1] - rect.top) // CELL

    def _follow(self, margin=0):
        """Scroll so the cursor is on screen (with `margin` columns to spare, for the keyboard)."""
        cols = min(self.width, VIEW_COLS)
        col = self.cell[0]
        self.view = max(min(self.view, col - margin), col + margin - cols + 1)
        self.view = clamp(self.view, 0, self.width - cols)

    # ------------------------------------------------------------ notes
    def _say(self, text, colour=GOLD, seconds=3.0):
        self.note = [text, seconds, colour]

    def _refuse(self, text):
        self.game.audio.play("bump")
        self._say(text, BLOOD)

    def _line(self, name):
        """An editor line, said the touch way when it names a key a phone doesn't have."""
        return TOUCH_LINES[name] if self.game.controls.touch.active and name in TOUCH_LINES else EDITOR_LINES[name]

    # ------------------------------------------------------------ actions
    def _checked(self):
        """The level checked exactly like a stranger's would be, or None (and the reason said)."""
        try:
            return packs.parse_level(to_dict(self.level()), packs.CUSTOM)
        except ValueError as err:
            why = str(err)
            self._refuse(EDITOR_LINES["invalid"].format(why=why[:1].upper() + why[1:]))
            return None

    def _test(self):
        defn = self._checked()
        if defn is None:
            return
        self.game.audio.play("ui_select")
        self.game.scenes.switch(SandboxScene(self.game, packs.CUSTOM, lambda: self, defn=defn,
                                             difficulty="normal", on_win=self._proved))

    def _proved(self, code, seconds):
        """The sandbox saw a clean win on this grid: that run is the level's proof - if it's short
        enough for a pack to replay it (packs.proven refuses longer ones)."""
        if seconds > packs.MAX_PROOF_STEPS / PHYSICS_HZ:
            self._refuse(EDITOR_LINES["too_long"].format(minutes=packs.MAX_PROOF_STEPS // PHYSICS_HZ // 60))
            return
        self.proof = code
        self._say(self._line("proved"), TOXIC)

    def _save(self):
        if self.proof is None:
            self._refuse(EDITOR_LINES["beat_it"])
            return
        if self.saved:
            self._refuse(EDITOR_LINES["already"])
            return
        try:
            packs.save_level(self.level(), self.proof, self.folder, author=self.game.save.player_name or "")
        except (ValueError, OSError) as err:
            no_write = (WEB_LINES if settings.WEB else EDITOR_LINES)["no_write"]
            why = str(err) if isinstance(err, ValueError) else no_write
            self._refuse(EDITOR_LINES["save_failed"].format(why=why))
            return
        self.saved, self.dirty = True, False
        self.game.audio.play("ui_select")
        self._say(WEB_LINES["saved"] if settings.WEB else EDITOR_LINES["saved"].format(file=packs.MY_LEVELS), GOLD)

    def _copy(self):
        defn = self._checked()
        if defn is None:
            return
        where = packs.copy(packs.level_code(defn, self.proof), _share_file())
        if where is None:
            self._refuse(PACK_LINES["copy_failed"])
            return
        self.game.audio.play("ui_select")
        self._say(PACK_LINES["copied" if where == "clipboard" else "copied_file"], TOXIC)

    def _step(self, dx, dy):
        """Move the keyboard cursor one tile; holding paint (or DEL) draws (or erases) as it goes."""
        old = tuple(self.cell)
        self.cell = [clamp(old[0] + dx, 0, self.width - 1), clamp(old[1] + dy, 0, ROWS - 1)]
        if tuple(self.cell) == old:
            return
        self._follow(FOLLOW)
        self.game.audio.play("ui_move")
        if self.game.controls.held("confirm"):
            self.paint(*self.cell, self.tile)
        elif pygame.key.get_pressed()[pygame.K_DELETE]:
            self.paint(*self.cell, ".")

    def _pick(self, step):
        self.tile = PALETTE[(PALETTE.index(self.tile) + step) % len(PALETTE)]
        self.chrome = None
        self.game.audio.play("ui_move")

    # ------------------------------------------------------------ the frame
    def update(self, dt, events):
        super().update(dt, events)
        controls, audio = self.game.controls, self.game.audio
        if self.note:
            self.note[1] -= dt
            if self.note[1] <= 0:
                self.note = None
        if self.repeat:                                  # an arrow held down keeps stepping
            if pygame.key.get_pressed()[self.repeat[0]]:
                self.repeat[1] -= dt
                while self.repeat[1] <= 0:
                    self.repeat[1] += 0.05
                    self._step(*ARROWS[self.repeat[0]])
            else:
                self.repeat = None
        for e in events:
            if e.type == pygame.KEYDOWN:
                if e.key in ARROWS:
                    self._step(*ARROWS[e.key])
                    self.repeat = [e.key, 0.3]
                elif e.key == pygame.K_DELETE:
                    self.paint(*self.cell, ".")
                elif e.key in (pygame.K_q, pygame.K_e):
                    self._pick(1 if e.key == pygame.K_e else -1)
                elif e.key in WIDER or e.key in NARROWER:
                    self.resize(WIDTH_STEP if e.key in WIDER else -WIDTH_STEP)
                elif e.key == pygame.K_TAB:
                    names = list(THEMES)
                    self._set_theme(names[(names.index(self.theme) + 1) % len(names)])
                    audio.play("ui_move")
                    self._changed(grid=False)
                elif e.key == pygame.K_n:
                    self.name = EDITOR_NAMES[(EDITOR_NAMES.index(self.name) + 1) % len(EDITOR_NAMES)]
                    audio.play("ui_move")
                    self._changed(grid=False)
                elif e.key == pygame.K_t:
                    self._test()
                    return
                elif e.key == pygame.K_s:
                    self._save()
                elif e.key == pygame.K_c:
                    self._copy()
            elif e.type in (pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN):
                hit = self._cell_at(e.pos)
                if hit is not None:
                    self.cell = list(hit)
                    held = e.buttons if e.type == pygame.MOUSEMOTION else \
                        (e.button == 1, False, e.button == 3)
                    if held[0] or held[2]:
                        self.paint(*hit, self.tile if held[0] else ".")
                elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                    for ch, chip in zip(PALETTE, CHIPS):
                        if chip.collidepoint(e.pos) and ch != self.tile:
                            self.tile, self.chrome = ch, None
                            audio.play("ui_move")
            elif e.type == pygame.MOUSEWHEEL:
                if e.y:
                    self._pick(-1 if e.y > 0 else 1)
                if e.x:                                  # a sideways wheel scrolls the map
                    cols = min(self.width, VIEW_COLS)
                    self.view = clamp(self.view + (1 if e.x > 0 else -1) * 4, 0, self.width - cols)
                    self.cell[0] = clamp(self.cell[0], self.view, self.view + cols - 1)
        if controls.consume("confirm"):
            self.paint(*self.cell, self.tile)
        if controls.consume("back"):
            if self.dirty and not self.warned:
                self.warned = True
                self._refuse(self._line("unsaved"))
            else:
                audio.play("ui_back")
                self.game.scenes.switch(self.back())

    def _draw_chrome(self):
        """The panels and the palette chips, on one transparent sheet: they only change with the
        theme, the width or the selected tile, so they aren't rebuilt every frame."""
        sheet = pygame.Surface((VIRTUAL_W, VIRTUAL_H), pygame.SRCALPHA)
        panel(sheet, BAR, fill=(22, 18, 30, 235), border=(255, 255, 255, 34), width=2)
        panel(sheet, self.grid_rect().inflate(12, 12), fill=(22, 18, 30, 235),
              border=(*THEMES[self.theme]["accent"], 150), width=2)
        panel(sheet, TRAY, fill=(22, 18, 30, 235), border=(255, 255, 255, 34), width=2)
        for ch, chip in zip(PALETTE, CHIPS):
            live = ch == self.tile
            panel(sheet, chip, fill=(44, 36, 58, 235) if live else (14, 11, 20, 200),
                  border=(*GOLD, 230) if live else (255, 255, 255, 24), radius=6, width=2)
            if ch != ".":
                sheet.blit(self.art[ch], self.art[ch].get_rect(center=chip.center))
        return sheet

    def draw(self, surface):
        self.bg.draw(surface, self.time * 10)
        dim(surface, 165)
        if self.chrome is None:
            self.chrome = self._draw_chrome()
        surface.blit(self.chrome, (0, 0))

        bar = BAR
        left = draw_text(surface, EDITOR_LINES["title"], (bar.left + 18, bar.centery), 14, DIM, bold=True,
                         anchor="midleft")
        left = draw_text(surface, self.name.upper(), (left.right + 16, bar.centery), 20, GOLD, bold=True,
                         anchor="midleft")
        draw_text(surface, EDITOR_LINES["bar"].format(theme=self.theme.upper(), width=self.width),
                  (left.right + 16, bar.centery), 16, MUTED, bold=True, anchor="midleft")
        proven = self.proof is not None
        draw_text(surface, PROOF_LINES[("saved" if self.saved else "kept") if proven else "none"],
                  (bar.right - 18, bar.centery), 14, TOXIC if proven else DIM, bold=True, anchor="midright")

        grid = self.grid_rect()
        surface.blit(self.sky, grid.topleft, (0, 0, grid.width, grid.height))
        if self.map is None:
            self.map = self._draw_map()
        surface.blit(self.map, grid.topleft, (self.view * CELL, 0, grid.width, grid.height))
        if self.width > VIEW_COLS:                       # where the view sits along the whole map
            track = pygame.Rect(grid.left, grid.bottom + 2, grid.width, 3)
            pygame.draw.rect(surface, DIM, track)
            thumb = pygame.Rect(track.left + track.width * self.view // self.width, track.top,
                                track.width * VIEW_COLS // self.width, 3)
            pygame.draw.rect(surface, GOLD, thumb)
        cx, cy = self.cell
        box = pygame.Rect(grid.left + (cx - self.view) * CELL, grid.top + cy * CELL, CELL, CELL)
        pygame.draw.rect(surface, GOLD, box.inflate(4, 4), 2 + int(math.sin(self.time * 6) > 0), border_radius=4)

        if self.note:
            draw_text(surface, self.note[0], (VIRTUAL_W // 2, 557), 20, self.note[2], bold=True)

        tray = TRAY
        draw_text(surface, EDITOR_LINES["cursor"].format(col=cx, row=cy), (tray.right - 18, CHIPS[0].centery), 14,
                  DIM, bold=True, anchor="midright")
        shown = draw_text(surface, self.tile, (tray.left + 18, tray.bottom - 18), 18, GOLD, bold=True,
                          anchor="midleft")
        draw_text(surface, TILES[self.tile][1], (shown.right + 12, tray.bottom - 18), 16, MUTED, bold=True,
                  anchor="midleft")
        if not self.game.controls.touch.active:
            draw_text(surface, EDITOR_LINES["mouse"], (tray.right - 18, tray.bottom - 18), 14, DIM, bold=True,
                      anchor="midright")

        if not tap_bar(self, surface, [(EDITOR_TAP_LABELS[name], key) for name, key in TAPS], y=VIRTUAL_H - 29,
                       height=50, size=15, pad=10, gap=4, width=72):
            draw_text(surface, FOOTER, (VIRTUAL_W // 2, VIRTUAL_H - 38), 18, DIM, bold=True)
