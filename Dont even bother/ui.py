# I am adding comments for me to easily understand the codes
# ui.py - reusable menu widgets. One Menu class handles buttons, sliders
# and on/off toggles, and works with keyboard, mouse and gamepad.

import math

import pygame

from settings import PAPER, MUTED, INK, BLOOD, WHITE, DIM, GOLD
from graphics import draw_text, render_text
from look import focus_rail, draw_mark, BLACK, EDGE, DRY, RAISED
from utils import damp


class MenuItem:
    """kind is 'button', 'slider' or 'toggle'.
    Sliders/toggles read and write their value through get/set callbacks."""

    def __init__(self, label, action=None, kind="button", get=None, set=None, step=0.1, enabled=True,
                 hint=None):
        self.label = label
        self.action = action
        self.kind = kind
        self.get = get
        self.set = set
        self.step = step
        self.enabled = enabled
        self.hint = hint
        self.anim = 0.0          # 0..1 highlight animation
        self.rect = pygame.Rect(0, 0, 0, 0)
        self.bar_rect = None


class Menu:
    def __init__(self, items, center, spacing=64, width=460, size=36, align="center", accent=BLOOD, columns=1, gap=24, buttons=False):
        self.items = items
        self.center = center
        self.spacing = spacing
        self.width = width
        self.size = size
        self.align = align
        self.accent = accent
        self.buttons = buttons          # dialog style: every row is a raised button, the focused one red
        self.columns = columns          # items run down the first column, then the next; up/down stay linear
        self.gap = gap
        self.index = 0
        self.time = 0.0
        self.dragging = False
        self._skip_disabled(1)

    # ------------------------------------------------------------ navigation
    def _skip_disabled(self, direction):
        for _ in range(len(self.items)):
            if self.items[self.index].enabled:
                return
            self.index = (self.index + direction) % len(self.items)

    def move(self, direction, audio=None):
        self.index = (self.index + direction) % len(self.items)
        self._skip_disabled(direction)
        if audio:
            audio.play("ui_move")

    @property
    def current(self):
        return self.items[self.index]

    def _adjust(self, item, direction, audio):
        if item.kind == "slider":
            value = round(min(1.0, max(0.0, item.get() + item.step * direction)), 2)
            item.set(value)
            if audio:
                audio.play("ui_move")
        elif item.kind == "toggle":
            item.set(not item.get())
            if audio:
                audio.play("ui_select")

    def update(self, dt, controls, events, audio=None):
        """Returns the action of an activated button (or None)."""
        self.time += dt
        for i, item in enumerate(self.items):
            item.anim = damp(item.anim, 1.0 if i == self.index else 0.0, 14, dt)

        if controls.consume("up"):
            self.move(-1, audio)
        if controls.consume("down"):
            self.move(1, audio)
        item = self.current
        if item.kind in ("slider", "toggle"):
            if controls.consume("left"):
                self._adjust(item, -1, audio)
            if controls.consume("right"):
                self._adjust(item, 1, audio)
        elif self.columns > 1:
            side = int(controls.consume("right")) - int(controls.consume("left"))
            rows = math.ceil(len(self.items) / self.columns)
            other = self.index + side * rows
            if side and 0 <= other < len(self.items) and self.items[other].enabled:
                self.index = other
                item = self.current
                if audio:
                    audio.play("ui_move")
        if controls.consume("confirm") and item.enabled:
            if item.kind == "toggle":
                self._adjust(item, 1, audio)
            elif item.kind == "button":
                if audio:
                    audio.play("ui_select")
                return item.action

        # mouse
        for event in events:
            if event.type == pygame.MOUSEMOTION:
                for i, it in enumerate(self.items):
                    if it.enabled and it.rect.collidepoint(event.pos) and i != self.index:
                        self.index = i
                        if audio:
                            audio.play("ui_move", 0.6)
                if self.dragging and self.current.kind == "slider":
                    self._set_slider_from_mouse(self.current, event.pos[0])
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                for i, it in enumerate(self.items):
                    if it.enabled and it.rect.collidepoint(event.pos):
                        self.index = i
                        if it.kind == "slider":
                            self.dragging = True
                            self._set_slider_from_mouse(it, event.pos[0])
                        elif it.kind == "toggle":
                            self._adjust(it, 1, audio)
                        else:
                            if audio:
                                audio.play("ui_select")
                            return it.action
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                self.dragging = False
            elif event.type == pygame.MOUSEWHEEL and self.current.kind == "slider":
                self._adjust(self.current, 1 if event.y > 0 else -1, audio)
        return None

    def _set_slider_from_mouse(self, item, mx):
        if item.bar_rect:
            value = (mx - item.bar_rect.left) / item.bar_rect.width
            item.set(round(min(1.0, max(0.0, value)), 2))

    # ------------------------------------------------------------ drawing
    def draw(self, surface, alpha=255, show_cursor=True):
        """The focused row is a red block with a black label, a double focus rail and a wedge. Other rows are
        paper labels on the scene. show_cursor=False keeps the choice visible (a dry outline) while focus is
        elsewhere. Rows are square, at least 44 high, and the hit area never moves with decoration."""
        cx, cy = self.center
        rows = -(-len(self.items) // self.columns)
        top = cy - (rows - 1) * self.spacing / 2
        faded = alpha < 250
        target = pygame.Surface(surface.get_size(), pygame.SRCALPHA) if faded else surface
        for i, item in enumerate(self.items):
            col, line = divmod(i, rows)
            y = int(top + line * self.spacing)
            row = pygame.Rect(0, 0, self.width, max(44, min(self.spacing - 2, self.spacing - 6)))
            row.center = (int(cx + (col - (self.columns - 1) / 2) * (self.width + self.gap)), y)
            item.rect = row
            focused = i == self.index and show_cursor and item.enabled
            chosen = i == self.index and not show_cursor
            if self.buttons:
                pygame.draw.rect(target, BLACK, row.move(5, 6))
                pygame.draw.rect(target, BLOOD if focused else RAISED, row)
                if focused:
                    focus_rail(target, row, on_paper=True)
                fg = INK if focused else (PAPER if item.enabled else EDGE)
            elif focused:
                pygame.draw.rect(target, BLOOD, row)
                focus_rail(target, row)
                fg = INK
            else:
                if chosen:
                    pygame.draw.rect(target, EDGE, row, 2)
                fg = PAPER if item.enabled else EDGE
            if self.align == "center" and item.kind == "button":
                draw_text(target, item.label, (row.centerx, y - (7 if item.hint else 0)), self.size, fg, "display")
                if item.hint:       # e.g. a locked entry saying what it's waiting for
                    draw_text(target, item.hint, (row.centerx, y + self.size // 2 - 2), max(14, self.size - 18),
                              INK if focused else GOLD, "body", bold=True)
            else:
                draw_text(target, item.label, (row.left + (46 if focused else 26), y), self.size, fg,
                          "body", anchor="midleft", bold=True)
                if item.kind == "slider":
                    self._draw_slider(target, item, row, y, fg, focused)
                elif item.kind == "toggle":
                    self._draw_toggle(target, item, row, y, fg, focused)
                elif item.hint:
                    draw_text(target, item.hint, (row.right - 26, y), max(14, self.size - 7), fg if focused else MUTED,
                              "mono", anchor="midright", bold=True)
            if not item.enabled:
                draw_mark(target, "lock", row.right - 30, y, 20, EDGE, BLACK)
        if faded:
            target.set_alpha(alpha)
            surface.blit(target, (0, 0))

    def _draw_slider(self, surface, item, row, y, fg, focused):
        value = item.get()
        bar = pygame.Rect(0, 0, 220, 12)
        bar.midright = (row.right - 100, y)
        item.bar_rect = bar
        pygame.draw.rect(surface, BLACK, bar.inflate(6, 6))
        pygame.draw.rect(surface, DRY if not focused else RAISED, bar)
        fill = bar.copy()
        fill.width = int(bar.width * value)
        pygame.draw.rect(surface, PAPER, fill)
        knob = pygame.Rect(0, 0, 14, 26)
        knob.center = (bar.left + fill.width, y)
        pygame.draw.rect(surface, PAPER, knob)
        pygame.draw.rect(surface, BLACK, knob, 2)
        draw_text(surface, f"{int(round(value * 100))}%", (row.right - 22, y), max(16, self.size - 8), fg, "mono",
                  anchor="midright", bold=True)

    def _draw_toggle(self, surface, item, row, y, fg, focused):
        """A square switch with the word on it, so state is never colour alone."""
        on = item.get()
        sw = pygame.Rect(0, 0, 96, 34)
        sw.midright = (row.right - 22, y)
        pygame.draw.rect(surface, BLACK, sw.inflate(6, 6))
        pygame.draw.rect(surface, PAPER if on else RAISED, sw)
        pygame.draw.rect(surface, EDGE, sw, 2)
        half = pygame.Rect(0, 0, 46, 30)
        half.center = (sw.right - 25, y) if on else (sw.left + 25, y)
        pygame.draw.rect(surface, INK if on else DRY, half)
        draw_text(surface, "ON" if on else "OFF", (half.centerx, y), 18, PAPER if on else MUTED, "mono", bold=True)
        if on:
            draw_mark(surface, "check", sw.left + 20, y, 18, INK, None)
