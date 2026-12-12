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
from world_art import impact, pace_ghost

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
                      TOOLS, TOOL_NAMES, TOOL_HINTS, TOOL_LINES, BOARD_SIZE, TOUCH_LINES, WEB_LINES)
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
import look
from look import focus_rail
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
            self.fade = 1.0 if look.reduced(self.game) else min(1.0, self.fade + dt / self.FADE_TIME)
            if self.fade >= 1.0:
                self.leave_all(self.pending)
                self.stack = [self.pending]
                self.pending.enter()
                self.pending = None
                self.fade_dir = -1
            self.game.controls.pressed.clear()
            events = []
        elif self.fade_dir == -1:
            self.fade = 0.0 if look.reduced(self.game) else max(0.0, self.fade - dt / self.FADE_TIME)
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


class ChoiceScene(Scene):
    """A modal over its caller, with the safe action first."""

    overlay = True

    def __init__(self, game, title, lines, actions, kicker="DON'T EVEN BOTHER"):
        super().__init__(game)
        self.title, self.lines, self.kicker = title, lines, kicker
        self.callbacks = dict(actions)
        self.menu = Menu([MenuItem(label, label) for label in self.callbacks],
                         center=(640, 511), spacing=55, width=336, size=22,
                         columns=len(actions), gap=20, align="split", buttons=True)

    def update(self, dt, events):
        controls = self.game.controls
        action = self.menu.update(dt, controls, events, self.game.audio)
        if action is not None or controls.consume("back"):
            self.game.scenes.pop()
            callback = self.callbacks.get(action)
            if callback:
                callback()

    def draw(self, surface):
        dim(surface, 189)
        look.dialog(surface, pygame.Rect(246, 152, 788, 416), self.title, self.lines, kicker=self.kicker)
        self.menu.draw(surface)
        look.action_rail(surface, [("Arrows", "Move"), ("Enter", "Select"), ("Esc", "Close")],
                         device=look.device(self.game))


class RecoveryScene(Scene):
    music = "menu"

    def __init__(self, game):
        super().__init__(game)
        problem, backup = game.save.recovery
        copy = (f"Backup: {backup}" if backup and backup.startswith("browser storage")
                else f"Backup: {os.path.basename(backup)}" if backup
                else "A backup could not be created.")
        tail = ("This session runs without saving to protect the existing file." if game.save.write_blocked
                else "You can continue with the data this version can open.")
        self.lines = [problem, copy, tail]
        self.menu = Menu([MenuItem("Continue", "continue")], (454, 511), width=336, size=24,
                         align="split", buttons=True)

    def update(self, dt, events):
        controls = self.game.controls
        if self.menu.update(dt, controls, events, self.game.audio) or controls.consume("back"):
            self.game.save.recovery = None
            self.game.scenes.switch(TitleScene(self.game))

    def draw(self, surface):
        look.backdrop(surface)
        look.dialog(surface, pygame.Rect(246, 152, 788, 416), "Save recovery", self.lines)
        self.menu.draw(surface)
        look.action_rail(surface, [("Enter", "Continue")], device=look.device(self.game))


# The same launcher works for keyboard, pad, mouse and browser taps.
ACTION_BUTTON = pygame.Rect(1052, 659, 180, 46)


def action_sheet(scene, events, title, actions):
    controls = scene.game.controls
    if (look.device(scene.game) == "gamepad" and controls.consume("pause")) or any(
            (e.type == pygame.KEYDOWN and e.key == pygame.K_F2) or
            (e.type == pygame.MOUSEBUTTONDOWN and e.button == 1 and ACTION_BUTTON.collidepoint(e.pos))
            for e in events):
        scene.game.scenes.push(ActionScene(scene.game, title, actions))
        return True
    return False


def draw_action_button(surface, game):
    trigger = "Start" if look.device(game) == "gamepad" else "F2"
    look.row(surface, ACTION_BUTTON, "Actions", trigger, size=18)


