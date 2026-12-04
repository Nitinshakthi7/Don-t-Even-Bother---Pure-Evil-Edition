# I am adding comments for me to easily understand the codes
# scenes.py - every screen of the game is a Scene (splash, title, level
# select, settings, gameplay, credits). The SceneManager swaps between them
# with a fade, and can stack one scene on top of another (settings over pause).

import datetime
import functools
import json
import math
import os
import random

import pygame

import settings
from settings import (CURRENCY, VIRTUAL_W, VIRTUAL_H, FIXED_DT, MAX_STEPS_PER_FRAME, RESPAWN_DELAY, HITSTOP_TIME,
                      THEMES, GAME_TITLE, GAME_SUBTITLE, STUDIO_NAME, DEVELOPER_NAME, VERSION, PAPER, MUTED, DIM, INK,
                      WHITE, BLOOD, DARK_BLOOD, EMBER, GOLD, TOXIC, PLAYER_BODY, PLAYER_SCARF,
                      RANK_COLOURS, MAX_DEATH_MARKERS, NIGHT, RETURN_LINES, DIFFICULTIES, ACTS, MAX_NAME,
                      CHECKPOINT_LINE, KEY_LINE, ECHO_LINE, QUIT_LINES, CAUSE_NAMES, COWARD_OFFER_LINE,
                      FAKE_CHECKPOINT_LINE, COWARD_RESTART_LINE, COWARD_SUBTITLE, COWARD_SPEEDS, COWARD_SHIELDS, SHIELD_LINE,
                      TROLL_REVEAL_LINES, HIDDEN_AWARD_TEXT, BRIBE_LINES, SAVE_DIR, GALLERY_LINES,
                      DEATH_GALLERY_SIZE, MUTATORS, MUTATOR_NAMES, MUTATOR_HINTS, MUTATOR_LINES, PRACTICE_HINT,
                      TEXT_SCALES, KEY_LABELS, ACCESS_LINES, PACK_LINES, PROOF_LINES, FINALE_LINES,
                      TOOLS, TOOL_NAMES, TOOL_HINTS, TOOL_LINES, LOW_FX, TOUCH_LINES, WEB_LINES)
import bonus
import campaign
import packs
from traps import SPIKE_HITBOX
import speedrun
import gallery
from touch import is_echo
from utils import today
from controls import KEYMAP, REBINDABLE, RESERVED, MENU_ACTIONS, key_name, keymap_with, real_key
from graphics import (draw_text, render_text, panel, dim, draw_skull, draw_lock, draw_clock, Background,
                      glow_circle, font, fast)
from particles import ParticleSystem, AmbientField
from renderer import WorldRenderer
from ui import Menu, MenuItem
from utils import (Camera, format_time, rank_for_deaths, ease_out_cubic, ease_out_back, clamp, damp, lerp_colour,
                   heat_strip)
from world import World
import cosmetics
import achievements
import ghosts
import director
from economy import clear_payout, total_of, death_payout
from settings import PAYOUT
from player import wants_jump


# ================================================================== framework
class Scene:
    music = None
    overlay = False          # overlays are drawn on top of the scene below them
    cursor = True
    touch_mode = "menu"      # which on-screen buttons a finger gets here (touch.LAYOUTS)
    taps = ()                # (rect, key) pairs: what draw() offers a finger instead of a keyboard

    def __init__(self, game):
        self.game = game
        self.time = 0.0

    def enter(self):
        if self.music:
            self.game.audio.play_music(self.music)
        pygame.mouse.set_visible(self.cursor)

    def update(self, dt, events):
        self.time += dt

    def draw(self, surface):
        pass

    def leave(self, next_scene):
        """Called once when this scene is replaced (next_scene is None when the game closes)."""


class SceneManager:
    FADE_TIME = 0.3

    def __init__(self, game):
        self.game = game
        self.stack = []
        self.fade = 0.0
        self.fade_dir = 0
        self.pending = None

    @property
    def top(self):
        return self.stack[-1] if self.stack else None

    def leave_all(self, next_scene):
        for scene in self.stack:
            scene.leave(next_scene)

    def switch(self, scene, instant=False):
        if instant or not self.stack:
            self.leave_all(scene)
            self.stack = [scene]
            scene.enter()
            return
        if self.fade_dir == 1:
            return
        self.pending = scene
        self.fade_dir = 1

    def push(self, scene):
        self.stack.append(scene)
        scene.enter()

    def pop(self):
        if len(self.stack) > 1:
            self.stack.pop()
            self.stack[-1].enter()

    def update(self, dt, events):
        if self.fade_dir == 1:
            self.fade = min(1.0, self.fade + dt / self.FADE_TIME)
            if self.fade >= 1.0:
                self.leave_all(self.pending)
                self.stack = [self.pending]
                self.pending.enter()
                self.pending = None
                self.fade_dir = -1
            self.game.controls.pressed.clear()
            events = []
        elif self.fade_dir == -1:
            self.fade = max(0.0, self.fade - dt / self.FADE_TIME)
            if self.fade <= 0:
                self.fade_dir = 0
        if self.top:
            if self.game.controls.touch.active:
                events = [e for e in events if not self._taken(e)]
            self.top.update(dt, events)

    def _taken(self, event):
        """A click the scene mustn't see: SDL's second copy of a tap, or a tap on one of the scene's
        buttons, which becomes that key press (next frame, through Controls, like a real one)."""
        if is_echo(event):
            return True
        if event.type != pygame.MOUSEBUTTONDOWN or event.button != 1:
            return False
        key = next((key for rect, key in self.top.taps if rect.collidepoint(event.pos)), None)
        if key is None:
            return False
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key, mod=0, unicode=""))
        return True

    def draw(self, surface):
        if self.top and self.top.overlay and len(self.stack) > 1:
            self.stack[-2].draw(surface)
        if self.top:
            self.top.taps = ()                  # draw() offers this frame's buttons afresh
            self.top.draw(surface)
            # Menus draw their own BACK button, since a phone has no ESC key.
            # Gameplay puts its own pad up, so it is left alone here.
            if not isinstance(self.top, GameScene):
                self.game.controls.touch.draw(surface, self.top.touch_mode)
        if self.fade > 0:
            dim(surface, int(255 * ease_out_cubic(self.fade)))


@functools.lru_cache(maxsize=64)
def _button_face(size):
    """A tap button's panel, built once per size (the editor draws sixteen of them every frame)."""
    face = pygame.Surface(size, pygame.SRCALPHA)
    panel(face, face.get_rect(), fill=(44, 36, 58, 240), border=(*GOLD, 170), radius=10, width=2)
    return face


def tap_button(scene, surface, rect, label, key, size=18):
    """A button for a finger: tapping it presses `key` (see SceneManager)."""
    surface.blit(_button_face(rect.size), rect)
    draw_text(surface, label, rect.center, size, PAPER, bold=True)
    scene.taps = (*scene.taps, (rect, key))


def tap_bar(scene, surface, buttons, y=VIRTUAL_H - 30, height=46, size=18, pad=36, gap=14, width=96):
    """On a phone the footer's keys become a row of (label, key) buttons. False when no finger has
    touched the screen, so the caller draws its usual footer."""
    if not scene.game.controls.touch.active:
        return False
    widths = [max(width, render_text(label, size, PAPER, "body", True).get_width() + pad) for label, _ in buttons]
    x = (VIRTUAL_W - sum(widths) - gap * (len(widths) - 1)) // 2
    for (label, key), w in zip(buttons, widths):
        rect = pygame.Rect(x, 0, w, height)
        rect.centery = y
        tap_button(scene, surface, rect, label, key, size)
        x += w + gap
    return True


def any_key(events):
    return any(e.type in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN, pygame.JOYBUTTONDOWN) for e in events)


def controls_line(keymap=KEYMAP, dash=False):
    """The in-game keys, read from the (player's) key map, in the footer style ("ENTER  play     ESC  back")."""
    def keys(*actions):
        names = [key_name(k) for a in actions for k in keymap[a]]
        return " / ".join(dict.fromkeys(names))       # each key once, in key-map order

    extra = f"{keys('dash')}  dash     " if dash and keymap["dash"] else ""      # no key left: don't list one
    return (f"{keys('left', 'right')}  move     {keys('jump')}  jump     {extra}{keys('restart')}  "
            f"back to checkpoint     {keys('pause')}  pause")


# ================================================================== splash
class SplashScene(Scene):
    """Content warning, then the studio logo. Any key skips."""

    touch_mode = "none"                 # a tap anywhere skips; no BACK that does nothing

    WARNING_TIME = 3.4
    LOGO_TIME = 3.0

    def __init__(self, game):
        super().__init__(game)
        self.phase = 0
        self.phase_time = 0.0
        self.drips = []

    def update(self, dt, events):
        super().update(dt, events)
        self.phase_time += dt
        if any_key(events):
            self.phase_time = 99
        limit = self.WARNING_TIME if self.phase == 0 else self.LOGO_TIME
        if self.phase_time >= limit:
            self.phase += 1
            self.phase_time = 0.0
            if self.phase == 1:
                self.game.audio.play("splat", 0.8)
            if self.phase >= 2:
                self.game.scenes.switch(TitleScene(self.game))

    def _alpha(self, limit):
        t = self.phase_time
        a = min(1.0, t / 0.5, max(0.0, (limit - t) / 0.5))
        return int(255 * max(0.0, a))

    def draw(self, surface):
        surface.fill((0, 0, 0))
        cx, cy = VIRTUAL_W // 2, VIRTUAL_H // 2
        if self.phase == 0:
            a = self._alpha(self.WARNING_TIME)
            draw_text(surface, "WARNING", (cx, cy - 120), 54, BLOOD, "display", alpha=a)
            lines = ["This game contains flashing lights, screen shake,",
                     "invisible spikes and a narrator who does not like you.",
                     "",
                     "Screen shake and film grain can be turned down in Settings.",
                     "Headphones recommended. Patience required."]
            for i, line in enumerate(lines):
                draw_text(surface, line, (cx, cy - 40 + i * 36), 26, PAPER if i < 2 else MUTED, alpha=a)
        elif self.phase == 1:
            a = self._alpha(self.LOGO_TIME)
            t = self.phase_time
            logo = draw_text(surface, STUDIO_NAME, (cx, cy - 10), 76, PAPER, "display", alpha=a)
            # a drop of blood falls from the logo
            drop_y = logo.bottom - 6 + min(1.0, max(0.0, t - 0.7) / 0.9) ** 2 * 120
            if t > 0.5 and a > 0:
                pygame.draw.circle(surface, BLOOD, (logo.right - 26, int(drop_y)), 7)
                pygame.draw.polygon(surface, BLOOD, [(logo.right - 33, int(drop_y) - 1),
                                                     (logo.right - 26, int(drop_y) - 16),
                                                     (logo.right - 19, int(drop_y) - 1)])
            draw_text(surface, "presents", (cx, cy + 60), 24, MUTED, alpha=a)


# ================================================================== title
# ================================================================== title backdrop
def _ridge_surface(colour, rim, height=190, seed=3):
    """A near-black foreground ridge with spikes along its crest.

    It sits at the bottom of the title screen so the scene has a foreground,
    and it is the game in one shape: ground, and something sharp on it.
    """
    rng = random.Random(seed)
    surf = pygame.Surface((VIRTUAL_W, height), pygame.SRCALPHA)
    crest = []
    for x in range(0, VIRTUAL_W + 1, 10):
        y = 70 - math.sin(x / VIRTUAL_W * math.tau * 1.5) * 22 - math.sin(x / VIRTUAL_W * math.tau * 5) * 8
        crest.append((x, y))
    pygame.draw.polygon(surf, colour, [(0, height)] + crest + [(VIRTUAL_W, height)])
    for x, y in crest[::4]:
        h = rng.randint(26, 48)
        w = rng.randint(10, 15)
        pygame.draw.polygon(surf, colour, [(x - w, y + 3), (x, y - h), (x + w, y + 3)])
        pygame.draw.line(surf, rim, (x, y - h), (x + w, y + 3), 2)
        pygame.draw.line(surf, rim, (x, y - h), (x - w, y + 3), 1)
    pygame.draw.lines(surf, rim, False, crest, 2)
    return fast(surf)


def _far_ridge(colour, height=150, seed=8):
    """A softer ridge behind the sharp one, so the foreground has depth."""
    surf = pygame.Surface((VIRTUAL_W, height), pygame.SRCALPHA)
    pts = [(0, height)]
    for x in range(0, VIRTUAL_W + 1, 12):
        y = 74 - math.sin(x / VIRTUAL_W * math.tau * 2.2 + 1.1) * 26
        pts.append((x, y))
    pts.append((VIRTUAL_W, height))
    pygame.draw.polygon(surf, colour, pts)
    return fast(surf)


def _left_scrim(width=760, alpha=170):
    """A soft dark wash down the left, so the menu always has something to sit on."""
    surf = pygame.Surface((width, VIRTUAL_H), pygame.SRCALPHA)
    for x in range(width):
        a = int(alpha * (1 - x / width) ** 1.6)
        surf.fill((6, 4, 10, a), (x, 0, 1, VIRTUAL_H))
    return fast(surf)


def draw_character_display(surface, skin, centre, scale, t, glow=True, bright=False):
    """The equipped skin, idling, big enough to be worth having earned."""
    bob = math.sin(t * 2.0) * 5
    cx, cy = centre[0], centre[1] + bob
    if glow:
        pulse = 18 * math.sin(t * 2.4) if bright else 0
        halo = glow_circle(170, skin.scarf, int((96 if bright else 52) + pulse))
        surface.blit(halo, (cx - 170, cy - 170))
    # no ground shadow: without a frame there is nothing for it to fall on
    draw_skin_preview(surface, skin, (cx, cy), scale)


