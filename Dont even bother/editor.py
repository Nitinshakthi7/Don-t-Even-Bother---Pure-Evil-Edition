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
import look
from graphics import TileArt, draw_text, panel, dim
from enemies import Crawler, SpikeCrawler, Mimic, Swooper, Sentry, Oracle, Learner, KeyItem
from traps import (Door, Checkpoint, Spring, FlipBlock, BlinkBlock, ConveyorBlock, IceBlock)
from world_art import WorldBackdrop, EDGE
import cosmetics
from levels import LevelDef, to_dict
from scenes import ChoiceScene, Scene, SandboxScene, action_sheet, draw_action_button, preview_copy
from settings import (VIRTUAL_W, VIRTUAL_H, ROWS, THEMES, PAPER, MUTED, DIM, GOLD, BLOOD, TOXIC, INK, EMBER, ICE, STEEL,
                      STEEL_DARK, DARK_BLOOD, EDITOR_LINES, EDITOR_NAMES, PACK_LINES, PROOF_LINES, PHYSICS_HZ,
                      TOUCH_LINES, WEB_LINES, EDITOR_TAP_LABELS)
from utils import clamp
from world import TILES, LOOKS_SOLID

CELL = 25                           # a tile on the editor's grid, in pixels (the game's are 40)
VIEW_COLS = 48                      # columns on screen at once; the view scrolls to follow the cursor
GRID_TOP = 83
MIN_W, MAX_W, WIDTH_STEP = 32, 120, 4
GROUND = 3                          # solid rows at the bottom of a new map
FOLLOW = 3                          # keyboard cursor keeps this many columns between it and the edge
PALETTE = tuple(ch for ch in TILES if not ch.isdigit())
CHIPS = [pygame.Rect(40 + i * 36, 586, 30, 30) for i in range(len(PALETTE))]   # 36 pitch, all 33 tiles on one row
BAR, TRAY = pygame.Rect(0, 0, VIRTUAL_W, 62), pygame.Rect(0, 572, VIRTUAL_W, 80)
ARROWS = {pygame.K_LEFT: (-1, 0), pygame.K_RIGHT: (1, 0), pygame.K_UP: (0, -1), pygame.K_DOWN: (0, 1)}
WIDER, NARROWER = (pygame.K_EQUALS, pygame.K_PLUS, pygame.K_KP_PLUS), (pygame.K_MINUS, pygame.K_KP_MINUS)
HINTS = [("Arrows", "Move"), ("Space", "Paint"), ("Del", "Erase"), ("T", "Test"), ("S", "Save"), ("C", "Copy code"),
         ("Esc", "Back")]                       # Q / E, - / + , Tab and N live on the bar and the tray
FOOTER = "     ".join(f"{k}  {v}" for k, v in HINTS)
SPIKES = {"^": "up", ">": "right", "v": "down", "<": "left", "h": "up"}
BRUSH_ACTORS = {
    "G": Door, "X": Door, "K": Checkpoint, "C": Checkpoint, "B": Spring,
    "e": Crawler, "S": SpikeCrawler, "m": Mimic, "u": Swooper, "o": Sentry,
    "O": Oracle, "N": Learner, "k": KeyItem, "I": IceBlock,
    "R": lambda x, y: FlipBlock(x, y, "red"), "U": lambda x, y: FlipBlock(x, y, "blue"),
    "T": lambda x, y: BlinkBlock(x, y, 0), "Y": lambda x, y: BlinkBlock(x, y, 1),
    "{": lambda x, y: ConveyorBlock(x, y, -1), "}": lambda x, y: ConveyorBlock(x, y, 1),
}
EDITOR_LABELS = set("~xihXCMRTUYPGK")


def new_grid(width=48):
    """A fresh map with a start, exit and solid ground."""
    rows = [["."] * width for _ in range(ROWS - GROUND)] + [["#"] * width for _ in range(GROUND)]
    rows[ROWS - GROUND - 1][2] = "P"
    rows[ROWS - GROUND - 1][width - 3] = "G"
    return ["".join(r) for r in rows]


def grid_to_level(rows, name, theme, number=packs.CUSTOM):
    """The map as a LevelDef (rows may be strings or lists of characters)."""
    return LevelDef(number, name, EDITOR_LINES["tagline"], theme, ["".join(r) for r in rows],
                    intro=EDITOR_LINES["intro"])


