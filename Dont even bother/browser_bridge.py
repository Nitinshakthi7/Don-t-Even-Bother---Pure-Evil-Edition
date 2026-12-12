"""Translate inputs from the accessible controls beside the browser canvas."""

import json

from settings import MAX_NAME
from scenes import GameScene, NameEntryScene
from touch import ALIASES


class BrowserInput:
    def __init__(self, window):
        self.window = window
        self.name_entry = None

    def update(self, game):
        read = getattr(self.window, "__debReadControls")
        raw = str(read())
        if not raw:
            return
        held, pressed, name = json.loads(raw)
        # Jump is also "up" (menus), exactly as on the game's own touch controls
        held += [alias for action in held for alias in ALIASES.get(action, ())]
        pressed += [alias for action in pressed for alias in ALIASES.get(action, ())]
        controls = game.controls
        controls.browser_held = held
        if pressed:
            controls.last_device = "touch"
            controls.pressed.update(pressed)
        scene = game.scenes.top
        if isinstance(scene, GameScene) and not scene.paused and "back" in pressed:
            controls.pressed.add("pause")
        if isinstance(scene, NameEntryScene) and name is not None:
            scene.text = "".join(char for char in name if char.isprintable())[:MAX_NAME]
            scene._accept()

    def draw(self, scene):
        name = scene if isinstance(scene, NameEntryScene) else None
        if name is not self.name_entry:
            self.name_entry = name
            getattr(self.window, "__debNameEntry")(name.text if name else False)