class ActionScene(Scene):
    overlay = True

    def __init__(self, game, title, actions):
        super().__init__(game)
        self.title = title
        self.callbacks = dict(actions)
        self.editor = title == "Editor actions"
        self.menu = Menu([MenuItem(label, label) for label in self.callbacks] + [MenuItem("Back", "back")],
                         (352, 406) if self.editor else (640, 415),
                         spacing=48 if self.editor else 52, width=608 if self.editor else 340,
                         size=23 if self.editor else 21, columns=1 if self.editor else 2, gap=20,
                         align="split", buttons=True)

    def update(self, dt, events):
        controls = self.game.controls
        action = self.menu.update(dt, controls, events, self.game.audio)
        if action is not None or controls.consume("back"):
            self.game.scenes.pop()
            if action in self.callbacks:
                self.callbacks[action]()

    def draw(self, surface):
        if self.editor:
            look.page(surface, "DEB   /   LEVEL EDITOR", self.title,
                      [("Arrows", "Move"), ("Enter", "Select"), ("Esc", "Return to grid")],
                      device=look.device(self.game))
            self.menu.draw(surface)
            locked = "Save locked" in self.callbacks
            look.narrator_strip(surface, "Beat this grid to unlock Save." if locked else "This grid has a verified clear.",
                                pos=(724, 210), width=506, label="SAVE LOCKED" if locked else "SAVE READY")
            guidance = ("D-pad moves. A paints. X erases. Bumpers change the brush." if look.device(self.game) == "gamepad"
                        else "Arrows move the cursor. Space paints. Delete erases. Q and E change the brush.")
            draw_text(surface, "On the grid", (724, 366), 29, PAPER, "body", bold=True, anchor="midleft")
            for i, line in enumerate(look.wrap_text(guidance, 22, 500)):
                draw_text(surface, line, (724, 408 + i * 30), 22, look.MUTED, "body", anchor="midleft")
            return
        dim(surface, 189)
        look.dialog(surface, pygame.Rect(246, 152, 788, 416), self.title, kicker="ACTIONS")
        self.menu.draw(surface)
        look.action_rail(surface, [("Arrows", "Move"), ("Enter", "Select"), ("Esc", "Back")],
                         device=look.device(self.game))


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
                destination = RecoveryScene if getattr(self.game.save, "recovery", None) else TitleScene
                self.game.scenes.switch(destination(self.game))

    def _alpha(self, limit):
        t = self.phase_time
        a = min(1.0, t / 0.5, max(0.0, (limit - t) / 0.5))
        return int(255 * max(0.0, a))

    def draw(self, surface):
        surface.blit(look.scratch_field(), (0, 0))
        cx = VIRTUAL_W // 2
        reduced = look.reduced(self.game)
        if self.phase == 0:
            a = 255 if reduced else self._alpha(self.WARNING_TIME)
            layer = pygame.Surface((VIRTUAL_W, VIRTUAL_H), pygame.SRCALPHA)
            draw_text(layer, "BEFORE YOU PLAY", (cx, 150), 18, look.RED, "mono", bold=True)
            draw_text(layer, "A FAIR WARNING", (cx, 232), 76, PAPER, "display")
            lines = ["This game contains flashing lights, screen shake,",
                     "invisible spikes and a narrator who does not like you.",
                     "",
                     "Screen shake and film grain can be turned down in Settings.",
                     "Headphones recommended. Patience required."]
            y = 330
            for i, line in enumerate(lines):
                if line:
                    draw_text(layer, line, (cx, y), 24 if i < 2 else 20, PAPER if i < 2 else look.MUTED, "body")
                y += 40 if i < 2 else 34
            layer.set_alpha(a)
            surface.blit(layer, (0, 0))
            look.action_rail(surface, [("Any key", "Skip")], None, look.device(self.game))
        elif self.phase == 1:
            a = 255 if reduced else self._alpha(self.LOGO_TIME)
            layer = pygame.Surface((VIRTUAL_W, VIRTUAL_H), pygame.SRCALPHA)
            mark = look.wordmark(520)
            layer.blit(mark, mark.get_rect(center=(cx, 270)))
            draw_text(layer, f"{STUDIO_NAME.upper()}   /   A GAME BY {DEVELOPER_NAME.upper()}", (cx, 500), 16, PAPER, "mono",
                      bold=True)
            layer.set_alpha(a)
            surface.blit(layer, (0, 0))
            look.action_rail(surface, [("Any key", "Skip")], None, look.device(self.game))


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
    LEFT = 62
    PANEL = pygame.Rect(535, 21, 700, 617)   # the poster is one labelled target: the skins, awards and tools collection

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
        # a fresh save leads with New game; a returning player leads with Continue
        items = [MenuItem("Continue", "play")] if has_progress else []
        items.append(MenuItem("New game", "new"))
        items += [
            MenuItem("Play", "play_menu"),
            MenuItem("Settings", "settings"),
            MenuItem("Credits", "credits"),
            MenuItem("Quit", "quit"),
        ]
        self.has_progress = has_progress
        # left command column: 388 wide, 49 pitch from y334 (plate 01)
        self.menu = Menu(items, center=(self.LEFT + 194, 334 + (len(items) - 1) * 49 // 2 + 22), spacing=49,
                         width=388, size=30, align="split")
        self.confirm = None
        self.glitch = 0.0
        self.next_glitch = 2.5
        self.focus = "menu"        # or "character", the skins button on the right

    def _open_quit_dialog(self):
        deaths = self.game.save.data["total_deaths"]
        self.game.scenes.push(ChoiceScene(
            self.game, next(text for limit, text in QUIT_LINES if deaths >= limit).format(n=deaths),
            ["Saved progress will be here when you return."],
            [("Stay", None), ("Quit anyway", self.game.quit)],
        ))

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
        elif action == "quit" or controls.consume("back"):
            self._open_quit_dialog()

    def draw_title(self, surface, y=None):
        surface.blit(look.wordmark(478), (self.LEFT, 36))

    def draw_character(self, surface):
        """The chase poster opens the collection and reflects the equipped colours."""
        save = self.game.save
        skin = cosmetics.equipped(save)
        selected = self.focus == "character"
        surface.blit(look.poster(700, None if skin.id == "default" else skin), (535, 21))
        tag = pygame.Rect(0, 0, 360, 54)
        tag.bottomright = (1190, 628)
        look.sheet(surface, tag)
        draw_text(surface, "Skins  /  Awards  /  Tools", (tag.left + 22, tag.centery), 23, look.INK, "body",
                  anchor="midleft", bold=True)
        draw_text(surface, ">", (tag.right - 24, tag.centery), 23, look.INK, "body", anchor="center", bold=True)
        if selected:
            look.focus_rail(surface, tag, on_paper=True, wedge=False)
        if save.spite:
            sp = pygame.Rect(0, 0, 150, 34)
            sp.bottomright = (tag.right, tag.top - 10)
            look.slab(surface, sp, look.BLACK)
            look.draw_mark(surface, "coin", sp.left + 20, sp.centery, 22, GOLD)
            draw_text(surface, f"{save.spite} {CURRENCY}", (sp.left + 40, sp.centery), 17, GOLD, "mono", anchor="midleft", bold=True)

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
        surface.blit(look.scratch_field(), (0, 0))
        self.draw_title(surface)
        self.draw_character(surface)
        self.menu.draw(surface, show_cursor=self.focus == "menu")
        deaths = self.game.save.data["total_deaths"]
        name = self.game.save.player_name
        label = f"{name}  /  {deaths} lifetime deaths" if name else f"{deaths} lifetime deaths"
        label = f"Wearing {cosmetics.equipped(self.game.save).name}  /  " + label
        draw_text(surface, label, (48, 618), 18, look.MUTED, "mono", anchor="midleft", bold=True)
        look.action_rail(surface, [("Arrows", "Move"), ("Enter", "Select"), ("Esc", "Quit")],
                         right=f"{STUDIO_NAME}  /  v{VERSION}", device=look.device(self.game))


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
        self.cards = [pygame.Rect(54, 301, 342, 132), pygame.Rect(453, 208, 759, 278),
                      pygame.Rect(54, 454, 342, 44)]
        self.anim = [0.0, 0.0, 0.0]
        self._pick_line()
        self.confirm = None          # second chance when picking Normal
        self.flash = 0.0
        self.normal_rect = pygame.Rect(self.cards[0])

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
            self.game.scenes.push(StoryScene(self.game))
        elif chosen == 1:
            self._commit("brutal")
        elif chosen == 0:
            audio.play("troll")
            self.confirm = Menu([MenuItem("Keep Normal", "normal"), MenuItem("Switch to Brutal", "brutal")],
                                center=(640, 511), spacing=55, width=336, size=23, columns=2,
                                gap=20, align="split", buttons=True)
        if controls.consume("back"):
            audio.play("ui_back")
            self.game.scenes.switch(TitleScene(self.game))
        for i in range(len(self.cards)):
            self.anim[i] = damp(self.anim[i], 1.0 if i == self.choice else 0.0, 12, dt)

    def draw(self, surface):
        surface.blit(look.scratch_field(), (0, 0))
        reduced = look.reduced(self.game)
        # shared header: kicker left, status right, rule under the title
        draw_text(surface, "DEB   /   " + ("NEW GAME" if self.from_title else "DIFFICULTY"), (48, 32), 18, look.RED,
                  "mono", anchor="topleft", bold=True)
        draw_text(surface, "PROGRESS SAVES SEPARATELY", (1232, 32), 18, look.MUTED, "mono", anchor="topright", bold=True)
        draw_text(surface, "PICK YOUR DIFFICULTY", (48, 58), 70, PAPER, "display", anchor="topleft")
        pygame.draw.line(surface, look.DRY, (48, 160), (1232, 160), 2)
        # --- NORMAL: small, grey, a bit embarrassing
        r = pygame.Rect(self.cards[0])
        lines = look.wrap_text("Checkpoints. Forgiving jumps.", 22, r.w - 48, "body", False)
        pygame.draw.rect(surface, look.BLACK, r.move(6, 7))
        pygame.draw.rect(surface, look.RAISED, r)
        pygame.draw.rect(surface, look.INK, r, 2)
        draw_text(surface, "Normal", (r.x + 24, r.y + 24), 30, look.MUTED, "body", anchor="topleft", bold=True)
        for i, text in enumerate(lines):
            draw_text(surface, text, (r.x + 24, r.y + 66 + i * 30), 22, PAPER, "body", anchor="topleft")
        self.normal_rect = r
        if self.choice == 0:
            look.focus_rail(surface, r)
        # --- Story: a plain informational line, not a button
        srow = pygame.Rect(54, max(476, self.normal_rect.bottom + 34) - 22, 342, 44)
        draw_text(surface, "Story Mode   /   Coming soon", (srow.x + 4, srow.centery), 18, look.MUTED, "mono",
                  anchor="midleft", bold=True)
        self.cards[2] = srow
        if self.choice == 2:
            look.focus_rail(surface, srow, wedge=False)
        # --- BRUTAL: big, red; the only place with unequal scale and a slow pulse
        pulse = 0 if reduced or self.time >= 3.6 else round(4 * (1 - math.cos(self.time * math.tau / 1.8)))
        r = self.cards[1]
        if self.choice == 1:
            pygame.draw.rect(surface, look.BLACK, r.inflate(36, 36))
            pygame.draw.rect(surface, PAPER, r.inflate(36, 36), 3)
        look.sheet(surface, r.inflate(pulse, pulse), look.RED, shadow=self.choice != 1)
        draw_text(surface, "I DARE YOU", (r.x + 32, r.y + 22), 18, look.BLACK, "mono", anchor="topleft", bold=True)
        draw_text(surface, "BRUTAL", (r.x + 26, r.y + 36), 150, look.BLACK, "display", anchor="topleft")
        skin = cosmetics.get("masochist")
        draw_skin_preview(surface, skin, (r.right - 100, r.y + 118), 3.6)
        for i, text in enumerate(look.wrap_text("No checkpoints by default. Coward Mode can restore them. "
                                               "Faster traps, extra hazards and tighter jumps.", 24, r.w - 64, "body", True)):
            draw_text(surface, text, (r.x + 32, r.bottom - 74 + i * 30), 24, look.BLACK, "body", anchor="topleft", bold=True)
        # narrator reacts to what you're pointing at; focus never commits
        look.narrator_strip(surface, self.line, brutal=self.choice == 1, pos=(193, 531), width=895)
        action_hints = [("Arrows", "Move"), ("Enter", "Select"), ("Esc", "Back")]
        look.action_rail(surface, action_hints, device=look.device(self.game))
        if self.confirm:
            dim(surface, 189)                                # 74% scrim
            box = pygame.Rect(246, 152, 788, 416)
            look.sheet(surface, box)
            draw_text(surface, "ARE YOU SURE?", (box.centerx, 258), 51, look.INK, "display")
            for i, text in enumerate(look.wrap_text("Normal keeps checkpoints. Brutal removes them by default. Real "
                                                   "players pick Brutal. Just saying.", 24, 706, "body", True)):
                draw_text(surface, text, (box.centerx, 316 + i * 32), 24, look.INK, "body", bold=True)
            self.confirm.draw(surface)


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
    COLS = 5
    AWARD_COLS = 4
    AWARD_ROWS = 4                  # rows of awards on screen; the rest scroll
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
        self.award_index = 0        # the award being inspected
        self.action_rect = pygame.Rect(0, 0, 0, 0)
        self.tool_index = 0

    def _award_scroll_max(self):
        return max(0, -(-len(achievements.ACHIEVEMENTS) // self.AWARD_COLS) - self.AWARD_ROWS)

    def _layout(self):
        cards = []
        for i in range(len(self.skins)):
            col, row = i % self.COLS, i // self.COLS
            cards.append(pygame.Rect(48 + col * 152, 184 + row * 149, 140, 136))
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
            self._update_awards(controls, audio, events)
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
                if self.action_rect.collidepoint(e.pos):
                    self._choose(audio)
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

    def _update_awards(self, controls, audio, events):
        count, cols = len(achievements.ACHIEVEMENTS), self.AWARD_COLS
        old = self.award_index
        step = ((1 if controls.consume("right") else 0) - (1 if controls.consume("left") else 0)
                + cols * ((1 if controls.consume("down") else 0) - (1 if controls.consume("up") else 0)))
        self.award_index = max(0, min(count - 1, self.award_index + step))
        wheel = -sum(e.y for e in events if e.type == pygame.MOUSEWHEEL)
        top = max(0, min(self._award_scroll_max(), self.award_top + wheel))
        row = self.award_index // cols
        if wheel:
            self.award_top = top
        for e in events:                                       # the mouse inspects what it rests on
            if e.type in (pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN):
                for i in range(self.award_top * cols, min(count, (self.award_top + self.AWARD_ROWS) * cols)):
                    if self._award_slot(i).collidepoint(e.pos):
                        self.award_index = i
        row = self.award_index // cols
        self.award_top = max(0, min(self._award_scroll_max(), self.award_top))
        if row < self.award_top:
            self.award_top = row
        elif row >= self.award_top + self.AWARD_ROWS:
            self.award_top = row - self.AWARD_ROWS + 1
        self.award_index = max(self.award_top * cols, min(count - 1, (self.award_top + self.AWARD_ROWS) * cols - 1,
                                                           self.award_index))
        if self.award_index != old:
            audio.play("ui_move")
        if controls.consume("back"):
            audio.play("ui_back")
            self.game.scenes.switch(TitleScene(self.game))

    # ------------------------------------------------------------ tools
    def _tool_rows(self):
        return [pygame.Rect(48 + i * 605, 190, 569, 336) for i in range(len(TOOLS))]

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

    def _tab_words(self):
        """(word, x, width) of the page names at the top, shared by drawing and tapping."""
        x = 48
        for word in ("DEB", "/", *[p.upper() for p in self.PAGES]):
            width = render_text(word, 18, look.PAPER, "mono", True).get_width()
            yield word, x, width
            x += width + 24

    def _tab_rects(self):
        """A finger-sized box around each page name."""
        return [pygame.Rect(x - 10, 14, width + 20, 56)
                for word, x, width in self._tab_words() if word.lower() in self.PAGES]

    def _draw_tabs(self, surface, title, status, hints):
        """Page chrome: DEB / SKINS / AWARDS / TOOLS with the current page in paper and underlined."""
        look.page(surface, None, title, hints, device=look.device(self.game), status=status)
        for word, x, width in self._tab_words():
            live = word.lower() == self.page
            surface.blit(render_text(word, 18, look.PAPER if live else look.RED, "mono", True), (x, 32))
            if live:
                pygame.draw.rect(surface, look.PAPER, (x, 54, width, 3))

    def _draw_tools(self, surface):
        save = self.game.save
        on = achievements.tools_on(save)
        keymap = getattr(self.game.controls, "keymap", KEYMAP)
        keys = " / ".join(key_name(k) for k in keymap["dash"]) or "No key"
        self._draw_tabs(surface, "Tools", "Earn only", [("Arrows", "Move"), ("Enter", "Toggle unlocked tool"),
                                                         ("Tab", "Next page"), ("Esc", "Back")])
        glyph = {"double_jump": "JUMP x2", "dash": ">>"}
        for i, (tool, r) in enumerate(zip(TOOLS, self._tool_rows())):
            award = achievements.TOOL_AWARDS[tool]
            got = achievements.has(save, award.id)
            live = i == self.tool_index
            ink = look.INK if got else look.PAPER
            look.sheet(surface, r, fill=look.PAPER if got else look.RAISED)
            if live:
                look.focus_rail(surface, r, on_paper=got, wedge=False)
            draw_text(surface, TOOL_NAMES[tool], (r.x + 30, r.y + 56), 56, ink, "display", anchor="midleft")
            draw_text(surface, glyph.get(tool, ""), (r.right - 34, r.y + 58), 20, ink, "mono", anchor="midright", bold=True)
            for j, line in enumerate(look.wrap_text(TOOL_HINTS[tool].format(keys=keys), 20, r.w - 220, "body", False)[:3]):
                draw_text(surface, line, (r.x + 30, r.y + 112 + j * 26), 20, ink, "body", anchor="midleft")
            if got:
                line = TOOL_LINES["earned"].format(award=award.name)
                state = "Unlocked   /   " + ("On" if tool in on else "Off")
            else:
                line = TOOL_LINES["locked"].format(award=award.name, how=award.description)
                counter = achievements.progress_of(award, save, len(self.game.levels))
                if counter:
                    line += f"  \u00b7  {counter[0]} / {counter[1]}"
                state = "Locked"
            for j, row in enumerate(look.wrap_text(line, 14, r.w - 50, "mono", True)[:2]):
                draw_text(surface, row, (r.x + 30, r.bottom - 100 + j * 20), 14, ink if got else look.MUTED, "mono",
                          anchor="midleft", bold=True)
            draw_text(surface, state, (r.x + 30, r.bottom - 42), 30, ink, "body", anchor="midleft", bold=True)
            draw_skin_preview(surface, cosmetics.equipped(save), (r.right - 80, r.bottom - 96), 2.6, 255 if got else 80)
            if not got:
                look.draw_mark(surface, "lock", r.right - 80, r.bottom - 96, 26, look.MUTED, None)
        draw_text(surface, TOOL_LINES["subtitle"], (48, 560), 20, look.MUTED, "body", anchor="midleft", bold=True)
        for j, row in enumerate(look.wrap_text(TOOL_LINES["rules"], 20, 1184, "body", True)[:2]):
            draw_text(surface, row, (48, 592 + j * 26), 20, look.PAPER, "body", anchor="midleft", bold=True)
        if self.note:
            draw_text(surface, self.note[0], (1232, 560), 20, self.note[1] if self.note[1] != BLOOD else look.RED,
                      "body", anchor="midright", bold=True)

    def _award_slot(self, index):
        slot = index - self.award_top * self.AWARD_COLS
        return pygame.Rect(48 + (slot % self.AWARD_COLS) * 204, 182 + (slot // self.AWARD_COLS) * 111, 190, 98)

    def _draw_awards(self, surface):
        save = self.game.save
        levels = len(self.game.levels)
        awards = achievements.ACHIEVEMENTS
        done, total = achievements.progress(save, levels)
        hidden = sum(1 for a in awards if a.hidden and not achievements.has(save, a.id))
        self._draw_tabs(surface, "Awards", f"{done} of {total} earned   /   {hidden} hidden until earned",
                        [("Arrows", "Inspect"), ("Tab", "Next page"), ("Esc", "Back")])
        first = self.award_top * self.AWARD_COLS
        for index in range(first, min(len(awards), first + self.AWARD_ROWS * self.AWARD_COLS)):
            award = awards[index]
            r = self._award_slot(index)
            got = achievements.has(save, award.id)
            secret = award.hidden and not got
            live = index == self.award_index
            ink = look.INK if live else look.PAPER
            look.sheet(surface, r, fill=look.PAPER if live else look.RAISED)
            look.draw_medal(surface, r.x + 32, r.y + 36, 15, None, label="?" if secret else str(index + 1),
                            colour=look.GOLD if got else look.MUTED)
            name = "???" if secret else award.name
            draw_text(surface, name, (r.x + 58, r.y + 36), fit_size(name, 18, "body", r.w - 66, True), ink, "body",
                      anchor="midleft", bold=True)
            draw_text(surface, "Hidden" if secret else ("Earned" if got else "Locked"), (r.x + 58, r.y + 66), 16,
                      ink if live else look.MUTED, "mono", anchor="midleft", bold=True)
        # the inspected award, large, with its words
        award = awards[self.award_index]
        got = achievements.has(save, award.id)
        secret = award.hidden and not got
        cx = 1056
        look.draw_medal(surface, cx, 296, 82, None, label="?" if secret else str(self.award_index + 1),
                        colour=look.GOLD if got else look.MUTED)
        name = "???" if secret else award.name
        draw_text(surface, name.upper(), (cx, 462), fit_size(name.upper(), 46, "display", 340), look.PAPER, "display")
        text = HIDDEN_AWARD_TEXT if secret else award.description
        lines = look.wrap_text(text, 22, 330, "body", False)[:3]
        for i, line in enumerate(lines):
            draw_text(surface, line, (cx, 508 + i * 28), 22, look.PAPER, "body")
        extra = None
        if not secret:
            if award.skin:
                extra = ("SKIN UNLOCKED" if got else "UNLOCKS A SKIN")
            elif award.tool:
                extra = TOOL_LINES["reward"].format(tool=TOOL_NAMES[award.tool])
            counter = None if got else achievements.progress_of(award, save, levels)
            if counter:
                extra = (extra + "   /   " if extra else "") + f"{counter[0]:,} / {counter[1]:,}"
        if extra:
            draw_text(surface, extra, (cx, 508 + len(lines) * 28 + 22), 16, look.RED, "mono", bold=True)

    def draw(self, surface):
        if self.page == "awards":
            self._draw_awards(surface)
            return
        if self.page == "tools":
            self._draw_tools(surface)
            return
        save = self.game.save
        worn = cosmetics.equipped(save).id
        owned_count = sum(1 for s in self.skins if cosmetics.is_unlocked(save, s))
        self._draw_tabs(surface, "Skins", f"{save.spite} {CURRENCY.upper()}   /   {owned_count} of {len(self.skins)} owned",
                        [("Arrows", "Move"), ("Enter", "Equip / Buy"), ("Tab", "Next page"), ("Esc", "Back")])
        for i, (skin, r) in enumerate(zip(self.skins, self._layout())):
            owned = cosmetics.is_unlocked(save, skin)
            live = i == self.index
            look.sheet(surface, r, fill=look.RED if live else look.RAISED)
            if live:
                look.focus_rail(surface, r, wedge=False)
            draw_skin_preview(surface, skin, (r.centerx, r.y + 50), 1.5, 255 if owned else 70)
            if not owned:
                look.draw_mark(surface, "lock", r.centerx, r.y + 50, 22, look.MUTED if not live else look.BLACK, None)
            ink = look.BLACK if live else (look.PAPER if owned else look.MUTED)
            draw_text(surface, skin.name, (r.centerx, r.y + 98), fit_size(skin.name, 18, "body", r.w - 12, True), ink,
                      "body", bold=True)
            if skin.id == worn:
                caption = "EQUIPPED"
            elif owned:
                caption = "OWNED"
            elif skin.cost:
                caption = f"{skin.cost} {CURRENCY.upper()}"
            else:
                caption = "LOCKED"
            draw_text(surface, caption, (r.centerx, r.y + 120), 14, ink, "mono", bold=True)
        # the chosen skin, large, with the one thing Enter will do
        skin = self.skins[self.index]
        owned = cosmetics.is_unlocked(save, skin)
        cx = 1034
        pygame.draw.circle(surface, look.RED, (cx, 312), 134)
        draw_skin_preview(surface, skin, (cx, 312), 5.2, 255 if owned else 90)
        if not owned:
            look.draw_mark(surface, "lock", cx, 312, 54, look.PAPER, look.BLACK)
        draw_text(surface, skin.name.upper(), (cx, 478), fit_size(skin.name.upper(), 52, "display", 350), look.PAPER, "display")
        for i, line in enumerate(look.wrap_text(self._how(skin), 18, 340, "body", True)[:2]):
            draw_text(surface, line, (cx, 516 + i * 22), 18, look.MUTED, "body", bold=True)
        if self.note:
            draw_text(surface, self.note[0], (cx, 560), 18, self.note[1] if self.note[1] != BLOOD else look.RED, "mono", bold=True)
        if skin.id == worn:
            label, hot = "Equipped", False
        elif owned:
            label, hot = "Equip", True
        elif skin.cost:
            label, hot = f"Buy for {skin.cost} {CURRENCY}", True
        else:
            label, hot = "Locked", False
        self.action_rect = pygame.Rect(0, 0, 340, 52)
        self.action_rect.midtop = (cx, 574)
        look.sheet(surface, self.action_rect, fill=look.RED if hot else look.RAISED)
        ink = look.BLACK if hot else look.MUTED
        look.draw_mark(surface, "wedge", self.action_rect.x + 30, self.action_rect.centery, 16, ink, None)
        draw_text(surface, label, (self.action_rect.x + 60, self.action_rect.centery), 24, ink, "body", anchor="midleft", bold=True)
        if self.flash > 0 and not look.reduced(self.game):
            dim(surface, int(80 * self.flash), GOLD)


# ================================================================== starting over
class NewGameScene(Scene):
    """Asked before a new game wipes anything, because a save is hard-won here."""

    music = "menu"

    def __init__(self, game):
        super().__init__(game)
        self.bg = Background(THEMES["abyss"], seed=71)
        self.menu = Menu([
            MenuItem("Keep my progress", "keep"),
            MenuItem("Wipe it all and start fresh", "wipe"),
            MenuItem("Back", "back"),
        ], center=(VIRTUAL_W // 2, 472), spacing=58, width=520, size=24, align="split", buttons=True)

    def update(self, dt, events):
        super().update(dt, events)
        controls, audio = self.game.controls, self.game.audio
        action = self.menu.update(dt, controls, events, audio)
        if action == "keep":
            self.game.scenes.switch(NameEntryScene(self.game))
        elif action == "wipe":
            self.game.scenes.push(ChoiceScene(
                self.game, "Erase progress?", ["This clears both difficulties, records, skins, awards and Spite.",
                                               "Your name and settings are kept."],
                [("Keep progress", None), ("Erase progress", self._wipe)],
            ))
        elif action == "back" or controls.consume("back"):
            audio.play("ui_back")
            self.game.scenes.switch(TitleScene(self.game))

    def _wipe(self):
        name = self.game.save.player_name
        self.game.save.reset_progress()
        self.game.save.set_name(name)
        self.game.audio.play("slam", 0.8)
        self.game.scenes.switch(NameEntryScene(self.game))

    def draw(self, surface):
        look.backdrop(surface)
        save = self.game.save
        cleared = sum(stats.get("completed") is True
                      for difficulty in save.data["modes"].values() for stats in difficulty["levels"].values())
        look.dialog(surface, pygame.Rect(246, 120, 788, 470), "You already have a game",
                    [f"{save.data['total_deaths']} deaths and {cleared} levels cleared are sitting in that save.",
                     "Wiping clears levels, times and awards. Skins and spite go too."])
        self.menu.draw(surface)
        look.action_rail(surface, [("Arrows", "Move"), ("Enter", "Select"), ("Esc", "Back")], None, look.device(self.game))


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
        self.continue_rect = pygame.Rect(280, 470, 350, 54)
        self.back_rect = pygame.Rect(654, 470, 350, 54)
        self.picker_rect = pygame.Rect(280, 406, 240, 42)
        self.text = game.save.player_name
        self.caret = 0.0
        self.prompt = random.choice(self.PROMPTS)
        self.on_done = on_done or (lambda: self.game.scenes.switch(DifficultyScene(self.game, start_at=1)))

    def _accept(self):
        self.game.save.set_name(self.text)
        self.game.audio.play("ui_select")
        self.on_done()

    def _open_picker(self):
        groups = [
            ("Uppercase", tuple((c, c) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ")),
            ("Lowercase", tuple((c, c) for c in "abcdefghijklmnopqrstuvwxyz")),
            ("Numbers and symbols", tuple((c, c) for c in "0123456789-_'!?.,@#&+")),
        ]
        self.game.scenes.push(PickerScene(self.game, "Enter your name", groups, self._pick_character,
                                          preview=lambda: f"{self.text}   {len(self.text)} / {MAX_NAME}",
                                          delete=lambda: self._pick_character(None), done=self._accept))

    def _pick_character(self, char):
        if char is None:
            self.text = self.text[:-1]
        elif len(self.text) < MAX_NAME:
            self.text += char

    def update(self, dt, events):
        super().update(dt, events)
        self.caret = (self.caret + dt) % 1.0
        controls, audio = self.game.controls, self.game.audio
        if look.device(self.game) == "gamepad":
            if controls.consume("back"):
                audio.play("ui_back")
                self.game.scenes.switch(TitleScene(self.game))
                return
            if controls.consume("confirm") or controls.consume("pause"):
                self._open_picker()
                return
        for e in events:
            if e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                if self.picker_rect.collidepoint(e.pos):
                    self._open_picker()
                    return
                if self.continue_rect.collidepoint(e.pos):
                    self._accept()
                    return
                if self.back_rect.collidepoint(e.pos):
                    audio.play("ui_back")
                    self.game.scenes.switch(TitleScene(self.game))
                    return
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
        look.backdrop(surface)
        look.dialog(surface, pygame.Rect(246, 120, 788, 470), "What do we call you?", [self.prompt])
        box = pygame.Rect(280, 330, 724, 64)
        pygame.draw.rect(surface, look.INK, box)
        pygame.draw.rect(surface, look.EDGE, box, 2)
        shown = self.text
        draw_text(surface, shown or "nobody", (box.x + 22, box.centery), 34, PAPER if shown else look.MUTED, "body",
                  anchor="midleft", bold=True)
        if self.caret < 0.5 or look.reduced(self.game):
            width = render_text(shown, 34, PAPER, "body", True).get_width() if shown else 0
            pygame.draw.rect(surface, look.PAPER, (box.x + 22 + width + 4, box.centery - 18, 4, 36))
        draw_text(surface, f"{len(self.text)} / {MAX_NAME}", (box.right - 18, box.centery), 18, look.MUTED, "mono",
                  anchor="midright", bold=True)
        look.row(surface, self.picker_rect, "Character picker", size=18)
        for rect, label, hot in ((self.continue_rect, "Continue", True), (self.back_rect, "Back", False)):
            pygame.draw.rect(surface, look.BLACK, rect.move(5, 6))
            pygame.draw.rect(surface, look.RED if hot else look.RAISED, rect)
            if hot:
                look.focus_rail(surface, rect, on_paper=True)
            look.draw_mark(surface, "wedge", rect.x + 28, rect.centery, 16, look.BLACK if hot else look.PAPER, None)
            draw_text(surface, label, (rect.x + 56, rect.centery), 24, look.BLACK if hot else look.PAPER, "body",
                      anchor="midleft", bold=True)
        pad = look.device(self.game) == "gamepad"
        hints = [("Enter", "Open picker"), ("Esc", "Back")] if pad else [
            ("Type", "a name"), ("Enter", "Continue"), ("Esc", "Back")]
        look.action_rail(surface, hints, device=look.device(self.game))


class PickerScene(Scene):
    """A small character or key grid usable with a controller and pointer."""

    overlay = True
    COLS = 8

    def __init__(self, game, title, groups, select, preview=None, delete=None, done=None):
        super().__init__(game)
        self.title, self.groups, self.select = title, groups, select
        self.preview, self.delete, self.done = preview, delete, done
        self.group = self.index = 0
        self.columns = 12 if done else self.COLS
        self.original = game.scenes.top.text if delete else None

    def _options(self):
        options = list(self.groups[self.group][1])
        if self.done:
            options += [("Space", " "), ("Delete", "delete"), ("Change set", "change"), ("Done", "done")]
        return options

    def _rect(self, index):
        if self.done:
            count = len(self.groups[self.group][1])
            if index >= count:
                return pygame.Rect(48 + (index - count) * 299, 549, 285, 52)
            row, col = divmod(index, self.columns)
            return pygame.Rect(48 + col * 99, 292 + row * 76, 90, 62)
        row, col = divmod(index, self.columns)
        return pygame.Rect(285 + col * 89, 313 + row * 49, 83, 44)

    def update(self, dt, events):
        controls = self.game.controls
        if controls.consume("back"):
            if self.delete:
                self.game.scenes.stack[-2].text = self.original
            self.game.scenes.pop()
            return
        step = int(controls.consume("next_tab")) - int(controls.consume("previous_tab"))
        if any(e.type == pygame.KEYDOWN and e.key == pygame.K_TAB for e in events):
            step = 1
        if step:
            self.group = (self.group + step) % len(self.groups)
            self.index = 0
        if self.delete and controls.consume("restart"):
            self.delete()
        options = self._options()
        offset = int(controls.consume("right")) - int(controls.consume("left"))
        offset += self.columns * (int(controls.consume("down")) - int(controls.consume("up")))
        self.index = max(0, min(len(options) - 1, self.index + offset))
        clicked = False
        for event in events:
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                group_control = next((i for i, x in enumerate((287, 949)) if not self.done and
                                      pygame.Rect(x, 268, 46, 36).collidepoint(event.pos)), None)
                if group_control is not None:
                    self.group = (self.group + (1 if group_control else -1)) % len(self.groups)
                    self.index = 0
                    return
                for i in range(len(options)):
                    if self._rect(i).collidepoint(event.pos):
                        self.index, clicked = i, True
        if clicked or controls.consume("confirm"):
            _, value = options[self.index]
            if value == "delete" and self.delete:
                self.delete()
            elif value == "change" and self.done:
                self.group = (self.group + 1) % len(self.groups)
                self.index = 0
            elif value == "done" and self.done:
                self.game.scenes.pop()
                self.done()
            else:
                if not self.done:
                    self.game.scenes.pop()
                self.select(value)

    def draw(self, surface):
        if self.done:
            look.page(surface, "DEB   /   INPUT", self.title, [], device=look.device(self.game))
            field = pygame.Rect(48, 188, 1184, 58)
            look.sheet(surface, field)
            draw_text(surface, self.preview(), (68, field.centery), 25, look.INK, "mono", bold=True, anchor="midleft")
            draw_text(surface, self.groups[self.group][0], (48, 269), 18, look.MUTED, "mono", anchor="midleft", bold=True)
        else:
            dim(surface, 189)
            look.dialog(surface, pygame.Rect(246, 152, 788, 462), self.title, kicker="INPUT")
            draw_text(surface, self.groups[self.group][0], (640, 287), 24, look.INK, bold=True)
            for x, label in ((287, "<"), (949, ">")):
                look.row(surface, pygame.Rect(x, 268, 46, 36), label, size=18)
        for i, (label, _) in enumerate(self._options()):
            size = 22 if self.done else 13 if len(label) > 6 else 19
            look.row(surface, self._rect(i), label, focused=i == self.index, size=size)
        hints = [("Arrows", "Move"), ("Enter", "Select"), ("LB/RB" if look.device(self.game) == "gamepad"
                                                        else "Tab", "Change set"), ("Esc", "Cancel")]
        look.action_rail(surface, hints, device=look.device(self.game))


# ================================================================== how to play
class PlayScene(Scene):
    """Every way to play, and the difficulty that applies to them."""

    music = "menu"

    def __init__(self, game):
        super().__init__(game)
        save = game.save
        label = DIFFICULTIES[save.difficulty]["label"]
        acts = len({lv.act for lv in game.levels})
        # ten rows between the title (y 150) and the footer lines (y 650 / 682)
        self.menu = Menu([
            MenuItem("Campaign", "campaign", hint=f"{len(game.levels)} levels, {acts} acts"),
            MenuItem("Finales", "finales", hint=FINALE_LINES["menu"]),
            MenuItem("Race the bot", "race", hint="or your own ghost"),
            MenuItem("Mutators", "mutators", hint="same levels, worse ideas"),
            MenuItem("Practice", "practice", hint="learn a trap before it learns you"),
            MenuItem("Death gallery", "gallery", hint="your finest moments"),
            MenuItem("Level packs", "packs", hint="other people's bad ideas"),
            MenuItem("Story mode", "story", hint="coming soon"),
            MenuItem(f"Difficulty: {label}", "difficulty"),
            MenuItem("Back", "back"),
        ], center=(348, 406), spacing=45, width=600, size=25, align="split")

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
        elif action == "story":
            self.game.scenes.push(StoryScene(self.game))
        elif action == "difficulty":
            self.game.scenes.switch(DifficultyScene(self.game, from_title=True))
        elif action == "back" or controls.consume("back"):
            audio.play("ui_back")
            self.game.scenes.switch(TitleScene(self.game))

    def draw(self, surface):
        save = self.game.save
        look.page(surface, "DEB   /   MAIN MENU", "Play", [("Arrows", "Move"), ("Enter", "Select"), ("Esc", "Back")],
                  device=look.device(self.game), status=f"{DIFFICULTIES[save.difficulty]['label']}   /   {save.spite} {CURRENCY.upper()}")
        self.menu.draw(surface)
        done = sum(1 for lv in self.game.levels if save.level_stats(lv.number)["completed"])
        poster = look.poster(460)
        surface.blit(poster, (720, 172))
        look.narrator_strip(surface, f"{done} of {len(self.game.levels)} levels cleared on "
                                     f"{DIFFICULTIES[save.difficulty]['label']}.", False, (1232, 630), 520, 24, "bottomright",
                            label="PROGRESS")


class StoryScene(Scene):
    music = "menu"

    def update(self, dt, events):
        controls = self.game.controls
        if controls.consume("back") or controls.consume("confirm") or any(
                e.type == pygame.MOUSEBUTTONDOWN and e.button == 1 and
                pygame.Rect(48, 659, 180, 46).collidepoint(e.pos) for e in events):
            self.game.scenes.pop()

    def draw(self, surface):
        look.page(surface, "DEB   /   PLAY", "Story mode", [], device=look.device(self.game))
        draw_text(surface, "COMING SOON", (48, 244), 83, PAPER, "display", anchor="midleft")
        look.narrator_strip(surface, DifficultyScene.STORY_LINES[1], pos=(48, 373), width=590)
        pygame.draw.circle(surface, look.RED, (897, 379), 174)
        draw_skin_preview(surface, cosmetics.equipped(self.game.save), (897, 379), 7)
        look.row(surface, pygame.Rect(48, 659, 180, 46), "Back",
                 "B" if look.device(self.game) == "gamepad" else "Esc", size=18)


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
        info = ACTS[self.act]
        t = self.time
        reduced = look.reduced(self.game)
        a = 255 if reduced else int(255 * min(1.0, t / 0.6, max(0.0, (4.2 - t) / 0.6)))
        surface.fill(look.BLACK)
        layer = pygame.Surface((VIRTUAL_W, VIRTUAL_H))
        layer.blit(look.scratch_field(), (0, 0))
        layer.blit(look.act_art(self.act), (610, 44))
        if self.act != 1:
            centre = (976, 330) if self.act == 2 else (914, 342)
            draw_skin_preview(layer, cosmetics.equipped(self.game.save), centre, 3.7)
        numbers = [d.number for d in self.game.levels if d.act == self.act]
        rng = f"LEVELS {min(numbers):02d} - {max(numbers):02d}" if numbers else ""
        draw_text(layer, f"{info['name']}   /   {rng}", (48, 262), 18, look.RED, "mono", anchor="midleft", bold=True)
        draw_text(layer, info["title"].upper(), (48, 340), fit_size(info["title"].upper(), 104, "display", 700), PAPER,
                  "display", anchor="midleft")
        draw_text(layer, info["tagline"], (48, 424), 26, PAPER, "body", anchor="midleft")
        if self.game.save.difficulty == "brutal":
            assisted = self.game.save.settings.get("assist_checkpoints") is True
            warning = "CHECKPOINT ASSIST ON" if assisted else "NO CHECKPOINTS"
            draw_text(layer, f"BRUTAL MODE  /  {warning}", (48, 476), 18, look.RED, "mono",
                      anchor="midleft", bold=True)
        look.action_rail(layer, [("Any key", "Continue")], None, look.device(self.game))
        layer.set_alpha(a)
        surface.blit(layer, (0, 0))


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
        self.arrows = (pygame.Rect(880, 98, 168, 44), pygame.Rect(1064, 98, 168, 44))   # act controls, in the header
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
            return [pygame.Rect(48, 180, 576, 420)]
        return [pygame.Rect(48 + (i % 2) * 346, 180 + (i // 2) * 89, 334, 77) for i in range(count)]

    def _switch_act(self, direction, audio):
        acts = self._acts()
        i = acts.index(self.act) + direction
        if 0 <= i < len(acts):
            self.act = acts[i]
            self.index = 0 if direction > 0 else len(self._act_levels()) - 1
            audio.play("ui_select")

    def _practice(self, room, number):
        self.game.audio.play("ui_select")
        self.game.scenes.switch(SandboxScene(self.game, room.number, lambda: LevelSelectScene(self.game, number),
                                             defn=room))

    def update(self, dt, events):
        super().update(dt, events)
        controls, audio = self.game.controls, self.game.audio
        number = self._act_levels()[self.index].number
        room = self._practice_room(number)
        actions = [("Previous act", lambda: self._switch_act(-1, audio)),
                   ("Next act", lambda: self._switch_act(1, audio))]
        if room:
            actions.append(("Practice this trap", lambda: self._practice(room, number)))
        if action_sheet(self, events, "Campaign actions", actions):
            return
        cards = self._layout()
        count = len(cards)
        cols = 2 if count > 1 else 1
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
            self._practice(room, number)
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

    def _draw_tower(self, surface, defn):
        save = self.game.save
        box = self._layout()[0]
        look.sheet(surface, box)
        theme = THEMES[defn.theme]["name"].upper()
        draw_text(surface, f"{defn.number:02d}", (box.x + 38, box.y + 109), 128, look.INK, "display", anchor="midleft")
        draw_text(surface, defn.name.upper(), (box.x + 185, box.y + 109), 57, look.INK, "display", anchor="midleft")
        unlocked = save.is_unlocked(defn.number)
        if unlocked:
            stats = save.level_stats(defn.number)
            best = format_time(stats["best_time"]) if stats["best_time"] is not None else "—"
            grade = rank_for_deaths(stats["best_deaths"])[0] if stats["best_deaths"] is not None else "—"
            draw_text(surface, f"{theme}   /   {stats['deaths']} DEATHS   /   GRADE {grade}",
                      (box.x + 38, box.y + 226), 18, look.INK, "mono", bold=True, anchor="midleft")
            best_label = f"BEST {best}"
            clean = self.heat[defn.number][2]
            if clean:
                best_label = f"{best_label}   /   {clean}"
            draw_text(surface, best_label, (box.x + 38, box.y + 271),
                      fit_size(best_label, 18, "mono", box.w - 76, True), look.INK, "mono", bold=True, anchor="midleft")
            look.row(surface, pygame.Rect(box.x + 37, box.bottom - 90, box.w - 74, 57),
                     "Play level", focused=True, size=26)
        else:
            draw_text(surface, "Clear The Gauntlet to unlock the tower.", (box.x + 38, box.y + 235),
                      24, look.INK, "body", anchor="midleft", bold=True)
        bars = self.heat[defn.number][0]
        peak = max(bars)
        x, y = 700, 385
        if unlocked:
            draw_text(surface, "WHERE YOU DIED   /   BOTTOM TO TOP", (x, 237),
                      18, look.MUTED, "mono", bold=True, anchor="midleft")
            if peak:
                for i, deaths in enumerate(bars):
                    h = round(123 * deaths / peak)
                    pygame.draw.rect(surface, look.RED, (x + i * 21, y - h, 15, h))
            else:
                draw_text(surface, "No deaths here yet", (x, y - 54), 24, PAPER, "body", anchor="midleft")
            if ghosts.par(defn.number, save.difficulty):
                draw_text(surface, "PROVEN   /   VERIFIED BOT ROUTE", (x, 443),
                          18, look.MUTED, "mono", bold=True, anchor="midleft")
        draw_text(surface, defn.tagline, (x, 520), 24, PAPER, "body", anchor="midleft")

    def draw(self, surface):
        save = self.game.save
        info = ACTS[self.act]
        brutal = save.difficulty == "brutal"
        look.page(surface, f"DEB   /   CAMPAIGN   /   {info['name']}", info["title"],
                  [("Arrows", "Move"), ("Enter", "Play"), ("P", "Practice"), ("Esc", "Back")],
                  device=look.device(self.game), status=f"Mode: {DIFFICULTIES[save.difficulty]['label']}")
        draw_action_button(surface, self.game)
        acts = self._acts()
        for i, rect in enumerate(self.arrows):          # act controls; at the first or last act that side is unavailable
            on = (i == 0 and self.act != acts[0]) or (i == 1 and self.act != acts[-1])
            pygame.draw.rect(surface, look.RAISED if on else look.INK, rect)
            pygame.draw.rect(surface, look.EDGE if on else look.DRY, rect, 2)
            cx, cy = rect.center
            tri = look.PAPER if on else look.DRY
            if i == 0:                                   # point left
                pygame.draw.polygon(surface, tri, [(rect.x + 30, cy - 9), (rect.x + 18, cy), (rect.x + 30, cy + 9)])
            else:
                pygame.draw.polygon(surface, tri, [(rect.right - 30, cy - 9), (rect.right - 18, cy), (rect.right - 30, cy + 9)])
            draw_text(surface, "PREVIOUS ACT" if i == 0 else "NEXT ACT", (rect.centerx + (6 if i == 0 else -6), cy), 15,
                      look.PAPER if on else look.MUTED, "mono", bold=True)
        levels = self._act_levels()
        if self.act == 3 and len(levels) == 1:
            self._draw_tower(surface, levels[0])
            return
        cards = self._layout()
        for i, (defn, r) in enumerate(zip(levels, cards)):
            number = defn.number
            theme = THEMES[defn.theme]
            focused = i == self.index
            unlocked = save.is_unlocked(number)
            stats = save.level_stats(number)
            big = r.w > 400
            if focused:
                pygame.draw.rect(surface, look.RED, r)
                focus_fg = look.BLACK
            else:
                pygame.draw.rect(surface, look.RAISED if unlocked else look.INK, r)
                pygame.draw.rect(surface, look.EDGE if unlocked else look.DRY, r, 2)
                focus_fg = look.PAPER if unlocked else look.MUTED
            pygame.draw.rect(surface, theme["accent"] if unlocked else look.DRY, (r.x, r.y, 8, r.h))   # the world's own colour
            if focused:
                look.focus_rail(surface, r, wedge=False)
            draw_text(surface, f"{number:02d}", (r.x + 26, r.centery), 52 if big else 40, focus_fg, "display", anchor="midleft")
            if not unlocked:
                draw_text(surface, "LOCKED", (r.x + 100, r.centery), 22, focus_fg, "mono", anchor="midleft", bold=True)
                look.draw_mark(surface, "lock", r.right - 30, r.centery, 24, focus_fg)
                continue
            draw_text(surface, defn.name.upper(), (r.x + 100, r.centery - 12), fit_size(defn.name.upper(), 20 if not big else 34, "body", r.w - (170 if not big else 230), True),
                      focus_fg, "body", anchor="midleft", bold=True)
            draw_text(surface, f"{stats['deaths']} deaths", (r.x + 100, r.centery + 16), 16, focus_fg, "mono", anchor="midleft", bold=True)
            if stats["completed"] and stats["best_deaths"] is not None:
                letter, _ = rank_for_deaths(stats["best_deaths"])
                badge = pygame.Rect(0, 0, 40, 40)
                badge.midright = (r.right - 16, r.centery)
                pygame.draw.rect(surface, look.BLACK, badge)
                pygame.draw.rect(surface, look.PAPER if focused else RANK_COLOURS[letter], badge, 2)
                draw_text(surface, letter, badge.center, 28, RANK_COLOURS[letter], "display")
            if stats["completed"] and stats["best_time"] is not None:
                draw_text(surface, format_time(stats["best_time"]), (r.right - 70, r.centery), 17, focus_fg, "mono", anchor="midright", bold=True)
        # ---- the selected level's sheet (x773, 456 wide)
        defn = levels[self.index]
        box = pygame.Rect(773, 180, 456, 452)
        look.sheet(surface, box)
        theme = THEMES[defn.theme]
        if not save.is_unlocked(defn.number):
            look.draw_mark(surface, "lock", box.centerx, box.y + 120, 64, look.INK, None)
            draw_text(surface, f"{defn.number:02d}  LOCKED", (box.centerx, box.y + 200), 40, look.INK, "display")
            for i, line in enumerate(look.wrap_text("Beat the previous level to unlock. Good luck with that.", 22, 380, "body", True)):
                draw_text(surface, line, (box.centerx, box.y + 250 + i * 30), 22, look.INK, "body", bold=True)
            return
        stats = save.level_stats(defn.number)
        draw_text(surface, f"{defn.number:02d}  /  {theme['name'].upper()}", (box.x + 28, box.y + 30), 18, look.INK, "mono", anchor="midleft", bold=True)
        draw_text(surface, defn.name.upper(), (box.x + 28, box.y + 74), fit_size(defn.name.upper(), 51, "display", 400), look.INK, "display", anchor="midleft")
        for i, line in enumerate(look.wrap_text(f"\u201c{defn.tagline}\u201d", 22, 400, "body", True)[:2]):
            draw_text(surface, line, (box.x + 28, box.y + 124 + i * 30), 22, look.INK, "body", anchor="midleft", bold=True)
        record = self.heat[defn.number][2]
        stat_rows = [("Deaths", str(stats["deaths"])),
                     ("Best time", format_time(stats["best_time"]) if stats["completed"] and stats["best_time"] is not None else "-"),
                     ("Death grade", rank_for_deaths(stats["best_deaths"])[0] if stats["completed"] and stats["best_deaths"] is not None else "-")]
        for i, (label, value) in enumerate(stat_rows):
            y = box.y + 196 + i * 38
            draw_text(surface, label, (box.x + 28, y), 20, look.INK, "body", anchor="midleft")
            draw_text(surface, value, (box.right - 28, y), 20, look.INK, "mono", anchor="midright", bold=True)
            pygame.draw.line(surface, (200, 185, 150), (box.x + 28, y + 19), (box.right - 28, y + 19), 1)
        par = ghosts.par(defn.number, save.difficulty)
        if record:
            won = ghosts.medal(stats["run"]["time"], par) if stats.get("run") else None
            look.draw_medal(surface, box.right - 60, box.y + 76, 17, {"GOLD": 1, "SILVER": 2, "BRONZE": 3}.get(won))
        if par:
            look.stamp(surface, pygame.Rect(box.x + 28, box.y + 316, 270, 34), "PROVEN", "solver route")
        # where you die on this level, start to exit (bottom to top on the Climb), scaled to 384 x 48
        bars = self.heat[defn.number][0]
        most = max(bars)
        hist = pygame.Rect(box.x + 36, box.y + 368, 384, 48)
        pygame.draw.rect(surface, look.INK, hist)
        if most:
            bw = hist.w / len(bars)
            for b, deaths in enumerate(bars):
                if deaths:
                    h = max(3, int(hist.h * deaths / most))
                    pygame.draw.rect(surface, look.RED, (hist.x + int(b * bw), hist.bottom - h, max(1, int(bw) - 1), h))
        else:
            draw_text(surface, "No deaths here yet", hist.center, 16, look.MUTED, "mono", bold=True)
        suspects = self.heat[defn.number][1]
        room = self._practice_room(defn.number)
        note = suspects or (PRACTICE_HINT.format(trap=room.name.upper()) if room else None)
        if note:
            for i, line in enumerate(look.wrap_text(note, 15, 396, "body", True)[:2]):
                draw_text(surface, line, (box.x + 28, box.y + 428 + i * 18), 15, look.INK, "body", anchor="midleft", bold=True)


# ================================================================== settings
class SettingsScene(Scene):
    overlay = True

    def __init__(self, game):
        super().__init__(game)
        s = game.save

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
        ], center=(VIRTUAL_W // 2, 406), spacing=55, width=575, size=24, align="split", columns=2, gap=24)

    def _coward_hint(self):
        return "ON. We noticed." if director.assists(self.game.save.settings, "brutal") else "for the weak"

    def enter(self):
        super().enter()
        coward = next(it for it in self.menu.items if it.action == "coward")
        coward.hint = self._coward_hint()          # back from the Coward Mode screen

    def _reset(self):
        self.game.save.reset_progress()
        self.game.markers.clear()
        self.game.audio.play("ui_select")

    def update(self, dt, events):
        super().update(dt, events)
        controls, audio = self.game.controls, self.game.audio
        action = self.menu.update(dt, controls, events, audio)
        if action == "reset":
            self.game.scenes.push(ChoiceScene(
                self.game, "Reset all progress?", ["This clears your name, progress, records, skins, awards and Spite.",
                                                   "Your settings are kept."],
                [("Keep progress", None), ("Reset progress", self._reset)], kicker="SETTINGS",
            ))
            return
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
        look.page(surface, "DEB   /   SETTINGS", "Settings", [("Arrows", "Move"), ("Left/Right", "Change"),
                                                               ("Enter", "Select"), ("Esc", "Back")],
                  device=look.device(self.game), status="Saved as you change them")
        shake = next(it for it in self.menu.items if it.label == "Screen shake")
        shake.hint = "Off while Reduce Motion is on" if look.reduced(self.game) else None
        self.menu.draw(surface)
        if look.reduced(self.game):
            draw_text(surface, "Reduce Motion is on: shake, flashes, glitches, pulses, wipes and grain are off.",
                      (48, 640), 18, look.MUTED, "body", anchor="midleft", bold=True)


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
            MenuItem("Reduce Motion", kind="toggle", get=lambda: s.settings.get("reduce_motion") is True,
                     set=lambda v: s.set_setting("reduce_motion", v)),
        ]
        items += [MenuItem(KEY_LABELS[action], f"key:{action}") for action in REBINDABLE]
        items += [MenuItem("Reset keys", "reset_keys"), MenuItem("Back", "back")]
        self.menu = Menu(items, center=(VIRTUAL_W // 2, 346), spacing=52, width=575, size=24, align="split",
                         columns=2, gap=24)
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

    def _key_result(self, action, key):
        problem = self._bind(action, key)
        self.game.audio.play("bump" if problem else "ui_select")
        self.note = [problem, 3.0, BLOOD] if problem else None
        self.listening = None
        self.game.controls.pressed.clear()
        self._show_values()

    def _key_picker(self, action):
        groups = [
            ("Letters", tuple(getattr(pygame, f"K_{letter}") for letter in "abcdefghijklmnopqrstuvwxyz")),
            ("Numbers and punctuation", tuple(map(ord, "0123456789-=[];',./`\\") )),
            ("Navigation and modifiers", (pygame.K_SPACE, pygame.K_RETURN, pygame.K_TAB, pygame.K_BACKSPACE,
                pygame.K_LEFT, pygame.K_RIGHT, pygame.K_UP, pygame.K_DOWN, pygame.K_DELETE, pygame.K_HOME,
                pygame.K_END, pygame.K_PAGEUP, pygame.K_PAGEDOWN, pygame.K_LSHIFT, pygame.K_RSHIFT,
                pygame.K_LCTRL, pygame.K_RCTRL, pygame.K_LALT, pygame.K_RALT, pygame.K_ESCAPE)),
            ("Function keys", tuple(getattr(pygame, f"K_F{i}") for i in range(1, 16))),
            ("Number pad", tuple(getattr(pygame, f"K_KP{i}") for i in range(10)) +
                (pygame.K_KP_ENTER, pygame.K_KP_PLUS, pygame.K_KP_MINUS, pygame.K_KP_PERIOD)),
        ]
        choices = [(label, tuple((key_name(key), key) for key in keys)) for label, keys in groups]
        self.game.scenes.push(PickerScene(self.game, f"Choose a key for {KEY_LABELS[action]}", choices,
                                          lambda key: self._key_result(action, key)))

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
                    self._key_result(self.listening, e.key)
                    return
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
            if look.device(self.game) == "gamepad":
                self._key_picker(action[4:])
                return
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
        hints = [("Arrows", "Move"), ("Enter", "Select"), ("Esc", "Cancel" if self.listening else "Back")]
        look.page(surface, "DEB   /   SETTINGS   /   ACCESSIBILITY", "Accessibility", hints, device=look.device(self.game))
        self.menu.draw(surface, show_cursor=True)
        # the narration size, shown at its real size (it is measured again at 100, 125 and 150 percent)
        size = {1.0: 24, 1.25: 30, 1.5: 36}.get(text_scale(self.game.save.settings), 24)
        look.narrator_strip(surface, "Walk right. How hard can it be?", False, (48, 628), 590, size, "bottomleft")
        if self.note:
            look.slab(surface, pygame.Rect(660, 544, 572, 84), look.BLACK, radius=3, edge=self.note[2] if self.note[2] != BLOOD else look.RED)
            for i, line in enumerate(look.wrap_text(self.note[0], 20, 540, "body", True)[:2]):
                draw_text(surface, line, (676, 570 + i * 26), 20, look.PAPER, "body", anchor="midleft", bold=True)
        if self.listening:
            dim(surface, 189)
            label = KEY_LABELS[self.listening]
            aliases = " / ".join(key_name(k) for k in self._keymap()[self.listening]) or "No key"
            look.dialog(surface, pygame.Rect(246, 152, 788, 416), "Press a key",
                        [f"Rebinding {label}. Current: {aliases}.", "Esc cancels and keeps your current binding."],
                        kicker="ACCESSIBILITY")
            look.row(surface, pygame.Rect(280, 485, 336, 54), "Cancel", "Esc", focused=True)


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
        ], center=(348, 292), spacing=56, width=600, size=25, align="split")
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
        s = self.game.save
        look.page(surface, "DEB   /   SETTINGS", "Coward mode", [("Arrows", "Move / Adjust"), ("Esc", "Back")],
                  device=look.device(self.game))
        self.menu.draw(surface)
        assist = director.assists(s.settings, "brutal") or {"speed": COWARD_SPEEDS[0]}
        x = 48
        draw_text(surface, "SPEED", (x, 470), 16, look.MUTED, "mono", anchor="midleft", bold=True)
        x += 84
        for speed in COWARD_SPEEDS:
            word = f"{int(round(speed * 100))}%"
            img = render_text(word, 18, PAPER if speed == assist["speed"] else look.MUTED, "mono", True)
            surface.blit(img, (x, 470 - img.get_height() // 2))
            if speed == assist["speed"]:
                pygame.draw.rect(surface, look.PAPER, (x, 484, img.get_width(), 3))
            x += img.get_width() + 30
        for i, line in enumerate(look.wrap_text(COWARD_SUBTITLE, 20, 600, "body", False)[:3]):
            draw_text(surface, line, (48, 528 + i * 28), 20, PAPER, "body", anchor="midleft")
        pygame.draw.circle(surface, look.RED, (930, 330), 132)
        draw_skin_preview(surface, cosmetics.equipped(s), (930, 330), 5.0)
        look.narrator_strip(surface, "Assists let you through. Clean records stay closed.", False, (1232, 630), 460, 24,
                            "bottomright", label="ASSISTS")


# ================================================================== credits / ending
class CreditsScene(Scene):
    music = "menu"

    def __init__(self, game, ending=False):
        super().__init__(game)
        self.ending = ending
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
            ("A GAME BY", 18, look.RED, "mono"), (DEVELOPER_NAME, 86, PAPER, "display"),
            (STUDIO_NAME, 28, PAPER, "body"), ("", 20, PAPER, "body"),
            (f"{GAME_TITLE}  /  {GAME_SUBTITLE}", 18, MUTED, "mono"),
            ("Python  +  Pygame", 18, MUTED, "mono"), ("", 60, PAPER, "body"),
            (f"Lifetime deaths: {save['total_deaths']}", 34, BLOOD, "display"),
            (f"Lifetime time spent suffering: {format_time(save['total_time'])}", 26, PAPER, "body"),
            ("", 70, PAPER, "body"),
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
        wrapped = []                                          # the crawl is left-aligned and 620 wide
        for text, size, colour, kind in lines:
            rows = look.wrap_text(text, size, 620, kind, kind == "display") if text else [""]
            wrapped += [(row, size, colour, kind) for row in rows]
        self.lines = wrapped
        self.start_y = 220
        self.scroll = -self.start_y
        self.height = sum(size + 18 for _, size, _, _ in wrapped)
        self.page_starts = [0]
        y = 0
        page_y = 0
        for text, size, *_ in self.lines:
            if text and y + size - page_y > 382:
                self.page_starts.append(y)
                page_y = y
            y += size + 18
        self.page = 0

    def update(self, dt, events):
        super().update(dt, events)
        controls = self.game.controls
        if look.reduced(self.game):
            step = (int(controls.consume("right") or controls.consume("next_tab"))
                    - int(controls.consume("left") or controls.consume("previous_tab")))
            if controls.consume("confirm"):
                step = 1
            if controls.consume("back") or self.page + step >= len(self.page_starts):
                self.game.scenes.switch(TitleScene(self.game))
                return
            self.page = max(0, self.page + step)
            self.scroll = self.page_starts[self.page] - self.start_y
            return
        speed = 200 if (controls.held("confirm") or controls.held("jump")) else 60
        self.scroll += dt * speed
        done = self.scroll > self.height - VIRTUAL_H * 0.45
        if controls.consume("back") or (done and any_key(events)):
            self.game.audio.play("ui_back")
            self.game.scenes.switch(TitleScene(self.game))
        self.scroll = min(self.scroll, self.height - VIRTUAL_H * 0.45)

    def draw(self, surface):
        reduced = look.reduced(self.game)
        hints = [("Arrows", "Pages"), ("Enter", "Next"), ("Esc", "Back")] if reduced else [
            ("Hold Space", "Faster"), ("Esc", "Back")]
        look.page(surface, "DEB   /   MAIN MENU", "Credits", hints,
                  device=look.device(self.game))
        surface.blit(look.poster(552), (678, 162))
        surface.set_clip(pygame.Rect(48, 180, 640, 452))
        y = -self.scroll
        limit = self.page_starts[self.page + 1] if reduced and self.page + 1 < len(self.page_starts) else self.height
        start = self.page_starts[self.page] if reduced else 0
        offset = 0
        for text, size, colour, kind in self.lines:
            if offset >= limit:
                break
            if text and offset >= start and 150 < y + size and y < VIRTUAL_H:
                draw_text(surface, text, (48, y), size, colour, kind, anchor="topleft")
            y += size + 18
            offset += size + 18
        surface.set_clip(None)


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
                               center=(VIRTUAL_W // 2, VIRTUAL_H // 2 + 90), spacing=52, width=520, size=34, align="split")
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
        self._act_splits = None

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
        self.burst = {"x": x, "y": y, "t0": self.time}          # drawn by _draw_burst while the run waits to restart
        self.death_cause = d["cause"]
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
        completed_act = self._act_finished()
        finale = (next((lv.name for lv in bonus.FINALES if lv.act == self.defn.act), None)
                  if first_clear and completed_act else None)
        prev_best_deaths = stats["best_deaths"]
        new_time, new_deaths = save.record_clear(self.number, self.level_time, self.deaths, bests=not self.tools)
        letter, comment = rank_for_deaths(self.deaths)
        # a clear with tools pays for progress only: "best deaths 0 already" switches the low-death bonuses off
        lines = clear_payout(self.deaths, first_clear, new_time, completed_act,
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
                "clean_place": getattr(self, "clean_place", None), "finale_unlock": finale,
                "act_run": self._split_act_run(), "act_splits": getattr(self, "_act_splits", None)}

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
        save = self.game.save
        top = save.level_stats(self.number)["top"]
        place = 1 + sum(entry["time"] <= round(seconds, 3) for entry in top)
        self.clean_place = place if place <= BOARD_SIZE else None
        return seconds, save.record_run(self.number, seconds, code)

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
        self._act_splits = {"act": run.act, "levels": list(run.levels), "splits": list(run.splits),
                            "old": list(run.best["splits"]) if run.best else None}      # for the splits page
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
        act_done = bool(getattr(self, "complete_data", None) and self.complete_data.get("act_splits"))
        return ([MenuItem("FINISH" if last else "NEXT LEVEL", "next")] + ([MenuItem("ACT SPLITS", "splits")] if act_done else [])
                + [MenuItem("RETRY", "retry"), MenuItem("LEVEL SELECT", "levels")])

    def _open_complete(self):
        pygame.mouse.set_visible(True)
        self.complete = {"t": 0.0, "menu": Menu(self._complete_items(), center=(VIRTUAL_W // 2, 545), spacing=50,
                                                width=360, size=30), "tools": bool(self.tools), **self.complete_data}

    def _complete_action(self, action, controls):
        if action == "splits":
            self.complete["view"] = "splits"
            self.complete["back"] = Menu([MenuItem("Continue", "back")], center=(640, 604), spacing=50, width=240, size=24)
        elif action == "next":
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
            if self.complete.get("view") == "splits":                     # the act's splits page: Enter or Esc returns
                if self.complete["back"].update(dt, controls, events, audio) == "back" or controls.consume("back"):
                    self.complete["view"] = None
                return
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
        for toast in self.toasts[:1]:                 # one at a time: the rest wait their turn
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
                self.world.player.skin = cosmetics.equipped(self.game.save)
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
        if w.height > VIRTUAL_H and p.alive:
            if p.on_ground:
                if p.bottom - getattr(self, "_drop_top", p.bottom) > 200:
                    self._fall_notice = self.time + 0.6
                self._drop_top = p.bottom
            else:
                self._drop_top = min(p.bottom, getattr(self, "_drop_top", p.bottom))
        else:
            self._drop_top = p.bottom
        self.camera.shake_scale = 0.0 if look.reduced(self.game) else self.game.save.settings["screen_shake"]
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
        reduced = look.reduced(self.game)
        ox, oy = self.camera.shake_offset()
        cam = (self.camera.view_x() + ox, self.camera.view_y() + oy)
        self.renderer.art.reduce_motion = reduced
        self.renderer.draw_back(c, cam, self.time)
        self.renderer.art.colorblind = self.game.save.settings.get("colorblind") is True   # traps read it to draw
        self.renderer.draw_world(c, cam, self.time, ground_feedback=self._draw_ground_feedback)
        self._draw_world_extras(c, cam)
        blinking = not reduced and w.invulnerable > 0 and int(self.time * 16) % 2
        if (w.state != "won" or self.win_timer > 0.6) and not blinking:
            w.player.draw(c, cam[0], cam[1], reduce_motion=reduced)
        if reduced and w.player.alive and w.invulnerable > 0:
            pygame.draw.rect(c, GOLD, w.player.rect.move(-cam[0], -cam[1]).inflate(8, 8), 2, border_radius=5)
        if not reduced:
            self.particles.draw(c, cam[0], cam[1])
        self._draw_burst(c, cam)
        self.renderer.draw_darkness(c, cam, (w.player.centerx, w.player.centery) if w.player.alive else
                                    (self.markers[-1] if self.markers else None))
        # the narrator's hints and the hitbox guide sit above the dark, so dark levels can't hide them
        self.renderer.draw_revealed(c, cam, self.time)
        if self.game.save.settings.get("show_hitboxes"):
            self._draw_hitboxes(c, cam)
        if self.mirror:                              # the world flips; the HUD drawn next stays readable
            c.blit(pygame.transform.flip(c, True, False), (0, 0))
        if self.flash > 0 and not look.reduced(self.game):
            shade = pygame.Surface((VIRTUAL_W, VIRTUAL_H), pygame.SRCALPHA)
            shade.fill((*self.flash_colour, int(160 * self.flash)))
            c.blit(shade, (0, 0))
        if self.game.vignette:
            c.blit(self.game.vignette, (0, 0))
        self._cam = cam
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

    def _draw_ground_feedback(self, canvas, cam):
        if self.game.save.settings["death_markers"]:
            self.renderer.draw_heat(canvas, cam)
            self.renderer.draw_death_markers(canvas, cam, self.markers, self.time)

    def _draw_world_extras(self, canvas, cam):
        """Nothing extra in a normal run; the race scene paints its ghost here."""

    def _draw_burst(self, canvas, cam):
        """On a real death: crossed eyes and a radial cut-paper burst at the impact, for as long as the run waits to
        restart. It opens fast, or just sits there (no animation) with Reduce Motion. Drawing only: it reads the scene
        clock, never the simulation, and decides nothing."""
        b = getattr(self, "burst", None)
        if not b or self.dead_timer <= 0:
            return
        k = 1.0 if look.reduced(self.game) else min(1.0, 0.3 + (self.time - b["t0"]) / 0.1)
        impact(canvas, (b["x"] - cam[0], b["y"] - cam[1]), k, still=look.reduced(self.game))

    def _draw_hitboxes(self, canvas, cam):
        """What can kill you right now, outlined with the real geometry after the camera: a paper 2 px rectangle
        with corner ticks for you, gold 2 px contours with an X inside for spike boxes, saw circles, laser beams while
        they fire, creatures and shots. Every stroke has a black 4 px under-stroke so it reads on any world. Interiors
        stay clear. Falling blocks aren't outlined - they're the blocks. A guide, not a ruler."""
        w = self.world
        ox, oy = int(cam[0]), int(cam[1])
        view = pygame.Rect(ox, oy, VIRTUAL_W, VIRTUAL_H)

        def lethal(rect):
            if not view.colliderect(rect):
                return
            r = rect.move(-ox, -oy)
            pygame.draw.rect(canvas, look.BLACK, r.inflate(2, 2), 4)
            pygame.draw.rect(canvas, look.GOLD, r, 2)
            canvas.set_clip(r)                                         # the X stays inside the box
            for a, b in ((r.topleft, r.bottomright), (r.topright, r.bottomleft)):
                pygame.draw.line(canvas, look.BLACK, a, b, 4)
                pygame.draw.line(canvas, look.GOLD, a, b, 2)
            canvas.set_clip(None)

        p = w.player
        me = pygame.Rect(int(p.x) - ox, int(p.y) - oy, p.w, p.h)
        pygame.draw.rect(canvas, look.BLACK, me.inflate(2, 2), 4)
        pygame.draw.rect(canvas, look.PAPER, me, 2)
        for cx, cy, dx, dy in ((me.left, me.top, 1, 1), (me.right, me.top, -1, 1), (me.left, me.bottom, 1, -1),
                               (me.right, me.bottom, -1, -1)):          # square corner ticks, drawn outward
            for end in ((cx - dx * 6, cy), (cx, cy - dy * 6)):
                pygame.draw.line(canvas, look.BLACK, (cx, cy), end, 4)
                pygame.draw.line(canvas, look.PAPER, (cx, cy), end, 2)
        for s in (*w.static_spikes, *w.spikes):
            if s.active:                       # hidden, retracted or vanished spikes can't hurt: no free hints
                hx, hy, hw, hh = SPIKE_HITBOX[s.direction]
                lethal(pygame.Rect(s.rect.x + hx, s.rect.y + hy, hw, hh))
        for laser in w.lasers:
            if laser.beam is not None and laser.firing:
                lethal(laser.beam)
        for thing in (*w.enemies, *w.orbs, *w.arrows):
            if getattr(thing, "alive", True) and not getattr(thing, "dead", False):
                lethal(thing.rect)
        for saw in w.saws:
            centre = (int(saw.x - ox), int(saw.y - oy))
            r = int(saw.radius * saw.HIT_SCALE)
            pygame.draw.circle(canvas, look.BLACK, centre, r + 1, 4)
            pygame.draw.circle(canvas, look.GOLD, centre, r, 2)
            d = int(r * 0.7)
            for a, b in (((centre[0] - d, centre[1] - d), (centre[0] + d, centre[1] + d)),
                         ((centre[0] + d, centre[1] - d), (centre[0] - d, centre[1] + d))):
                pygame.draw.line(canvas, look.BLACK, a, b, 4)
                pygame.draw.line(canvas, look.GOLD, a, b, 2)

    # ------------------------------------------------------------ HUD (plates 18-26, 60-62, 72, 79)
    HUD_PAD = 20

    def _hud_label(self, c, rect, text, size=18, fg=PAPER, fill=None, align="left", kind="mono"):
        """One solid black HUD chip (radius 3) with a text label that is shrunk, never clipped."""
        look.slab(c, rect, fill or look.BLACK, radius=3)
        size = fit_size(text, size, kind, rect.w - 20, True)
        if align == "left":
            draw_text(c, text, (rect.x + 12, rect.centery), size, fg, kind, anchor="midleft", bold=True)
        elif align == "right":
            draw_text(c, text, (rect.right - 12, rect.centery), size, fg, kind, anchor="midright", bold=True)
        else:
            draw_text(c, text, rect.center, size, fg, kind, bold=True)

    def _checkpoint_state(self):
        """The true checkpoint status: (label, mark colour, slashed?) read from the world, never invented."""
        w = self.world
        if not w.diff.get("checkpoints"):
            return "NONE", look.MUTED, True
        if w.checkpoint_spawn:
            return "SAVED", look.GOLD, False
        return "EMPTY", look.MUTED, False

    def _extra_clock(self):
        return None

    def _right_stack(self, c, top):
        """Display the right-hand HUD chips. A None canvas measures their combined height."""
        s = self.game.save.settings
        P = self.HUD_PAD
        testing = getattr(self, "on_win", None) is not None             # the editor's test play: it exists to prove a level
        ry = top
        if s["show_timer"]:
            if c is not None:
                self._hud_label(c, pygame.Rect(VIRTUAL_W - P - 178, ry, 178, 44), format_time(self.level_time), 25,
                                PAPER, align="center")
            ry += 48
            run = self.game.act_run
            if run is not None and run.next_level == self.number and self.tracked:
                if c is not None:
                    # The whole act so far and the gap to the previous best at this point.
                    total = f"ACT  {format_time(run.total + self.level_time)}"
                    delta = run.delta(self.level_time)
                    if delta is not None:
                        gap = f"{delta:+.2f}s" if delta else "EVEN"
                        total += f"  /  {gap}"
                    self._hud_label(c, pygame.Rect(VIRTUAL_W - P - 302, ry, 302, 44), total, 19)
                ry += 48
        if self.demo is not None or testing:       # a replay or autoplay: how to leave, and that none of it is recorded
            if c is not None:
                text = "OFF THE RECORD" if self.demo is not None else "CLEAN WIN TO SAVE"
                self._hud_label(c, pygame.Rect(VIRTUAL_W - P - 300, ry, 300, 36), text, 15, PAPER, align="center")
            ry += 40
        extra = self._extra_clock()
        if extra:
            if c is not None:
                self._hud_label(c, pygame.Rect(VIRTUAL_W - P - 302, ry, 302, 44), *extra)
            ry += 48
        limit = self.defn.time_limit
        if limit is not None and self.world.state != "dead":
            # urgent clock: always labelled LEFT, solid warning triangle and a thick edge at 5 s or less, no blinking
            if c is not None:
                left = max(0.0, limit - self.world.time)
                box = pygame.Rect(VIRTUAL_W - P - 269, ry, 269, 74)
                look.slab(c, box, look.BLACK, radius=3)
                if left <= 5:
                    pygame.draw.rect(c, look.RED, box, 5, border_radius=3)
                    look.draw_mark(c, "warn", box.x + 30, box.centery, 34, look.RED)
                draw_text(c, "LEFT", (box.x + (62 if left <= 5 else 16), box.y + 16), 16, look.MUTED, "mono", anchor="midleft", bold=True)
                draw_text(c, format_time(left), (box.right - 14, box.centery + 8), 42, look.RED if left <= 5 else PAPER,
                          "mono", anchor="midright", bold=True)
            ry += 78
        if s.get("show_hitboxes"):
            if c is not None:
                self._hud_label(c, pygame.Rect(VIRTUAL_W - P - 190, ry, 190, 36), "HITBOXES   /   ON", 15, look.GOLD,
                                align="center")
            ry += 40
        return ry

    def _screen_rect(self, rect):
        x, y = getattr(self, "_cam", (0, 0))
        view = rect.move(-int(x), -int(y))
        if self.mirror:
            view.x = VIRTUAL_W - view.right
        return view

    def _player_clearance(self):
        player = self.world.player
        area = self._screen_rect(player.rect).inflate(192, 144)
        vx = -player.vx if self.mirror else player.vx
        return area.union(area.move(int(vx * .24), int(max(0, player.vy) * .16)))

    def _demo_label(self):
        """What the HUD says while the game plays itself; a phone has no ESC to be told about."""
        return TOUCH_LINES["replay"] if self.game.controls.touch.active else self.autoplay_label

    def _draw_hud(self, c):
        s = self.game.save.settings
        reduced = look.reduced(self.game)
        brutal = self.difficulty == "brutal"
        P = self.HUD_PAD
        # ---- left stack: identity and mode (335 x 44), deaths (160) and checkpoint (171), then modifiers
        mode = DIFFICULTIES[self.difficulty]["label"].upper()
        left_area = pygame.Rect(P, 18, 335, 146)
        near = self._player_clearance() if self.world.player.alive else None
        left_y = 18
        if near and near.colliderect(left_area):
            left_y = VIRTUAL_H - 290
        ident = pygame.Rect(P, left_y, 335, 44)
        who = f"{self.tag or f'{self.number:02d}'}  {self.defn.name.upper()}"
        testing = getattr(self, "on_win", None) is not None             # the editor's test play: it exists to prove a level
        self._hud_label(c, ident, f"{self.autoplay_label.split()[0]}   /   {who}" if self.demo is not None
                        else f"TEST PLAY   /   {self.defn.name.upper()}" if testing else f"{who}   /   {mode}",
                        18, PAPER if not brutal else look.RED)
        deaths = pygame.Rect(P, left_y + 48, 160, 44)
        look.slab(c, deaths, look.BLACK, radius=3)
        look.draw_mark(c, "death", deaths.x + 22, deaths.centery, 22, PAPER)
        draw_text(c, f"{self.deaths:03d} DEATHS" if self.deaths < 1000 else f"{self.deaths} DEATHS",
                  (deaths.x + 40, deaths.centery), 17, PAPER, "mono", anchor="midleft", bold=True)
        cp = pygame.Rect(P + 164, left_y + 48, 171, 44)
        look.slab(c, cp, look.BLACK, radius=3)
        label, colour, slashed = self._checkpoint_state()
        look.draw_mark(c, "flag", cp.x + 22, cp.centery, 22, colour)
        if slashed:
            pygame.draw.line(c, look.BLACK, (cp.x + 8, cp.centery + 12), (cp.x + 36, cp.centery - 12), 5)
            pygame.draw.line(c, look.MUTED, (cp.x + 9, cp.centery + 11), (cp.x + 35, cp.centery - 11), 2)
        draw_text(c, f"FLAG  {label}", (cp.x + 44, cp.centery), 16, PAPER, "mono", anchor="midleft", bold=True)
        left_y += 96
        extras = []
        if self.mutators:
            extras.append(" + ".join(MUTATOR_NAMES[m] for m in MUTATORS if m in self.mutators))
        if self.tools:
            extras.append(TOOL_LINES["hud"].format(tools=" + ".join(TOOL_NAMES[t] for t in TOOLS if t in self.tools)))
        if self.assist:
            shields = self.world.shields
            extras.append("COWARD MODE" + (f"  {shields} SHIELD{'' if shields == 1 else 'S'}" if self.world.max_shields else ""))
        if self.world.key:
            extras.append("KEY  COLLECTED" if self.world.has_key else "KEY  REQUIRED")
        if getattr(self, "daily", None):
            extras.append(f"DAILY  /  {self.daily}")
        for text in extras:
            self._hud_label(c, pygame.Rect(P, left_y + 4, 335, 36), text, 16, look.GOLD)
            left_y += 40
        if s.get("show_hitboxes"):             # the legend stays up for as long as the guide does
            leg = pygame.Rect(P, left_y + 4, 335, 36)
            look.slab(c, leg, look.BLACK, radius=3)
            pygame.draw.rect(c, PAPER, (leg.x + 14, leg.centery - 7, 14, 14), 2)
            draw_text(c, "YOU", (leg.x + 38, leg.centery), 15, PAPER, "mono", anchor="midleft", bold=True)
            look.draw_mark(c, "x", leg.x + 128, leg.centery, 16, look.GOLD)
            draw_text(c, "LETHAL", (leg.x + 146, leg.centery), 15, look.GOLD, "mono", anchor="midleft", bold=True)
            left_y += 40
        if s.get("streamer_mode"):
            save = self.game.save
            lines = [f"TOTAL DEATHS  {save.data['total_deaths']}",
                     f"THIS SESSION  {self.game.session_deaths}",
                     f"THIS LEVEL (ALL TIME)  {self._stats()['deaths']}"]
            look.slab(c, pygame.Rect(P, left_y + 4, 335, 92), look.BLACK, radius=3)
            for i, text in enumerate(lines):
                draw_text(c, text, (P + 14, left_y + 24 + i * 26), 20, PAPER if i else look.RED, "mono", bold=True, anchor="midleft")
        # ---- right stack, ending at x1260: elapsed 178 x 44, act and split <= 302 x 44, finale remaining 269 x 74.
        # It measures itself first and steps to the bottom corner while the player is near its top corner (plate 79),
        # coming home 200 ms after the way is clear.
        height = self._right_stack(None, 0)
        stack = pygame.Rect(VIRTUAL_W - P - 302, 18, 302, height)
        bottom = stack.move(0, VIRTUAL_H - 36 - height)
        slot = getattr(self, "_hud_slot", 0)
        if near and near.colliderect(stack if slot == 0 else bottom) and not near.colliderect(bottom if slot == 0 else stack):
            slot, self._hud_clear = 1 - slot, None
        elif slot == 1 and (near is None or not near.colliderect(stack)):
            self._hud_clear = self._hud_clear if getattr(self, "_hud_clear", None) is not None else self.time
            if self.time - self._hud_clear >= 0.2:
                slot, self._hud_clear = 0, None
        self._hud_slot = slot
        ry = self._right_stack(c, 18 if slot == 0 else VIRTUAL_H - 18 - height)
        if slot == 1:
            ry = 18 + height
        if self.world.height > VIRTUAL_H:
            # altitude meter for the tower, below the right stack
            p = self.world.player
            climbed = 1.0 - clamp(p.bottom / self.world.height, 0, 1)
            top = max(190, ry + 8)
            bar = pygame.Rect(VIRTUAL_W - 34, top, 14, 400)
            pygame.draw.rect(c, look.BLACK, bar.inflate(10, 36), border_radius=3)
            pygame.draw.rect(c, look.RAISED, bar)
            fill = bar.copy()
            fill.height = int(bar.height * climbed)
            fill.bottom = bar.bottom
            pygame.draw.rect(c, look.PAPER, fill)
            for mx, my in self.markers[-40:]:
                yy = bar.bottom - int(bar.height * (1.0 - clamp(my / self.world.height, 0, 1)))
                pygame.draw.line(c, look.RED, (bar.left - 8, yy), (bar.left - 1, yy), 2)
            draw_text(c, f"{int(climbed * 100)}%", (bar.centerx, bar.bottom + 14), 16, PAPER, "mono", bold=True)
        if self.world.reverse:
            self._hud_label(c, pygame.Rect(VIRTUAL_W // 2 - 190, 18, 380, 44), "<  CONTROLS REVERSED  >", 20,
                            PAPER, align="center")
        # ---- level intro card: one paper sheet, centred
        if self.intro < 2.6:
            t = self.intro
            appear = 1.0 if reduced else ease_out_cubic(min(1.0, t / 0.4))
            leave = 0.0 if reduced else ease_out_cubic(max(0.0, (t - 2.0) / 0.6))
            if reduced and t > 2.3:
                appear = 0.0
            if appear * (1 - leave) > 0.02:
                name, line = self.defn.name.upper(), self.defn.tagline       # a player's level can name itself anything
                box = pygame.Rect(0, 0, 760, 170)
                box.center = (VIRTUAL_W // 2, VIRTUAL_H // 2 - 110 - int(30 * leave))
                look.sheet(c, box)
                draw_text(c, self.tag or f"LEVEL {self.number}", (box.centerx, box.y + 28), 18, look.INK, "mono", bold=True)
                draw_text(c, name, (box.centerx, box.y + 78), fit_size(name, 64, "display", box.w - 60), look.INK, "display")
                draw_text(c, line, (box.centerx, box.y + 134), fit_size(line, 22, "body", box.w - 60, True), look.INK,
                          "body", bold=True)
        # ---- narrator strip (bottom), at the player's chosen text size; it steps aside if the player nears it
        scale = text_scale(s)
        if self.subtitle and self.subtitle[1] > 0:
            text, t, duration = self.subtitle
            shown = len(text)
            size = {1.0: 24, 1.25: 30, 1.5: 36}.get(scale, 24)
            self._draw_narrator(c, text, shown, size, brutal)
        # ---- after death: a short DEAD strip, the cause line, and the real return point
        if self.dead_timer > 0 and self.world.state == "dead":
            cause = getattr(self, "death_cause", "")
            box = pygame.Rect(0, 0, 475, 148)
            box.midtop = (VIRTUAL_W // 2, 188)
            look.slab(c, box, look.BLACK, radius=3, edge=look.RED)
            draw_text(c, "DEAD  /  TIME EXPIRED" if cause == "time" else "DEAD",
                      (box.centerx, box.y + 48), 51, look.RED, "display")
            back = ("Returning to checkpoint" if self.world.checkpoint_spawn else
                    "Back to the bottom" if self.world.height > VIRTUAL_H else "Restarting from the start")
            draw_text(c, back, (box.centerx, box.y + 109), 23, PAPER, "body", bold=True)
            if self.taunt:
                self._draw_narrator(c, self.taunt[0], len(self.taunt[0]), int(24 * scale), brutal)
        elif self.world.player.alive and self.time < getattr(self, "_fall_notice", 0):
            self._hud_label(c, pygame.Rect(954, 116, 306, 40), "DROPPED  /  STILL ALIVE", 16)

    def _draw_narrator(self, c, text, shown, size, brutal):
        """Strip placement: bottom left, then bottom right, top left, top right. The strip never sits on the
        player or the middle of the screen; it swaps at once on conflict and comes home after 200 ms clear."""
        p = self.world.player
        guard = self._player_clearance()
        if not p.alive:                                   # while the run waits to restart, keep clear of the burst instead
            b = getattr(self, "burst", None)
            guard = self._screen_rect(pygame.Rect(b["x"] - 110, b["y"] - 110, 220, 220)) if b else pygame.Rect(0, 0, 0, 0)
        # the exit and the traps anyone can see stay clear too (hidden ones are left out: the strip must not give them away)
        screen = pygame.Rect(0, 0, VIRTUAL_W, VIRTUAL_H)
        seen = [self._screen_rect(o.rect).inflate(24, 24)
                for o in (*self.world.doors, *self.world.static_spikes, *self.world.saws) if hasattr(o, "rect")]
        seen = [r for r in seen if r.colliderect(screen)]
        width = 590 if len(text) <= 70 else 920
        slots = [((30, 692), "bottomleft"), ((VIRTUAL_W - 30, 692), "bottomright"), ((30, 150), "topleft"),
                 ((VIRTUAL_W - 30, 150), "topright")]

        middle = pygame.Rect(256, 162, 768, 396)
        text_boxes = ([pygame.Rect(402, 188, 475, 148)] if self.dead_timer > 0 else []) + (
            [pygame.Rect(VIRTUAL_W - 428, VIRTUAL_H - 110, 408, 90)] if self.toasts else [])   # award toast are text too

        def cost(slot):
            """What a slot would sit on: you (never allowed), the DEAD strip, the exit and visible traps, the middle."""
            r = look.narrator_strip(pygame.Surface((1, 1)), text, brutal, slot[0], width, size, slot[1], draw=False)
            return (r.colliderect(guard), any(r.colliderect(b) for b in text_boxes), any(r.colliderect(s) for s in seen),
                    r.colliderect(middle))
        costs = [cost(slot) for slot in slots]
        home = getattr(self, "_strip_slot", 0)
        if any(costs[home]):
            self._strip_clear = None
            home = min(range(len(slots)), key=lambda i: (costs[i], i))      # the quietest edge, first corner on a tie
        elif home != 0 and not any(costs[0]):
            self._strip_clear = self._strip_clear if getattr(self, "_strip_clear", None) is not None else self.time
            if self.time - self._strip_clear >= 0.2:
                home, self._strip_clear = 0, None
        self._strip_slot = home
        if costs[home][0]:                      # every edge is on top of you: the quip waits, nothing is covered
            return
        look.narrator_strip(c, text, brutal, slots[home][0], width, size, slots[home][1], reveal=shown)

    def _draw_pause(self, surface):
        dim(surface, 150, NIGHT)
        box = pygame.Rect(46, 37, 586, 594)
        look.sheet(surface, box, look.INK)
        draw_text(surface, "PAUSED", (box.x + 28, box.y + 28), 70, PAPER, "display", anchor="topleft")
        save = self.game.save
        draw_text(surface, f"{save.spite} {CURRENCY}".upper(), (box.right - 30, box.y + 74), 18, look.MUTED, "mono",
                  anchor="midright", bold=True)
        draw_text(surface, f"{self.deaths} deaths this attempt  /  {self._stats()['deaths']} on this level  /  "
                           f"{save.data['total_deaths']} total", (box.x + 30, box.bottom - 24), 16, look.MUTED, "mono",
                  anchor="midleft", bold=True)
        self.pause_menu.center = (box.x + 292, box.y + 168 + (len(self.pause_menu.items) - 1) * 30)
        self.pause_menu.spacing, self.pause_menu.width, self.pause_menu.size = 60, 525, 25
        self.pause_menu.draw(surface)
        keymap = getattr(self.game.controls, "keymap", KEYMAP)
        look.action_rail(surface, [("Enter", "Select"), ("Esc", "Resume"),
                                   (key_name(keymap["restart"][0]), "Back to checkpoint")], device=look.device(self.game))

    def _draw_toasts(self, surface):
        """One unlock receipt at a time, bottom right (away from the player and the HUD); the rest queue."""
        if not self.toasts:
            return
        won, t = self.toasts[0]
        box = pygame.Rect(0, 0, 408, 90)
        box.bottomright = (VIRTUAL_W - 20, VIRTUAL_H - 20)
        look.slab(surface, box, look.BLACK, radius=3, edge=look.GOLD)
        look.draw_mark(surface, "check", box.x + 30, box.centery, 26, look.GOLD)
        draw_text(surface, "ACHIEVEMENT", (box.x + 60, box.y + 22), 16, look.GOLD, "mono", anchor="midleft", bold=True)
        title = draw_text(surface, won.name, (box.x + 60, box.y + 54), fit_size(won.name, 26, "display", box.w - 150),
                          PAPER, "display", anchor="midleft")
        if won.skin:
            draw_skin_preview(surface, cosmetics.get(won.skin), (box.right - 44, box.centery), 1.1)
        if won.tool:                                      # beside the name: the right side is the skin's
            draw_text(surface, TOOL_LINES["reward"].format(tool=TOOL_NAMES[won.tool]),
                      (box.x + 60, box.bottom - 12), 14, look.GOLD, "mono", bold=True, anchor="midleft")

    def _draw_splits(self, surface):
        """The finished act, level by level: the splits of this run, and the signed gap to the best before it."""
        d = self.complete
        info, sp = ACTS[d["act_splits"]["act"]], d["act_splits"]
        look.page(surface, f"DEB   /   {info['name']}   /   {info['title']}", f"{info['name']} SPLITS",
                  [("Enter", "Continue")], device=look.device(self.game),
                  status=f"{DIFFICULTIES[self.difficulty]['label'].upper()}   /   {format_time(sum(sp['splits']))}")
        total, half = 0.0, (len(sp["levels"]) + 1) // 2
        for i, (number, seconds) in enumerate(zip(sp["levels"], sp["splits"])):
            total += seconds
            col, line = divmod(i, half)
            row = pygame.Rect(48 + col * 600, 188 + line * 76, 584, 72)
            pygame.draw.line(surface, look.DRY, (row.x, row.bottom - 2), (row.right, row.bottom - 2), 1)
            draw_text(surface, f"{number:02d}", (row.x + 8, row.centery), 20, look.MUTED, "mono", anchor="midleft", bold=True)
            name = self.game.levels[number - 1].name
            draw_text(surface, name, (row.x + 62, row.centery), fit_size(name, 26, "body", 280, True), PAPER, "body",
                      anchor="midleft", bold=True)
            draw_text(surface, format_time(total), (row.right - 8, row.centery - 12), 20, PAPER, "mono",
                      anchor="midright", bold=True)
            if sp["old"] and i < len(sp["old"]):
                gap = seconds - sp["old"][i]
                draw_text(surface, f"{'-' if gap <= 0 else '+'}{abs(gap):.2f}s", (row.right - 8, row.centery + 14), 14,
                          PAPER if gap <= 0 else look.RED, "mono", anchor="midright", bold=True)
        self.complete["back"].draw(surface)

    def _draw_unranked(self, surface):
        """A clear that can't be a record (Coward Mode or tools): progress saved, and plainly why nothing else was."""
        d = self.complete
        reduced = look.reduced(self.game)
        t = 9.0 if reduced else d["t"]
        look.page(surface, f"DEB   /   RESULT   /   {'TOOLS' if d.get('tools') else 'ASSISTED'}", "No record this time.",
                  [("Arrows", "Move"), ("Enter", "Select")], device=look.device(self.game))
        box = pygame.Rect(48, 190, 696, 330)
        look.sheet(surface, box)
        status = "LEVEL CLEARED"
        if self.tracked:
            status += "   /   SESSION ONLY" if self.game.save.write_blocked else "   /   CAMPAIGN PROGRESS"
        draw_text(surface, status, (box.x + 32, box.y + 34), 16, look.INK, "mono",
                  anchor="midleft", bold=True)
        draw_text(surface, format_time(d["time"]), (box.x + 32, box.y + 112), 84, look.INK, "display", anchor="midleft")
        reason = ("Movement tools were equipped." if d.get("tools") else "Coward Mode was used.")
        reason += " Clean records, medals and leaderboard places require a clear without assists or tools."
        for i, line in enumerate(look.wrap_text(reason, 21, box.w - 64, "body", False)[:3]):
            draw_text(surface, line, (box.x + 32, box.y + 190 + i * 30), 21, look.INK, "body", anchor="midleft")
        if d.get("earned"):
            draw_text(surface, f"{CURRENCY.upper()} EARNED   +{d['earned']}", (box.x + 32, box.bottom - 34), 16, look.INK,
                      "mono", anchor="midleft", bold=True)
        if t > 0.8:
            m = d["menu"]
            m.center, m.spacing, m.width, m.size, m.align = (998, 266, ), 58, 405, 26, "split"
            m.center = (998, 266 + (len(m.items) - 1) * 29)
            m.draw(surface)

    def _draw_complete(self, surface):
        d = self.complete
        if d.get("view") == "splits":
            return self._draw_splits(surface)
        if not d.get("act_splits") and not d.get("clean") and (self.run_assisted or d.get("tools")) and "proof" not in d:
            return self._draw_unranked(surface)
        reduced = look.reduced(self.game)
        t = 9.0 if reduced else d["t"]
        surface.blit(look.scratch_field(), (0, 0))
        brutal = self.difficulty == "brutal"
        act = ACTS[d["act_splits"]["act"]] if d.get("act_splits") else None
        draw_text(surface, (f"DEB   /   {act['title']}   /   " if act else f"DEB   /   {self.tag or f'{self.number:02d}'}   /   "
                            f"{self.defn.name.upper()}   /   ") + DIFFICULTIES[self.difficulty]['label'].upper(), (48, 32), 18,
                  look.RED, "mono", anchor="topleft", bold=True)
        heading = f"{act['name']} COMPLETE" if act else f"{self.tag or 'LEVEL'} CLEARED" + ("" if d["deaths"] < 60 else "... SOMEHOW")
        draw_text(surface, heading, (48, 58), fit_size(heading, 70, "display", 1180), PAPER, "display", anchor="topleft")
        pygame.draw.line(surface, look.DRY, (48, 160), (1232, 160), 2)
        # The receipt shows final values from the first frame.
        rows = [("Level time", format_time(d["time"]) + ("   NEW BEST" if d["new_time"] else "")),
                ("Deaths", str(d["deaths"]) + ("   NEW BEST" if d["new_deaths"] else "")),
                ("Grade", f"{d['letter']}   {d['comment']}")]
        if act:                                  # a finished act run: its own time and the best it replaced
            total, new_act, old_act = d["act_run"]
            n = len(d["act_splits"]["levels"])
            rows = [("Levels cleared", f"{n} / {n}"), ("Act time", format_time(total) + ("   NEW BEST" if new_act else "")),
                    ("Previous best", format_time(old_act) if old_act is not None else "None yet"),
                    ("Final split", format_time(total))]
        if d.get("par") and not act:
            gap = d["time"] - d["par"]
            rows.append(("Solver time", f"{format_time(d['par'])}   {'+' if gap > 0 else '-'}{abs(gap):.1f}s"))
        if d.get("clean") and not act:
            place = d.get("clean_place")
            rows.append(("Local rank", f"#{place} of {BOARD_SIZE}" if place else "Outside top five"))
        elif self.tracked and self.run_spawn is not None and not act:
            rows.append(("Run", "Checkpoint start"))
        if d.get("finale_unlock"):
            rows.append(("Finale unlocked", d["finale_unlock"]))
        if d.get("earned"):
            rows.append((f"{CURRENCY.title()} earned", f"+{d['earned']}"))
        records = None if act else self._records_line(d)
        rec_lines = look.wrap_text(records[0], 19, 600, "body", True) if records else []
        row_step = 43 if len(rows) > 5 else 49
        box = pygame.Rect(48, 190, 696, min(442, 104 + len(rows) * row_step + len(rec_lines) * 26))
        look.sheet(surface, box)
        draw_text(surface, "RESULT   /   LOCAL", (box.x + 32, box.y + 32), 18, look.INK, "mono", anchor="midleft", bold=True)
        for i, (label, value) in enumerate(rows):
            y = box.y + 76 + i * row_step
            draw_text(surface, label, (box.x + 32, y), 24, look.INK, "body", anchor="midleft")
            draw_text(surface, value, (box.right - 32, y), fit_size(value, 24, "mono", 430, True), look.INK, "mono",
                      anchor="midright", bold=True)
            pygame.draw.line(surface, (200, 185, 150), (box.x + 32, y + 20), (box.right - 32, y + 20), 1)
        for i, line in enumerate(rec_lines[:3]):
            draw_text(surface, line, (box.x + 32, box.y + 76 + len(rows) * row_step + i * 26), 19, look.INK, "body",
                      anchor="midleft", bold=True)
        # the medal and its words (a clean run against the solver's time), or a dash and "No medal"
        if act:                                  # the act has one prize: a faster act than your best
            won, place = ("PERSONAL BEST", 1) if d["act_run"][1] else ("ACT CLEARED", None)
        else:
            won = ghosts.medal(d["clean"][0], d.get("par")) if d.get("clean") else None
            place = {"GOLD": 1, "SILVER": 2, "BRONZE": 3}.get(won)
        look.draw_medal(surface, 996, 272, 77, place)
        draw_text(surface, won or "NO MEDAL", (996, 424), 36 if len(won or "") < 10 else 30,
                  {1: look.GOLD, 2: look.SILVER, 3: look.BRONZE}.get(place, look.MUTED), "display")
        if t > 0.8:
            m = d["menu"]
            n = len(m.items)
            m.spacing = 58 if n <= 3 else 46                      # four buttons (act cards) still clear the medal's name
            m.center, m.width, m.size, m.align = (998, (489 if n <= 3 else 476) + (n - 1) * m.spacing // 2), 405, 26, "split"
            m.draw(surface)
        look.action_rail(surface, [("Arrows", "Move"), ("Enter", "Select")], device=look.device(self.game))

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
        self.burst = {"x": d["x"], "y": d["y"], "t0": self.time}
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
                       "menu": Menu([MenuItem("Race again", "again"), MenuItem("Pick a level", "levels"),
                                     MenuItem("Main menu", "menu")],
                                    center=(996, 534), spacing=58, width=420, size=24, align="split", buttons=True)}
        self._check_achievements()

    # ------------------------------------------------------------ update
    def update(self, dt, events):
        Scene.update(self, dt, events)
        controls, audio = self.game.controls, self.game.audio
        for toast in self.toasts[:1]:                 # one at a time: the rest wait their turn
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
        """The ghost, behind everything the player cares about: subdued fill, a hollow dashed contour, a small label."""
        if self.ghost.finished and self.ghost.won:
            return
        g = self.ghost.player
        if not g.alive:
            return
        pace_ghost(canvas, g.rect.move(-cam[0], -cam[1]))
        box = pygame.Rect(int(g.x - cam[0]) - 4, int(g.y - cam[1]) - 4, g.w + 8, g.h + 8)
        tag = pygame.Rect(0, 0, 8 + render_text(self.rival.replace("THE ", ""), 12, PAPER, "mono", True).get_width(), 20)
        tag.midbottom = (box.centerx, box.top - 6)
        if not tag.colliderect(self.world.player.rect.move(-int(cam[0]), -int(cam[1])).inflate(24, 24)):
            look.slab(canvas, tag, look.BLACK, radius=3, edge=look.PAPER)
            draw_text(canvas, self.rival.replace("THE ", ""), tag.center, 12, PAPER, "mono", bold=True)

    def _draw_hud(self, c):
        super()._draw_hud(c)
        if not self.result and not self.started:
            slab = pygame.Rect(0, 0, 470, 60)
            slab.midtop = (VIRTUAL_W // 2, 92)
            look.slab(c, slab, look.BLACK, radius=3, edge=look.PAPER)
            draw_text(c, "MOVE TO START", (slab.centerx, slab.y + 20), 22, PAPER, "body", bold=True)
            to_beat = f"{format_time(self.ghost.par)} to beat" if self.own else f"par {format_time(self.ghost.par)}"
            draw_text(c, f"{self.rival} waits  /  {to_beat}".upper(), (slab.centerx, slab.y + 42), 13, look.MUTED, "mono",
                      bold=True)

    def _extra_clock(self):
        if self.result or not self.started:
            return None
        opponent = self.rival.replace("THE ", "")
        if not self.ghost.finished:
            return f"{opponent} TARGET  {format_time(self.ghost.par)}", 17, PAPER
        gap = self.level_time - self.ghost.time
        state = f"{gap:+.2f}s {'BEHIND' if gap > 0 else 'AHEAD OF'}" if gap else "EVEN WITH"
        return f"{state} {opponent}", 17, look.RED if gap > 0 else PAPER

    def _draw_result(self, surface):
        d = self.result
        t = 9.0 if look.reduced(self.game) else d["t"]
        look.page(surface, f"DEB   /   RACE   /   {self.defn.name.upper()}",
                  ("You beat yourself." if d["beaten"] else "Your ghost wins.") if self.own
                  else ("You beat the bot." if d["beaten"] else "The bot wins."),
                  [("Arrows", "Move"), ("Enter", "Select")], device=look.device(self.game))
        box = pygame.Rect(48, 180, 640, 400)
        look.sheet(surface, box)
        draw_text(surface, "RESULT   /   LOCAL", (box.x + 30, box.y + 34), 14, look.INK, "mono", anchor="midleft", bold=True)
        margin = abs(d["mine"] - d["theirs"])
        rows = [("You", format_time(d["mine"])), ("Ghost" if self.own else "Bot", format_time(d["theirs"])),
                ("Margin", f"{margin:.2f}s " + ("ahead" if d["beaten"] else "behind"))]
        if d["earned"]:
            rows.append(("First win", f"+{d['earned']} {CURRENCY}"))
        for i, (label, value) in enumerate(rows):
            y = box.y + 90 + i * 58
            draw_text(surface, label, (box.x + 30, y), 22, look.INK, "body", anchor="midleft")
            draw_text(surface, value, (box.right - 30, y), 22, look.INK, "mono", anchor="midright", bold=True)
            pygame.draw.line(surface, (200, 185, 150), (box.x + 30, y + 28), (box.right - 30, y + 28), 1)
        if d["clean"] and d["clean"][1]:
            draw_text(surface, "NEW BEST CLEAN RUN  /  YOUR GHOST JUST GOT FASTER", (box.x + 30, box.bottom - 34), 14,
                      look.INK, "mono", anchor="midleft", bold=True)
        look.draw_medal(surface, 996, 262, 72, 1 if d["beaten"] else None)
        draw_text(surface, "YOU WIN" if d["beaten"] else ("GHOST WINS" if self.own else "BOT WINS"), (996, 428), 40, PAPER,
                  "display")
        if t > 0.5:
            d["menu"].draw(surface)


class RaceSelectScene(Scene):
    """Which level to race on: against the bot (levels you've finished) or against your own
    ghost (levels with a clean run saved). TAB switches."""

    music = "menu"

    def __init__(self, game, selected=None, own=False):
        super().__init__(game)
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
        return _card_grid(len(self.levels), 184, 80, cols=4, width=770, gap=10)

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

    def _switch_rival(self):
        self.own = not self.own
        self._pick_levels(self.levels[self.index].number if self.levels else None)
        self.game.audio.play("ui_move")

    def update(self, dt, events):
        super().update(dt, events)
        controls, audio = self.game.controls, self.game.audio
        if action_sheet(self, events, "Race actions", [("Switch rival", self._switch_rival)]):
            return
        if (controls.consume("next_tab") or controls.consume("previous_tab") or
                any(e.type == pygame.KEYDOWN and e.key == pygame.K_TAB for e in events)):
            self._switch_rival()
        old = self.index
        self.index, clicked = _pick_card(self._layout(), self.index, controls, events, cols=4)
        if old != self.index:
            audio.play("ui_move")
        if clicked is not None or controls.consume("confirm"):
            self._choose(audio)
        if controls.consume("back"):
            audio.play("ui_back")
            self.game.scenes.switch(TitleScene(self.game))
        _lift(self.anims, self.index, len(self.levels), dt)

    def draw(self, surface):
        save = self.game.save
        look.page(surface, "DEB   /   PLAY   /   RACE", "Race your ghost" if self.own else "Race the bot",
                  [("Arrows", "Move"), ("Enter", "Race"), ("Tab", "Bot / your ghost"), ("Esc", "Back")],
                  device=look.device(self.game), status=f"{DIFFICULTIES[save.difficulty]['label']}   /   local records")
        draw_action_button(surface, self.game)
        if self.own and not self.levels:               # nothing to race yet: say so, and what makes a ghost
            draw_text(surface, "NO GHOST YET", (48, 290), 64, look.PAPER, "display", anchor="midleft")
            for i, line in enumerate(look.wrap_text("No ghosts yet. Clear a level from the start, no Coward Mode, no tools, "
                                                    "and haunt it.", 22, 560, "body", True)):
                draw_text(surface, line, (48, 360 + i * 32), 22, look.PAPER, "body", anchor="midleft", bold=True)
            pygame.draw.circle(surface, look.RED, (1010, 386), 146)
            draw_skin_preview(surface, cosmetics.get("ghost"), (1010, 386), 5.2)
        for i, (defn, r) in enumerate(zip(self.levels, self._layout())):
            playable = self._playable(defn)
            ink = look.card(surface, r, focused=i == self.index, enabled=playable)
            draw_text(surface, f"{defn.number:02d}", (r.x + 12, r.y + 22), 26, ink, "display", anchor="midleft")
            draw_text(surface, clip_text(defn.name, 15, r.w - 62, "body", True), (r.x + 52, r.y + 22), 15, ink, "body",
                      anchor="midleft", bold=True)
            if not playable:
                look.draw_mark(surface, "lock", r.right - 20, r.y + 22, 16, look.MUTED, None)
                draw_text(surface, "Clear it first", (r.x + 12, r.y + 58), 13, ink, "mono", anchor="midleft", bold=True)
                continue
            par = ghosts.par(defn.number, save.difficulty)
            if self.own:
                run = save.level_stats(defn.number)["run"]
                draw_text(surface, f"GHOST {format_time(run['time'])}", (r.x + 12, r.y + 48), 13, ink, "mono",
                          anchor="midleft", bold=True)
                medal = ghosts.medal(run["time"], par)
                if medal:
                    draw_text(surface, medal, (r.x + 12, r.y + 66), 13, ink, "mono", anchor="midleft", bold=True)
                continue
            draw_text(surface, f"BOT {format_time(par)}", (r.x + 12, r.y + 48), 13, ink, "mono", anchor="midleft", bold=True)
            mine, won = self._race_record(defn.number)
            if mine is not None:
                draw_text(surface, f"YOU {format_time(mine)}" + ("  BEATEN" if won else ""), (r.x + 12, r.y + 66), 13, ink,
                          "mono", anchor="midleft", bold=True)
        if self.levels:
            defn = self.levels[self.index]
            top = save.level_stats(defn.number)["top"]
            box = pygame.Rect(838, 184, 394, 440)
            look.sheet(surface, box)
            draw_text(surface, f"{defn.number:02d}   /   {clip_text(defn.name.upper(), 13, 200, 'mono', True)}   /   "
                               f"{DIFFICULTIES[save.difficulty]['label'].upper()}", (box.x + 28, box.y + 30), 13, look.INK,
                      "mono", anchor="midleft", bold=True)
            draw_text(surface, "TOP FIVE", (box.x + 28, box.y + 80), 52, look.INK, "display", anchor="midleft")
            for i in range(5):
                y = box.y + 140 + i * 46
                entry = top[i] if i < len(top) else None
                name = clip_text(entry["name"].upper(), 20, 170, "mono", True) if entry else "—"
                time = format_time(entry["time"]) if entry else "—"
                draw_text(surface, str(i + 1), (box.x + 28, y), 20, look.INK, "mono", anchor="midleft", bold=True)
                draw_text(surface, name, (box.x + 70, y), 20, look.INK, "mono", anchor="midleft", bold=True)
                draw_text(surface, time, (box.right - 28, y), 20, look.INK, "mono", anchor="midright", bold=True)
                pygame.draw.line(surface, (200, 185, 150), (box.x + 28, y + 23), (box.right - 28, y + 23), 1)
            draw_text(surface, "VERIFIED CLEAN RUNS" if top else "NO CLEAN RUNS YET", (box.x + 28, box.bottom - 32),
                      13, look.INK, "mono", anchor="midleft", bold=True)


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
        self.finish = None                   # a watched clip's "replay finished" dialog, once it has held on the death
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
                self.world.player.skin = cosmetics.equipped(self.game.save)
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
            controls = self.game.controls
            if self.ended > 1.6:                 # it has held on the death for a moment: now ask what next
                if self.finish is None:
                    self.finish = Menu([MenuItem("Watch again", "retry"), MenuItem("Back", "back")], center=(246 + 34 + 360, 500),
                                       spacing=54, width=355, size=24, align="split", columns=2, gap=12, buttons=True)
                action = self.finish.update(dt, controls, events, self.game.audio)
                if action == "retry":
                    self._complete_action("retry", controls)
                elif action == "back" or controls.consume("back"):
                    self.game.scenes.switch(self.back())
            elif controls.consume("back"):
                self.game.scenes.switch(self.back())
            return
        super().update(dt, events)

    def draw(self, surface):
        super().draw(surface)
        if self.finish is not None:
            veil = pygame.Surface((VIRTUAL_W, VIRTUAL_H), pygame.SRCALPHA)
            veil.fill((*look.BLACK, 170))
            surface.blit(veil, (0, 0))
            cause = CAUSE_NAMES.get(self.clip.get("cause"), self.clip.get("cause", ""))
            box = pygame.Rect(246, 150, 788, 420)
            y = look.dialog(surface, box, "Replay finished", [], kicker="DEATH GALLERY")
            draw_text(surface, f"{self.number:02d}   {self.defn.name}   /   {cause}", (box.x + 34, box.y + 160), 20, look.INK,
                      "body", anchor="midleft", bold=True)
            draw_text(surface, "No campaign progress changed.", (box.x + 34, box.y + 192), 20, look.INK, "body", anchor="midleft")
            self.finish.draw(surface)


def _share_file():
    """Where a code goes when there's no clipboard (read at call time, so tests can move SAVE_DIR)."""
    return os.path.join(SAVE_DIR, "share_code.txt")


class CodeScene(ChoiceScene):
    def __init__(self, game, title, lines, actions, code=None, error=False):
        super().__init__(game, title, lines, actions, kicker="SHARE  /  LOCAL")
        self.code, self.error = code, error

    def draw(self, surface):
        super().draw(surface)
        if self.code:
            preview = self.code[:24].encode("unicode_escape").decode("ascii")
            summary = f"{preview}{'...' if len(self.code) > 24 else ''}    {len(self.code):,} characters"
            box = pygame.Rect(280, 404, 720, 48)
            look.slab(surface, box, look.BLACK, radius=0, edge=look.RED if self.error else look.EDGE)
            draw_text(surface, summary, (box.x + 16, box.centery), fit_size(summary, 18, "mono", box.w - 32, True),
                      PAPER, "mono", bold=True, anchor="midleft")


def preview_copy(game, code, kind):
    """Preview only the prefix. Copy the original payload after the player confirms."""
    def copy():
        path = _share_file()
        where = packs.copy(code, path)
        title, message = {
            "clipboard": ("Code copied", "The full code is on the clipboard."),
            "file": ("Code saved", f"The full code was written to {path}."),
            "manual": ("Copy code", "The browser opened a field containing the full code."),
        }.get(where, ("Couldn't copy", "The code could not be written. Try again."))
        game.audio.play("ui_select" if where else "bump")
        game.scenes.push(CodeScene(game, title, [message], [("Done", None)], code, not where))

    game.scenes.push(CodeScene(game, f"Copy {kind} code", [f"This shares the selected {kind}."],
                               [("Copy code", copy), ("Cancel", None)], code))


class PacksScene(Scene):
    """Players' levels: every pack in packs/, played off the books on Normal. PROVEN means the pack's
    recorded run really beats the level. Share codes come in here (V) and the editor starts here (E)."""

    music = "menu"
    ROWS = 6

    def __init__(self, game, selected=0, folder=packs.PACK_DIR, quiet=False):
        """quiet: coming back from a level or the editor, so don't repeat the broken-pack note."""
        super().__init__(game)
        self.folder = folder
        found, skipped = packs.load_packs(folder)
        self.rejected = skipped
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

    def _editor(self):
        from editor import EditorScene
        self.game.audio.play("ui_select")
        self.game.scenes.switch(EditorScene(self.game, self._back_here(), folder=self.folder))

    def _copy(self, audio):
        if not self.rows:
            audio.play("bump")
            return
        pack, i = self.rows[self.index]
        preview_copy(self.game, packs.level_code(pack.levels[i], pack.proofs[i]), "level")

    def _open_paste(self):
        instructions = ("Paste a level or replay code into the browser's input dialog."
                        if os.sys.platform == "emscripten"
                        else "Use a level or replay code from the clipboard or share_code.txt.")
        self.game.scenes.push(CodeScene(
            self.game, "Paste a code", [instructions],
            [("Read code", lambda: self._paste(self.game.audio)), ("Cancel", None)],
        ))

    def _paste(self, audio):
        text, source = packs.paste_with_source(_share_file())
        try:
            if text is None:
                raise ValueError("No code was found. Copy a full code or put it in share_code.txt.")
            if text.startswith(packs.RUN_PREFIX):
                clip = packs.read_run_code(text)
                defn = campaign.find(clip["level"])
                def watch():
                    self.game.scenes.switch(SandboxScene(self.game, clip["level"], self._back_here(), clip=clip, defn=defn))
                action = ("Watch replay", watch)
            elif text.startswith(packs.LEVEL_PREFIX):
                defn, _ = packs.read_level_code(text)
                action = ("Open level", lambda: self._play(defn))
            else:
                raise ValueError("This text does not start with a supported level or replay code.")
        except ValueError as err:
            audio.play("bump")
            why = str(err)
            self.game.scenes.push(CodeScene(
                self.game, "Can't open this code", [why[:1].upper() + why[1:]],
                [("Paste again", self._open_paste), ("Cancel", None)], text, True,
            ))
            return
        audio.play("ui_select")
        source_name = source if source in ("Clipboard", "Browser entry") else os.path.basename(source)
        self.game.scenes.push(CodeScene(self.game, "Code ready", [defn.name, f"Source: {source_name}"],
                                       [action, ("Cancel", None)], text))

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
        actions = [("Paste code", self._open_paste), ("Open editor", self._editor)]
        if self.rows:
            actions.append(("Copy level code", lambda: self._copy(audio)))
        if action_sheet(self, events, "Level pack actions", actions):
            return
        for e in events:
            if e.type == pygame.KEYDOWN and e.key == pygame.K_v:
                self._open_paste()
                return
            if e.type == pygame.KEYDOWN and e.key == pygame.K_e:
                self._editor()
                return
            if e.type == pygame.KEYDOWN and e.key == pygame.K_c:
                self._copy(audio)
        if not self.rows:
            return
        old = self.index
        if controls.consume("up") or controls.consume("left"):      # a phone's pad has no "down"
            self.index = max(0, self.index - 1)
        if controls.consume("down") or controls.consume("right"):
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
                if self.rows and pygame.Rect(722, 444, 330, 46).collidepoint(e.pos):
                    self._choose_level()
                    return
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
            self._choose_level()

    def _choose_level(self):
        self.game.audio.play("ui_select")
        pack, n = self.rows[self.index]
        self._play(pack.levels[n])

    def _layout(self):
        return [(i, pygame.Rect(48, 184 + (i - self.top) * 58, 600, 50))
                for i in range(self.top, min(len(self.rows), self.top + self.ROWS))]

    def draw(self, surface):
        look.page(surface, "DEB   /   PLAY   /   LOCAL", "Level packs",
                  [("Enter", "Play"), ("E", "Editor"), ("C", "Copy"), ("V", "Paste"), ("Esc", "Back")],
                  device=look.device(self.game), status="Normal   /   no campaign progress")
        draw_action_button(surface, self.game)
        if not self.rows:
            for i, line in enumerate(look.wrap_text(PACK_LINES["empty"], 24, 560, "body", True)):
                draw_text(surface, line, (48, 214 + i * 32), 24, PAPER, "body", anchor="midleft", bold=True)
        for i, r in self._layout():
            pack, n = self.rows[i]
            defn = pack.levels[n]
            look.row(surface, r, clip_text(f"{n + 1:02d}   {defn.name}", 22, 360, "body", True),
                     PROOF_LINES["yes" if pack.verified[n] else "no"], focused=i == self.index, size=22)
        if self.rows:
            pack, n = self.rows[self.index]
            defn, ok = pack.levels[n], pack.verified[n]
            box = pygame.Rect(692, 184, 540, 330)
            look.sheet(surface, box)
            draw_text(surface, clip_text(pack.name.upper(), 14, 480, "mono", True), (box.x + 30, box.y + 34), 14, look.INK,
                      "mono", anchor="midleft", bold=True)
            title = clip_text(defn.name.upper(), 44, 480, "display", False)
            draw_text(surface, title, (box.x + 30, box.y + 84), 44, look.INK, "display", anchor="midleft")
            if pack.author:
                draw_text(surface, clip_text(f"By {pack.author}", 20, 480, "body", False), (box.x + 30, box.y + 130), 20,
                          look.INK, "body", anchor="midleft")
            for j, line in enumerate(look.wrap_text(f"\u201c{defn.tagline}\u201d" if defn.tagline else "", 20, 480, "body", False)[:2]):
                draw_text(surface, line, (box.x + 30, box.y + 170 + j * 26), 20, look.INK, "body", anchor="midleft")
            look.draw_mark(surface, "check" if ok else "x", box.x + 42, box.y + 244, 20, look.INK, None)
            draw_text(surface, PROOF_LINES["yes" if ok else "no"] + ("   /   VERIFIED REPLAY" if ok else ""),
                      (box.x + 66, box.y + 244), 15, look.INK, "mono", anchor="midleft", bold=True)
            go = pygame.Rect(box.x + 30, box.bottom - 70, 330, 46)
            pygame.draw.rect(surface, look.RED, go)
            look.draw_mark(surface, "wedge", go.x + 26, go.centery, 15, look.BLACK, None)
            draw_text(surface, "Play level", (go.x + 54, go.centery), 22, look.BLACK, "body", anchor="midleft", bold=True)
        if self.rejected:
            file, reason = self.rejected[0]
            count = len(self.rejected)
            x = 692 if self.rows else 48
            look.draw_mark(surface, "warn", x + 12, 549, 24, look.RED)
            draw_text(surface, f"{count} REJECTED {'FILE' if count == 1 else 'FILES'}", (x + 36, 549),
                      17, look.RED, "mono", anchor="midleft", bold=True)
            for offset, line in enumerate(look.wrap_text(f"{file} · {reason}", 19, 530, "body", False)[:2]):
                draw_text(surface, line, (x, 582 + offset * 24), 19, PAPER, "body", anchor="midleft")
        if self.note and not self.rejected:
            note = pygame.Rect(48, 548, 600, 80)
            look.slab(surface, note, look.BLACK, radius=0, edge=look.RED if self.note[1] == BLOOD else look.EDGE)
            size = fit_size(self.note[0], 18, "body", 560, True)
            for j, line in enumerate(look.wrap_text(self.note[0], size, 560, "body", True)[:2]):
                draw_text(surface, line, (note.x + 20, note.y + 28 + j * 26), size, look.PAPER, "body", anchor="midleft",
                          bold=True)


class GalleryScene(Scene):
    """Your latest deaths, kept as replays: watch one, save its code, or turn it into a GIF."""

    music = "menu"
    ROWS = 8

    def __init__(self, game, selected=0):
        super().__init__(game)
        self.clips = list(game.save.data["gallery"])
        self.index = max(0, min(selected, len(self.clips) - 1))
        self.top = max(0, self.index - self.ROWS + 1)
        self.note = None                     # [text, colour, seconds left]
        self.exporting = None                # a clip to turn into a GIF on the next frame
        self.saved = None                    # the "GIF saved" dialog: {"name": file, "menu": its Done button}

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
        code = packs.run_code(clip["level"], clip["mode"], clip.get("spawn"), clip["code"], clip.get("tools", ()))
        preview_copy(self.game, code, "replay")

    def _export(self, clip):
        name = f"death_{clip.get('date', 'someday')}_level{clip['level']:02d}_{self.index + 1}.gif"
        try:
            gallery.export_gif(self.game.levels[clip["level"] - 1], clip, os.path.join(SAVE_DIR, "gallery", name),
                               skin=cosmetics.equipped(self.game.save), reduce_motion=look.reduced(self.game),
                               colorblind=self.game.save.settings.get("colorblind") is True)
        except ImportError:
            self._say("GIF export needs Pillow. You can still copy the replay code.", BLOOD, 4.0)
            return
        except (ValueError, OSError, IndexError):
            self._say(GALLERY_LINES["failed"], BLOOD)
            return
        self.game.audio.play("checkpoint")
        self.saved = {"name": name, "menu": Menu([MenuItem("Done", "done")], center=(246 + 34 + 126, 500), spacing=54,
                                                 width=252, size=24, align="split", buttons=True)}

    def _queue_export(self):
        clip = self.clips[self.index]
        if settings.WEB:                                  # no Pillow in a browser
            self._say(WEB_LINES["no_gif"], BLOOD)
        elif self._playable(clip):
            self.exporting = clip
        else:
            self._say(GALLERY_LINES["damaged"], BLOOD)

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
        if self.saved:                       # the dialog is modal: Done, Enter or Esc closes it
            if self.saved["menu"].update(dt, controls, events, audio) == "done" or controls.consume("back"):
                self.saved = None
            return
        if controls.consume("back"):
            audio.play("ui_back")
            self.game.scenes.switch(PlayScene(self.game))
            return
        if not self.clips:
            return
        if action_sheet(self, events, "Death gallery actions", [
                ("Watch replay", lambda: self._watch(audio)), ("Copy replay code", lambda: self._save_code(audio)),
                ("Save GIF", self._queue_export)]):
            return
        old = self.index
        if controls.consume("up") or controls.consume("left"):      # a phone's pad has no "down"
            self.index = max(0, self.index - 1)
        if controls.consume("down") or controls.consume("right"):
            self.index = min(len(self.clips) - 1, self.index + 1)
        rows = self._layout()
        for e in events:
            if e.type == pygame.KEYDOWN and e.key == pygame.K_c:
                self._save_code(audio)
            elif e.type == pygame.KEYDOWN and e.key == pygame.K_g:
                self._queue_export()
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
        return [(i, pygame.Rect(48, 184 + (i - self.top) * 54, 600, 46))
                for i in range(self.top, min(len(self.clips), self.top + self.ROWS))]

    def draw(self, surface):
        look.page(surface, "DEB   /   PLAY   /   REPLAYS", "Death gallery",
                  [("Enter", "Watch"), ("C", "Copy code"), ("G", "Save GIF"), ("Esc", "Back")],
                  device=look.device(self.game),
                  status=f"{len(self.clips):02d} / {DEATH_GALLERY_SIZE}   /   newest first")
        if self.clips:
            draw_action_button(surface, self.game)
        if not self.clips:
            for i, line in enumerate(look.wrap_text(GALLERY_LINES["empty"], 26, 560, "body", True)):
                draw_text(surface, line, (48, 214 + i * 34), 26, PAPER, "body", anchor="midleft", bold=True)
        for i, r in self._layout():
            clip = self.clips[i]
            known = 1 <= clip["level"] <= len(self.game.levels)
            name = self.game.levels[clip["level"] - 1].name if known else "???"
            look.row(surface, r, f"{clip['level']:02d}   {name}", CAUSE_NAMES.get(clip["cause"], clip["cause"]),
                     focused=i == self.index, size=22)
        if self.clips:
            clip = self.clips[self.index]
            known = 1 <= clip["level"] <= len(self.game.levels)
            name = self.game.levels[clip["level"] - 1].name if known else "???"
            pygame.draw.circle(surface, look.RED, (966, 340), 124)
            body = pygame.Rect(907, 266, 118, 148)
            pygame.draw.rect(surface, look.BLACK, body.inflate(16, 16), border_radius=30)
            pygame.draw.rect(surface, look.PAPER, body, border_radius=23)
            for x in (946, 985):
                look.draw_mark(surface, "x", x, 315, 25, look.BLACK, None)
            look.poly(surface, look.BLACK, [(903, 355), (842, 339), (868, 365), (851, 380), (911, 382)])
            look.poly(surface, look.RED, [(904, 362), (861, 350), (887, 368), (867, 375), (910, 375)])
            pygame.draw.rect(surface, look.RED, (904, 359, 125, 22))
            tools = "   /   TOOLS" if clip.get("tools") else ""
            when = f"{DIFFICULTIES[clip['mode']]['label']}{tools}   /   {clip.get('date', '')}"
            draw_text(surface, when.upper(), (966, 490), 16, look.MUTED, "mono", bold=True)
            if self.note:
                look.narrator_strip(surface, self.note[0], False, (1232, 630), 520, 24, "bottomright", label="NOTE")
            else:
                cause = CAUSE_NAMES.get(clip["cause"], clip["cause"])
                look.narrator_strip(surface, f"{cause} on {name}.", False, (1232, 630), 520, 24, "bottomright",
                                    label="DEATH CLIP")
        elif self.note:
            look.narrator_strip(surface, self.note[0], False, (1232, 630), 520, 24, "bottomright", label="NOTE")
        if self.exporting is not None or self.saved:
            veil = pygame.Surface((VIRTUAL_W, VIRTUAL_H), pygame.SRCALPHA)
            veil.fill((*look.BLACK, 200))
            surface.blit(veil, (0, 0))
            box = pygame.Rect(246, 150, 788, 420)
            if self.exporting is not None:               # the render blocks, so there is no honest percentage to show
                look.dialog(surface, box, "Saving GIF", ["Rendering replay frames. Keep this window open."],
                            kicker="DEATH GALLERY   /   EXPORT")
            else:
                look.dialog(surface, box, "GIF saved", ["Saved in the gallery folder."], kicker="EXPORT   /   COMPLETE")
                chip = pygame.Rect(box.x + 34, box.y + 238, box.w - 68, 46)
                pygame.draw.rect(surface, look.BLACK, chip)
                draw_text(surface, f"gallery/{self.saved['name']}", (chip.x + 14, chip.centery),
                          fit_size(self.saved["name"], 18, "mono", chip.w - 150, True), PAPER, "mono", anchor="midleft", bold=True)
                self.saved["menu"].draw(surface)


def _card_grid(count, top, height, cols=5, left=48, width=1184, gap=12):
    """The card grid the race, mutator, practice and finale screens share: `cols` cards across `width`."""
    card_w = (width - (cols - 1) * gap) // cols
    return [pygame.Rect(left + (i % cols) * (card_w + gap), top + (i // cols) * (height + gap), card_w, height)
            for i in range(count)]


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
    DAILY_BUTTON = pygame.Rect(992, 560, 210, 48)
    GRID_BOUNDS = pygame.Rect(48, 258, 1184, 266)

    def __init__(self, game, selected=None, mutators=frozenset()):
        super().__init__(game)
        save = game.save
        self.levels = [lv for lv in game.levels if save.level_stats(lv.number)["completed"]]
        self.index = next((i for i, lv in enumerate(self.levels) if lv.number == selected), 0)
        self.top = max(0, self.index // 3 - 3)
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

    def _toggle(self, mutator):
        self.mutators ^= {mutator}
        self.game.audio.play("ui_move")

    def _play_daily(self):
        level, mutator = self.daily
        if any(lv.number == level for lv in self.levels):
            self.game.audio.play("ui_select")
            self._play(level, {mutator}, daily=self.today)
        else:
            self.game.audio.play("bump")
            self.note = [MUTATOR_LINES["locked"].format(n=level), 3.0]

    def _chips(self):
        return [pygame.Rect(48 + i * 400, 182, 384, 64) for i in range(len(MUTATORS))]

    def update(self, dt, events):
        super().update(dt, events)
        controls, audio = self.game.controls, self.game.audio
        if self.note:
            self.note[1] -= dt
            if self.note[1] <= 0:
                self.note = None
        actions = [(f"{MUTATOR_NAMES[m]} {'Off' if m in self.mutators else 'On'}", lambda m=m: self._toggle(m))
                   for m in MUTATORS]
        if action_sheet(self, events, "Mutator actions", actions + [("Play today's daily", self._play_daily)]):
            return
        for e in events:
            if e.type == pygame.KEYDOWN and e.key in self.KEYS:
                self._toggle(self.KEYS[e.key])
            elif (e.type == pygame.KEYDOWN and e.key == pygame.K_TAB or
                  e.type == pygame.MOUSEBUTTONDOWN and e.button == 1 and self.DAILY_BUTTON.collidepoint(e.pos)):
                self._play_daily()
                return
            elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                mutator = next((m for m, chip in zip(MUTATORS, self._chips()) if chip.collidepoint(e.pos)), None)
                if mutator:
                    self._toggle(mutator)
                    return
        if controls.consume("back"):
            audio.play("ui_back")
            self.game.scenes.switch(PlayScene(self.game))
            return
        if not self.levels:
            return
        old = self.index
        self.index, clicked = _pick_card(self._layout(), self.index, controls, events, cols=3)
        for event in events:
            if event.type == pygame.MOUSEWHEEL:
                self.index = clamp(self.index - event.y * 3, 0, len(self.levels) - 1)
        row = self.index // 3
        self.top = clamp(self.top, max(0, row - 3), row)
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

    def _layout(self):
        return [card.clip(self.GRID_BOUNDS) for card in _card_grid(len(self.levels), 262 - self.top * 66, 54, cols=3)]

    def draw(self, surface):
        save = self.game.save
        look.page(surface, "DEB   /   PLAY", "Mutators",
                  [("1/2/3", "Toggle"), ("Enter", "Play selection"), ("Tab", "Play daily"), ("Esc", "Back")],
                  device=look.device(self.game), status="Cleared levels only")
        draw_action_button(surface, self.game)
        for i, (m, chip) in enumerate(zip(MUTATORS, self._chips())):
            on = m in self.mutators
            ink = look.card(surface, chip, focused=on)
            draw_text(surface, f"{i + 1}   {MUTATOR_NAMES[m]}", (chip.x + 20, chip.y + 23), 22, ink, "body",
                      anchor="midleft", bold=True)
            draw_text(surface, MUTATOR_HINTS[m], (chip.x + 20, chip.y + 47), 13, ink, "mono", anchor="midleft", bold=True)
            draw_text(surface, "ON" if on else "OFF", (chip.right - 18, chip.y + 23), 18, ink, "mono", anchor="midright",
                      bold=True)
        if not self.levels:
            draw_text(surface, MUTATOR_LINES["empty"], (48, 300), 24, look.PAPER, "body", anchor="midleft", bold=True)
        combo = self._combo()
        for i, (defn, r) in enumerate(zip(self.levels, self._layout())):
            if not r:
                continue
            ink = look.card(surface, r, focused=i == self.index)
            draw_text(surface, f"{defn.number:02d}", (r.x + 14, r.centery), 26, ink, "display", anchor="midleft")
            draw_text(surface, clip_text(defn.name, 16, r.w - 70, "body", True), (r.x + 60, r.centery - 11), 16, ink,
                      "body", anchor="midleft", bold=True)
            best = save.level_stats(defn.number)["mutators"].get(combo) if combo else None
            draw_text(surface, f"BEST {format_time(best)}" if best is not None else "BEST  --:--.--",
                      (r.x + 60, r.centery + 12), 13, ink, "mono", anchor="midleft", bold=True)
        level, mutator = self.daily
        best = save.daily_best(self.today)
        box = pygame.Rect(48, 536, 1184, 96)
        look.sheet(surface, box)
        draw_text(surface, f"DAILY CHALLENGE   /   {self.today}", (box.x + 30, box.y + 24), 14, look.INK, "mono",
                  anchor="midleft", bold=True)
        draw_text(surface, f"{level:02d}   {self.game.levels[level - 1].name.upper()}   /   {MUTATOR_NAMES[mutator]}",
                  (box.x + 30, box.y + 62), 36, look.INK, "display", anchor="midleft")
        draw_text(surface, f"BEST {format_time(best) if best is not None else '-'}", (box.right - 270, box.y + 62), 18,
                  look.INK, "mono", anchor="midright", bold=True)
        go = self.DAILY_BUTTON
        pygame.draw.rect(surface, look.RED, go)
        look.draw_mark(surface, "wedge", go.x + 24, go.centery, 15, look.BLACK, None)
        draw_text(surface, "Tab   Play daily", (go.x + 50, go.centery), 20, look.BLACK, "body", anchor="midleft", bold=True)
        if self.note:
            draw_text(surface, clip_text(self.note[0], 16, 760, "body", True), (box.x + 30, box.bottom - 12), 16, look.INK,
                      "body", anchor="midleft", bold=True)


class PracticeScene(Scene):
    """One short room per trap, to learn it before the level that springs it on you. Off the books."""

    music = "menu"

    def __init__(self, game, selected=0):
        super().__init__(game)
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
        self.index, clicked = _pick_card(self._layout(), self.index, controls, events, cols=4)
        if old != self.index:
            audio.play("ui_move")
        _lift(self.anims, self.index, len(self.rooms), dt)
        if clicked is not None or controls.consume("confirm"):
            audio.play("ui_select")
            room, index = self.rooms[self.index], self.index
            self.game.scenes.switch(SandboxScene(self.game, room.number, lambda: PracticeScene(self.game, index),
                                                 defn=room))

    def _layout(self):
        # Five rows leave room for the selected room's tagline and the footer.
        return _card_grid(len(self.rooms), 184, 72, cols=4)

    def draw(self, surface):
        look.page(surface, "DEB   /   PLAY   /   PRACTICE", "Practice rooms",
                  [("Arrows", "Move"), ("Enter", "Practice"), ("Esc", "Back")], device=look.device(self.game),
                  status=f"{DIFFICULTIES[self.game.save.difficulty]['label']}   /   off the record")
        for i, (room, r) in enumerate(zip(self.rooms, self._layout())):
            ink = look.card(surface, r, focused=i == self.index)
            draw_text(surface, clip_text(f"{i + 1:02d}  {room.name}", 17, r.w - 28, "body", True), (r.x + 16, r.y + 20), 17,
                      ink, "body", anchor="midleft", bold=True)
            first = self.seen.get(room.number)
            where = f"FIRST IN LEVEL {first:02d}" if first else "NOT IN THE CAMPAIGN YET"
            if "C" in bonus.ROOMS[i][4] and self.game.save.difficulty == "brutal":
                where = "ONLY LIES ON NORMAL"               # Brutal has no checkpoints, real or fake
            draw_text(surface, where, (r.x + 16, r.y + 42), 13, ink, "mono", anchor="midleft", bold=True)
            par = ghosts.par(room.number, self.game.save.difficulty)
            if par:
                draw_text(surface, f"BOT {format_time(par)}", (r.x + 16, r.y + 60), 13, ink, "mono", anchor="midleft",
                          bold=True)
        room = self.rooms[self.index]
        line = f"\u201c{room.tagline}\u201d"
        draw_text(surface, line, (48, 616), fit_size(line, 22, "body", 1184, True), look.PAPER, "body", anchor="midleft",
                  bold=True)


class FinaleScene(Scene):
    """One timed level per act (bonus.FINALES), unlocked by clearing that act's last level on this
    difficulty. Off the books (the sandbox): only your best clean time per difficulty is kept."""

    music = "menu"

    def __init__(self, game, selected=0):
        super().__init__(game)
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
        return _card_grid(len(self.finales), 190, 300, cols=3, gap=24)

    def draw(self, surface):
        save = self.game.save
        look.page(surface, "DEB   /   PLAY", "Finales", [("Arrows", "Move"), ("Enter", "Play"), ("Esc", "Back")],
                  device=look.device(self.game), status="Best clean time only")
        for i, (defn, r) in enumerate(zip(self.finales, self._layout())):
            unlocked = self._unlocked(defn)
            ink = look.INK if unlocked else look.PAPER
            look.sheet(surface, r, fill=look.PAPER if unlocked else look.RAISED)
            if i == self.index:
                look.focus_rail(surface, r, on_paper=unlocked, wedge=False)
            draw_text(surface, FINALE_LINES["card"].format(act=ACTS[defn.act]["name"]), (r.x + 28, r.y + 34), 16, ink, "mono",
                      anchor="midleft", bold=True)
            draw_text(surface, f"{defn.time_limit:g}s", (r.x + 28, r.y + 116), 104, ink, "display", anchor="midleft")
            draw_text(surface, clip_text(defn.name, 32, r.w - 56, "body", True), (r.x + 28, r.y + 196), 32, ink, "body",
                      anchor="midleft", bold=True)
            draw_text(surface, FINALE_LINES["limit"].format(time=format_time(defn.time_limit)), (r.x + 28, r.y + 236), 16,
                      ink, "mono", anchor="midleft", bold=True)
            if not unlocked:
                look.draw_mark(surface, "lock", r.right - 44, r.y + 40, 30, look.MUTED, None)
                draw_text(surface, FINALE_LINES["locked"].format(n=self._gate(defn)), (r.x + 28, r.y + 268), 16, ink, "mono",
                          anchor="midleft", bold=True)
                continue
            best = save.finale_best(defn.number)
            draw_text(surface, FINALE_LINES["best"].format(time=format_time(best)) if best is not None
                      else FINALE_LINES["no_best"], (r.x + 28, r.y + 268), 16, ink, "mono", anchor="midleft", bold=True)
        line = f"\u201c{self.finales[self.index].tagline}\u201d"
        draw_text(surface, line, (48, 530), fit_size(line, 26, "body", 1184, True), look.PAPER, "body", anchor="midleft",
                  bold=True)
        for j, row in enumerate(look.wrap_text(FINALE_LINES["rules"].format(mode=DIFFICULTIES[save.difficulty]["label"]), 18,
                                               1184, "body", True)[:2]):
            draw_text(surface, row, (48, 576 + j * 26), 18, look.RED if save.difficulty == "brutal" else look.MUTED, "body",
                      anchor="midleft", bold=True)