def _tile_art(ch, art):
    """Reuse the runtime silhouettes, with labels for authored distinctions."""
    if ch in "#~xciM":
        image = art.make_block_surface((False,) * 4, 0, ch == "c")
    elif ch in SPIKES:
        image = art.spikes[SPIKES[ch]]
    else:
        image = pygame.Surface((80, 96), pygame.SRCALPHA)
        if ch == "P":
            cosmetics.draw_body(image, cosmetics.DEFAULT, pygame.Rect(27, 28, 26, 34))
        elif ch in BRUSH_ACTORS:
            actor = BRUSH_ACTORS[ch](0, 0)
            if isinstance(actor, (Door, Checkpoint)):
                actor.draw(image, (-20, -40), art, 0)
            else:
                actor.draw(image, (-20, -23), art, 0)
        if image.get_bounding_rect().w:
            image = image.subsurface(image.get_bounding_rect())
    s = pygame.Surface((CELL, CELL), pygame.SRCALPHA)
    if image.get_width() and image.get_height():
        scaled = pygame.transform.smoothscale(image, image.get_rect().fit(s.get_rect()).size)
        s.blit(scaled, scaled.get_rect(center=s.get_rect().center))
    if ch in EDITOR_LABELS:
        pygame.draw.rect(s, EDGE, (0, CELL-12, 12, 12))
        draw_text(s, ch, (6, CELL-6), 12, PAPER, "mono", bold=True)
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
        self.sky = pygame.Surface((VIRTUAL_W, VIRTUAL_H))
        WorldBackdrop(theme, t, 71).draw(self.sky, 0)
        dim(self.sky, 105)
        self.tile_art = TileArt(t)
        self.tile_art.reduce_motion = True
        self.art = {ch: _tile_art(ch, self.tile_art) for ch in PALETTE if ch != "."}
        self.map = self.chrome = None

    def _draw_map(self):
        """The whole grid as one picture, redrawn only after an edit."""
        def joined(x, y):
            return 0 <= y < ROWS and 0 <= x < self.width and self.rows[y][x] in LOOKS_SOLID

        surf = pygame.Surface((self.width * CELL, ROWS * CELL), pygame.SRCALPHA)
        terrain = {}
        line = (255, 255, 255, 16)
        for c in range(self.width + 1):
            pygame.draw.line(surf, line, (c * CELL, 0), (c * CELL, ROWS * CELL))
        for r in range(ROWS + 1):
            pygame.draw.line(surf, line, (0, r * CELL), (self.width * CELL, r * CELL))
        for r, row in enumerate(self.rows):
            for c, ch in enumerate(row):
                if ch == "#":
                    neighbours = (joined(c, r-1), joined(c, r+1), joined(c-1, r), joined(c+1, r))
                    key = (neighbours, (c*7919+r*104729) % 17)
                    tile = terrain.get(key)
                    if tile is None:
                        image = self.tile_art.make_block_surface(*key)
                        tile = terrain[key] = pygame.transform.smoothscale(image, (CELL, CELL))
                    surf.blit(tile, (c * CELL, r * CELL))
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
        preview_copy(self.game, packs.level_code(defn, self.proof), "level")

    def _scroll(self, columns):
        """Slide the view along the map, keeping the cursor on screen."""
        cols = min(self.width, VIEW_COLS)
        self.view = clamp(self.view + columns, 0, self.width - cols)
        self.cell[0] = clamp(self.cell[0], self.view, self.view + cols - 1)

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

    def _change_theme(self):
        names = list(THEMES)
        self._set_theme(names[(names.index(self.theme) + 1) % len(names)])
        self._changed(grid=False)
        self.game.audio.play("ui_move")

    def _change_name(self):
        self.name = EDITOR_NAMES[(EDITOR_NAMES.index(self.name) + 1) % len(EDITOR_NAMES)]
        self._changed(grid=False)
        self.game.audio.play("ui_move")

    def _resize_request(self, step):
        width = self.width + step
        if MIN_W <= width < self.width and any(
                tile != ("#" if r >= ROWS - GROUND and row[width - 1] == "#" else ".")
                for r, row in enumerate(self.rows) for tile in row[width:]):
            self.game.scenes.push(ChoiceScene(
                self.game, "Crop the right edge?", ["Narrowing removes tiles from the last four columns."],
                [("Keep width", None), ("Narrow map", lambda: self.resize(step))], kicker="LEVEL EDITOR",
            ))
        else:
            self.resize(step)

    def _close(self):
        self.game.audio.play("ui_back")
        self.game.scenes.switch(self.back())

    def _leave_request(self):
        if self.dirty:
            self.game.scenes.push(ChoiceScene(
                self.game, "Leave this draft?", ["You have unsaved edits. Leaving discards them."],
                [("Keep editing", None), ("Discard and leave", self._close)], kicker="LEVEL EDITOR",
            ))
        else:
            self._close()

    # ------------------------------------------------------------ the frame
    def update(self, dt, events):
        super().update(dt, events)
        controls, audio = self.game.controls, self.game.audio
        if action_sheet(self, events, "Editor actions", [
                ("Test play", self._test), ("Save" if self.proof else "Save locked", self._save),
                ("Copy code", self._copy), ("Change name", self._change_name), ("Change theme", self._change_theme),
                ("Narrow map", lambda: self._resize_request(-WIDTH_STEP)),
                ("Widen map", lambda: self._resize_request(WIDTH_STEP)), ("Leave editor", self._leave_request)]):
            return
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
        if look.device(self.game) == "gamepad":
            dx = int(controls.consume("right")) - int(controls.consume("left"))
            dy = int(controls.consume("down")) - int(controls.consume("up"))
            if dx or dy:
                self._step(dx, dy)
            if controls.consume("dash"):
                self.paint(*self.cell, ".")
            brush = int(controls.consume("next_tab")) - int(controls.consume("previous_tab"))
            if brush:
                self._pick(brush)
        elif look.device(self.game) == "touch":          # the pad's arrows scroll a wide map
            dx = int(controls.consume("right")) - int(controls.consume("left"))
            if dx:
                self._scroll(dx * 4)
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
                    self._resize_request(WIDTH_STEP if e.key in WIDER else -WIDTH_STEP)
                    return
                elif e.key == pygame.K_TAB:
                    self._change_theme()
                elif e.key == pygame.K_n:
                    self._change_name()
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
                    self._scroll(4 if e.x > 0 else -4)
        if controls.consume("confirm"):
            self.paint(*self.cell, self.tile)
        if controls.consume("back"):
            self._leave_request()

    def _draw_chrome(self):
        """The bar, the tray and the palette chips, on one transparent sheet: they only change with the
        theme, the width or the selected tile, so they aren't rebuilt every frame."""
        sheet = pygame.Surface((VIRTUAL_W, VIRTUAL_H), pygame.SRCALPHA)
        pygame.draw.rect(sheet, look.BLACK, BAR)
        pygame.draw.rect(sheet, look.BLACK, TRAY)
        pygame.draw.rect(sheet, look.DRY, self.grid_rect().inflate(8, 8), 2)
        for ch, chip in zip(PALETTE, CHIPS):
            live = ch == self.tile
            pygame.draw.rect(sheet, look.RAISED, chip)
            if ch != ".":
                sheet.blit(self.art[ch], self.art[ch].get_rect(center=chip.center))
            if live:
                pygame.draw.rect(sheet, look.BLACK, chip.inflate(6, 6), 2)
                pygame.draw.rect(sheet, look.PAPER, chip.inflate(2, 2), 3)
                pygame.draw.polygon(sheet, look.PAPER, [(chip.centerx - 6, chip.top - 6), (chip.centerx + 6, chip.top - 6),
                                                        (chip.centerx, chip.top + 1)])          # the wedge on the brush
        return sheet

    def draw(self, surface):
        surface.blit(look.scratch_field(), (0, 0))
        if self.chrome is None:
            self.chrome = self._draw_chrome()
        surface.blit(self.chrome, (0, 0))

        bar = BAR
        x = draw_text(surface, EDITOR_LINES["title"], (24, bar.centery + 2), 30, PAPER, "display", anchor="midleft").right + 28
        for key, word in (("N", self.name), ("Tab", self.theme.title()), ("- / +", f"{self.width} wide")):
            k = draw_text(surface, key, (x, bar.centery), 15, PAPER, "mono", bold=True, anchor="midleft")
            w = draw_text(surface, word, (k.right + 10, bar.centery), 15, look.MUTED, "mono", bold=True, anchor="midleft")
            x = w.right + 30
        proven = self.proof is not None
        draw_text(surface, PROOF_LINES[("saved" if self.saved else "kept") if proven else "none"],
                  (bar.right - 24, bar.centery), 15, look.RED if not proven else PAPER, "mono", bold=True, anchor="midright")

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
            pygame.draw.rect(surface, PAPER, thumb)
        cx, cy = self.cell
        box = pygame.Rect(grid.left + (cx - self.view) * CELL, grid.top + cy * CELL, CELL, CELL)
        weight = 3 if look.reduced(self.game) else 2 + int(math.sin(self.time * 6) > 0)
        pygame.draw.rect(surface, look.BLACK, box.inflate(6, 6), 2)
        pygame.draw.rect(surface, PAPER, box.inflate(2, 2), weight)

        if self.note:
            draw_text(surface, self.note[0], (VIRTUAL_W // 2, 552), 20, look.RED if self.note[2] == BLOOD else self.note[2],
                      bold=True)

        tray = TRAY
        draw_text(surface, EDITOR_LINES["cursor"].format(col=cx, row=cy), (VIRTUAL_W - 24, tray.bottom - 18), 14,
                  look.MUTED, "mono", bold=True, anchor="midright")
        k = draw_text(surface, "Q / E", (24, tray.bottom - 18), 14, PAPER, "mono", bold=True, anchor="midleft")
        shown = draw_text(surface, f"{self.tile}   {TILES[self.tile][1]}", (k.right + 14, tray.bottom - 18), 14, look.MUTED,
                          "mono", bold=True, anchor="midleft")
        draw_text(surface, EDITOR_LINES["mouse"], (VIRTUAL_W - 190, tray.bottom - 18), 14, look.MUTED, "mono", bold=True,
                  anchor="midright")
        hints = [(k, ("Save" if proven else "Locked") if k == "S" else v) for k, v in HINTS]
        if look.device(self.game) == "gamepad":
            hints = [("Arrows", "Move"), ("Enter", "Paint"), ("X", "Erase"), ("LB/RB", "Brush"), ("Esc", "Back")]
        look.action_rail(surface, hints, None, look.device(self.game))
        draw_action_button(surface, self.game)