class TitleScene(Scene):
    music = "menu"

    # the left column everything hangs off
    LEFT = 96
    PANEL = pygame.Rect(902, 150, 300, 366)

    def __init__(self, game):
        super().__init__(game)
        self.bg = Background(THEMES["abyss"], seed=5)
        self.embers = AmbientField(VIRTUAL_W, VIRTUAL_H, (255, 110, 70), count=70, rising=True, seed=9)
        # light enough to read as a shape against the dark sky, dark enough to
        # still be a silhouette
        self.ridge = _ridge_surface((27, 18, 31), (86, 46, 56))
        self.far_ridge = _far_ridge((16, 11, 19))
        self.scrim = _left_scrim()
        self._baked = None            # LOW_FX: the whole static backdrop, flattened
        self.cam = 0.0
        save = game.save
        has_progress = save.mode["unlocked"] > 1 or save.data["total_deaths"] > 0
        items = [MenuItem("NEW GAME", "new")]
        if has_progress:
            items.append(MenuItem("CONTINUE", "play"))
        items += [
            MenuItem("PLAY", "play_menu"),
            MenuItem("SETTINGS", "settings"),
            MenuItem("CREDITS", "credits"),
            MenuItem("QUIT", "quit"),
        ]
        self.has_progress = has_progress
        rows = len(items)
        self.menu = Menu(items, center=(self.LEFT + 210, 300 + (rows - 1) * 25), spacing=50,
                         width=420, size=34, align="split")
        self.confirm = None
        self.glitch = 0.0
        self.next_glitch = 2.5
        self.focus = "menu"        # or "character", the skins button on the right

    def _open_quit_dialog(self):
        deaths = self.game.save.data["total_deaths"]
        msg = next(text for limit, text in QUIT_LINES if deaths >= limit).format(n=deaths)
        self.confirm = (msg, Menu([MenuItem("STAY", "stay"), MenuItem("QUIT ANYWAY", "quit")],
                                  center=(VIRTUAL_W // 2, VIRTUAL_H // 2 + 60), spacing=60, width=340, size=32))

    def update(self, dt, events):
        super().update(dt, events)
        self.cam += dt * 24
        self.embers.update(dt)
        self.next_glitch -= dt
        self.glitch = max(0.0, self.glitch - dt)
        if self.next_glitch <= 0:
            self.glitch = 0.18
            self.next_glitch = random.uniform(2.5, 5.0)

        controls = self.game.controls
        audio = self.game.audio
        if self.confirm:
            action = self.confirm[1].update(dt, controls, events, audio)
            if action == "stay" or controls.consume("back"):
                self.confirm = None
            elif action == "quit":
                self.game.running = False
            return

        # the character on the right IS the skins button
        for e in events:
            if e.type == pygame.MOUSEMOTION:
                where = "character" if self.PANEL.collidepoint(e.pos) else None
                if where is None and any(item.rect.collidepoint(e.pos) for item in self.menu.items):
                    where = "menu"
                if where and where != self.focus:
                    self.focus = where
                    audio.play("ui_move", 0.6)
            elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1 and self.PANEL.collidepoint(e.pos):
                audio.play("ui_select")
                self.game.scenes.switch(SkinsScene(self.game))
                return

        if self.focus == "character":
            if controls.consume("confirm"):
                audio.play("ui_select")
                self.game.scenes.switch(SkinsScene(self.game))
                return
            if controls.consume("left") or controls.consume("up") or controls.consume("down"):
                self.focus = "menu"
                audio.play("ui_move")
            elif controls.consume("back"):
                self._open_quit_dialog()
            return

        if controls.consume("right"):
            self.focus = "character"
            audio.play("ui_move")
            return

        action = self.menu.update(dt, controls, events, audio)
        if action == "play":
            self.game.start_level(self.game.continue_level())
        elif action == "new":
            self.game.scenes.switch(NewGameScene(self.game) if self.has_progress
                                    else NameEntryScene(self.game))
        elif action == "play_menu":
            self.game.scenes.switch(PlayScene(self.game))
        elif action == "skins":
            self.game.scenes.switch(SkinsScene(self.game))
        elif action == "settings":
            self.game.scenes.push(SettingsScene(self.game))
        elif action == "credits":
            self.game.scenes.switch(CreditsScene(self.game))
        elif action == "quit":
            self._open_quit_dialog()

    def draw_title(self, surface, y):
        if LOW_FX:
            # glow, title and tagline are already in the baked backdrop; only the glitch flicker is live
            if self.glitch > 0:
                for offset, colour in ((-6, (255, 30, 60)), (6, (40, 220, 255))):
                    draw_text(surface, GAME_TITLE, (self.LEFT + offset, y + random.randint(-3, 3)), 84, colour,
                              "display", alpha=150, anchor="midleft")
            return
        pulse = 1.0 + 0.012 * math.sin(self.time * 2.2)
        glow = glow_circle(240, BLOOD, 60)
        surface.blit(glow, (self.LEFT + 120 - 240, y - 240))
        if self.glitch > 0:
            for offset, colour in ((-6, (255, 30, 60)), (6, (40, 220, 255))):
                draw_text(surface, GAME_TITLE, (self.LEFT + offset, y + random.randint(-3, 3)), 84, colour,
                          "display", alpha=150, scale=pulse, anchor="midleft")
        draw_text(surface, GAME_TITLE, (self.LEFT, y), 84, PAPER, "display", shadow=DARK_BLOOD,
                  scale=pulse, anchor="midleft")
        draw_text(surface, "  ".join(GAME_SUBTITLE), (self.LEFT + 4, y + 58), 21, BLOOD, "body",
                  bold=True, anchor="midleft")

    def draw_character(self, surface):
        save = self.game.save
        skin = cosmetics.equipped(save)
        selected = self.focus == "character"
        # No frame around this: the character stands in the same scene the menu
        # does. PANEL is only the click target.
        box = self.PANEL
        draw_text(surface, "WEARING", (box.centerx, box.top + 30), 16, MUTED, bold=True)
        draw_character_display(surface, skin, (box.centerx, box.top + 186), 4.6, self.time,
                               glow=selected or not LOW_FX, bright=selected)
        draw_text(surface, skin.name, (box.centerx, box.bottom - 64), 28, PAPER if selected else MUTED,
                  "display")
        owned = len(cosmetics.unlocked_ids(save))
        draw_text(surface, f"{owned} of {len(cosmetics.SKINS)} skins", (box.centerx, box.bottom - 32), 17,
                  MUTED, bold=True)
        draw_text(surface, "SKINS", (box.centerx, box.bottom + 16), 30, GOLD if selected else MUTED,
                  "display")
        if not selected:
            bob = math.sin(self.time * 4) * 2
            draw_text(surface, "\u2192", (box.left - 30 + bob, box.centery), 30, DIM, "display")
        if selected:
            pygame.draw.line(surface, GOLD, (box.centerx - 52, box.bottom + 36),
                             (box.centerx + 52, box.bottom + 36), 2)
        if save.spite:
            draw_text(surface, f"{save.spite} {CURRENCY}", (box.centerx, box.bottom + 60), 19,
                      GOLD, bold=True)

    def _bake_backdrop(self, size):
        """Flatten every static layer of the backdrop into one opaque image.

        A full-screen translucent blit costs about 35ms in a browser against
        0.6ms for an opaque one, and this screen used to stack four of them
        every frame. None of them move, so they can all be painted once.
        """
        canvas = pygame.Surface(size)
        self.bg.draw(canvas, self.cam)
        dim(canvas, 70)
        canvas.blit(self.far_ridge, (0, VIRTUAL_H - self.far_ridge.get_height() - 26))
        canvas.blit(self.ridge, (0, VIRTUAL_H - self.ridge.get_height()))
        canvas.blit(self.scrim, (0, 0))
        # the title's glow and tagline, the character's resting halo and the footer never change either
        canvas.blit(glow_circle(240, BLOOD, 60), (self.LEFT + 120 - 240, 168 - 240))
        draw_text(canvas, "  ".join(GAME_SUBTITLE), (self.LEFT + 4, 168 + 58), 21, BLOOD, "body",
                  bold=True, anchor="midleft")
        box = self.PANEL
        skin = cosmetics.equipped(self.game.save)
        canvas.blit(glow_circle(170, skin.scarf, 52), (box.centerx - 170, box.top + 186 - 170))
        deaths = self.game.save.data["total_deaths"]
        draw_skull(canvas, (40, VIRTUAL_H - 38), 26)
        name = self.game.save.player_name
        label = f"{name}  ·  {deaths} lifetime deaths" if name else f"{deaths} lifetime deaths"
        draw_text(canvas, label, (64, VIRTUAL_H - 38), 22, PAPER, anchor="midleft")
        draw_text(canvas, f"v{VERSION}  |  {STUDIO_NAME}", (VIRTUAL_W - 30, VIRTUAL_H - 38), 20, MUTED,
                  anchor="midright")
        # and the title itself, still: its slow 1% breathing is not worth a big text blit every frame
        draw_text(canvas, GAME_TITLE, (self.LEFT, 168), 84, PAPER, "display", shadow=DARK_BLOOD, anchor="midleft")
        return canvas.convert()

    def draw(self, surface):
        if LOW_FX:
            if self._baked is None:
                self._baked = self._bake_backdrop(surface.get_size())
            surface.blit(self._baked, (0, 0))
            # the embers still move, so they go on top of the flattened layers
            self.embers.draw(surface, self.cam, 0.5)
        else:
            self.bg.draw(surface, self.cam)
            self.embers.draw(surface, self.cam, 0.5)
            dim(surface, 70)
            surface.blit(self.far_ridge, (0, VIRTUAL_H - self.far_ridge.get_height() - 26))
            surface.blit(self.ridge, (0, VIRTUAL_H - self.ridge.get_height()))
            surface.blit(self.scrim, (0, 0))
            if self.game.vignette:
                surface.blit(self.game.vignette, (0, 0))
        self.draw_title(surface, 168)
        if self.confirm:
            self.menu.draw(surface, alpha=90)
            dim(surface, 170)
            box = pygame.Rect(0, 0, 760, 280)
            box.center = (VIRTUAL_W // 2, VIRTUAL_H // 2 + 10)
            panel(surface, box)
            draw_text(surface, self.confirm[0], (VIRTUAL_W // 2, box.top + 60), 28, PAPER)
            self.confirm[1].draw(surface)
            return
        self.menu.draw(surface, show_cursor=self.focus == "menu")
        self.draw_character(surface)
        if LOW_FX:
            return              # the footer is part of the baked backdrop
        deaths = self.game.save.data["total_deaths"]
        draw_skull(surface, (40, VIRTUAL_H - 38), 26)
        name = self.game.save.player_name
        label = f"{name}  ·  {deaths} lifetime deaths" if name else f"{deaths} lifetime deaths"
        draw_text(surface, label, (64, VIRTUAL_H - 38), 22, PAPER, anchor="midleft")
        draw_text(surface, f"v{VERSION}  |  {STUDIO_NAME}", (VIRTUAL_W - 30, VIRTUAL_H - 38), 20, MUTED,
                  anchor="midright")


# ================================================================== difficulty choice
class DifficultyScene(Scene):
    """The ego trap. Normal is right there... if you can live with yourself."""

    music = "menu"
    NORMAL_LINES = ["Really? Normal?", "Your chat is typing 'L' right now.", "Sure. Pick the baby mode.",
                    "Nobody's watching. (Everyone's watching.)", "Mum said you could pick Normal?"]
    BRUTAL_LINES = ["That's the spirit.", "Finally, someone with a spine.", "You won't last ten minutes.",
                    "No checkpoints. No mercy. Good.", "Bold. Stupid, but bold."]
    STORY_LINES = ["Not yet. Suffer without context for now.",
                   "A story? For you? It's being written.",
                   "Locked. Even the narrator hasn't read it.",
                   "Soon. Assuming you survive the other two."]

    def __init__(self, game, from_title=False, start_at=None):
        super().__init__(game)
        self.from_title = from_title
        self.start_at = start_at
        self.bg = Background(THEMES["abyss"], seed=31)
        self.embers = AmbientField(VIRTUAL_W, VIRTUAL_H, (255, 90, 60), count=80, seed=12)
        self.choice = 1 if not game.save.difficulty_chosen else (1 if game.save.difficulty == "brutal" else 0)
        self.cards = [pygame.Rect(55, 210, 360, 330), pygame.Rect(435, 175, 430, 400),
                      pygame.Rect(890, 215, 330, 330)]           # the third one is Story: locked
        self.anim = [0.0, 0.0, 0.0]
        self.line = random.choice(self.BRUTAL_LINES)
        self.confirm = None          # second chance when picking Normal
        self.flash = 0.0

    def _pick_line(self):
        pool = (self.NORMAL_LINES, self.BRUTAL_LINES, self.STORY_LINES)[self.choice]
        self.line = random.choice(pool)

    def _commit(self, mode):
        save = self.game.save
        save.set_difficulty(mode)
        audio = self.game.audio
        audio.play("slam" if mode == "brutal" else "sad", 0.8)
        if self.from_title:
            self.game.scenes.switch(TitleScene(self.game))
        else:
            self.game.start_level(self.start_at or self.game.continue_level())

    def update(self, dt, events):
        super().update(dt, events)
        self.embers.update(dt)
        self.flash = max(0.0, self.flash - dt * 2)
        controls, audio = self.game.controls, self.game.audio
        if self.confirm:
            action = self.confirm.update(dt, controls, events, audio)
            if action == "normal":
                self._commit("normal")
            elif action == "brutal":
                self.confirm = None
                self.choice = 1
                self.flash = 1.0
                self._commit("brutal")
            elif controls.consume("back"):
                self.confirm = None
            return
        old = self.choice
        if controls.consume("left"):
            self.choice = max(0, self.choice - 1)
        if controls.consume("right"):
            self.choice = min(len(self.cards) - 1, self.choice + 1)
        chosen = None
        for e in events:
            if e.type == pygame.MOUSEMOTION:
                for i, card in enumerate(self.cards):
                    if card.collidepoint(e.pos):
                        self.choice = i
            elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                for i, card in enumerate(self.cards):
                    if card.collidepoint(e.pos):
                        self.choice = i
                        chosen = i
        if old != self.choice:
            audio.play("ui_move")
            self._pick_line()
        if controls.consume("confirm"):
            chosen = self.choice
        if chosen == 2:
            audio.play("sad", 0.7)         # Story mode is not here yet
            self.line = random.choice(self.STORY_LINES)
        elif chosen == 1:
            self._commit("brutal")
        elif chosen == 0:
            audio.play("troll")
            self.confirm = Menu([MenuItem("FINE. BRUTAL.", "brutal"), MenuItem("I'M SCARED (NORMAL)", "normal")],
                                center=(VIRTUAL_W // 2, 470), spacing=62, width=460, size=32)
        if controls.consume("back"):
            audio.play("ui_back")
            self.game.scenes.switch(TitleScene(self.game))
        for i in range(len(self.cards)):
            self.anim[i] = damp(self.anim[i], 1.0 if i == self.choice else 0.0, 12, dt)

    def draw(self, surface):
        self.bg.draw(surface, self.time * 12)
        self.embers.draw(surface, self.time * 12)
        dim(surface, 120)
        draw_text(surface, "CHOOSE YOUR SUFFERING", (VIRTUAL_W // 2, 86), 60, PAPER, "display", shadow=INK)
        # --- NORMAL: small, grey, a bit embarrassing
        a = self.anim[0]
        r = self.cards[0].inflate(int(12 * a), int(12 * a))
        panel(surface, r, fill=(20, 18, 26, 230), border=(255, 255, 255, 60 if a > 0.5 else 25))
        draw_text(surface, "NORMAL", (r.centerx, r.y + 60), 48, MUTED, "display")
        for i, text in enumerate(["Checkpoints.", "Forgiving jumps.", "For people who want to", "see the ending."]):
            draw_text(surface, text, (r.centerx, r.y + 130 + i * 34), 24, MUTED)
        draw_text(surface, "(nobody will judge you. we will.)", (r.centerx, r.bottom - 36), 18, DIM, bold=True)
        # --- BRUTAL: big, red, pulsing
        a = self.anim[1]
        pulse = 0.5 + 0.5 * math.sin(self.time * 4)
        r = self.cards[1].inflate(int(16 * a), int(16 * a))
        gr = 210 if LOW_FX else 300
        surface.blit(glow_circle(gr, BLOOD, int(60 + 50 * pulse)), (r.centerx - gr, r.centery - gr))
        panel(surface, r, fill=(40, 6, 14, 240), border=(*BLOOD, 255), width=4)
        draw_text(surface, "I DARE YOU", (r.centerx, r.y + 34), 20, GOLD, bold=True)
        draw_text(surface, "BRUTAL", (r.centerx, r.y + 92), 76, BLOOD, "display", shadow=INK,
                  scale=1.0 + 0.03 * pulse)
        for i, text in enumerate(["No checkpoints. Anywhere.", "Faster saws. Faster floors.", "Extra traps in every level.",
                                  "The way it was meant to be suffered."]):
            draw_text(surface, text, (r.centerx, r.y + 175 + i * 36), 25, PAPER if i < 3 else EMBER)
        draw_text(surface, "Only 1% of players will finish this.", (r.centerx, r.bottom - 40), 18, GOLD, bold=True)
        # --- STORY: locked, for now
        a = self.anim[2]
        r = self.cards[2].inflate(int(10 * a), int(10 * a))
        panel(surface, r, fill=(16, 16, 24, 230), border=(*GOLD, 90 if a > 0.5 else 35), width=2)
        draw_text(surface, "STORY", (r.centerx, r.y + 52), 44, MUTED, "display")
        draw_text(surface, "MODE", (r.centerx, r.y + 96), 44, MUTED, "display")
        badge = pygame.Rect(0, 0, r.width - 60, 40)
        badge.center = (r.centerx, r.y + 165)
        panel(surface, badge, fill=(60, 45, 10, 220), border=(*GOLD, 160), width=2)
        draw_text(surface, "COMING SOON", badge.center, 22, GOLD, bold=True)
        for i, text in enumerate(["Who are you?", "Why is the door lying?", "Who built this place?"]):
            draw_text(surface, text, (r.centerx, r.y + 212 + i * 30), 21, DIM)
        draw_text(surface, "being written", (r.centerx, r.bottom - 32), 17, DIM, bold=True)
        # narrator reacts to what you're hovering
        draw_text(surface, self.line, (VIRTUAL_W // 2, 640), 28, BLOOD if self.choice == 0 else GOLD, bold=True)
        draw_text(surface, "Progress is saved separately for each mode.", (VIRTUAL_W // 2, 690), 16, DIM, bold=True)
        if self.confirm:
            dim(surface, 190)
            box = pygame.Rect(0, 0, 720, 330)
            box.center = (VIRTUAL_W // 2, VIRTUAL_H // 2 + 20)
            panel(surface, box, fill=(14, 10, 20, 252), border=(*BLOOD, 200), width=3)
            draw_text(surface, "Are you sure?", (VIRTUAL_W // 2, box.top + 56), 44, PAPER, "display")
            draw_text(surface, "Real players pick Brutal. Just saying.", (VIRTUAL_W // 2, box.top + 110), 26, MUTED)
            self.confirm.draw(surface)
        if self.flash > 0:
            dim(surface, int(200 * self.flash), BLOOD)


# ================================================================== skins
_PREVIEW_CACHE = {}


def draw_skin_preview(surface, skin, center, scale=1.0, alpha=255):
    """A stand-in for the player, drawn by the same code that draws the real one."""
    key = (skin.id, round(scale * 100))
    layer = _PREVIEW_CACHE.get(key)
    if layer is None:
        w, h = int(26 * scale), int(34 * scale)
        pad = int(18 * scale)
        layer = pygame.Surface((w + pad * 2, h + pad * 2), pygame.SRCALPHA)
        inner = pygame.Rect(pad, pad, w, h)
        # a stub of scarf, since the real one trails behind a moving player
        pygame.draw.rect(layer, skin.scarf, (inner.x - int(7 * scale), inner.y + int(h * 0.5) + 1,
                                             int(8 * scale), max(2, int(4 * scale))))
        cosmetics.draw_body(layer, skin, inner)
        layer = fast(layer)
        if len(_PREVIEW_CACHE) > 64:
            _PREVIEW_CACHE.clear()
        _PREVIEW_CACHE[key] = layer
    if alpha < 255:
        layer.set_alpha(alpha)
    surface.blit(layer, (center[0] - layer.get_width() // 2, center[1] - layer.get_height() // 2))
    if alpha < 255:
        layer.set_alpha(255)


class SkinsScene(Scene):
    """Three pages: pick what you die in (looks only), see your awards, and switch on the movement
    tools some of those awards unlock."""

    music = "menu"
    COLS = 7
    AWARD_ROWS = 6                  # rows of awards on screen; the rest scroll
    PAGES = ("skins", "awards", "tools")          # TAB (pad: LB / RB) turns the page

    def __init__(self, game):
        super().__init__(game)
        self.bg = Background(THEMES["abyss"], seed=44)
        self.skins = list(cosmetics.SKINS)
        worn = cosmetics.equipped(game.save).id
        self.index = next((i for i, s in enumerate(self.skins) if s.id == worn), 0)
        self.anims = {}
        self.flash = 0.0
        self.note = None            # [text, colour, seconds left]
        self.page = "skins"         # one of PAGES
        self.award_top = 0          # first award row on screen
        self.tool_index = 0

    def _award_scroll_max(self):
        return max(0, (len(achievements.ACHIEVEMENTS) + 1) // 2 - self.AWARD_ROWS)

    def _layout(self):
        cards = []
        for i in range(len(self.skins)):
            col, row = i % self.COLS, i // self.COLS
            cards.append(pygame.Rect(32 + col * 176, 178 + row * 190, 160, 170))
        return cards

    def _say(self, text, colour):
        self.note = [text, colour, 2.4]

    def _how(self, skin):
        """How to get a skin, with how far along you are when an award hands it over."""
        if cosmetics.is_unlocked(self.game.save, skin):
            return skin.how
        award = next((a for a in achievements.ACHIEVEMENTS if a.skin == skin.id), None)
        counter = achievements.progress_of(award, self.game.save, len(self.game.levels))
        return f"{skin.how}  ·  {counter[0]:,} / {counter[1]:,}" if counter else skin.how

    def _choose(self, audio):
        save, skin = self.game.save, self.skins[self.index]
        if cosmetics.is_unlocked(save, skin):
            if cosmetics.equipped(save).id == skin.id:
                audio.play("ui_move")
                return
            cosmetics.equip(save, skin.id)
            audio.play("ui_select")
            self.flash = 1.0
            self._say(skin.name + " EQUIPPED", TOXIC)
        elif skin.cost:
            if cosmetics.buy(save, skin):
                audio.play("checkpoint")
                cosmetics.equip(save, skin.id)
                self.flash = 1.0
                self._say("BOUGHT " + skin.name, GOLD)
            else:
                audio.play("bump")
                self._say(f"{skin.cost - save.spite} MORE {CURRENCY} NEEDED", BLOOD)
        else:
            audio.play("bump")
            self._say(skin.how.upper(), MUTED)

    def update(self, dt, events):
        super().update(dt, events)
        controls, audio = self.game.controls, self.game.audio
        self.flash = max(0.0, self.flash - dt * 2.5)
        if self.note:
            self.note[2] -= dt
            if self.note[2] <= 0:
                self.note = None
        old = self.index
        for e in events:
            turn = 1 if e.type == pygame.KEYDOWN and e.key == pygame.K_TAB else 0
            if e.type == pygame.JOYBUTTONDOWN and e.button in (4, 5):        # LB / RB
                turn = 1 if e.button == 5 else -1
            if controls.touch.active and e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                for i, title in enumerate(self._tab_rects()):                # a finger taps the page's title
                    if title.collidepoint(e.pos):
                        turn = i - self.PAGES.index(self.page)
            if turn:
                self.page = self.PAGES[(self.PAGES.index(self.page) + turn) % len(self.PAGES)]
                self.note = None
                audio.play("ui_move")
        if self.page == "tools":
            self._update_tools(controls, audio, events)
            return
        if self.page == "awards":
            scroll = (1 if controls.consume("down") else 0) - (1 if controls.consume("up") else 0)
            scroll -= sum(e.y for e in events if e.type == pygame.MOUSEWHEEL)
            top = max(0, min(self._award_scroll_max(), self.award_top + scroll))
            if top != self.award_top:
                self.award_top = top
                audio.play("ui_move")
            if controls.consume("back"):
                audio.play("ui_back")
                self.game.scenes.switch(TitleScene(self.game))
            return
        if controls.consume("left"):
            self.index = max(0, self.index - 1)
        if controls.consume("right"):
            self.index = min(len(self.skins) - 1, self.index + 1)
        if controls.consume("up"):
            self.index = max(0, self.index - self.COLS)
        if controls.consume("down"):
            self.index = min(len(self.skins) - 1, self.index + self.COLS)
        cards = self._layout()
        for e in events:
            if e.type == pygame.MOUSEMOTION:
                for i, rect in enumerate(cards):
                    if rect.collidepoint(e.pos):
                        self.index = i
            elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                for i, rect in enumerate(cards):
                    if rect.collidepoint(e.pos):
                        self.index = i
                        self._choose(audio)
        if old != self.index:
            audio.play("ui_move")
        if controls.consume("confirm"):
            self._choose(audio)
        if controls.consume("back"):
            audio.play("ui_back")
            self.game.scenes.switch(TitleScene(self.game))
        for i in range(len(self.skins)):
            self.anims[i] = damp(self.anims.get(i, 0.0), 1.0 if i == self.index else 0.0, 14, dt)

    # ------------------------------------------------------------ tools
    def _tool_rows(self):
        return [pygame.Rect(VIRTUAL_W // 2 - 440, 164 + i * 164, 880, 146) for i in range(len(TOOLS))]

    def _toggle_tool(self, audio):
        save, tool = self.game.save, TOOLS[self.tool_index]
        award = achievements.TOOL_AWARDS[tool]
        if not achievements.has(save, award.id):
            audio.play("bump")
            self._say(TOOL_LINES["refused"].format(award=award.name), BLOOD)
            return
        on = achievements.tools_on(save) ^ {tool}
        save.set_setting("tools", [t for t in TOOLS if t in on])
        save.save()
        audio.play("ui_select")
        self._say(TOOL_LINES["on" if tool in on else "off"].format(tool=TOOL_NAMES[tool]),
                  TOXIC if tool in on else MUTED)

    def _update_tools(self, controls, audio, events):
        old = self.tool_index
        self.tool_index, clicked = _pick_card(self._tool_rows(), old, controls, events, cols=1)
        if old != self.tool_index:
            audio.play("ui_move")
        if controls.consume("confirm") or clicked is not None:
            self._toggle_tool(audio)
        if controls.consume("back"):
            audio.play("ui_back")
            self.game.scenes.switch(TitleScene(self.game))

    def _draw_tools(self, surface):
        save = self.game.save
        draw_text(surface, TOOL_LINES["subtitle"], (VIRTUAL_W // 2, 124), 22, MUTED)
        on = achievements.tools_on(save)
        keymap = getattr(self.game.controls, "keymap", KEYMAP)
        keys = " / ".join(key_name(k) for k in keymap["dash"]) or "No key"
        for i, (tool, r) in enumerate(zip(TOOLS, self._tool_rows())):
            award = achievements.TOOL_AWARDS[tool]
            got = achievements.has(save, award.id)
            live = i == self.tool_index
            panel(surface, r, fill=(22, 18, 30, 235) if got else (13, 11, 17, 235),
                  border=(*GOLD, 220) if live else (255, 255, 255, 40), width=3 if live else 2)
            draw_text(surface, TOOL_NAMES[tool], (r.left + 30, r.top + 36), 34, PAPER if got else MUTED, "display",
                      anchor="midleft")
            hint = (TOUCH_LINES["dash"] if tool == "dash" and self.game.controls.touch.active
                    else TOOL_HINTS[tool].format(keys=keys))
            draw_text(surface, hint, (r.left + 30, r.top + 78), 18, PAPER if got else MUTED, anchor="midleft")
            if got:
                line = TOOL_LINES["earned"].format(award=award.name)
                draw_text(surface, "ON" if tool in on else "OFF", (r.right - 36, r.top + 36), 40,
                          TOXIC if tool in on else DIM, "display", anchor="midright")
            else:
                line = TOOL_LINES["locked"].format(award=award.name, how=award.description)
                counter = achievements.progress_of(award, save, len(self.game.levels))
                if counter:
                    line += f"  \u00b7  {counter[0]} / {counter[1]}"
                draw_lock(surface, (r.right - 48, r.top + 36), 20, DIM)
            draw_text(surface, line, (r.left + 30, r.top + 116), 16, GOLD, bold=True, anchor="midleft")
        draw_text(surface, TOOL_LINES["rules"], (VIRTUAL_W // 2, 520), 18, MUTED, bold=True)
        if self.note:
            draw_text(surface, self.note[0], (VIRTUAL_W // 2, VIRTUAL_H - 88), 28, self.note[1], bold=True)
        if not self.game.controls.touch.active:
            draw_text(surface, "UP / DOWN / MOUSE  choose     ENTER  on / off     TAB / LB RB  skins     ESC  back",
                  (VIRTUAL_W // 2, VIRTUAL_H - 38), 18, DIM, bold=True)

    def _tab_rects(self):
        return [pygame.Rect(VIRTUAL_W // 2 + (i - 1) * 200 - 95, 28, 190, 56) for i in range(len(self.PAGES))]

    def _draw_tabs(self, surface):
        for key, title in zip(self.PAGES, self._tab_rects()):
            live = self.page == key
            draw_text(surface, key.upper(), title.center, 40 if live else 32, PAPER if live else DIM, "display",
                      shadow=INK if live else None)
        draw_text(surface, TOUCH_LINES["tabs"] if self.game.controls.touch.active else "TAB / LB RB  switch",
                  (VIRTUAL_W // 2, 92), 15, DIM, bold=True)

    def _draw_awards(self, surface):
        save = self.game.save
        levels = len(self.game.levels)
        done, total = achievements.progress(save, levels)
        draw_text(surface, f"{done} of {total} earned", (VIRTUAL_W // 2, 124), 22, GOLD, bold=True)
        first = self.award_top * 2
        for i, award in enumerate(achievements.ACHIEVEMENTS[first:first + self.AWARD_ROWS * 2]):
            col, row = i % 2, i // 2
            r = pygame.Rect(40 + col * 610, 156 + row * 88, 590, 76)
            got = achievements.has(save, award.id)
            secret = award.hidden and not got
            panel(surface, r, fill=(22, 18, 30, 230) if got else (13, 11, 17, 230),
                  border=(*GOLD, 180) if got else (255, 255, 255, 30), width=2)
            if award.skin:
                draw_skin_preview(surface, cosmetics.get(award.skin), (r.left + 46, r.centery), 1.1,
                                  255 if got else 45)
            else:
                draw_skull(surface, (r.left + 46, r.centery), 22 if got else 20,
                           PAPER if got else DIM)
            title = draw_text(surface, "???" if secret else award.name, (r.left + 86, r.top + 26), 24,
                              PAPER if got else MUTED, "display", anchor="midleft")
            if award.tool and not secret:                 # skin awards show their skin; tool awards say so
                draw_text(surface, TOOL_LINES["reward"].format(tool=TOOL_NAMES[award.tool]),
                          (title.right + 12, title.centery), 14, GOLD if got else DIM, bold=True, anchor="midleft")
            draw_text(surface, HIDDEN_AWARD_TEXT if secret else award.description, (r.left + 86, r.top + 52), 17,
                      MUTED if got else DIM, anchor="midleft")
            if got:
                draw_text(surface, "EARNED", (r.right - 20, r.centery), 16, TOXIC, bold=True,
                          anchor="midright")
                continue
            draw_lock(surface, (r.right - 34, r.centery), 18, DIM)
            counter = None if secret else achievements.progress_of(award, save, levels)
            if counter:
                have, need = counter
                # same idiom as the HUD altitude meter: dark backing, filled part on top
                bar = pygame.Rect(r.left + 86, r.bottom - 12, r.w - 86 - 80, 4)
                pygame.draw.rect(surface, (10, 8, 14), bar.inflate(4, 4), border_radius=4)
                if have:
                    pygame.draw.rect(surface, GOLD, (bar.x, bar.y, max(2, bar.w * have // need), bar.h),
                                     border_radius=2)
                draw_text(surface, f"{have:,} / {need:,}", (r.right - 60, r.centery), 15, DIM, bold=True,
                          anchor="midright")

    def draw(self, surface):
        self.bg.draw(surface, self.time * 12)
        dim(surface, 160)
        save = self.game.save
        self._draw_tabs(surface)
        if self.page == "awards":
            self._draw_awards(surface)
            more = "UP / DOWN  scroll     " if self._award_scroll_max() else ""
            scroll = [(TOUCH_LINES["up"], pygame.K_UP), (TOUCH_LINES["down"], pygame.K_DOWN)]    # no wheel on a phone
            if not (more and tap_bar(self, surface, scroll, y=VIRTUAL_H - 24, height=40)) \
                    and not self.game.controls.touch.active:             # a phone taps titles and BACK
                draw_text(surface, f"{more}TAB  tools     ESC  back", (VIRTUAL_W // 2, VIRTUAL_H - 38), 18, DIM,
                          bold=True)
            return
        if self.page == "tools":
            self._draw_tools(surface)
            return
        draw_text(surface, f"{save.spite}  {CURRENCY}", (VIRTUAL_W // 2, 124), 24, GOLD, bold=True)
        worn = cosmetics.equipped(save).id
        for i, (skin, r0) in enumerate(zip(self.skins, self._layout())):
            a = self.anims.get(i, 0.0)
            r = r0.inflate(int(12 * a), int(12 * a)).move(0, int(-5 * a))
            owned = cosmetics.is_unlocked(save, skin)
            border = (*GOLD, 220) if i == self.index else (255, 255, 255, 40)
            panel(surface, r, fill=(22, 18, 30, 235) if owned else (13, 11, 17, 235),
                  border=border, width=3 if i == self.index else 2)
            draw_skin_preview(surface, skin, (r.centerx, r.y + 56), 1.35, 255 if owned else 45)
            if not owned:
                draw_lock(surface, (r.centerx, r.y + 56), 20, DIM)
            draw_text(surface, skin.name, (r.centerx, r.y + 112), 16, PAPER if owned else MUTED, bold=True)
            if skin.id == worn:
                draw_text(surface, "EQUIPPED", (r.centerx, r.y + 138), 15, TOXIC, bold=True)
            elif owned:
                draw_text(surface, "OWNED", (r.centerx, r.y + 138), 15, MUTED, bold=True)
            elif skin.cost:
                draw_text(surface, f"{skin.cost} {CURRENCY}", (r.centerx, r.y + 138), 16,
                          GOLD if save.spite >= skin.cost else DIM, bold=True)
            else:
                draw_text(surface, "LOCKED", (r.centerx, r.y + 138), 15, DIM, bold=True)
        draw_text(surface, self._how(self.skins[self.index]), (VIRTUAL_W // 2, VIRTUAL_H - 132), 24, MUTED)
        if self.note:
            draw_text(surface, self.note[0], (VIRTUAL_W // 2, VIRTUAL_H - 88), 28, self.note[1], bold=True)
        if not self.game.controls.touch.active:
            draw_text(surface, "ARROWS / MOUSE  choose     ENTER  equip or buy     TAB  awards     ESC  back",
                      (VIRTUAL_W // 2, VIRTUAL_H - 38), 18, DIM, bold=True)
        if self.flash > 0:
            dim(surface, int(80 * self.flash), GOLD)


# ================================================================== starting over
class NewGameScene(Scene):
    """Asked before a new game wipes anything, because a save is hard-won here."""

    music = "menu"

    def __init__(self, game):
        super().__init__(game)
        self.bg = Background(THEMES["abyss"], seed=71)
        self.menu = Menu([
            MenuItem("KEEP MY PROGRESS", "keep"),
            MenuItem("WIPE IT ALL AND START FRESH", "wipe"),
            MenuItem("BACK", "back"),
        ], center=(VIRTUAL_W // 2, 430), spacing=58, width=620, size=30)

    def update(self, dt, events):
        super().update(dt, events)
        controls, audio = self.game.controls, self.game.audio
        action = self.menu.update(dt, controls, events, audio)
        if action == "keep":
            self.game.scenes.switch(NameEntryScene(self.game))
        elif action == "wipe":
            name = self.game.save.player_name
            self.game.save.reset_progress()
            self.game.save.set_name(name)
            audio.play("slam", 0.8)
            self.game.scenes.switch(NameEntryScene(self.game))
        elif action == "back" or controls.consume("back"):
            audio.play("ui_back")
            self.game.scenes.switch(TitleScene(self.game))

    def draw(self, surface):
        self.bg.draw(surface, self.time * 12)
        dim(surface, 170)
        save = self.game.save
        draw_text(surface, "YOU ALREADY HAVE A GAME", (VIRTUAL_W // 2, 190), 48, PAPER, "display", shadow=INK)
        draw_text(surface, f"{save.data['total_deaths']} deaths and "
                           f"{sum(1 for lv in self.game.levels if save.level_stats(lv.number)['completed'])} "
                           f"levels cleared are sitting in that save.",
                  (VIRTUAL_W // 2, 248), 22, MUTED)
        draw_text(surface, "Wiping clears levels, times and awards. Skins and spite go too.",
                  (VIRTUAL_W // 2, 286), 19, DIM, bold=True)
        self.menu.draw(surface)


# ================================================================== who are you
class NameEntryScene(Scene):
    """Asks what to call you. The narrator will use it, which is the whole point."""

    music = "menu"
    touch_mode = "none"                 # its own BACK button: the corner one only suits screens that read "back"
    PROMPTS = ["So the narrator knows who to blame.",
               "It will be used against you.",
               "Leave it blank if you're shy."]

    def __init__(self, game, on_done=None):
        super().__init__(game)
        self.bg = Background(THEMES["abyss"], seed=63)
        self.text = game.save.player_name
        self.caret = 0.0
        self.prompt = random.choice(self.PROMPTS)
        self.on_done = on_done or (lambda: self.game.scenes.switch(DifficultyScene(self.game, start_at=1)))

    def _accept(self):
        self.game.save.set_name(self.text)
        self.game.audio.play("ui_select")
        self.on_done()

    def update(self, dt, events):
        super().update(dt, events)
        self.caret = (self.caret + dt) % 1.0
        controls, audio = self.game.controls, self.game.audio
        for e in events:
            if e.type != pygame.KEYDOWN:
                continue
            if e.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self._accept()
                return
            if e.key == pygame.K_ESCAPE:
                audio.play("ui_back")
                self.game.scenes.switch(TitleScene(self.game))
                return
            if e.key == pygame.K_BACKSPACE:
                if self.text:
                    self.text = self.text[:-1]
                    audio.play("ui_move", 0.5)
                continue
            char = e.unicode
            if char and char.isprintable() and len(self.text) < MAX_NAME:
                self.text += char
                audio.play("ui_move", 0.4)
        if controls.consume("confirm"):
            self._accept()

    def draw(self, surface):
        self.bg.draw(surface, self.time * 12)
        dim(surface, 170)
        draw_text(surface, "WHAT DO WE CALL YOU?", (VIRTUAL_W // 2, 210), 52, PAPER, "display", shadow=INK)
        draw_text(surface, self.prompt, (VIRTUAL_W // 2, 262), 22, MUTED)
        box = pygame.Rect(0, 0, 560, 96)
        box.center = (VIRTUAL_W // 2, 380)
        panel(surface, box, fill=(18, 14, 24, 240), border=(*GOLD, 200), width=3)
        shown = self.text if self.text else ""
        draw_text(surface, shown, (box.centerx, box.centery), 44, PAPER, "display")
        if not self.text:
            draw_text(surface, "nobody", (box.centerx, box.centery), 40, DIM, "display")
        if self.caret < 0.5:
            width = render_text(shown, 44, PAPER, "display").get_width() if shown else 0
            cx = box.centerx + width // 2 + 12
            pygame.draw.rect(surface, GOLD, (cx, box.centery - 22, 4, 44))
        draw_text(surface, f"{len(self.text)} / {MAX_NAME}", (box.right - 16, box.bottom - 14), 16, DIM,
                  bold=True, anchor="midright")
        if not tap_bar(self, surface, [(TOUCH_LINES["back"], pygame.K_ESCAPE),
                                       (TOUCH_LINES["continue"], pygame.K_RETURN)], y=VIRTUAL_H - 60, width=180):
            draw_text(surface, "TYPE a name     ENTER  continue     ESC  back",
                      (VIRTUAL_W // 2, VIRTUAL_H - 60), 20, DIM, bold=True)


# ================================================================== how to play
class PlayScene(Scene):
    """Every way to play, and the difficulty that applies to them."""

    music = "menu"

    def __init__(self, game):
        super().__init__(game)
        self.bg = Background(THEMES["neon"], seed=55)
        save = game.save
        label = DIFFICULTIES[save.difficulty]["label"]
        acts = len({lv.act for lv in game.levels})
        # ten rows between the title (y 150) and the footer lines (y 650 / 682)
        self.menu = Menu([
            MenuItem("CAMPAIGN", "campaign", hint=f"{len(game.levels)} levels, {acts} acts"),
            MenuItem("FINALES", "finales", hint=FINALE_LINES["menu"]),
            MenuItem("RACE THE BOT", "race", hint="or your own ghost"),
            MenuItem("MUTATORS", "mutators", hint="same levels, worse ideas"),
            MenuItem("PRACTICE", "practice", hint="learn a trap before it learns you"),
            MenuItem("DEATH GALLERY", "gallery", hint="your finest moments"),
            MenuItem("LEVEL PACKS", "packs", hint="other people's bad ideas"),
            MenuItem("STORY MODE", "story", enabled=False, hint="coming soon"),
            MenuItem(f"DIFFICULTY: {label}", "difficulty"),
            MenuItem("BACK", "back"),
        ], center=(VIRTUAL_W // 2, 410), spacing=44, width=560, size=30, align="split")

    def update(self, dt, events):
        super().update(dt, events)
        controls, audio = self.game.controls, self.game.audio
        action = self.menu.update(dt, controls, events, audio)
        if action == "campaign":
            self.game.scenes.switch(LevelSelectScene(self.game))
        elif action == "finales":
            self.game.scenes.switch(FinaleScene(self.game))
        elif action == "race":
            self.game.scenes.switch(RaceSelectScene(self.game))
        elif action == "gallery":
            self.game.scenes.switch(GalleryScene(self.game))
        elif action == "mutators":
            self.game.scenes.switch(MutatorScene(self.game))
        elif action == "practice":
            self.game.scenes.switch(PracticeScene(self.game))
        elif action == "packs":
            self.game.scenes.switch(PacksScene(self.game))
        elif action == "difficulty":
            self.game.scenes.switch(DifficultyScene(self.game, from_title=True))
        elif action == "back" or controls.consume("back"):
            audio.play("ui_back")
            self.game.scenes.switch(TitleScene(self.game))

    def draw(self, surface):
        self.bg.draw(surface, self.time * 14)
        dim(surface, 160)
        draw_text(surface, "HOW DO YOU WANT TO SUFFER?", (VIRTUAL_W // 2, 150), 50, PAPER, "display",
                  shadow=INK)
        self.menu.draw(surface)
        save = self.game.save
        done = sum(1 for lv in self.game.levels if save.level_stats(lv.number)["completed"])
        draw_text(surface, f"{done} of {len(self.game.levels)} levels cleared on "
                           f"{DIFFICULTIES[save.difficulty]['label']}",
                  (VIRTUAL_W // 2, VIRTUAL_H - 70), 20, MUTED)
        draw_text(surface, "ENTER  choose     ESC  back", (VIRTUAL_W // 2, VIRTUAL_H - 38), 18, DIM, bold=True)


# ================================================================== act title card
class ActCardScene(Scene):
    """Big title card between acts. Any key skips."""

    music = None
    touch_mode = "none"                 # a tap anywhere skips
    cursor = False

    def __init__(self, game, act, next_level):
        super().__init__(game)
        self.act = act
        self.next_level = next_level
        self.done = False

    def enter(self):
        super().enter()
        self.game.audio.play("rumble", 0.8)

    def update(self, dt, events):
        super().update(dt, events)
        if not self.done and (self.time > 4.2 or (self.time > 0.6 and any_key(events))):
            self.done = True                 # the fade keeps updating this card: start once
            # the card only ever opens an act's first level, so this is where an act run begins
            self.game.act_run = speedrun.start(self.game, self.act)
            self.game.start_level(self.next_level, card=False)

    def draw(self, surface):
        surface.fill((0, 0, 0))
        info = ACTS[self.act]
        t = self.time
        a = int(255 * min(1.0, t / 0.6, max(0.0, (4.2 - t) / 0.6)))
        cx, cy = VIRTUAL_W // 2, VIRTUAL_H // 2
        draw_text(surface, info["name"], (cx, cy - 90), 30, BLOOD, bold=True, alpha=a)
        draw_text(surface, info["title"], (cx, cy - 20), 96, PAPER, "display", alpha=a,
                  scale=1.0 + 0.02 * min(t, 3))
        draw_text(surface, info["tagline"], (cx, cy + 60), 26, MUTED, alpha=a)
        if self.game.save.difficulty == "brutal":
            draw_text(surface, "BRUTAL MODE  \u00b7  NO CHECKPOINTS  \u00b7  NO MERCY", (cx, cy + 120), 18, BLOOD,
                      bold=True, alpha=a)


# ================================================================== level select
class LevelSelectScene(Scene):
    """Levels grouped into acts. Left/right past the edge of an act flips to the next one."""

    music = "menu"

    def __init__(self, game, selected=None):
        super().__init__(game)
        self.bg = Background(THEMES["ruins"], seed=21)
        self.levels = game.levels
        number = selected or game.continue_level()
        self.act = self.levels[number - 1].act
        self.index = [d.number for d in self._act_levels()].index(number)
        self.anims = {}
        self.arrows = (pygame.Rect(30, 330, 60, 80), pygame.Rect(VIRTUAL_W - 90, 330, 60, 80))
        # where and how you die on each level: worked out once, the save can't change on this screen
        self.heat = {}
        for d in self.levels:
            stats = game.save.level_stats(d.number)
            top3 = sorted(stats["causes"].items(), key=lambda cause_n: -cause_n[1])[:3]
            suspects = "USUAL SUSPECTS: " + "  ·  ".join(
                f"{CAUSE_NAMES.get(c, c).upper()} {n}" for c, n in top3) if top3 else None
            record = None
            if stats["run"]:                 # your fastest clean run, and its medal against the bot's par
                won = ghosts.medal(stats["run"]["time"], ghosts.par(d.number, game.save.difficulty))
                record = f"CLEAN RUN {format_time(stats['run']['time'])}" + (f"  ·  {won}" if won else "")
            self.heat[d.number] = (heat_strip(stats["spots"], len(d.rows[0]), len(d.rows), 24), suspects, record)
        # the practice room for the first trap each level springs on you (P plays it)
        self.practice = {}
        for room_number, level_number in bonus.first_seen(self.levels).items():
            self.practice.setdefault(level_number, campaign.find(room_number))

    def _act_levels(self, act=None):
        return [d for d in self.levels if d.act == (act or self.act)]

    def _acts(self):
        return sorted({d.act for d in self.levels})

    def _practice_room(self, number):
        """The room the NEW HERE line offers (and P plays): an unlocked level you haven't died on yet."""
        if self.game.save.is_unlocked(number) and not self.heat[number][1]:
            return self.practice.get(number)
        return None

    def _layout(self):
        levels = self._act_levels()
        count = len(levels)
        if count == 1:
            return [pygame.Rect(VIRTUAL_W // 2 - 260, 170, 520, 360)]
        cols = 5 if count > 8 else 4
        card_w, card_h, gap = 210, 180, 26
        rows = (count + cols - 1) // cols
        total_w = cols * card_w + (cols - 1) * gap
        x0 = (VIRTUAL_W - total_w) // 2
        y0 = 160 if rows > 1 else 240
        return [pygame.Rect(x0 + (i % cols) * (card_w + gap), y0 + (i // cols) * (card_h + gap), card_w, card_h)
                for i in range(count)]

    def _switch_act(self, direction, audio):
        acts = self._acts()
        i = acts.index(self.act) + direction
        if 0 <= i < len(acts):
            self.act = acts[i]
            self.index = 0 if direction > 0 else len(self._act_levels()) - 1
            audio.play("ui_select")

    def update(self, dt, events):
        super().update(dt, events)
        controls, audio = self.game.controls, self.game.audio
        cards = self._layout()
        count = len(cards)
        cols = 5 if count > 8 else (4 if count > 1 else 1)
        old = (self.act, self.index)
        if controls.consume("left"):
            if self.index % cols == 0:
                self._switch_act(-1, audio)
            else:
                self.index -= 1
        if controls.consume("right"):
            if self.index % cols == cols - 1 or self.index == count - 1:
                self._switch_act(1, audio)
            else:
                self.index += 1
        if controls.consume("up") and self.index >= cols:
            self.index -= cols
        if controls.consume("down") and self.index + cols < count:
            self.index += cols
        cards = self._layout()
        for e in events:
            if e.type == pygame.MOUSEMOTION:
                for i, rect in enumerate(cards):
                    if rect.collidepoint(e.pos):
                        self.index = i
            elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                arrow = next((step for rect, step in zip(self.arrows, (-1, 1)) if rect.collidepoint(e.pos)), None)
                if arrow:                    # an arrow only changes act, even where a card sits under it
                    self._switch_act(arrow, audio)
                    cards = self._layout()
                    continue
                for i, rect in enumerate(cards):
                    if rect.collidepoint(e.pos):
                        self.index = i
                        self._choose(audio)
        if old != (self.act, self.index):
            audio.play("ui_move")
        number = self._act_levels()[self.index].number
        room = self._practice_room(number)
        if room and any(e.type == pygame.KEYDOWN and e.key == pygame.K_p for e in events):
            audio.play("ui_select")
            self.game.scenes.switch(SandboxScene(self.game, room.number, lambda: LevelSelectScene(self.game, number),
                                                 defn=room))
            return
        if controls.consume("confirm"):
            self._choose(audio)
        if controls.consume("back"):
            audio.play("ui_back")
            self.game.scenes.switch(TitleScene(self.game))
        for d in self._act_levels():
            key = d.number
            target = 1.0 if d.number == self._act_levels()[self.index].number else 0.0
            self.anims[key] = damp(self.anims.get(key, 0.0), target, 14, dt)

    def _choose(self, audio):
        number = self._act_levels()[self.index].number
        if self.game.save.is_unlocked(number):
            audio.play("ui_select")
            self.game.start_level(number)
        else:
            audio.play("bump")

    def draw(self, surface):
        self.bg.draw(surface, self.time * 15)
        dim(surface, 150)
        save = self.game.save
        info = ACTS[self.act]
        draw_text(surface, f"{info['name']}  \u00b7  {info['title']}", (VIRTUAL_W // 2, 70), 54, PAPER, "display",
                  shadow=INK)
        brutal = save.difficulty == "brutal"
        draw_text(surface, f"MODE: {DIFFICULTIES[save.difficulty]['label']}", (VIRTUAL_W // 2, 116), 18,
                  BLOOD if brutal else MUTED, bold=True)
        acts = self._acts()
        for i, rect in enumerate(self.arrows):
            if (i == 0 and self.act != acts[0]) or (i == 1 and self.act != acts[-1]):
                cx, cy = rect.center
                d = -1 if i == 0 else 1
                pygame.draw.polygon(surface, PAPER, [(cx - 14 * d, cy - 26), (cx + 16 * d, cy), (cx - 14 * d, cy + 26)])
        for i, (defn, r0) in enumerate(zip(self._act_levels(), self._layout())):
            number = defn.number
            theme = THEMES[defn.theme]
            a = self.anims.get(number, 0.0)
            r = r0.inflate(int(14 * a), int(14 * a)).move(0, int(-6 * a))
            unlocked = save.is_unlocked(number)
            stats = save.level_stats(number)
            panel(surface, r, fill=(24, 18, 32, 235) if unlocked else (14, 12, 18, 235),
                  border=(*theme["accent"], 200) if a > 0.5 else (255, 255, 255, 30), width=3 if a > 0.5 else 2)
            strip = pygame.Rect(r.x + 3, r.y + 3, r.w - 6, 10)
            pygame.draw.rect(surface, theme["accent"] if unlocked else DIM, strip,
                             border_top_left_radius=12, border_top_right_radius=12)
            if not unlocked:
                draw_lock(surface, (r.centerx, r.centery - 8), 38, DIM)
                draw_text(surface, "LOCKED", (r.centerx, r.bottom - 32), 20, DIM, bold=True)
                continue
            big = r.w > 400
            draw_text(surface, f"{number:02d}", (r.x + 18, r.y + 22), 96 if big else 54, PAPER, "display",
                      anchor="topleft")
            draw_text(surface, defn.name.upper(), (r.x + 18, r.y + (150 if big else 92)), 34 if big else 21,
                      theme["accent"], bold=True, anchor="topleft")
            draw_skull(surface, (r.x + 28, r.bottom - 30), 18)
            draw_text(surface, str(stats["deaths"]), (r.x + 44, r.bottom - 30), 20, PAPER, anchor="midleft")
            # where you die on this level, start to exit (bottom to top on the Climb), from every session
            bars = self.heat[number][0]
            most = max(bars)
            if most:
                heat = pygame.Rect(r.x + 14, r.bottom - 12, r.w - 28, 6)
                pygame.draw.rect(surface, (10, 8, 14), heat.inflate(4, 4), border_radius=4)
                bar_w = heat.w / len(bars)
                for b, deaths in enumerate(bars):
                    if deaths:
                        pygame.draw.rect(surface, lerp_colour(DARK_BLOOD, BLOOD, deaths / most),
                                         (heat.x + int(b * bar_w), heat.y, max(1, int(bar_w) - 1), heat.h))
            if stats["completed"] and stats["best_time"] is not None:
                draw_clock(surface, (r.x + 110, r.bottom - 30), 18, MUTED)
                draw_text(surface, format_time(stats["best_time"]), (r.x + 124, r.bottom - 30), 18, MUTED,
                          anchor="midleft")
            if stats["completed"] and stats["best_deaths"] is not None:
                letter, _ = rank_for_deaths(stats["best_deaths"])
                badge = pygame.Rect(0, 0, 44, 44)
                badge.topright = (r.right - 14, r.y + 24)
                pygame.draw.rect(surface, INK, badge, border_radius=10)
                pygame.draw.rect(surface, RANK_COLOURS[letter], badge, 3, border_radius=10)
                draw_text(surface, letter, badge.center, 30, RANK_COLOURS[letter], "display")

        defn = self._act_levels()[self.index]
        if save.is_unlocked(defn.number):
            draw_text(surface, f"\u201c{defn.tagline}\u201d", (VIRTUAL_W // 2, 596), 26, PAPER)
            record = self.heat[defn.number][2]
            caption = THEMES[defn.theme]["name"].upper() + (f"  ·  {record}" if record else "")
            draw_text(surface, caption, (VIRTUAL_W // 2, 630), 18, MUTED, bold=True)
            suspects = self.heat[defn.number][1]
            room = self._practice_room(defn.number)
            if suspects:
                draw_text(surface, suspects, (VIRTUAL_W // 2, 660), 17, MUTED, bold=True)
            elif room and self.game.controls.touch.active:
                tap_button(self, surface, pygame.Rect(VIRTUAL_W // 2 - 300, 646, 600, 46),
                           TOUCH_LINES["practice"].format(trap=room.name.upper()), pygame.K_p)
            elif room:
                draw_text(surface, PRACTICE_HINT.format(trap=room.name.upper()), (VIRTUAL_W // 2, 660), 17, GOLD,
                          bold=True)
        else:
            draw_text(surface, "Beat the previous level to unlock. Good luck with that.", (VIRTUAL_W // 2, 606),
                      24, MUTED)
        if not self.taps:                                  # a phone's practice button sits where the keys were
            draw_text(surface, "ARROWS / MOUSE  select     LEFT / RIGHT past the edge  change act     ENTER  play"
                               "     ESC  back", (VIRTUAL_W // 2, VIRTUAL_H - 30), 17, DIM, bold=True)


# ================================================================== settings
class SettingsScene(Scene):
    overlay = True

    def __init__(self, game):
        super().__init__(game)
        s = game.save
        self.confirm_reset = 0

        def setter(key, after=None):
            def _set(value):
                s.set_setting(key, value)
                if after:
                    after(value)
            return _set

        self.menu = Menu([
            MenuItem("Master volume", kind="slider", get=lambda: s.settings["master_volume"],
                     set=setter("master_volume", lambda v: game.audio.update_volumes())),
            MenuItem("Music volume", kind="slider", get=lambda: s.settings["music_volume"],
                     set=setter("music_volume", lambda v: game.audio.update_volumes())),
            MenuItem("Sound effects", kind="slider", get=lambda: s.settings["sfx_volume"],
                     set=setter("sfx_volume", lambda v: game.audio.play("ui_move"))),
            MenuItem("Screen shake", kind="slider", get=lambda: s.settings["screen_shake"],
                     set=setter("screen_shake")),
            MenuItem("Fullscreen", kind="toggle", get=lambda: s.settings["fullscreen"],
                     set=setter("fullscreen", game.set_fullscreen)),
            MenuItem("Speedrun timer", kind="toggle", get=lambda: s.settings["show_timer"],
                     set=setter("show_timer")),
            MenuItem("Death markers", kind="toggle", get=lambda: s.settings["death_markers"],
                     set=setter("death_markers")),
            MenuItem("Film grain", kind="toggle", get=lambda: s.settings["film_grain"],
                     set=setter("film_grain")),
            MenuItem("Streamer mode (big stats)", kind="toggle", get=lambda: s.settings["streamer_mode"],
                     set=setter("streamer_mode")),
            MenuItem("Accessibility", "access", hint="keys, colours, text size"),
            MenuItem("Coward Mode", "coward", hint=self._coward_hint()),
            MenuItem("Reset all progress", "reset", hint="careful"),
            MenuItem("Back", "back"),
        ], center=(VIRTUAL_W // 2, VIRTUAL_H // 2 + 36), spacing=44, width=720, size=27, align="split")

    def _coward_hint(self):
        return "ON. We noticed." if director.assists(self.game.save.settings, "brutal") else "for the weak"

    def enter(self):
        super().enter()
        coward = next(it for it in self.menu.items if it.action == "coward")
        coward.hint = self._coward_hint()          # back from the Coward Mode screen

    def update(self, dt, events):
        super().update(dt, events)
        controls, audio = self.game.controls, self.game.audio
        action = self.menu.update(dt, controls, events, audio)
        reset_item = next(it for it in self.menu.items if it.action == "reset")
        if self.menu.current.action != "reset":
            self.confirm_reset = 0
            reset_item.label = "Reset all progress"
        if action == "reset":
            self.confirm_reset += 1
            if self.confirm_reset == 1:
                reset_item.label = "Really? Press again to wipe everything"
            else:
                self.game.save.reset_progress()
                self.game.markers.clear()
                reset_item.label = "Progress wiped. Fresh suffering awaits."
                audio.play("sad")
        if action == "coward":
            self.game.scenes.push(CowardScene(self.game))
            return
        if action == "access":
            self.game.scenes.push(AccessibilityScene(self.game))
            return
        if action == "back" or controls.consume("back") or controls.consume("pause"):
            audio.play("ui_back")
            self.game.save.save()
            self.game.scenes.pop()

    def draw(self, surface):
        dim(surface, 225, NIGHT)
        box = pygame.Rect(0, 0, 800, 590)
        box.midtop = (VIRTUAL_W // 2, 108)
        panel(surface, box, fill=(16, 12, 24, 240))
        draw_text(surface, "SETTINGS", (VIRTUAL_W // 2, 62), 58, PAPER, "display", shadow=INK)
        self.menu.draw(surface)


class AccessibilityScene(Scene):
    """Settings > Accessibility: your own keys, shape cues where colour was the only tell, bigger
    narrator text, and holding jump to keep hopping. Nothing here changes how hard a level is."""

    overlay = True

    def __init__(self, game):
        super().__init__(game)
        s = game.save
        self.listening = None                # the action waiting for a key press
        self.note = None
        items = [
            MenuItem("Hold jump to keep hopping", kind="toggle", get=lambda: s.settings["auto_hop"],
                     set=lambda v: s.set_setting("auto_hop", v)),
            MenuItem("Colour-blind cues", kind="toggle", get=lambda: s.settings.get("colorblind") is True,
                     set=lambda v: s.set_setting("colorblind", v)),
            MenuItem("Narrator text size", "text"),
        ]
        items += [MenuItem(KEY_LABELS[action], f"key:{action}") for action in REBINDABLE]
        items += [MenuItem("Reset keys", "reset_keys"), MenuItem("Back", "back")]
        self.menu = Menu(items, center=(VIRTUAL_W // 2, VIRTUAL_H // 2 + 36), spacing=46, width=720, size=27,
                         align="split")
        self._show_values()

    def _keymap(self):
        return getattr(self.game.controls, "keymap", KEYMAP)

    def _show_values(self):
        keymap = self._keymap()
        for item in self.menu.items:
            if item.action == "text":
                item.hint = f"{int(text_scale(self.game.save.settings) * 100)}%"
            elif item.action and item.action.startswith("key:"):
                action = item.action[4:]
                item.hint = ("press a key..." if action == self.listening
                             else " / ".join(dict.fromkeys(key_name(k) for k in keymap[action])) or "No key")

    def _bind(self, action, key):
        """Give `action` this key, unless the game owns it or another action already uses it
        (for the actions menus read, that includes the fixed menu keys)."""
        keymap = self._keymap()
        if key in RESERVED:
            return ACCESS_LINES["reserved"]
        if not real_key(key):
            return ACCESS_LINES["unknown"]
        rivals = REBINDABLE + (("up", "down", "confirm") if action in MENU_ACTIONS else ())
        taken = next((a for a in rivals if a != action and key in keymap[a]), None)
        if taken:
            return ACCESS_LINES["taken"].format(key=key_name(key), action=KEY_LABELS[taken].lower())
        keys = self.game.save.settings.get("keys")
        keys = dict(keys) if isinstance(keys, dict) else {}                 # a hand-edited save can hold anything
        keys[action] = key
        self._save_keys(keys)
        return None

    def _save_keys(self, keys):
        self.game.save.set_setting("keys", keys)                 # a new dict, never edited in place
        self.game.controls.keymap = keymap_with(keys)

    def update(self, dt, events):
        super().update(dt, events)
        controls, audio = self.game.controls, self.game.audio
        if self.note:
            self.note[1] -= dt
            if self.note[1] <= 0:
                self.note = None
        if self.listening:
            for e in events:
                # ESC, a pad button or a click cancels: nobody gets stuck here without a keyboard
                if e.type in (pygame.JOYBUTTONDOWN, pygame.MOUSEBUTTONDOWN) or (
                        e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE):
                    audio.play("ui_back")
                    self.note = None
                elif e.type == pygame.KEYDOWN:
                    problem = self._bind(self.listening, e.key)
                    audio.play("bump" if problem else "ui_select")
                    self.note = [problem, 3.0, BLOOD] if problem else None
                else:
                    continue
                self.listening = None
                controls.pressed.clear()                           # the key was for binding, not for menus
                self._show_values()
                break
            if self.listening and controls.consume("back"):        # a phone's corner BACK
                audio.play("ui_back")
                self.listening, self.note = None, None
                self._show_values()
            return
        action = self.menu.update(dt, controls, events, audio)
        current = self.menu.current.action
        step = (1 if controls.consume("right") else 0) - (1 if controls.consume("left") else 0)
        if action == "text" or (current == "text" and step):
            settings = self.game.save.settings
            i = TEXT_SCALES.index(text_scale(settings))
            self.game.save.set_setting("text_scale", TEXT_SCALES[(i + (step or 1)) % len(TEXT_SCALES)])
            self._show_values()
            if step:
                audio.play("ui_move")                              # ENTER already clicked; LEFT / RIGHT didn't
        elif action and action.startswith("key:"):
            self.listening = action[4:]
            ask = (TOUCH_LINES if controls.touch.active else ACCESS_LINES)["listening"]
            self.note = [ask.format(action=KEY_LABELS[self.listening].lower()), 30.0, GOLD]
            self._show_values()
        elif action == "reset_keys":
            self._save_keys({})
            self.note = [ACCESS_LINES["reset"], 3.0, GOLD]
            self._show_values()
        if action == "back" or (not self.listening and (controls.consume("back") or controls.consume("pause"))):
            audio.play("ui_back")
            self.game.save.save()
            self.game.scenes.pop()

    def draw(self, surface):
        dim(surface, 225, NIGHT)
        box = pygame.Rect(0, 0, 800, 590)
        box.midtop = (VIRTUAL_W // 2, 108)
        panel(surface, box, fill=(16, 12, 24, 240))
        draw_text(surface, "ACCESSIBILITY", (VIRTUAL_W // 2, 62), 58, PAPER, "display", shadow=INK)
        self.menu.draw(surface)
        if self.note:
            draw_text(surface, self.note[0], (VIRTUAL_W // 2, VIRTUAL_H - 38), 18, self.note[2], bold=True)


@functools.lru_cache(maxsize=256)                       # the subtitle and taunt ask every frame
def fit_size(text, size, kind, max_width, bold=False):
    """The biggest size up to `size` at which `text` fits in max_width: big text, never cut off."""
    while size > 16 and font(size, kind, bold).size(text)[0] > max_width:
        size -= 2
    return size


@functools.lru_cache(maxsize=256)
def clip_text(text, size, max_width, kind="body", bold=True):
    """Text someone typed (a pack, author or level name), cut short with "..." to fit max_width."""
    face = font(size, kind, bold)
    if face.size(text)[0] <= max_width:
        return text
    while text and face.size(text + "...")[0] > max_width:
        text = text[:-1]
    return text.rstrip() + "..."


def text_scale(settings):
    """The narrator's text size (a hand-edited save that broke it reads as normal size)."""
    scale = settings.get("text_scale")
    return scale if type(scale) in (int, float) and scale in TEXT_SCALES else TEXT_SCALES[0]


class CowardScene(Scene):
    """Settings > Coward Mode. Only the level gets easier; the narrator gets meaner."""

    overlay = True

    def __init__(self, game):
        super().__init__(game)
        s = game.save
        self.menu = Menu([
            MenuItem("Game speed", "speed"),
            MenuItem("Shields per attempt", "shields"),
            MenuItem("Checkpoints on Brutal", kind="toggle", get=lambda: s.settings.get("assist_checkpoints") is True,
                     set=lambda v: s.set_setting("assist_checkpoints", v)),
            MenuItem("Back", "back"),
        ], center=(VIRTUAL_W // 2, VIRTUAL_H // 2 + 40), spacing=48, width=720, size=27, align="split")
        self._show_values()

    CYCLES = {"speed": ("assist_speed", COWARD_SPEEDS), "shields": ("assist_shields", COWARD_SHIELDS)}

    def _show_values(self):
        assist = director.assists(self.game.save.settings, "brutal") or {"speed": COWARD_SPEEDS[0],
                                                                         "shields": COWARD_SHIELDS[0]}
        self.menu.items[0].hint = f"{int(round(assist['speed'] * 100))}%"
        self.menu.items[1].hint = str(assist["shields"])

    def _cycle(self, key, options, step=1):
        current = self.game.save.settings.get(key)
        i = options.index(current) if current in options else 0
        self.game.save.set_setting(key, options[(i + step) % len(options)])
        self._show_values()

    def update(self, dt, events):
        super().update(dt, events)
        controls, audio = self.game.controls, self.game.audio
        action = self.menu.update(dt, controls, events, audio)
        if action in self.CYCLES:                          # ENTER (or a click) steps forward...
            self._cycle(*self.CYCLES[action])
        cycle = self.CYCLES.get(self.menu.current.action)
        if cycle:                                          # ...and LEFT / RIGHT step either way, like a slider
            step = (1 if controls.consume("right") else 0) - (1 if controls.consume("left") else 0)
            if step:
                self._cycle(*cycle, step)
                audio.play("ui_move")
        if action == "back" or controls.consume("back") or controls.consume("pause"):
            audio.play("ui_back")
            self.game.save.save()
            self.game.scenes.pop()

    def draw(self, surface):
        dim(surface, 225, NIGHT)
        box = pygame.Rect(0, 0, 800, 300)
        box.midtop = (VIRTUAL_W // 2, 236)
        panel(surface, box, fill=(16, 12, 24, 240))
        draw_text(surface, "COWARD MODE", (VIRTUAL_W // 2, 190), 58, PAPER, "display", shadow=INK)
        draw_text(surface, COWARD_SUBTITLE, (VIRTUAL_W // 2, 272), 18, MUTED, bold=True)
        self.menu.draw(surface)
        draw_text(surface, "ENTER  change     ESC  back", (VIRTUAL_W // 2, VIRTUAL_H - 38), 18, DIM, bold=True)


# ================================================================== credits / ending
class CreditsScene(Scene):
    music = "menu"

    def __init__(self, game, ending=False):
        super().__init__(game)
        self.ending = ending
        self.bg = Background(THEMES["abyss"], seed=77)
        self.embers = AmbientField(VIRTUAL_W, VIRTUAL_H, (255, 120, 80), count=60, seed=4)
        save = game.save.data
        lines = []
        if ending and game.save.difficulty == "brutal":
            lines += [("YOU BEAT BRUTAL.", 64, BLOOD, "display"), ("", 30, PAPER, "body"),
                      ("That was not supposed to be possible.", 28, PAPER, "body"),
                      ("Go show your chat. They won't believe you.", 28, MUTED, "body"), ("", 60, PAPER, "body")]
        elif ending:
            lines += [("YOU ACTUALLY DID IT.", 64, PAPER, "display"), ("", 30, PAPER, "body"),
                      ("On Normal.", 28, MUTED, "body"),
                      ("Now try Brutal. Unless you're scared.", 28, BLOOD, "body"), ("", 60, PAPER, "body")]
        lines += [
            (f"Lifetime deaths: {save['total_deaths']}", 34, BLOOD, "display"),
            (f"Lifetime time spent suffering: {format_time(save['total_time'])}", 26, PAPER, "body"),
            ("", 70, PAPER, "body"),
            (GAME_TITLE, 60, PAPER, "display"), (GAME_SUBTITLE, 24, BLOOD, "body"), ("", 50, PAPER, "body"),
            ("A GAME BY", 20, MUTED, "body"), (DEVELOPER_NAME, 44, PAPER, "display"),
            (f"aka {STUDIO_NAME}", 24, BLOOD, "body"), ("", 30, PAPER, "body"),
            ("GAME DESIGN, CODE, ART & SOUND", 20, MUTED, "body"), (DEVELOPER_NAME, 34, PAPER, "display"),
            ("", 30, PAPER, "body"),
            ("BUILT WITH", 20, MUTED, "body"), ("Python  +  Pygame  +  numpy", 30, PAPER, "body"),
            ("", 30, PAPER, "body"),
            ("ART & AUDIO", 20, MUTED, "body"), ("100% procedurally generated at startup", 30, PAPER, "body"),
            ("No image files were loaded. Some were drawn, then ignored.", 24, MUTED, "body"),
            ("", 30, PAPER, "body"),
            ("LEVEL DESIGN", 20, MUTED, "body"), ("Pure, distilled spite", 30, PAPER, "body"),
            ("", 30, PAPER, "body"),
            ("QUALITY ASSURANCE", 20, MUTED, "body"),
            ("An automated solver that beat every level so you can't say it's impossible", 24, PAPER, "body"),
            ("", 30, PAPER, "body"),
            ("AWARDS", 20, MUTED, "body"),
            (f"{achievements.progress(game.save, len(game.levels))[0]} of "
             f"{len(achievements.ACHIEVEMENTS)} badges of suffering collected", 28, GOLD, "body"),
            ("", 30, PAPER, "body"),
            ("SPECIAL THANKS", 20, MUTED, "body"), ("You. For not quitting. Yet.", 30, PAPER, "body"),
            ("", 120, PAPER, "body"),
            ("THE END?", 70, BLOOD, "display"),
        ]
        self.lines = lines
        self.scroll = -VIRTUAL_H * 0.9
        self.height = sum(size + 18 for _, size, _, _ in lines)

    def update(self, dt, events):
        super().update(dt, events)
        self.embers.update(dt)
        controls = self.game.controls
        speed = 200 if (controls.held("confirm") or controls.held("jump")) else 60
        self.scroll += dt * speed
        done = self.scroll > self.height - VIRTUAL_H * 0.45
        if controls.consume("back") or (done and any_key(events)):
            self.game.audio.play("ui_back")
            self.game.scenes.switch(TitleScene(self.game))
        self.scroll = min(self.scroll, self.height - VIRTUAL_H * 0.45)

    def draw(self, surface):
        self.bg.draw(surface, self.time * 10)
        self.embers.draw(surface, self.time * 10)
        dim(surface, 140)
        y = -self.scroll
        for text, size, colour, kind in self.lines:
            if text and -80 < y < VIRTUAL_H + 80:
                draw_text(surface, text, (VIRTUAL_W // 2, y), size, colour, kind, anchor="midtop")
            y += size + 18
        if self.game.vignette:
            surface.blit(self.game.vignette, (0, 0))
        draw_text(surface, "hold SPACE to speed up   |   ESC to leave", (VIRTUAL_W // 2, VIRTUAL_H - 26), 16, DIM)


# ================================================================== gameplay
class GameScene(Scene):
    cursor = False
    tracked = True               # counts quits and writes telemetry (races don't; autoplay never does)
    result = None                # a race's results card

    autoplay_label = "AUTOPLAY (ESC to stop)"

    def __init__(self, game, number, demo=None, difficulty=None, defn=None, mutators=frozenset()):
        super().__init__(game)
        self.number = number
        # demo = the solver's recorded actions (autoplay), turned into one input per physics step
        self.demo = list(ghosts.steps(demo)) if demo is not None else None
        self.demo_step = 0
        self.defn = defn or game.levels[number - 1]          # defn: a practice room, not a campaign level
        # finales, practice rooms and players' levels go by name, not number
        self.tag = (None if number <= len(game.levels) else "CUSTOM" if number >= packs.CUSTOM
                    else "PRACTICE" if number >= bonus.FIRST_ROOM else "FINALE")
        self.mutators = frozenset(mutators)
        self.mirror = "mirror" in self.mutators              # left is right: input and picture flipped
        self.one_life = "one_hit" in self.mutators           # a death sends you back to the start, clock too
        self.music = self.defn.music
        self.difficulty = difficulty or game.save.difficulty
        # paid the narrator to keep quiet: lasts for this level, restarts included, until you play another
        key = (self.difficulty, number)
        if self.tracked and game.bribed != key:
            game.bribed = None
        self.bribed = game.bribed == key
        self.assist = self._assists()        # Coward Mode, or None
        self.tools = self._tools()           # unlocked movement tools in play (usually none)
        self._new_world()
        self.theme = self.renderer.theme
        self.camera = Camera(self.world.width, self.world.height)
        self.camera.snap(self.world.player.centerx, self.world.player.bottom)
        self.particles = ParticleSystem()
        self.canvas = pygame.Surface((VIRTUAL_W, VIRTUAL_H)).convert()
        self.markers = game.markers.setdefault((self.difficulty, number), [])

        self.accumulator = 0.0
        self.hitstop = 0.0
        self.dead_timer = 0.0
        self.win_timer = 0.0
        self.flash = 0.0
        self.flash_colour = WHITE
        self.level_time = 0.0
        self.deaths = 0
        self.death_bump = 0.0
        self.jump_queued = False
        self.dash_queued = False
        self.toasts = []             # achievements that just landed
        self.intro = 0.0
        self.taunt = None            # [text, timer]
        self.last_taunt = None
        self.subtitle = None         # [text, timer, duration]
        self.say_tick = 0.0
        self.paused = False
        bribe = BRIBE_LINES["offer"].format(cost=PAYOUT["bribe"], currency=CURRENCY)
        self.pause_menu = Menu([MenuItem("RESUME", "resume"), MenuItem("RESTART LEVEL", "restart"),
                                MenuItem("SETTINGS", "settings"), MenuItem(self._hitbox_label(), "hitboxes"),
                                MenuItem(bribe, "bribe"), MenuItem("LEVEL SELECT", "levels"),
                                MenuItem("MAIN MENU", "menu")],
                               center=(VIRTUAL_W // 2, VIRTUAL_H // 2 + 90), spacing=52, width=520, size=34)
        self.complete = None
        stats = self._stats()
        # the Director goes easier on a level you keep rage-quitting (never on Brutal)
        self.ease = director.ease(stats["quits"], self.difficulty, self.assist is not None)
        # the narrator remembers how badly this level went last time - unless it's letting up
        history = stats["deaths"]
        line = None
        if self.ease["jab"]:
            line = next((text.format(n=history) for limit, text in RETURN_LINES if history >= limit), None)
        if self.ease["offer_coward"] and demo is None and number not in game.coward_offered:
            game.coward_offered.add(number)       # once per level per session
            line = COWARD_OFFER_LINE
        if line or self.defn.intro:
            self._say(line or self.defn.intro, 3.2, delay=0.9)
        self._log("start")

    # ------------------------------------------------------------ the world, and coward mode
    def _stats(self):
        """This level's saved stats (a sandbox playing a practice room has none)."""
        return self.game.save.level_stats(self.number)

    def _assists(self):
        return director.assists(self.game.save.settings, self.difficulty)

    def _tools(self):
        """The tools this attempt is played with. Autoplay's run was solved without them."""
        return frozenset() if self.demo is not None else achievements.tools_on(self.game.save)

    @staticmethod
    def _world_assist(assist):
        """The part of Coward Mode the World itself is built with (speed is the scene's)."""
        return (assist["shields"], assist["checkpoints"]) if assist else (0, False)

    def _new_world(self):
        """A fresh World for this level, Coward Mode applied, and what's drawn from it."""
        revealed = self.renderer.revealed if hasattr(self, "renderer") else set()   # hints last the visit
        self.world = World(self.defn, self.difficulty, assist=self.assist, tools=self.tools)
        self.world.player.skin = cosmetics.equipped(self.game.save)   # looks only
        self.renderer = WorldRenderer(self.world)
        self.renderer.set_heat(self._stats()["spots"])
        self.renderer.revealed = revealed
        if "dark" in self.mutators:                          # lights out: drawing only, the World never knows
            self.renderer.force_dark = True
            self.renderer.dark_amount = 1.0
        # every physics step's input since the last (re)spawn: a replayable proof of this attempt
        self.run = bytearray()
        self.run_spawn = None        # checkpoint the attempt started from (None = level start)
        self.run_assisted = False    # Coward Mode was on at some point during this attempt

    def _refresh_assist(self):
        """Back from Settings: a new game speed applies at once, but shields or Brutal checkpoints
        need a new World, so the attempt starts over."""
        assist = self._assists()
        rebuild = self._world_assist(assist) != self._world_assist(self.assist)
        self.assist = assist
        if assist and self.game.act_run is not None:       # Coward Mode doesn't get splits
            self.game.act_run.cancel()
            self.game.act_run = None
        if rebuild and self.world.state != "won":
            self._new_world()
            self.camera.snap(self.world.player.centerx, self.world.player.bottom)
            self._say(COWARD_RESTART_LINE, 2.6)

    def _hitbox_label(self):
        return f"HITBOXES: {'ON' if self.game.save.settings.get('show_hitboxes') else 'OFF'}"

    # ------------------------------------------------------------ helpers
    def _log(self, event, **data):
        if self.tracked and self.demo is None:
            self.game.telemetry.log(event, level=self.number, mode=self.difficulty, **data)

    def leave(self, next_scene):
        """Leaving a level unfinished after dying on it is a (rage) quit. Retrying it isn't.
        An act run only survives going straight on to its next level."""
        if not self.tracked or self.demo is not None:
            return
        run = self.game.act_run
        if run is not None and not (self.world.state == "won" and isinstance(next_scene, GameScene)
                                    and next_scene.number == run.next_level):
            run.cancel()
            self.game.act_run = None
        if self.world.state == "won":
            return
        retry = isinstance(next_scene, GameScene) and next_scene.number == self.number
        reason = "retry" if retry else ("closed" if next_scene is None else "quit")
        if reason != "retry" and self.deaths:
            self.game.save.record_quit(self.number)
        self._log("leave", reason=reason, deaths=self.deaths, time=round(self.level_time, 2))

    def _say(self, text, duration=2.6, delay=0.0):
        if self.bribed:
            return                           # paid for silence: no narrator lines at all
        self.subtitle = [text, -delay, duration]

    def _taunt_for(self, cause, total_deaths, x, y, here):
        stats = self._stats()
        line = director.pick_taunt(
            random, cause, self.difficulty, total_deaths,
            session_here=here, saved_here=director.count_near(stats["spots"], x, y),
            cause_here=stats["causes"].get(cause, 0), name=self.game.save.player_name, last=self.last_taunt,
            coward=self.assist is not None)
        self.last_taunt = line
        return line

    def _reveal_trolls(self, x, y, here):
        """Third death on the same spot this session (Normal only): the narrator marks the troll
        tiles near it. Looks only - the traps themselves don't change. True if it marked new ones."""
        if here < 3 or self.difficulty == "brutal":
            return False
        new = director.troll_targets(self.world.rows, x, y) - self.renderer.revealed
        self.renderer.revealed |= new
        return bool(new)

    def _restart_from_checkpoint(self, count_death=True):
        if self.world.state == "play" and count_death:
            self.world.kill("restart")
            self._process_world_events()
            self.dead_timer = 0.25

    # ------------------------------------------------------------ world events -> juice
    def _process_world_events(self):
        audio = self.game.audio
        p = self.world.player
        for name, d in self.world.events:
            if name == "jump":
                audio.play("jump", 0.8, pitch_jitter=True)
                self.particles.dust(d["x"], d["y"], PAPER, 6)
            elif name == "dash":
                audio.play("swoop", 0.5)
                self.particles.dust(d["x"], d["y"], PAPER, 10)
            elif name == "land":
                speed = d["speed"]
                if speed > 250:
                    audio.play("land", clamp(speed / 1000, 0.3, 1.0))
                    self.particles.dust(d["x"], d["y"], PAPER, int(4 + speed / 120))
            elif name == "death":
                self._on_death(d)
            elif name == "crumble_start":
                audio.play("crumble", 0.35)
                self.particles.dust(d["x"], d["y"], self.theme["block_top"], 5)
            elif name == "crumble":
                audio.play("crumble", 0.8)
                self.particles.debris(d["rect"], self.theme["block"], 10)
            elif name == "spike_pop":
                audio.play("pop")
                self.particles.sparks(d["x"], d["y"], PAPER, 8)
            elif name == "reveal":
                audio.play("reveal")
                self.particles.sparks(d["x"], d["y"], GOLD, 14)
            elif name == "bump":
                audio.play("bump", 0.8)
            elif name == "spring":
                audio.play("spring")
                self.particles.dust(d["x"], d["y"], PAPER, 10)
                self.camera.add_trauma(0.15)
            elif name == "checkpoint":
                audio.play("checkpoint")
                self.particles.sparks(d["x"], d["y"], GOLD, 24)
                self._say(CHECKPOINT_LINE, 2.2)
            elif name == "fake_checkpoint":                  # it looks and sounds the part. Then:
                audio.play("checkpoint")
                self.particles.sparks(d["x"], d["y"], GOLD, 24)
                self._say(FAKE_CHECKPOINT_LINE, 2.4)
            elif name == "win":
                audio.play("win")
                self.particles.sparks(d["x"], d["y"], self.theme["accent"], 40)
                self.particles.sparks(d["x"], d["y"], GOLD, 30)
                self.flash, self.flash_colour = 0.5, WHITE
                self._on_win()
            elif name == "fake_door":
                audio.play("sad", 0.9)
                self.particles.sparks(d["x"], d["y"], EMBER, 40)
                self.particles.burst(d["x"], d["y"], 30, [(40, 30, 50), (80, 60, 90)], speed=(100, 400),
                                     life=(0.4, 0.9), size=(3, 7), square=True)
            elif name == "door_hop":
                audio.play("troll")
                self.particles.dust(d["x"], d["y"], PAPER, 12)
            elif name == "door_land":
                self.particles.dust(d["x"], d["y"], PAPER, 14)
                self.camera.add_trauma(0.12)
            elif name == "drop":
                audio.play("rumble", 0.5)
            elif name == "slam":
                audio.play("slam", 0.8)
                self.camera.add_trauma(0.4)
                self.particles.dust(d["x"], d["y"], self.theme["block_top"], 18)
            elif name == "arrow_fire":
                audio.play("arrow")
            elif name == "arrow_hit":
                self.particles.sparks(d["x"], d["y"], PAPER, 8)
            elif name == "saw_on":
                audio.play("saw_on")
            elif name == "say":
                self._say(d["text"], d["duration"])
            elif name == "shake":
                self.camera.add_trauma(d["amount"])
            elif name == "sound":
                audio.play(d["name"])
            elif name == "reverse":
                audio.play("reverse")
                self.flash, self.flash_colour = 0.25, (140, 60, 255)
            elif name == "dark":
                audio.play("dark")
            elif name == "appear":
                audio.play("pop")
            elif name == "stomp":
                audio.play("stomp")
                self.particles.burst(d["x"], d["y"], 16, [(120, 200, 90), PAPER], speed=(80, 260),
                                     life=(0.3, 0.7), size=(2, 5), square=True)
                self.camera.add_trauma(0.15)
            elif name == "orb":
                audio.play("orb", 0.6)
            elif name == "cannon":
                audio.play("cannon", 0.7)
                self.camera.add_trauma(0.08)
                self.particles.dust(d["x"], d["y"], (120, 120, 130), 6)
            elif name == "laser":
                audio.play("laser", 0.6)
            elif name == "flip":
                audio.play("flip", 0.35)
            elif name == "swoop":
                audio.play("swoop", 0.6)
            elif name == "key":
                audio.play("checkpoint")
                self.particles.sparks(d["x"], d["y"], GOLD, 30)
                self._say(KEY_LINE, 2.4)
            elif name == "echo":
                audio.play("reverse")
                self.flash, self.flash_colour = 0.3, (120, 40, 200)
                self._say(ECHO_LINE, 2.6)
            elif name == "respawn":
                self.particles.burst(d["x"], d["y"], 18, [PLAYER_BODY, self.theme["accent"]], speed=(40, 160),
                                     life=(0.2, 0.5), size=(2, 4), gravity=-100, drag=3)
            elif name == "shield":
                audio.play("bump")
                self.flash, self.flash_colour = 0.3, GOLD
                self.particles.sparks(d["x"], d["y"], GOLD, 20)
                self.camera.add_trauma(0.2)
                self._say(SHIELD_LINE.format(n=d["left"]), 2.0)
        self.world.events.clear()

    def _on_death(self, d):
        audio, save = self.game.audio, self.game.save
        audio.play("death")
        audio.play("splat", 0.8)
        self.hitstop = HITSTOP_TIME
        self.camera.add_trauma(0.65)
        self.flash, self.flash_colour = 0.35, BLOOD
        x, y = d["x"], d["y"]
        vx, vy = d["vx"] * 0.3, min(d["vy"], 0) * 0.3
        self.particles.burst(x, y, 16, [PLAYER_BODY, (222, 214, 200), PLAYER_SCARF], speed=(150, 420),
                             life=(0.6, 1.2), size=(3, 6), gravity=1500, drag=0.4, square=True, up_bias=200)
        self.particles.burst(x, y, 40, [BLOOD, (170, 20, 40), (240, 60, 70)], speed=(120, 520), life=(0.5, 1.4),
                             size=(2, 4.5), gravity=1300, drag=0.3, stain=True, up_bias=150)
        for p in self.particles.particles[-56:]:
            p.vx += vx
            p.vy += vy
        self.markers.append((int(x), int(y)))
        if len(self.markers) > MAX_DEATH_MARKERS:
            self.markers.pop(0)
        self.deaths += 1
        self.death_bump = 1.0
        if self.one_life:
            self.world.checkpoint_spawn = None       # one life: back to the very start
        total = self._record_death(d, x, y)
        # how many times have we died on this exact spot this session (this one included)?
        here = sum(1 for mx, my in self.markers if abs(mx - x) < 60 and abs(my - y) < 60)
        if self._reveal_trolls(x, min(y, self.world.height - 1), here):
            self.taunt = None if self.bribed else [random.choice(TROLL_REVEAL_LINES), 0.0]
        else:
            self.taunt = None if self.bribed else [self._taunt_for(d["cause"], total, x, y, here), 0.0]
        self._check_achievements()
        self.dead_timer = self.world.diff["respawn"] * self.ease["respawn"]

    def _record_death(self, d, x, y):
        """Everything a death writes down: stats, spite, telemetry, the death gallery.
        Returns lifetime deaths. (A sandbox writes nothing.)"""
        save = self.game.save
        # falls end below the map; remember them on its bottom row, where you can see them
        total = save.record_death(self.number, d["cause"], x, min(y, self.world.height - 1))
        self.renderer.set_heat(save.level_stats(self.number)["spots"])
        coin = death_payout(self.game.session_death_spite)
        if coin:
            self.game.session_death_spite += coin
            save.add_spite(coin)
        self._log("death", cause=d["cause"], x=int(x), y=int(y), t=round(self.level_time, 2), attempt=self.deaths,
                  spite=coin)
        if self.tracked and self.demo is None and not self.run_assisted and d["cause"] != "restart":
            clip = {"level": self.number, "mode": self.difficulty, "cause": d["cause"],
                    "spawn": list(self.run_spawn) if self.run_spawn else None,
                    "code": ghosts.encode(self.run), "date": today()}
            if self.tools:
                clip["tools"] = sorted(self.tools)           # it only replays with the same legs
            save.add_death_clip(clip)
        self.game.session_deaths += 1
        return total

    def _on_win(self):
        self.win_timer = 0.9
        self.complete_data = self._record_win()
        self._check_achievements()

    def _record_win(self):
        """Everything a clear writes down - progress, spite, a proven clean run, act splits.
        Returns what the results card shows. (A sandbox writes nothing.)"""
        save = self.game.save
        stats = save.level_stats(self.number)
        first_clear = not stats["completed"]
        prev_best_deaths = stats["best_deaths"]
        new_time, new_deaths = save.record_clear(self.number, self.level_time, self.deaths, bests=not self.tools)
        letter, comment = rank_for_deaths(self.deaths)
        # a clear with tools pays for progress only: "best deaths 0 already" switches the low-death bonuses off
        lines = clear_payout(self.deaths, first_clear, new_time, self._act_finished(),
                             brutal=self.difficulty == "brutal",
                             prev_best_deaths=0 if self.tools else prev_best_deaths)
        earned = total_of(lines)
        if earned:
            save.add_spite(earned)
            save.save()
        self._log("clear", time=round(self.level_time, 3), deaths=self.deaths, earned=earned)
        return {"time": self.level_time, "deaths": self.deaths, "letter": letter, "comment": comment,
                "new_time": new_time, "new_deaths": new_deaths, "payout": lines, "earned": earned,
                "par": ghosts.par(self.number, self.difficulty), "clean": self._record_clean_run(),
                "act_run": self._split_act_run()}

    def _proven_time(self):
        """This win's time if it counts as a clean run - from the level start, no Coward Mode, no tools,
        and its inputs replayed in a fresh World land on the same time - else None. Returns (seconds, code)."""
        if self.demo is not None or self.run_assisted or self.tools or self.run_spawn is not None:
            return None
        code = ghosts.encode(self.run)
        if ghosts.verify(self.defn, self.difficulty, code) != ("won", self.world.time):
            return None                      # the recording doesn't reproduce the run: don't trust it
        return self.world.time, code

    def _record_clean_run(self):
        """A proven clean run becomes your ghost and goes on your board. Returns (seconds, new best?) or None."""
        proven = self._proven_time()
        if proven is None:
            return None
        seconds, code = proven
        return seconds, self.game.save.record_run(self.number, seconds, code)

    def _split_act_run(self):
        """This clear is the next level of an act run: split it; at the act's end, keep the time.
        Returns (total, new best?, old best) once the act is done, else None."""
        run = self.game.act_run
        if run is None or run.next_level != self.number or self.demo is not None:
            return None
        if self.run_assisted or self.tools:  # Coward Mode and tools don't get splits
            run.cancel()
            self.game.act_run = None
            return None
        run.split(self.level_time)
        if not run.done:
            return None
        self.game.act_run = None
        new_best, old = self.game.save.record_act_run(run.act, run.mode, run.splits)
        return run.total, new_best, old

    def _bribe(self):
        """Pause menu: pay the narrator to keep quiet for the rest of this level (a spite sink)."""
        save, item = self.game.save, self.pause_menu.current
        if self.bribed:
            return
        cost = PAYOUT["bribe"]
        if save.spend_spite(cost):
            self.bribed = True
            self.game.bribed = (self.difficulty, self.number)
            self.subtitle = None
            save.data["bribes"] += 1
            save.save()
            item.label = BRIBE_LINES["paid"]
            self.game.audio.play("checkpoint")
            self._log("bribe", spite=cost)
            self._check_achievements()
        else:
            item.label = BRIBE_LINES["broke"].format(need=cost - save.spite, currency=CURRENCY)
            self.game.audio.play("bump")

    def _check_achievements(self):
        for won in achievements.check(self.game.save, len(self.game.levels)):
            self.toasts.append([won, 0.0])
            self.game.audio.play("reveal", 0.9)

    def _act_finished(self):
        """True when this level was the last one of its act."""
        levels = self.game.levels
        act = levels[self.number - 1].act
        later = [lv for lv in levels if lv.act == act and lv.number > self.number]
        return not later

    def _complete_items(self):
        last = self.number >= len(self.game.levels)
        return [MenuItem("FINISH" if last else "NEXT LEVEL", "next"), MenuItem("RETRY", "retry"),
                MenuItem("LEVEL SELECT", "levels")]

    def _open_complete(self):
        pygame.mouse.set_visible(True)
        self.complete = {"t": 0.0, "menu": Menu(self._complete_items(), center=(VIRTUAL_W // 2, 545), spacing=50,
                                                width=360, size=30), "tools": bool(self.tools), **self.complete_data}

    def _complete_action(self, action, controls):
        if action == "next":
            if self.number >= len(self.game.levels):
                self.game.scenes.switch(CreditsScene(self.game, ending=True))
            else:
                self.game.start_level(self.number + 1)
        elif action == "retry":
            self.game.start_level(self.number, card=False)
        elif action == "levels" or controls.consume("back"):
            self.game.scenes.switch(LevelSelectScene(self.game, self.number))

    def _stop_autoplay(self):
        self.game.stop_demo()

    # ------------------------------------------------------------ update
    def update(self, dt, events):
        super().update(dt, events)
        controls, audio = self.game.controls, self.game.audio

        if self.complete:
            before = self.complete["t"]
            self.complete["t"] += dt
            if before < 1.2 <= self.complete["t"]:
                audio.play("slam", 0.7)
                self.camera.add_trauma(0.25)
            self._update_visuals(dt)
            action = self.complete["menu"].update(dt, controls, events, audio) if self.complete["t"] > 0.8 else None
            if self.demo is not None:
                action = "next" if self.complete["t"] > 3.0 else None
                if controls.consume("back"):
                    self._stop_autoplay()
                    return
            self._complete_action(action, controls)
            return

        if self.paused:
            action = self.pause_menu.update(dt, controls, events, audio)
            if action == "resume" or controls.consume("pause") or controls.consume("back"):
                self._set_paused(False)
            elif action == "restart":
                self._complete_action("retry", controls)          # the sandbox restarts as itself
            elif action == "settings":
                self.game.scenes.push(SettingsScene(self.game))
            elif action == "hitboxes":
                self.game.save.set_setting("show_hitboxes", not self.game.save.settings.get("show_hitboxes"))
                self.pause_menu.current.label = self._hitbox_label()
            elif action == "bribe":
                self._bribe()
            elif action == "levels":
                self._complete_action("levels", controls)         # ...and goes back where it came from
            elif action == "menu":
                self.game.scenes.switch(TitleScene(self.game))
            return

        if self.demo is not None:
            if controls.consume("pause") or controls.consume("back"):
                self._stop_autoplay()
                return
            events = []
        elif controls.consume("pause"):
            self._set_paused(True)
            return
        for e in events:
            if e.type == pygame.WINDOWFOCUSLOST or (e.type == pygame.ACTIVEEVENT and getattr(e, "gain", 1) == 0):
                self._set_paused(True)
                return
        if controls.consume("restart"):
            self._restart_from_checkpoint()

        self.intro += dt
        for toast in self.toasts:
            toast[1] += dt
        self.toasts = [t for t in self.toasts if t[1] < 4.2]
        if self.world.state == "play":
            self.level_time += dt
            self.game.save.add_play_time(dt)

        if controls.was_pressed("jump"):
            self.jump_queued = True
        if "dash" in self.tools and controls.was_pressed("dash"):
            self.dash_queued = True

        # hit-stop: freeze the world for a split second when you die (it sells the impact)
        if self.hitstop > 0:
            self.hitstop -= dt
            self._update_visuals(dt * 0.1)
            return

        move = 0
        if controls.held("left"):
            move -= 1
        if controls.held("right"):
            move += 1
        jump_held = controls.held("jump")
        if self.mirror:
            move = -move                             # recorded flipped, so the run still replays as played
        if self.intro < 0.35 and self.demo is None:
            move, jump_held, self.jump_queued, self.dash_queued = 0, False, False, False

        # Coward Mode slows the clock that feeds the physics; every step is still FIXED_DT
        self.accumulator += dt * (self.assist["speed"] if self.assist else 1.0)
        if self.assist:
            self.run_assisted = True             # this attempt can't go on the boards or in the gallery
        steps = 0
        while self.accumulator >= FIXED_DT and steps < MAX_STEPS_PER_FRAME:
            if self.demo is not None:
                step = self._demo_input()
            else:
                step = (move, jump_held, wants_jump(self.jump_queued, jump_held, self.world.player.on_ground,
                                                    self.game.save.settings.get("auto_hop", True)),
                        self.dash_queued)
            self.run.append(ghosts.pack(*step))
            self.world.step(FIXED_DT, *step)
            self.jump_queued = self.dash_queued = False
            self.accumulator -= FIXED_DT
            steps += 1
            if self.world.events:
                self._process_world_events()
            if self.hitstop > 0:
                self.accumulator = 0.0
                break
        if steps == MAX_STEPS_PER_FRAME:
            self.accumulator = 0.0

        if self.world.state == "dead" and self.hitstop <= 0:
            self.dead_timer -= dt
            if self.dead_timer <= 0:
                old_x, old_y = self.camera.x, self.camera.y
                self.world.respawn()
                self.run = bytearray()
                self.run_spawn = self.world.checkpoint_spawn
                self.run_assisted = False
                if self.one_life:
                    self.level_time = 0.0            # ...and the clock with it
                self._process_world_events()
                p = self.world.player
                if abs(p.centerx - old_x - VIRTUAL_W / 2) > VIRTUAL_W or abs(p.bottom - old_y) > VIRTUAL_H * 1.5:
                    self.camera.snap(p.centerx, p.bottom)
        elif self.world.state == "won":
            self.win_timer -= dt
            if self.win_timer <= 0 and not self.complete:
                self._open_complete()

        self._update_visuals(dt)

    def _demo_input(self):
        """Feed the recorded run in exactly the way the level-solver played it."""
        step = self.demo[self.demo_step] if self.demo_step < len(self.demo) else (0, False, False)
        self.demo_step += 1
        return step

    def _update_visuals(self, dt):
        w = self.world
        p = w.player
        self.camera.shake_scale = self.game.save.settings["screen_shake"]
        if p.alive or not self.markers:
            focus = (p.centerx, p.bottom)
        else:
            focus = self.markers[-1]
        self.camera.update(dt, focus[0], p.facing if p.alive else 0, focus[1])
        if p.dashing and p.alive:                    # a streak, so you can see where it went wrong
            self.particles.dust(p.centerx, p.centery, PAPER, 2)
        self.particles.update(dt, w.solid_at, self.renderer.add_stain)
        self.renderer.update(dt)
        p.animate(dt)
        self.flash = max(0.0, self.flash - dt * 1.6)
        self.death_bump = max(0.0, self.death_bump - dt * 3)
        if self.taunt:
            self.taunt[1] += dt
            if self.taunt[1] > 2.2:
                self.taunt = None
        if self.subtitle:
            before = int(max(0, self.subtitle[1]) * 45)
            self.subtitle[1] += dt
            after = int(max(0, self.subtitle[1]) * 45)
            if after > before and after <= len(self.subtitle[0]) and after % 3 == 0:
                self.game.audio.play("say", 0.5)
            if self.subtitle[1] > self.subtitle[2] + len(self.subtitle[0]) / 45 + 0.4:
                self.subtitle = None

    def _set_paused(self, value):
        if self.paused == value:
            return
        self.paused = value
        bribe = next((it for it in self.pause_menu.items if it.action == "bribe"), None)   # none off the books
        if bribe:
            bribe.label = BRIBE_LINES["paid"] if self.bribed else BRIBE_LINES["offer"].format(
                cost=PAYOUT["bribe"], currency=CURRENCY)             # never a stale "N SHORT"
        self.game.audio.play("ui_select" if value else "ui_back")
        self.game.audio.duck_music(0.35 if value else 1.0)
        pygame.mouse.set_visible(value)
        if not value:
            self.game.audio.update_volumes()

    def enter(self):
        super().enter()
        pygame.mouse.set_visible(self.paused)
        self.game.audio.update_volumes()
        if self.paused:
            self.game.audio.duck_music(0.35)
        self._refresh_assist()

    # ------------------------------------------------------------ draw
    def draw(self, surface):
        c = self.canvas
        w = self.world
        ox, oy = self.camera.shake_offset()
        cam = (self.camera.view_x() + ox, self.camera.view_y() + oy)
        self.renderer.draw_back(c, cam, self.time)
        self.renderer.art.colorblind = self.game.save.settings.get("colorblind") is True   # traps read it to draw
        self.renderer.draw_world(c, cam, self.time)
        self._draw_world_extras(c, cam)
        if self.game.save.settings["death_markers"]:
            self.renderer.draw_heat(c, cam)
            self.renderer.draw_death_markers(c, cam, self.markers, self.time)
        blinking = w.invulnerable > 0 and int(self.time * 16) % 2      # a shield just broke
        if (w.state != "won" or self.win_timer > 0.6) and not blinking:
            w.player.draw(c, cam[0], cam[1])
        self.particles.draw(c, cam[0], cam[1])
        self.renderer.draw_darkness(c, cam, (w.player.centerx, w.player.centery) if w.player.alive else
                                    (self.markers[-1] if self.markers else None))
        # the narrator's hints and the hitbox guide sit above the dark, so dark levels can't hide them
        self.renderer.draw_revealed(c, cam, self.time)
        if self.game.save.settings.get("show_hitboxes"):
            self._draw_hitboxes(c, cam)
        if self.mirror:                              # the world flips; the HUD drawn next stays readable
            c.blit(pygame.transform.flip(c, True, False), (0, 0))
        # This used to allocate a fresh full-screen alpha surface every frame
        # it was visible. dim() keeps a cache; on web we skip the flash, where
        # one translucent full-screen blit costs more than the whole frame
        # budget and death already reads clearly from the hitstop and debris.
        if self.flash > 0 and not LOW_FX:
            dim(c, int(160 * self.flash), self.flash_colour)
        if self.game.vignette:
            c.blit(self.game.vignette, (0, 0))
        self._draw_hud(c)
        self._draw_toasts(c)
        surface.blit(c, (0, 0))
        if self.paused:
            self._draw_pause(surface)
        if self.complete:
            self._draw_complete(surface)
        # the pad only while actually playing: the menus take taps as clicks, and a results card must
        # not have unseen buttons under it eating them
        pad = ("menu" if self.paused else "none" if self.complete or self.result else
               "replay" if self.demo is not None else "play_dash" if "dash" in self.tools else "play")
        self.game.controls.touch.draw(surface, pad)

    def _draw_world_extras(self, canvas, cam):
        """Nothing extra in a normal run; the race scene paints its ghost here."""

    def _draw_hitboxes(self, canvas, cam):
        """What can kill you right now, outlined: spike boxes, saw circles, laser beams while they
        fire, creatures and shots (their boxes, a little bigger than the real check). Falling
        blocks aren't outlined - they're the blocks. A guide, not a ruler."""
        w = self.world
        view = pygame.Rect(int(cam[0]), int(cam[1]), VIRTUAL_W, VIRTUAL_H)

        def outline(rect, colour):
            if view.colliderect(rect):
                pygame.draw.rect(canvas, colour, rect.move(-int(cam[0]), -int(cam[1])), 1)

        p = w.player
        outline(pygame.Rect(int(p.x), int(p.y), p.w, p.h), TOXIC)
        for s in (*w.static_spikes, *w.spikes):
            if s.active:                       # hidden, retracted or vanished spikes can't hurt: no free hints
                hx, hy, hw, hh = SPIKE_HITBOX[s.direction]
                outline(pygame.Rect(s.rect.x + hx, s.rect.y + hy, hw, hh), BLOOD)
        for laser in w.lasers:
            if laser.beam is not None and laser.firing:
                outline(laser.beam, BLOOD)
        for thing in (*w.enemies, *w.orbs, *w.arrows):
            if getattr(thing, "alive", True) and not getattr(thing, "dead", False):
                outline(thing.rect, BLOOD)
        for saw in w.saws:
            pygame.draw.circle(canvas, BLOOD, (int(saw.x - cam[0]), int(saw.y - cam[1])),
                               int(saw.radius * saw.HIT_SCALE), 1)

    def _demo_label(self):
        """What the HUD says while the game plays itself; a phone has no ESC to be told about."""
        return TOUCH_LINES["replay"] if self.game.controls.touch.active else self.autoplay_label

    def _draw_hud(self, c):
        s = self.game.save.settings
        # deaths (top left)
        bump = 1.0 + 0.5 * self.death_bump
        if not (self.paused and self.game.controls.touch.active):     # a phone's BACK sits here while paused
            panel(c, pygame.Rect(18, 16, 150, 50), fill=(10, 8, 14, 160), border=None, radius=12)
            draw_skull(c, (46, 41), int(26 * bump), PAPER if self.death_bump < 0.3 else BLOOD)
            draw_text(c, str(self.deaths), (72, 41), int(30 * bump), PAPER, "display", anchor="midleft")
        # level name (top centre)
        draw_text(c, f"{self.tag or f'{self.number:02d}'}  ·  {self.defn.name.upper()}", (VIRTUAL_W // 2, 30), 20,
                  MUTED, bold=True)
        brutal = self.difficulty == "brutal"
        label = DIFFICULTIES[self.difficulty]["label"] + (f"  ·  {self._demo_label()}" if self.demo is not None else "")
        if self.mutators:
            label += "  ·  " + " + ".join(MUTATOR_NAMES[m] for m in MUTATORS if m in self.mutators)
        if self.tools:
            label += "  ·  " + TOOL_LINES["hud"].format(tools=" + ".join(TOOL_NAMES[t] for t in TOOLS
                                                                          if t in self.tools))
        if self.assist:
            shields = self.world.shields
            label += "  ·  COWARD MODE" + (f"  ·  {shields} SHIELD{'' if shields == 1 else 'S'}"
                                           if self.world.max_shields else "")
        draw_text(c, label, (VIRTUAL_W // 2, 52), 14, BLOOD if brutal else DIM, bold=True)
        if s.get("streamer_mode"):
            save = self.game.save
            lines = [f"TOTAL DEATHS  {save.data['total_deaths']}",
                     f"THIS SESSION  {self.game.session_deaths}",
                     f"THIS LEVEL (ALL TIME)  {self._stats()['deaths']}"]
            top = 108 if self.game.controls.touch.active else 74          # below a phone's pause button
            panel(c, pygame.Rect(18, top, 270, 86), fill=(10, 8, 14, 170), border=None, radius=12)
            for i, text in enumerate(lines):
                draw_text(c, text, (32, top + 18 + i * 25), 18, PAPER if i else BLOOD, bold=True, anchor="midleft")
        if self.world.height > VIRTUAL_H:
            # altitude meter for the tower
            p = self.world.player
            climbed = 1.0 - clamp(p.bottom / self.world.height, 0, 1)
            bar = pygame.Rect(VIRTUAL_W - 34, 90, 10, 420)
            pygame.draw.rect(c, (10, 8, 14), bar.inflate(6, 6), border_radius=6)
            fill = bar.copy()
            fill.height = int(bar.height * climbed)
            fill.bottom = bar.bottom
            pygame.draw.rect(c, self.theme["accent"], fill, border_radius=5)
            for mx, my in self.markers[-40:]:
                yy = bar.bottom - int(bar.height * (1.0 - clamp(my / self.world.height, 0, 1)))
                pygame.draw.line(c, BLOOD, (bar.left - 5, yy), (bar.left - 1, yy), 2)
            draw_text(c, f"{int(climbed * 100)}%", (bar.centerx, bar.bottom + 22), 16, PAPER, bold=True)
        # timer (top right)
        if s["show_timer"]:
            panel(c, pygame.Rect(VIRTUAL_W - 178, 16, 160, 50), fill=(10, 8, 14, 160), border=None, radius=12)
            draw_text(c, format_time(self.level_time), (VIRTUAL_W - 34, 41), 26, PAPER, "mono",
                      anchor="midright", bold=True)
            run = self.game.act_run
            if run is not None and run.next_level == self.number and self.tracked:
                # the whole act so far, and the gap to your best act run at this point. It sits left of
                # the level timer: below it are the Climb's altitude meter and the award popups.
                act = pygame.Rect(VIRTUAL_W - 350, 16, 160, 50)
                panel(c, act, fill=(10, 8, 14, 160), border=None, radius=12)
                draw_text(c, "ACT", (act.left + 14, act.top + 16), 13, MUTED, bold=True, anchor="midleft")
                draw_text(c, format_time(run.total + self.level_time), (act.right - 14, act.top + 16), 18, PAPER,
                          "mono", anchor="midright", bold=True)
                delta = run.delta(self.level_time)
                if delta is not None:
                    draw_text(c, f"{'-' if delta <= 0 else '+'}{abs(delta):.2f}s", (act.right - 14, act.top + 37), 15,
                              TOXIC if delta <= 0 else BLOOD, "mono", anchor="midright", bold=True)
        if self.world.reverse:
            a = int(160 + 95 * math.sin(self.time * 10))
            draw_text(c, "<  CONTROLS REVERSED  >", (VIRTUAL_W // 2, 72), 24, (190, 120, 255), bold=True, alpha=a)
        # a finale's clock (this attempt's time left), under the mode line. Hidden while you're dead,
        # where the taunt goes; it throbs for the last 10 seconds
        limit = self.defn.time_limit
        if limit is not None and self.world.state != "dead":
            left = max(0.0, limit - self.world.time)
            throb = 1.0 + 0.12 * abs(math.sin(self.time * 7)) if left < 10 else 1.0
            draw_text(c, format_time(left), (VIRTUAL_W // 2, 100), 36, BLOOD, "mono", bold=True, shadow=INK,
                      scale=throb)

        # level intro card
        if self.intro < 2.6:
            t = self.intro
            appear = ease_out_cubic(min(1.0, t / 0.4))
            leave = ease_out_cubic(max(0.0, (t - 2.0) / 0.6))
            a = int(255 * appear * (1 - leave))
            y = VIRTUAL_H // 2 - 90 - int(30 * leave)
            band = pygame.Surface((VIRTUAL_W, 150), pygame.SRCALPHA)
            band.fill((0, 0, 0, int(150 * appear * (1 - leave))))
            c.blit(band, (0, y - 75))
            draw_text(c, self.tag or f"LEVEL {self.number}", (VIRTUAL_W // 2, y - 40), 22, self.theme["accent"], bold=True,
                      alpha=a)
            name, line = self.defn.name.upper(), self.defn.tagline       # a player's level can name itself anything
            draw_text(c, name, (VIRTUAL_W // 2 + int(40 * (1 - appear)), y + 4),
                      fit_size(name, 64, "display", VIRTUAL_W - 80), PAPER, "display", alpha=a)
            draw_text(c, line, (VIRTUAL_W // 2, y + 50), fit_size(line, 20, "body", VIRTUAL_W - 80, True), MUTED,
                      bold=True, alpha=a)

        # narrator subtitle (bottom), at the player's chosen text size
        scale = text_scale(s)
        if self.subtitle and self.subtitle[1] > 0:
            text, t, duration = self.subtitle
            shown = text[: int(t * 45)]
            fade = clamp((duration + len(text) / 45 + 0.4 - t) / 0.4, 0, 1)
            size = fit_size(text, int(26 * scale), "body", VIRTUAL_W - 120)
            surf = render_text(text, size, PAPER)
            box = pygame.Rect(0, 0, surf.get_width() + 60, int(52 * scale))
            box.midbottom = (VIRTUAL_W // 2, VIRTUAL_H - 28)
            panel(c, box, fill=(8, 6, 12, int(200 * fade)), border=(255, 255, 255, int(30 * fade)), radius=26)
            draw_text(c, shown, (box.left + 30, box.centery), size, PAPER, anchor="midleft", alpha=int(255 * fade))

        # taunt after death
        if self.taunt:
            text, t = self.taunt
            pop = ease_out_back(min(1.0, t / 0.25))
            a = int(255 * clamp((2.2 - t) / 0.4, 0, 1))
            draw_text(c, text, (VIRTUAL_W // 2, 140), fit_size(text, int(44 * scale), "display", VIRTUAL_W - 80),
                      BLOOD, "display", shadow=INK, alpha=a, scale=0.6 + 0.4 * pop)

    def _draw_pause(self, surface):
        dim(surface, 175, NIGHT)
        draw_text(surface, "PAUSED", (VIRTUAL_W // 2, 150), 80, PAPER, "display", shadow=INK)
        if self.difficulty == "normal":
            draw_text(surface, "Pausing on Normal. Of course.", (VIRTUAL_W // 2, 250), 18, DIM, bold=True)
        save = self.game.save
        draw_text(surface, f"{self.deaths} deaths this attempt  ·  {self._stats()['deaths']} "
                           f"on this level  ·  {save.data['total_deaths']} total",
                  (VIRTUAL_W // 2, 222), 22, MUTED)
        self.pause_menu.draw(surface)
        keymap = getattr(self.game.controls, "keymap", KEYMAP)
        draw_text(surface, controls_line(keymap, dash="dash" in self.tools), (VIRTUAL_W // 2, VIRTUAL_H - 70), 17,
                  DIM, bold=True)
        draw_text(surface, f"Tip: {key_name(keymap['restart'][0])} takes you back to the last checkpoint. Instantly.",
                  (VIRTUAL_W // 2, VIRTUAL_H - 40), 18, DIM, bold=True)

    def _draw_toasts(self, surface):
        """Achievement popups, sliding in at the top right and drifting away."""
        for i, (won, t) in enumerate(self.toasts):
            slide = ease_out_back(min(1.0, t / 0.45))
            fade = 1.0 if t < 3.4 else max(0.0, (4.2 - t) / 0.8)
            box = pygame.Rect(0, 0, 420, 76)
            box.topright = (VIRTUAL_W - 24 + int(440 * (1 - slide)), 96 + i * 88)
            panel(surface, box, fill=(20, 16, 28, int(240 * fade)), border=(*GOLD, int(220 * fade)), width=3)
            draw_text(surface, "ACHIEVEMENT", (box.left + 20, box.top + 22), 15, GOLD, bold=True,
                      anchor="midleft", alpha=int(255 * fade))
            title = draw_text(surface, won.name, (box.left + 20, box.top + 48), 26, PAPER, "display",
                              anchor="midleft", alpha=int(255 * fade))
            if won.skin:
                draw_skin_preview(surface, cosmetics.get(won.skin), (box.right - 44, box.centery), 1.1)
            if won.tool:                                      # beside the name: the right side is the skin's
                draw_text(surface, TOOL_LINES["reward"].format(tool=TOOL_NAMES[won.tool]),
                          (title.right + 12, title.centery), 15, GOLD, bold=True, anchor="midleft",
                          alpha=int(255 * fade))

    def _draw_complete(self, surface):
        d = self.complete
        t = d["t"]
        dim(surface, int(170 * min(1.0, t / 0.4)), NIGHT)
        rise = ease_out_cubic(min(1.0, t / 0.5))
        box = pygame.Rect(0, 0, 640, 580)
        box.center = (VIRTUAL_W // 2, VIRTUAL_H // 2 + int(40 * (1 - rise)))
        panel(surface, box, border=(*self.theme["accent"], 160), width=3)
        heading = f"{self.tag or 'LEVEL'} CLEARED" + ("" if d["deaths"] < 60 else "... SOMEHOW")
        draw_text(surface, heading, (box.centerx, box.top + 50), 46, PAPER, "display", alpha=int(255 * rise))
        # count-up stats
        k = ease_out_cubic(clamp((t - 0.3) / 0.8, 0, 1))
        rows = [("TIME", format_time(d["time"] * k), d["new_time"]),
                ("DEATHS", str(int(round(d["deaths"] * k))), d["new_deaths"])]
        for i, (label, value, best) in enumerate(rows):
            y = box.top + 125 + i * 56
            draw_text(surface, label, (box.left + 70, y), 24, MUTED, bold=True, anchor="midleft")
            draw_text(surface, value, (box.left + 330, y), 34, PAPER, "display", anchor="midright")
            if best and t > 1.1:
                draw_text(surface, "NEW BEST", (box.left + 350, y), 18, TOXIC, bold=True, anchor="midleft")
        if d.get("par") and t > 1.0:
            gap = d["time"] - d["par"]
            if gap > 0:
                nudge = f"THE BOT DID IT IN {format_time(d['par'])}  ·  YOU WERE {gap:.1f}s SLOWER"
            else:
                nudge = f"THE BOT NEEDED {format_time(d['par'])}  ·  YOU WERE FASTER"
            draw_text(surface, nudge, (box.centerx, box.top + 224), 17, MUTED, bold=True)
            draw_text(surface, "RACE THE BOT  ·  MAIN MENU", (box.centerx, box.top + 246), 15, GOLD,
                      bold=True)
        # rank stamp slams in
        if t > 1.2:
            s = ease_out_back(min(1.0, (t - 1.2) / 0.3))
            colour = RANK_COLOURS[d["letter"]]
            badge = pygame.Rect(0, 0, 120, 120)
            badge.center = (box.right - 120, box.top + 150)
            pygame.draw.rect(surface, INK, badge.inflate(int(20 * (1 - s)), int(20 * (1 - s))), border_radius=18)
            pygame.draw.rect(surface, colour, badge, 5, border_radius=18)
            draw_text(surface, d["letter"], badge.center, 90, colour, "display", scale=2.2 - 1.2 * s)
            draw_text(surface, d["comment"], (box.centerx, box.top + 278), 26, colour)
        if t > 1.5 and d.get("earned"):
            k2 = ease_out_cubic(clamp((t - 1.5) / 0.6, 0, 1))
            draw_text(surface, f"+{int(round(d['earned'] * k2))} {CURRENCY}",
                      (box.centerx, box.top + 330), 34, GOLD, "display")
            reasons = "  ·  ".join(label.lower() for label, _ in d["payout"])
            draw_text(surface, reasons, (box.centerx, box.top + 360), 16, MUTED, bold=True)
        records = self._records_line(d)
        if t > 1.5 and records:
            text, best = records
            draw_text(surface, text, (box.centerx, box.top + 392), 17, GOLD if best else MUTED, bold=True)
        if t > 0.8:
            d["menu"].draw(surface)

    @staticmethod
    def _records_line(d):
        """The results card's records: a proven clean run (and its medal), a finished act run.
        Returns (text, anything new?) or None."""
        parts, best = [], False
        if d.get("clean"):
            seconds, new = d["clean"]
            won = ghosts.medal(seconds, d.get("par"))
            parts.append(f"CLEAN RUN {format_time(seconds)}" + ("  NEW BEST" if new else "")
                         + (f"  {won}" if won else ""))
            best |= new
        if d.get("act_run"):
            total, new, old = d["act_run"]
            parts.append(f"ACT {format_time(total)}  " + ("NEW BEST" if new else f"BEST {format_time(old)}"))
            best |= new
        if d.get("mutator_best"):
            label, seconds, new = d["mutator_best"]
            parts.append(f"{label} {format_time(seconds)}" + ("  NEW BEST" if new else ""))
            best |= new
        if d.get("daily_best"):
            _, new = d["daily_best"]
            parts.append("DAILY  " + ("NEW BEST TODAY" if new else "NOT TODAY'S BEST"))
            best |= new
        if d.get("finale_best"):
            seconds, new = d["finale_best"]
            parts.append(FINALE_LINES["record"].format(time=format_time(seconds)) + ("  NEW BEST" if new else ""))
            best |= new
        if "proof" in d:                     # a player's level, test-played from the editor
            parts.append(PROOF_LINES["kept"] if d["proof"] else PROOF_LINES["none"])
            best |= d["proof"]
        elif d.get("tools"):                 # says why there's no record
            parts.append(TOOL_LINES["run"])
        return ("  ·  ".join(parts), best) if parts else None


# ================================================================== racing the bot
class RaceScene(GameScene):
    """You against the solver's verified run, side by side, from the same frame.

    The ghost lives in its own World and replays recorded inputs, so it cannot
    touch you. Dying just restarts the race - there are no deaths to count here
    and nothing to lose but time.
    """

    tracked = False

    def __init__(self, game, number, own=False):
        super().__init__(game, number)
        self.own = own               # racing your own fastest clean run instead of the bot
        self.ghost_run = game.save.level_stats(number)["run"] if own else None
        self.ghost = ghosts.Ghost(self.defn, self.difficulty, run=self.ghost_run)
        self.rival = "YOUR GHOST" if own else "THE BOT"
        self.result = None           # set when someone crosses the line
        self.started = False         # neither runner moves until you do
        self.intro = 0.0

    # ------------------------------------------------------------ racing
    def _assists(self):
        return None                  # races are always run as designed: no Coward Mode

    def _tools(self):
        return frozenset()           # ...and no tools: everyone has the same legs

    def _restart_race(self):
        """Both runners go back to the start. No death count, no checkpoints."""
        self._new_world()
        self.ghost = ghosts.Ghost(self.defn, self.difficulty, run=self.ghost_run)
        self.camera.snap(self.world.player.centerx, self.world.player.bottom)
        self.started = False
        self.level_time = 0.0
        self.dead_timer = 0.0
        self.hitstop = 0.0
        self.accumulator = 0.0

    def _on_death(self, d):
        """Dying costs you the run and nothing else."""
        self.game.audio.play("death")
        self.camera.add_trauma(0.5)
        self.flash, self.flash_colour = 0.3, BLOOD
        self.particles.burst(d["x"], d["y"], 30, [BLOOD, (170, 20, 40)], speed=(120, 460),
                             life=(0.4, 1.0), size=(2, 4.5), gravity=1300, drag=0.3)
        self.dead_timer = 0.45

    def _on_win(self):
        self.win_timer = 0.6
        save = self.game.save
        mine, theirs = self.level_time, self.ghost.par
        beaten = mine < theirs
        clean = self._record_clean_run()     # a race is a clean run from the start: it can improve your ghost
        earned = 0
        if not self.own and save.record_race(self.number, mine, beaten):
            earned = PAYOUT["clear"] * 2      # the first time you beat the bot here, never again
            save.add_spite(earned)
            save.save()
        self.result = {"t": 0.0, "mine": mine, "theirs": theirs, "beaten": beaten, "earned": earned, "clean": clean,
                       "menu": Menu([MenuItem("RACE AGAIN", "again"), MenuItem("PICK A LEVEL", "levels"),
                                     MenuItem("MAIN MENU", "menu")],
                                    center=(VIRTUAL_W // 2, 500), spacing=48, width=340, size=28)}
        self._check_achievements()

    # ------------------------------------------------------------ update
    def update(self, dt, events):
        Scene.update(self, dt, events)
        controls, audio = self.game.controls, self.game.audio
        for toast in self.toasts:
            toast[1] += dt
        self.toasts = [t for t in self.toasts if t[1] < 4.2]

        if self.result:
            self.result["t"] += dt
            self._update_visuals(dt)
            action = self.result["menu"].update(dt, controls, events, audio) if self.result["t"] > 0.5 else None
            if action == "again":
                self.game.scenes.switch(RaceScene(self.game, self.number, self.own))
            elif action == "levels":
                self.game.scenes.switch(RaceSelectScene(self.game, self.number, self.own))
            elif action == "menu" or controls.consume("back"):
                self.game.scenes.switch(TitleScene(self.game))
            return

        if controls.consume("back") or controls.consume("pause"):
            audio.play("ui_back")
            self.game.scenes.switch(RaceSelectScene(self.game, self.number, self.own))
            return
        if controls.consume("restart"):
            self._restart_race()
            return

        self.intro += dt
        if self.dead_timer > 0:
            self.dead_timer -= dt
            self._update_visuals(dt)
            if self.dead_timer <= 0:
                self._restart_race()
            return

        if controls.was_pressed("jump"):
            self.jump_queued = True
        move = (1 if controls.held("right") else 0) - (1 if controls.held("left") else 0)
        jump_held = controls.held("jump")
        if self.intro < 0.35:
            move, jump_held, self.jump_queued = 0, False, False

        if not self.started:
            # The bot replays a recording, so it would react on the exact frame
            # every time while you are still reaching for a key. Nothing moves -
            # not your world, not the ghost's, not the clock - until you go.
            if self.intro >= 0.35 and (move or jump_held or self.jump_queued):
                self.started = True
            else:
                self._update_visuals(dt)
                return

        self.accumulator += dt
        steps = 0
        while self.accumulator >= FIXED_DT and steps < MAX_STEPS_PER_FRAME:
            pressed = wants_jump(self.jump_queued, jump_held, self.world.player.on_ground,
                                 self.game.save.settings.get("auto_hop", True))
            self.run.append(ghosts.pack(move, jump_held, pressed))
            self.world.step(FIXED_DT, move, jump_held, pressed)
            self.ghost.step(FIXED_DT)              # started on the same frame you did
            self.jump_queued = False
            self.accumulator -= FIXED_DT
            steps += 1
            if self.world.events:
                self._process_world_events()
            if self.world.state != "play":
                break
        # The bot's par is World.time from the solver's run, so read the clock the
        # same way here: same mechanism, same rounding, nothing to argue about.
        self.level_time = self.world.time
        self._update_visuals(dt)

    # ------------------------------------------------------------ draw
    def draw(self, surface):
        super().draw(surface)
        if self.result:
            self._draw_result(surface)

    def _draw_world_extras(self, canvas, cam):
        """The ghost, drawn behind everything the player cares about."""
        if self.ghost.finished and self.ghost.won:
            return
        layer = pygame.Surface((VIRTUAL_W, VIRTUAL_H), pygame.SRCALPHA)
        self.ghost.player.draw(layer, cam[0], cam[1])
        layer.set_alpha(110)
        canvas.blit(layer, (0, 0))

    def _draw_hud(self, c):
        super()._draw_hud(c)
        if self.result:
            return
        if not self.started:
            pulse = 0.6 + 0.4 * math.sin(self.time * 5)
            draw_text(c, "MOVE TO START", (VIRTUAL_W // 2, 104), 36, GOLD, "display",
                      alpha=int(255 * pulse), shadow=INK)
            to_beat = f"{format_time(self.ghost.par)} to beat" if self.own else f"par {format_time(self.ghost.par)}"
            draw_text(c, f"{self.rival.lower()} waits for you  ·  {to_beat}", (VIRTUAL_W // 2, 140), 18, MUTED,
                      bold=True)
            return
        gap = self.level_time - self.ghost.time
        ahead = gap <= 0
        colour = TOXIC if ahead else BLOOD
        label = f"{'-' if ahead else '+'}{abs(gap):.2f}s"
        draw_text(c, label, (VIRTUAL_W // 2, 92), 34, colour, "display", shadow=INK)
        draw_text(c, f"{'AHEAD OF' if ahead else 'BEHIND'} {self.rival}", (VIRTUAL_W // 2, 122), 16, colour, bold=True)
        draw_text(c, f"{'YOUR GHOST' if self.own else 'BOT PAR'}  {format_time(self.ghost.par)}",
                  (VIRTUAL_W // 2, VIRTUAL_H - 28), 18, MUTED, bold=True)

    def _draw_result(self, surface):
        d = self.result
        t = d["t"]
        dim(surface, int(180 * min(1.0, t / 0.4)), NIGHT)
        # 470 tall (and its menu at y 500) so the clean-run line has its own band above RACE AGAIN
        box = pygame.Rect(0, 0, 620, 470)
        box.center = (VIRTUAL_W // 2, VIRTUAL_H // 2 + 10 + int(30 * (1 - ease_out_cubic(min(1.0, t / 0.5)))))
        panel(surface, box, border=(*(GOLD if d["beaten"] else BLOOD), 200), width=3)
        if self.own:
            heading = "YOU BEAT YOURSELF" if d["beaten"] else "YOUR GHOST WINS"
        else:
            heading = "YOU BEAT THE BOT" if d["beaten"] else "THE BOT WINS"
        draw_text(surface, heading, (box.centerx, box.top + 54), 44, GOLD if d["beaten"] else PAPER,
                  "display", shadow=INK)
        rows = [("YOU", format_time(d["mine"]), GOLD if d["beaten"] else PAPER),
                ("GHOST" if self.own else "BOT", format_time(d["theirs"]), PAPER if d["beaten"] else GOLD)]
        for i, (label, value, colour) in enumerate(rows):
            y = box.top + 120 + i * 50
            draw_text(surface, label, (box.left + 80, y), 24, MUTED, bold=True, anchor="midleft")
            draw_text(surface, value, (box.right - 80, y), 34, colour, "display", anchor="midright")
        margin = abs(d["mine"] - d["theirs"])
        draw_text(surface, f"by {margin:.2f} seconds", (box.centerx, box.top + 212), 22, MUTED)
        if d["earned"]:
            draw_text(surface, f"+{d['earned']} {CURRENCY}", (box.centerx, box.top + 248), 26, GOLD, bold=True)
        if d["clean"] and d["clean"][1]:
            draw_text(surface, "NEW BEST CLEAN RUN  ·  YOUR GHOST JUST GOT FASTER", (box.centerx, box.top + 278),
                      16, TOXIC, bold=True)
        if t > 0.5:
            d["menu"].draw(surface)


class RaceSelectScene(Scene):
    """Which level to race on: against the bot (levels you've finished) or against your own
    ghost (levels with a clean run saved). TAB switches."""

    music = "menu"

    def __init__(self, game, selected=None, own=False):
        super().__init__(game)
        self.bg = Background(THEMES["neon"], seed=77)
        self.own = own
        self._pick_levels(selected)
        self.anims = {}

    def _pick_levels(self, selected=None):
        save = self.game.save
        if self.own:
            self.levels = [lv for lv in self.game.levels if save.level_stats(lv.number)["run"]]
        else:
            self.levels = [lv for lv in self.game.levels if ghosts.available(lv.number, save.difficulty)]
        self.index = next((i for i, lv in enumerate(self.levels) if lv.number == selected), 0)

    def _layout(self):
        # starts at y 140 so four rows of cards (all 19 levels) end above the board line at y 650
        return _card_grid(len(self.levels), 140, 110)

    def _playable(self, defn):
        stats = self.game.save.level_stats(defn.number)
        return bool(stats["run"]) if self.own else stats["completed"]

    def _race_record(self, number):
        """Your best race time and whether you've beaten the bot here, this difficulty. Races from
        before results were kept per difficulty count as Normal."""
        save = self.game.save
        stats = save.level_stats(number)
        old = save.data["ghost"] if save.difficulty == "normal" else {"best": {}, "beaten": []}
        best = stats["race_best"] if stats["race_best"] is not None else old["best"].get(str(number))
        return best, stats["bot_beaten"] or str(number) in old["beaten"]

    def _choose(self, audio):
        if not self.levels:
            audio.play("bump")
            return
        defn = self.levels[self.index]
        if self._playable(defn):
            audio.play("ui_select")
            self.game.scenes.switch(RaceScene(self.game, defn.number, self.own))
        else:
            audio.play("bump")

    def update(self, dt, events):
        super().update(dt, events)
        controls, audio = self.game.controls, self.game.audio
        for e in events:
            if e.type == pygame.KEYDOWN and e.key == pygame.K_TAB:
                self.own = not self.own
                self._pick_levels(self.levels[self.index].number if self.levels else None)   # keep your place
                audio.play("ui_move")
        old = self.index
        self.index, clicked = _pick_card(self._layout(), self.index, controls, events)
        if old != self.index:
            audio.play("ui_move")
        if clicked is not None or controls.consume("confirm"):
            self._choose(audio)
        if controls.consume("back"):
            audio.play("ui_back")
            self.game.scenes.switch(TitleScene(self.game))
        _lift(self.anims, self.index, len(self.levels), dt)

    def draw(self, surface):
        self.bg.draw(surface, self.time * 14)
        dim(surface, 165)
        save = self.game.save
        draw_text(surface, "RACE YOUR GHOST" if self.own else "RACE THE BOT", (VIRTUAL_W // 2, 58), 54, PAPER,
                  "display", shadow=INK)
        draw_text(surface, "Your fastest clean runs, replayed. Beat yourself." if self.own else
                  "The solver proved every level. Now beat its time.", (VIRTUAL_W // 2, 104), 20, MUTED)
        if self.own and not self.levels:
            draw_text(surface, "No ghosts yet. Clear a level from the start, no Coward Mode, no tools, and haunt it.",
                      (VIRTUAL_W // 2, VIRTUAL_H // 2), 22, MUTED)
        for i, (defn, r0) in enumerate(zip(self.levels, self._layout())):
            r = _lifted(r0, self.anims.get(i, 0.0))
            playable = self._playable(defn)
            theme = THEMES[defn.theme]
            panel(surface, r, fill=(22, 18, 30, 235) if playable else (13, 11, 17, 235),
                  border=(*theme["accent"], 210) if i == self.index else (255, 255, 255, 34),
                  width=3 if i == self.index else 2)
            draw_text(surface, f"{defn.number:02d}", (r.left + 18, r.top + 26), 30, PAPER if playable else DIM,
                      "display", anchor="midleft")
            draw_text(surface, defn.name.upper(), (r.left + 18, r.top + 54), 16,
                      theme["accent"] if playable else DIM, bold=True, anchor="midleft")
            if not playable:
                draw_lock(surface, (r.right - 30, r.top + 30), 18, DIM)
                draw_text(surface, "clear it first", (r.left + 18, r.bottom - 22), 15, DIM,
                          bold=True, anchor="midleft")
                continue
            par = ghosts.par(defn.number, save.difficulty)
            if self.own:
                run = save.level_stats(defn.number)["run"]
                draw_text(surface, f"GHOST {format_time(run['time'])}", (r.left + 18, r.bottom - 38), 17, MUTED,
                          bold=True, anchor="midleft")
                medal = ghosts.medal(run["time"], par)
                if medal:
                    draw_text(surface, medal, (r.right - 18, r.bottom - 22), 16, GOLD, bold=True, anchor="midright")
                continue
            draw_text(surface, f"BOT {format_time(par)}", (r.left + 18, r.bottom - 38), 17, MUTED,
                      bold=True, anchor="midleft")
            mine, won = self._race_record(defn.number)
            if mine is not None:
                draw_text(surface, f"YOU {format_time(mine)}", (r.left + 18, r.bottom - 18), 17,
                          GOLD if won else MUTED, bold=True, anchor="midleft")
            if won:
                draw_text(surface, "BEATEN", (r.right - 18, r.bottom - 22), 16, TOXIC, bold=True,
                          anchor="midright")
        if self.levels:
            # your local leaderboard for the selected level: the fastest clean runs, proven by replay
            top = save.level_stats(self.levels[self.index].number)["top"]
            if top:
                board = "  ·  ".join(f"{i}. {format_time(e['time'])} {e['name'].upper()}"
                                          for i, e in enumerate(top, 1))
                draw_text(surface, f"BOARD:  {board}", (VIRTUAL_W // 2, VIRTUAL_H - 70), 17, MUTED, bold=True)
        other = TOUCH_LINES["race_bot" if self.own else "race_own"]
        if not tap_bar(self, surface, [(other, pygame.K_TAB)]):
            draw_text(surface, "ARROWS / MOUSE  choose     ENTER  race     TAB  bot / your ghost     ESC  back",
                      (VIRTUAL_W // 2, VIRTUAL_H - 38), 18, DIM, bold=True)


# ================================================================== off the books
class SandboxScene(GameScene):
    """A level played off the books: nothing here reaches the save - no deaths, clears, spite,
    runs, quits, telemetry or awards. It replays death-gallery clips, and plays practice rooms,
    act finales, mutator runs and players' levels. `back` makes the scene to return to; `on_win(code, seconds)`
    hears about a proven clean win (the editor keeps it as the level's proof)."""

    tracked = False
    autoplay_label = "REPLAY (ESC to leave)"

    def __init__(self, game, number, back, clip=None, defn=None, mutators=frozenset(), daily=None,
                 difficulty=None, on_win=None):
        self.back = back
        self.clip = clip
        self.daily = daily                   # today's date when this is the daily mutator
        self.on_win = on_win
        # a practice room has no saved stats, and must not grow any: give it a blank set to read
        self.scratch = {"deaths": 0, "quits": 0, "spots": {}, "causes": {}}
        super().__init__(game, number, demo=[] if clip else None, difficulty=clip["mode"] if clip else difficulty,
                         defn=defn, mutators=mutators)
        self.markers = []                    # this session's real death markers stay untouched
        self.ended = 0.0
        # paused: no bribe (it spends real spite), and BACK goes where you came from. A test-play has
        # no MAIN MENU either: it would walk out of the editor without its unsaved-work warning.
        drop = {"bribe", "menu"} if on_win else {"bribe"}
        self.pause_menu.items = [it for it in self.pause_menu.items if it.action not in drop]
        next(it for it in self.pause_menu.items if it.action == "levels").label = "LEAVE"
        if clip:
            try:
                self.demo = [ghosts.unpack(value) for value in ghosts.decode(clip["code"])]
            except ValueError:
                self.demo = []               # a damaged clip just plays nothing
            if clip.get("spawn"):
                self.world.checkpoint_spawn = tuple(clip["spawn"])
                self.world.reset()
                self.camera.snap(self.world.player.centerx, self.world.player.bottom)

    def _assists(self):
        return None if self.clip else super()._assists()

    def _tools(self):
        """A clip replays with the tools it was recorded with, yours or not."""
        return frozenset(self.clip.get("tools", ())) if self.clip else super()._tools()

    def _stats(self):
        return super()._stats() if self.number <= len(self.game.levels) else self.scratch

    def _record_death(self, d, x, y):
        return self.game.save.data["total_deaths"]

    def _record_win(self):
        """Nothing campaign-side. A proven clean run with mutators on keeps its own best (per
        combination), the daily keeps today's best, and a finale its best per difficulty.
        Practice rooms keep nothing at all."""
        letter, comment = rank_for_deaths(self.deaths)
        data = {"time": self.level_time, "deaths": self.deaths, "letter": letter, "comment": comment,
                "new_time": False, "new_deaths": False, "payout": [], "earned": 0, "par": None}
        if self.tag == "FINALE":
            proven = self._proven_time()
            if proven is not None:
                new = self.game.save.record_finale(self.number, proven[0], self.difficulty)
                data["finale_best"] = (self.game.save.finale_best(self.number, self.difficulty), new)   # the BEST
        if self.mutators and self.number <= len(self.game.levels):
            proven = self._proven_time()
            if proven is not None:
                seconds = proven[0]
                combo = "+".join(sorted(self.mutators))
                label = " + ".join(MUTATOR_NAMES[m] for m in MUTATORS if m in self.mutators)
                data["mutator_best"] = (label, seconds, self.game.save.record_mutator_run(self.number, combo, seconds))
                if self.daily:
                    data["daily_best"] = (seconds, self.game.save.record_daily(self.daily, seconds))
        if self.on_win:
            proven = self._proven_time()
            data["proof"] = proven is not None
            if proven:
                self.on_win(proven[1], proven[0])
        return data

    def _check_achievements(self):
        pass                                 # nothing was written, so nothing can be earned

    def _complete_items(self):
        return [MenuItem("WATCH AGAIN" if self.clip else "RETRY", "retry"), MenuItem("BACK", "back")]

    def _complete_action(self, action, controls):
        if action == "retry":
            self.game.scenes.switch(SandboxScene(self.game, self.number, self.back, self.clip, self.defn,
                                                 self.mutators, self.daily, self.difficulty, self.on_win))
        elif action in ("back", "next", "levels") or controls.consume("back"):
            self.game.scenes.switch(self.back())

    def _stop_autoplay(self):
        self.game.scenes.switch(self.back())

    def update(self, dt, events):
        if self.clip is not None and self.world.state == "dead" and self.hitstop <= 0:
            # the clip ends where you did: hold on it for a moment, then go back (no respawn)
            Scene.update(self, dt, events)
            self.ended += dt
            self._update_visuals(dt)
            if self.ended > 1.6 or self.game.controls.consume("back"):
                self.game.scenes.switch(self.back())
            return
        super().update(dt, events)


def _share_file():
    """Where a code goes when there's no clipboard (read at call time, so tests can move SAVE_DIR)."""
    return os.path.join(SAVE_DIR, "share_code.txt")


class PacksScene(Scene):
    """Players' levels: every pack in packs/, played off the books on Normal. PROVEN means the pack's
    recorded run really beats the level. Share codes come in here (V) and the editor starts here (E)."""

    music = "menu"
    ROWS = 7

    def __init__(self, game, selected=0, folder=packs.PACK_DIR, quiet=False):
        """quiet: coming back from a level or the editor, so don't repeat the broken-pack note."""
        super().__init__(game)
        self.bg = Background(THEMES["foundry"], seed=47)
        self.folder = folder
        found, skipped = packs.load_packs(folder)
        self.rows = [(pack, i) for pack in found for i in range(len(pack.levels))]
        self.index = max(0, min(selected, len(self.rows) - 1))
        self.top = max(0, self.index - self.ROWS + 1)
        self.note = None                     # [text, colour, seconds left], as in the gallery
        if skipped and not quiet:
            file, why = skipped[0]
            more = f"  (+{len(skipped) - 1} more)" if len(skipped) > 1 else ""
            self._say(PACK_LINES["skipped"].format(file=file, why=why) + more, BLOOD, 6.0)

    def _say(self, text, colour=MUTED, seconds=3.0):
        self.note = [text, colour, seconds]

    def _back_here(self):
        index, folder = self.index, self.folder
        return lambda: PacksScene(self.game, index, folder, quiet=True)

    def _play(self, defn):
        self.game.scenes.switch(SandboxScene(self.game, defn.number, self._back_here(), defn=defn,
                                             difficulty="normal"))

    def _copy(self, audio):
        if not self.rows:
            audio.play("bump")
            return
        pack, i = self.rows[self.index]
        where = packs.copy(packs.level_code(pack.levels[i], pack.proofs[i]), _share_file())
        audio.play("ui_select" if where else "bump")
        self._say(PACK_LINES[{"clipboard": "copied", "file": "copied_file"}.get(where, "copy_failed")],
                  TOXIC if where else BLOOD)

    def _paste(self, audio):
        text = packs.paste(_share_file())
        try:
            if text is None:
                raise ValueError(PACK_LINES["nothing"])
            if text.startswith(packs.RUN_PREFIX):
                clip = packs.read_run_code(text)
                audio.play("ui_select")
                self.game.scenes.switch(SandboxScene(self.game, clip["level"], self._back_here(), clip=clip,
                                                     defn=campaign.find(clip["level"])))
            else:
                defn, _ = packs.read_level_code(text)
                audio.play("ui_select")
                self._play(defn)
        except ValueError as err:
            audio.play("bump")
            why = str(err)
            self._say(why if why == PACK_LINES["nothing"] else PACK_LINES["bad"].format(why=why[:1].upper() + why[1:]),
                      BLOOD, 4.0)

    def update(self, dt, events):
        super().update(dt, events)
        controls, audio = self.game.controls, self.game.audio
        if self.note:
            self.note[2] -= dt
            if self.note[2] <= 0:
                self.note = None
        if controls.consume("back"):
            audio.play("ui_back")
            self.game.scenes.switch(PlayScene(self.game))
            return
        for e in events:
            if e.type == pygame.KEYDOWN and e.key == pygame.K_v:
                self._paste(audio)
                return
            if e.type == pygame.KEYDOWN and e.key == pygame.K_e:
                from editor import EditorScene                 # editor.py builds on this module
                audio.play("ui_select")
                self.game.scenes.switch(EditorScene(self.game, self._back_here(), folder=self.folder))
                return
            if e.type == pygame.KEYDOWN and e.key == pygame.K_c:
                self._copy(audio)
        if not self.rows:
            return
        old = self.index
        if controls.consume("up"):
            self.index = max(0, self.index - 1)
        if controls.consume("down"):
            self.index = min(len(self.rows) - 1, self.index + 1)
        rows = self._layout()
        for e in events:
            if e.type == pygame.MOUSEWHEEL:
                self.index = max(0, min(len(self.rows) - 1, self.index - e.y))
            elif e.type == pygame.MOUSEMOTION:
                for i, r in rows:
                    if r.collidepoint(e.pos):
                        self.index = i
            elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                for i, r in rows:
                    if r.collidepoint(e.pos):
                        audio.play("ui_select")
                        self.index = i
                        pack, n = self.rows[i]
                        self._play(pack.levels[n])
                        return
        if old != self.index:
            audio.play("ui_move")
        self.top = min(self.top, self.index)
        self.top = max(self.top, self.index - self.ROWS + 1)
        if controls.consume("confirm"):
            audio.play("ui_select")
            pack, n = self.rows[self.index]
            self._play(pack.levels[n])

    def _layout(self):
        return [(i, pygame.Rect(VIRTUAL_W // 2 - 470, 150 + (i - self.top) * 58, 940, 50))
                for i in range(self.top, min(len(self.rows), self.top + self.ROWS))]

    def draw(self, surface):
        self.bg.draw(surface, self.time * 10)
        dim(surface, 165)
        draw_text(surface, "LEVEL PACKS", (VIRTUAL_W // 2, 58), 54, PAPER, "display", shadow=INK)
        draw_text(surface, PACK_LINES["subtitle"], (VIRTUAL_W // 2, 104), 20, MUTED)
        if not self.rows:
            empty = TOUCH_LINES["no_packs"] if self.game.controls.touch.active else PACK_LINES["empty"]
            draw_text(surface, empty, (VIRTUAL_W // 2, VIRTUAL_H // 2), 24, MUTED)
        for i, r in self._layout():
            pack, n = self.rows[i]
            defn, live = pack.levels[n], i == self.index
            accent = THEMES[defn.theme]["accent"]
            panel(surface, r, fill=(22, 18, 30, 235), border=(*accent, 210) if live else (255, 255, 255, 34),
                  width=3 if live else 2)
            draw_text(surface, f"{n + 1:02d}", (r.left + 20, r.centery), 26, PAPER, "display", anchor="midleft")
            # names come from strangers: each gets its own column and is cut short to stay in it
            draw_text(surface, clip_text(defn.name.upper(), 18, 290), (r.left + 70, r.centery), 18, accent,
                      bold=True, anchor="midleft")
            by = f"  ·  BY {pack.author.upper()}" if pack.author else ""
            draw_text(surface, clip_text(f"{pack.name.upper()}{by}", 16, 380), (r.centerx + 90, r.centery), 16,
                      MUTED, bold=True)
            draw_text(surface, PROOF_LINES["yes" if pack.verified[n] else "no"], (r.right - 20, r.centery), 16,
                      TOXIC if pack.verified[n] else DIM, bold=True, anchor="midright")
        tagline = self.rows[self.index][0].levels[self.rows[self.index][1]].tagline if self.rows else ""
        if tagline:
            line = f"“{tagline}”"
            draw_text(surface, line, (VIRTUAL_W // 2, 596), fit_size(line, 26, "body", VIRTUAL_W - 80), PAPER)
        if self.note:
            size = fit_size(self.note[0], 22, "body", VIRTUAL_W - 80, True)
            draw_text(surface, clip_text(self.note[0], size, VIRTUAL_W - 80), (VIRTUAL_W // 2, VIRTUAL_H - 88), size,
                      self.note[1], bold=True)
        taps = [(TOUCH_LINES["up"], pygame.K_UP), (TOUCH_LINES["down"], pygame.K_DOWN),
                (TOUCH_LINES["copy"], pygame.K_c)] if self.rows else []
        taps += [(TOUCH_LINES["paste"], pygame.K_v), (TOUCH_LINES["make"], pygame.K_e)]
        if not tap_bar(self, surface, taps):
            draw_text(surface, "ARROWS / MOUSE / WHEEL  choose     ENTER  play     C  copy code     V  paste code     "
                               "E  make one     ESC  back", (VIRTUAL_W // 2, VIRTUAL_H - 38), 18, DIM, bold=True)


class GalleryScene(Scene):
    """Your latest deaths, kept as replays: watch one, save its code, or turn it into a GIF."""

    music = "menu"
    ROWS = 8

    def __init__(self, game, selected=0):
        super().__init__(game)
        self.bg = Background(THEMES["abyss"], seed=91)
        self.clips = list(game.save.data["gallery"])
        self.index = max(0, min(selected, len(self.clips) - 1))
        self.top = max(0, self.index - self.ROWS + 1)
        self.note = None                     # [text, colour, seconds left]
        self.exporting = None                # a clip to turn into a GIF on the next frame

    def _say(self, text, colour=MUTED, seconds=3.0):
        self.note = [text, colour, seconds]

    def _playable(self, clip):
        if not 1 <= clip["level"] <= len(self.game.levels):
            return False
        try:
            ghosts.decode(clip["code"])
            return True
        except ValueError:
            return False

    def _watch(self, audio):
        clip = self.clips[self.index]
        if not self._playable(clip):
            audio.play("bump")
            self._say(GALLERY_LINES["damaged"], BLOOD)
            return
        audio.play("ui_select")
        index = self.index
        self.game.scenes.switch(SandboxScene(self.game, clip["level"], lambda: GalleryScene(self.game, index),
                                             clip=clip))

    def _save_code(self, audio):
        clip = self.clips[self.index]
        if not self._playable(clip):                         # a code nobody could play back
            audio.play("bump")
            self._say(GALLERY_LINES["damaged"], BLOOD)
            return
        where = packs.copy(packs.run_code(clip["level"], clip["mode"], clip.get("spawn"), clip["code"],
                                          clip.get("tools", ())), _share_file())
        if where is None:
            audio.play("bump")
            self._say(PACK_LINES["copy_failed"], BLOOD)
            return
        audio.play("ui_select")
        self._say(GALLERY_LINES["code_saved" if where == "clipboard" else "code_file"], TOXIC)

    def _export(self, clip):
        name = f"death_{clip.get('date', 'someday')}_level{clip['level']:02d}_{self.index + 1}.gif"
        try:
            gallery.export_gif(self.game.levels[clip["level"] - 1], clip, os.path.join(SAVE_DIR, "gallery", name))
        except ImportError:
            self._say(GALLERY_LINES["no_pillow"], BLOOD, 4.0)
            return
        except (ValueError, OSError, IndexError):
            self._say(GALLERY_LINES["failed"], BLOOD)
            return
        self.game.audio.play("checkpoint")
        self._say(GALLERY_LINES["gif_saved"].format(name=name), TOXIC, 4.0)

    def update(self, dt, events):
        super().update(dt, events)
        controls, audio = self.game.controls, self.game.audio
        if self.note:
            self.note[2] -= dt
            if self.note[2] <= 0:
                self.note = None
        if self.exporting is not None:       # drawn "rendering..." last frame; now do the slow part
            clip, self.exporting = self.exporting, None
            self._export(clip)
            return
        if controls.consume("back"):
            audio.play("ui_back")
            self.game.scenes.switch(PlayScene(self.game))
            return
        if not self.clips:
            return
        old = self.index
        if controls.consume("up"):
            self.index = max(0, self.index - 1)
        if controls.consume("down"):
            self.index = min(len(self.clips) - 1, self.index + 1)
        rows = self._layout()
        for e in events:
            if e.type == pygame.KEYDOWN and e.key == pygame.K_c:
                self._save_code(audio)
            elif e.type == pygame.KEYDOWN and e.key == pygame.K_g:
                if settings.WEB:                     # no Pillow in a browser: don't even try
                    audio.play("bump")
                    self._say(WEB_LINES["no_gif"], BLOOD, 4.0)
                elif self._playable(self.clips[self.index]):
                    self.exporting = self.clips[self.index]
                    self._say(GALLERY_LINES["rendering"], MUTED, 9.0)
            elif e.type == pygame.MOUSEWHEEL:
                self.index = max(0, min(len(self.clips) - 1, self.index - e.y))
            elif e.type == pygame.MOUSEMOTION:
                for i, r in rows:
                    if r.collidepoint(e.pos):
                        self.index = i
            elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                for i, r in rows:
                    if r.collidepoint(e.pos):
                        self.index = i
                        self._watch(audio)
                        return
        if old != self.index:
            audio.play("ui_move")
        self.top = min(self.top, self.index)
        self.top = max(self.top, self.index - self.ROWS + 1)
        if controls.consume("confirm"):
            self._watch(audio)

    def _layout(self):
        return [(i, pygame.Rect(VIRTUAL_W // 2 - 470, 150 + (i - self.top) * 58, 940, 50))
                for i in range(self.top, min(len(self.clips), self.top + self.ROWS))]

    def draw(self, surface):
        self.bg.draw(surface, self.time * 10)
        dim(surface, 165)
        draw_text(surface, "DEATH GALLERY", (VIRTUAL_W // 2, 58), 54, PAPER, "display", shadow=INK)
        draw_text(surface, f"Your last {DEATH_GALLERY_SIZE} deaths, kept forever. Well, until the next ones.",
                  (VIRTUAL_W // 2, 104), 20, MUTED)
        if not self.clips:
            draw_text(surface, GALLERY_LINES["empty"], (VIRTUAL_W // 2, VIRTUAL_H // 2), 24, MUTED)
        for i, r in self._layout():
            clip = self.clips[i]
            live = i == self.index
            known = 1 <= clip["level"] <= len(self.game.levels)
            defn = self.game.levels[clip["level"] - 1] if known else None
            accent = THEMES[defn.theme]["accent"] if defn else DIM
            panel(surface, r, fill=(22, 18, 30, 235), border=(*accent, 210) if live else (255, 255, 255, 34),
                  width=3 if live else 2)
            draw_text(surface, f"{clip['level']:02d}", (r.left + 20, r.centery), 26, PAPER, "display", anchor="midleft")
            draw_text(surface, defn.name.upper() if defn else "???", (r.left + 70, r.centery), 18, accent, bold=True,
                      anchor="midleft")
            draw_text(surface, CAUSE_NAMES.get(clip["cause"], clip["cause"]).upper(), (r.centerx + 60, r.centery),
                      18, BLOOD, bold=True)
            tools = "  ·  TOOLS" if clip.get("tools") else ""
            when = f"{DIFFICULTIES[clip['mode']]['label']}{tools}  ·  {clip.get('date', '')}"
            draw_text(surface, when, (r.right - 20, r.centery), 16, MUTED, bold=True, anchor="midright")
        if self.note:
            draw_text(surface, self.note[0], (VIRTUAL_W // 2, VIRTUAL_H - 88), 22, self.note[1], bold=True)
        taps = [(TOUCH_LINES["up"], pygame.K_UP), (TOUCH_LINES["down"], pygame.K_DOWN),      # no wheel on a phone,
                (TOUCH_LINES["copy"], pygame.K_c), (TOUCH_LINES["gif"], pygame.K_g)]         # and a tap on a row plays it
        if not tap_bar(self, surface, taps if self.clips else []):
            draw_text(surface, "ARROWS / MOUSE / WHEEL  choose     ENTER  watch     C  copy code     G  save GIF     "
                               "ESC  back", (VIRTUAL_W // 2, VIRTUAL_H - 38), 18, DIM, bold=True)


def _card_grid(count, top, height, cols=5, centre=False):
    """The level-card grid the race, mutator, practice and finale screens share. `centre` puts a
    short row (the three finales) in the middle of the screen instead of against the left."""
    left = (VIRTUAL_W - min(count, cols) * 228 + 20) // 2 if centre else 72
    return [pygame.Rect(left + (i % cols) * 228, top + (i // cols) * (height + 16), 208, height) for i in range(count)]


def _pick_card(cards, index, controls, events, cols=5):
    """Arrow keys and the mouse over a card grid. Returns (new index, the card clicked or None)."""
    count = len(cards)
    if controls.consume("left"):
        index -= 1
    if controls.consume("right"):
        index += 1
    if controls.consume("up"):
        index -= cols
    if controls.consume("down"):
        index += cols
    index = max(0, min(count - 1, index))
    clicked = None
    for e in events:
        for i, r in enumerate(cards):
            if r.collidepoint(getattr(e, "pos", (-1, -1))):
                if e.type == pygame.MOUSEMOTION:
                    index = i
                elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                    index = clicked = i
    return index, clicked


def _lift(anims, index, count, dt):
    """Ease the selected card up and the rest back down (draw them with _lifted)."""
    for i in range(count):
        anims[i] = damp(anims.get(i, 0.0), 1.0 if i == index else 0.0, 14, dt)


def _lifted(rect, a):
    """A card grown and lifted by its ease `a` (0 to 1), as on level select."""
    return rect.inflate(int(12 * a), int(12 * a)).move(0, int(-5 * a))


class MutatorScene(Scene):
    """Levels you've cleared, played again with a rule changed - and the daily, the same for everyone.
    Off the books (the sandbox): only each mutator combination's best clean time is kept."""

    music = "menu"
    KEYS = {pygame.K_1 + i: m for i, m in enumerate(MUTATORS)}    # 1 / 2 / 3, in the order the chips show

    def __init__(self, game, selected=None, mutators=frozenset()):
        super().__init__(game)
        self.bg = Background(THEMES["grove"], seed=63)
        save = game.save
        self.levels = [lv for lv in game.levels if save.level_stats(lv.number)["completed"]]
        self.index = next((i for i, lv in enumerate(self.levels) if lv.number == selected), 0)
        self.mutators = set(mutators)
        day = datetime.date.today()
        self.today = day.isoformat()
        self.daily = director.daily_pick(day, len(game.levels))         # (level, mutator)
        self.note = None
        self.anims = {}

    def _combo(self):
        return "+".join(sorted(self.mutators))

    def _play(self, number, mutators, daily=None):
        mine = set(self.mutators)                     # back here with your own pick, even after the daily
        self.game.scenes.switch(SandboxScene(self.game, number, lambda: MutatorScene(self.game, number, mine),
                                             mutators=frozenset(mutators), daily=daily))

    def update(self, dt, events):
        super().update(dt, events)
        controls, audio = self.game.controls, self.game.audio
        if self.note:
            self.note[1] -= dt
            if self.note[1] <= 0:
                self.note = None
        for e in events:
            toggled = None
            if e.type == pygame.KEYDOWN and e.key in self.KEYS:
                toggled = self.KEYS[e.key]
            elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:          # the chips are buttons too
                toggled = next((m for m, chip in zip(MUTATORS, self._chips()) if chip.collidepoint(e.pos)), None)
            if toggled:
                self.mutators ^= {toggled}
                audio.play("ui_move")
            elif e.type == pygame.KEYDOWN and e.key == pygame.K_TAB:          # D is "right" on WASD
                level, mutator = self.daily
                if any(lv.number == level for lv in self.levels):
                    audio.play("ui_select")
                    self._play(level, {mutator}, daily=self.today)
                    return
                audio.play("bump")
                self.note = [MUTATOR_LINES["locked"].format(n=level), 3.0]
        if controls.consume("back"):
            audio.play("ui_back")
            self.game.scenes.switch(PlayScene(self.game))
            return
        if not self.levels:
            return
        old = self.index
        self.index, clicked = _pick_card(self._layout(), self.index, controls, events)
        if old != self.index:
            audio.play("ui_move")
        _lift(self.anims, self.index, len(self.levels), dt)
        if clicked is not None or controls.consume("confirm"):
            if not self.mutators:
                audio.play("bump")
                self.note = [TOUCH_LINES["pick_mutator"] if controls.touch.active else MUTATOR_LINES["none"], 3.0]
            else:
                audio.play("ui_select")
                self._play(self.levels[self.index].number, self.mutators)

    def _chips(self):
        return [pygame.Rect(VIRTUAL_W // 2 + (i - 1) * 350 - 165, 140, 330, 56) for i in range(len(MUTATORS))]

    def _layout(self):
        return _card_grid(len(self.levels), 236, 80)

    def draw(self, surface):
        self.bg.draw(surface, self.time * 12)
        dim(surface, 165)
        save = self.game.save
        draw_text(surface, "MUTATORS", (VIRTUAL_W // 2, 58), 54, PAPER, "display", shadow=INK)
        draw_text(surface, "Same levels. Worse ideas.", (VIRTUAL_W // 2, 104), 20, MUTED)
        for i, (m, chip) in enumerate(zip(MUTATORS, self._chips())):
            on = m in self.mutators
            panel(surface, chip, fill=(60, 20, 34, 235) if on else (22, 18, 30, 235),
                  border=(*BLOOD, 220) if on else (255, 255, 255, 34), width=3 if on else 2)
            draw_text(surface, f"{i + 1}  {MUTATOR_NAMES[m]}", (chip.centerx, chip.top + 20), 20,
                      PAPER if on else MUTED, bold=True)
            draw_text(surface, MUTATOR_HINTS[m], (chip.centerx, chip.top + 41), 14, MUTED if on else DIM, bold=True)
        if not self.levels:
            draw_text(surface, MUTATOR_LINES["empty"], (VIRTUAL_W // 2, VIRTUAL_H // 2), 22, MUTED)
        combo = self._combo()
        for i, (defn, r0) in enumerate(zip(self.levels, self._layout())):
            r = _lifted(r0, self.anims.get(i, 0.0))
            live = i == self.index
            accent = THEMES[defn.theme]["accent"]
            panel(surface, r, fill=(22, 18, 30, 235), border=(*accent, 210) if live else (255, 255, 255, 34),
                  width=3 if live else 2)
            draw_text(surface, f"{defn.number:02d}", (r.left + 16, r.top + 22), 26, PAPER, "display", anchor="midleft")
            draw_text(surface, defn.name.upper(), (r.left + 16, r.top + 46), 15, accent, bold=True, anchor="midleft")
            best = save.level_stats(defn.number)["mutators"].get(combo) if combo else None
            if best is not None:
                draw_text(surface, f"BEST {format_time(best)}", (r.left + 16, r.bottom - 14), 15, MUTED, bold=True,
                          anchor="midleft")
        level, mutator = self.daily
        best = save.daily_best(self.today)
        daily = (f"TODAY'S DAILY:  LEVEL {level:02d} {self.game.levels[level - 1].name.upper()}  +  "
                 f"{MUTATOR_NAMES[mutator]}  ·  BEST {format_time(best) if best is not None else '-'}")
        if not tap_bar(self, surface, [(TOUCH_LINES["daily"], pygame.K_TAB)]):
            daily += "  ·  TAB  play it"
            draw_text(surface, "1 / 2 / 3  mutators     ARROWS / MOUSE  choose     ENTER  play     TAB  daily     "
                               "ESC  back", (VIRTUAL_W // 2, VIRTUAL_H - 38), 18, DIM, bold=True)
        draw_text(surface, daily, (VIRTUAL_W // 2, 620), 18, GOLD, bold=True)
        if self.note:
            draw_text(surface, self.note[0], (VIRTUAL_W // 2, 652), 18, BLOOD, bold=True)


class PracticeScene(Scene):
    """One short room per trap, to learn it before the level that springs it on you. Off the books."""

    music = "menu"

    def __init__(self, game, selected=0):
        super().__init__(game)
        self.bg = Background(THEMES["ruins"], seed=27)
        self.rooms = bonus.PRACTICE
        self.seen = bonus.first_seen(game.levels)        # {room: first level with that trap}
        self.index = max(0, min(selected, len(self.rooms) - 1))
        self.anims = {}

    def update(self, dt, events):
        super().update(dt, events)
        controls, audio = self.game.controls, self.game.audio
        if controls.consume("back"):
            audio.play("ui_back")
            self.game.scenes.switch(PlayScene(self.game))
            return
        old = self.index
        self.index, clicked = _pick_card(self._layout(), self.index, controls, events)
        if old != self.index:
            audio.play("ui_move")
        _lift(self.anims, self.index, len(self.rooms), dt)
        if clicked is not None or controls.consume("confirm"):
            audio.play("ui_select")
            room, index = self.rooms[self.index], self.index
            self.game.scenes.switch(SandboxScene(self.game, room.number, lambda: PracticeScene(self.game, index),
                                                 defn=room))

    def _layout(self):
        # four rows of 88 px cards end at y 540: clear of the tagline (596) and the footer (room for 20)
        return _card_grid(len(self.rooms), 140, 88)

    def draw(self, surface):
        self.bg.draw(surface, self.time * 12)
        dim(surface, 165)
        draw_text(surface, "PRACTICE", (VIRTUAL_W // 2, 58), 54, PAPER, "display", shadow=INK)
        draw_text(surface, "One trap at a time. Nothing here counts. Nothing here forgives either.",
                  (VIRTUAL_W // 2, 104), 20, MUTED)
        for i, (room, r0) in enumerate(zip(self.rooms, self._layout())):
            r = _lifted(r0, self.anims.get(i, 0.0))
            live = i == self.index
            accent = THEMES[room.theme]["accent"]
            panel(surface, r, fill=(22, 18, 30, 235), border=(*accent, 210) if live else (255, 255, 255, 34),
                  width=3 if live else 2)
            draw_text(surface, room.name.upper(), (r.left + 16, r.top + 24), 17, accent, bold=True, anchor="midleft")
            first = self.seen.get(room.number)
            where = f"FIRST IN LEVEL {first:02d}" if first else "NOT IN THE CAMPAIGN YET"
            if "C" in bonus.ROOMS[i][4] and self.game.save.difficulty == "brutal":
                where = "ONLY LIES ON NORMAL"               # Brutal has no checkpoints, real or fake
            draw_text(surface, where, (r.left + 16, r.bottom - 40), 15, MUTED, bold=True, anchor="midleft")
            par = ghosts.par(room.number, self.game.save.difficulty)
            if par:
                draw_text(surface, f"BOT {format_time(par)}", (r.left + 16, r.bottom - 18), 15, DIM, bold=True,
                          anchor="midleft")
        room = self.rooms[self.index]
        draw_text(surface, f"“{room.tagline}”", (VIRTUAL_W // 2, 596), 26, PAPER)
        draw_text(surface, "ARROWS / MOUSE  choose     ENTER  practice     ESC  back",
                  (VIRTUAL_W // 2, VIRTUAL_H - 38), 18, DIM, bold=True)


class FinaleScene(Scene):
    """One timed level per act (bonus.FINALES), unlocked by clearing that act's last level on this
    difficulty. Off the books (the sandbox): only your best clean time per difficulty is kept."""

    music = "menu"

    def __init__(self, game, selected=0):
        super().__init__(game)
        self.bg = Background(THEMES["abyss"], seed=41)
        self.finales = bonus.FINALES
        self.index = max(0, min(selected, len(self.finales) - 1))
        self.anims = {}

    def _gate(self, defn):
        """The campaign level that unlocks this finale: its act's last one."""
        return campaign.last_of_act(defn.act, self.game.levels)

    def _unlocked(self, defn):
        return self.game.save.level_stats(self._gate(defn))["completed"]

    def update(self, dt, events):
        super().update(dt, events)
        controls, audio = self.game.controls, self.game.audio
        if controls.consume("back"):
            audio.play("ui_back")
            self.game.scenes.switch(PlayScene(self.game))
            return
        old = self.index
        self.index, clicked = _pick_card(self._layout(), self.index, controls, events, cols=3)
        if old != self.index:
            audio.play("ui_move")
        _lift(self.anims, self.index, len(self.finales), dt)
        if clicked is not None or controls.consume("confirm"):
            defn, index = self.finales[self.index], self.index
            if not self._unlocked(defn):
                audio.play("bump")
                return
            audio.play("ui_select")
            self.game.scenes.switch(SandboxScene(self.game, defn.number, lambda: FinaleScene(self.game, index),
                                                 defn=defn))

    def _layout(self):
        return _card_grid(len(self.finales), 250, 180, cols=3, centre=True)

    def draw(self, surface):
        self.bg.draw(surface, self.time * 12)
        dim(surface, 165)
        save = self.game.save
        draw_text(surface, "FINALES", (VIRTUAL_W // 2, 58), 54, PAPER, "display", shadow=INK)
        draw_text(surface, FINALE_LINES["subtitle"], (VIRTUAL_W // 2, 104), 20, MUTED)
        for i, (defn, r0) in enumerate(zip(self.finales, self._layout())):
            r = _lifted(r0, self.anims.get(i, 0.0))
            live = i == self.index
            unlocked = self._unlocked(defn)
            accent = THEMES[defn.theme]["accent"]
            panel(surface, r, fill=(22, 18, 30, 235) if unlocked else (14, 12, 18, 235),
                  border=(*accent, 210) if live else (255, 255, 255, 34), width=3 if live else 2)
            draw_text(surface, FINALE_LINES["card"].format(act=ACTS[defn.act]["name"]), (r.left + 16, r.top + 26),
                      17, PAPER if unlocked else DIM, bold=True, anchor="midleft")
            draw_text(surface, defn.name.upper(), (r.left + 16, r.top + 60), 22, accent if unlocked else DIM,
                      bold=True, anchor="midleft")
            draw_clock(surface, (r.left + 25, r.bottom - 64), 18, MUTED if unlocked else DIM)
            draw_text(surface, FINALE_LINES["limit"].format(time=format_time(defn.time_limit)),
                      (r.left + 42, r.bottom - 64), 17, MUTED if unlocked else DIM, bold=True, anchor="midleft")
            if not unlocked:
                draw_lock(surface, (r.right - 34, r.top + 34), 30, DIM)
                draw_text(surface, FINALE_LINES["locked"].format(n=self._gate(defn)), (r.left + 16, r.bottom - 28),
                          15, DIM, bold=True, anchor="midleft")
                continue
            best = save.finale_best(defn.number)
            draw_text(surface, FINALE_LINES["best"].format(time=format_time(best)) if best is not None
                      else FINALE_LINES["no_best"], (r.left + 16, r.bottom - 28), 17, GOLD if best is not None else DIM,
                      bold=True, anchor="midleft")
        line = f"“{self.finales[self.index].tagline}”"
        draw_text(surface, line, (VIRTUAL_W // 2, 596), fit_size(line, 26, "body", VIRTUAL_W - 80), PAPER)
        draw_text(surface, FINALE_LINES["rules"].format(mode=DIFFICULTIES[save.difficulty]["label"]),
                  (VIRTUAL_W // 2, 632), 18, BLOOD if save.difficulty == "brutal" else MUTED, bold=True)
        draw_text(surface, "ARROWS / MOUSE  choose     ENTER  play     ESC  back",
                  (VIRTUAL_W // 2, VIRTUAL_H - 38), 18, DIM, bold=True)
