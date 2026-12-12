# I am adding comments for me to easily understand the codes
# controls.py - turns keyboard and gamepad input into simple "actions"
# (left, right, jump, confirm...) so the rest of the game never checks raw keys.

import pygame

from touch import TouchControls

# Every action can be triggered by any of these keys
KEYMAP = {
    "left": (pygame.K_a, pygame.K_LEFT),
    "right": (pygame.K_d, pygame.K_RIGHT),
    "up": (pygame.K_w, pygame.K_UP),
    "down": (pygame.K_s, pygame.K_DOWN),
    "jump": (pygame.K_SPACE, pygame.K_w, pygame.K_UP, pygame.K_z, pygame.K_k),
    "confirm": (pygame.K_RETURN, pygame.K_SPACE, pygame.K_KP_ENTER),
    "back": (pygame.K_ESCAPE, pygame.K_BACKSPACE),
    "pause": (pygame.K_ESCAPE, pygame.K_p),
    "restart": (pygame.K_r,),
    "dash": (pygame.K_LSHIFT, pygame.K_x),      # only read with the dash tool on
}

# Xbox-style layout: A=0, B=1, X=2, Y=3, Back=6, Start=7
PAD_BUTTONS = {
    "jump": (0,),
    "confirm": (0,),
    "back": (1,),
    "pause": (7,),
    "restart": (3, 6),
    "dash": (2,),
    "previous_tab": (4,),
    "next_tab": (5,),
}

AXIS_DEADZONE = 0.45
DIRECTIONS = ("left", "right", "up", "down")

# The keys a player can change (Settings > Accessibility), and the ones they can't take:
# ESC / BACKSPACE are "back" and F11 is fullscreen, so nobody can lock themselves out.
REBINDABLE = ("left", "right", "jump", "pause", "restart", "dash")
RESERVED = (pygame.K_ESCAPE, pygame.K_BACKSPACE, pygame.K_F11)
# a rebound action keeps one key: ESC always pauses, and the arrows always work the menus
KEPT = {"pause": pygame.K_ESCAPE, "left": pygame.K_LEFT, "right": pygame.K_RIGHT}
# menus read these, so they can't share a key with the fixed menu keys (jump and restart can)
MENU_ACTIONS = ("left", "right", "pause")


def key_name(key):
    """A key as the game writes it: 'SPACE', 'A', 'ESC'."""
    name = pygame.key.name(key)
    return {"escape": "ESC", "return": "ENTER"}.get(name, name.upper())


def keymap_with(bindings):
    """The key map with the player's own keys: one key per rebindable action, in place of its
    defaults (plus the KEPT key). Junk from a hand-edited save is ignored."""
    keymap = dict(KEYMAP)
    for action, key in (bindings.items() if isinstance(bindings, dict) else ()):
        if action in REBINDABLE and type(key) is int and key not in RESERVED and real_key(key):
            keymap[action] = (key, KEPT[action]) if action in KEPT else (key,)
    if keymap["dash"] == KEYMAP["dash"]:          # keys bound before dash existed may already use X or SHIFT
        used = {k for action in REBINDABLE if action != "dash" for k in keymap[action]}
        keymap["dash"] = tuple(k for k in keymap["dash"] if k not in used)
    return keymap


def real_key(key):
    """A key code SDL actually knows (arrow keys have bit 30 set, so no simple range check)."""
    try:
        return bool(pygame.key.name(key))
    except (ValueError, OverflowError, pygame.error):
        return False


class Controls:
    """Tracks which actions are held, and which were pressed this frame."""

    def __init__(self, bindings=None):
        self.keymap = keymap_with(bindings)
        self.pressed = set()
        self.released = set()
        self._key_held = set()
        self._pad_buttons_held = set()
        self._pad_dirs_prev = set()
        self.pads = {}
        self.browser_held = ()
        self.touch = TouchControls()      # stays invisible until a finger lands
        self.last_device = "keyboard"
        pygame.joystick.init()
        for i in range(pygame.joystick.get_count()):
            self._add_pad(i)

    # -------------------------------------------------------------- devices
    def _add_pad(self, index):
        try:
            pad = pygame.joystick.Joystick(index)
            self.pads[pad.get_instance_id()] = pad
        except pygame.error:
            pass

    # -------------------------------------------------------------- per frame
    def begin_frame(self):
        """Call once per frame before handling events."""
        self.pressed.clear()
        self.released.clear()
        self.touch.begin_frame()
        # Turn stick/d-pad directions into "pressed" edges for menus
        dirs = self._pad_directions()
        new_directions = dirs - self._pad_dirs_prev
        if new_directions:
            self.last_device = "gamepad"
            self.pressed.update(new_directions)
        self._pad_dirs_prev = dirs

    def process_event(self, event):
        if self.touch.handle_event(event):
            self.last_device = "touch"
            self.pressed.update(self.touch.pressed)
            return
        if event.type == pygame.KEYDOWN:
            self.last_device = "keyboard"
            for action, keys in self.keymap.items():
                if event.key in keys:
                    self.pressed.add(action)
                    self._key_held.add(action)
        elif event.type == pygame.KEYUP:
            for action, keys in self.keymap.items():
                if event.key in keys:
                    self.released.add(action)
        elif event.type == pygame.JOYBUTTONDOWN:
            self.last_device = "gamepad"
            for action, buttons in PAD_BUTTONS.items():
                if event.button in buttons:
                    self.pressed.add(action)
        elif event.type == pygame.JOYBUTTONUP:
            for action, buttons in PAD_BUTTONS.items():
                if event.button in buttons:
                    self.released.add(action)
        elif event.type == pygame.JOYDEVICEADDED:
            self._add_pad(event.device_index)
        elif event.type == pygame.JOYDEVICEREMOVED:
            self.pads.pop(event.instance_id, None)
        elif event.type in (pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN):
            self.last_device = "mouse"

    # -------------------------------------------------------------- queries
    def _pad_directions(self):
        dirs = set()
        for pad in self.pads.values():
            try:
                x = pad.get_axis(0) if pad.get_numaxes() > 0 else 0
                y = pad.get_axis(1) if pad.get_numaxes() > 1 else 0
                hx, hy = pad.get_hat(0) if pad.get_numhats() > 0 else (0, 0)
            except pygame.error:
                continue
            if x < -AXIS_DEADZONE or hx < 0:
                dirs.add("left")
            if x > AXIS_DEADZONE or hx > 0:
                dirs.add("right")
            if y < -AXIS_DEADZONE or hy > 0:
                dirs.add("up")
            if y > AXIS_DEADZONE or hy < 0:
                dirs.add("down")
        return dirs

    def held(self, action):
        if action in self.browser_held or self.touch.held(action):
            return True
        keys = pygame.key.get_pressed()
        try:
            if any(keys[k] for k in self.keymap.get(action, ())):
                return True
        except IndexError:
            pass                         # a key code this keyboard state doesn't cover
        if action in DIRECTIONS and action in self._pad_dirs_prev:
            return True
        for pad in self.pads.values():
            try:
                for b in PAD_BUTTONS.get(action, ()):
                    if b < pad.get_numbuttons() and pad.get_button(b):
                        return True
            except pygame.error:
                pass
        return False

    def was_pressed(self, action):
        return action in self.pressed

    def consume(self, action):
        """Return True once for a press, so two menus can't both react to it."""
        if action in self.pressed:
            self.pressed.discard(action)
            return True
        return False
