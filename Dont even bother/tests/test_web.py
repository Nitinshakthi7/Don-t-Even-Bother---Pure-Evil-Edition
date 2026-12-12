# I am adding comments for me to easily understand the codes
# tests/test_web.py - the browser and phone build, faked on the desktop: settings.WEB on, a
# dict-backed window for localStorage / clipboard / prompt, and real finger events for taps.
# Run from the game folder with:   python -m unittest tests.test_web -v

import json
import os
import platform
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
GAME = os.path.dirname(HERE)
sys.path.insert(0, GAME)
sys.path.insert(0, os.path.join(GAME, "dev_tools"))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame                       # noqa: E402

import campaign                     # noqa: E402
import ghosts                       # noqa: E402
import packs                        # noqa: E402
import settings                     # noqa: E402
import speedrun                     # noqa: E402
import telemetry                    # noqa: E402
import utils                        # noqa: E402
from controls import Controls       # noqa: E402
from settings import (DEFAULT_SETTINGS, EDITOR_LINES, PACK_LINES, TOUCH_LINES, WEB_LINES, VIRTUAL_W,  # noqa: E402
                      VIRTUAL_H, FIXED_DT)
from world import World             # noqa: E402


class FakeStore(dict):
    """localStorage: getItem gives None for a key that isn't there."""
    def getItem(self, key):
        return self.get(key)

    def setItem(self, key, value):
        self[key] = str(value)


class FakeWindow:
    def __init__(self):
        self.localStorage = FakeStore()
        self.copied, self.prompts, self.answer = [], [], None
        self.navigator = types.SimpleNamespace(clipboard=types.SimpleNamespace(writeText=self.copied.append))

    def prompt(self, message, default=""):
        self.prompts.append((message, default))
        return self.answer


def fake_browser(test):
    """From here to the end of the test, this is a browser."""
    window = FakeWindow()
    for patch in (mock.patch.object(settings, "WEB", True),
                  mock.patch.object(platform, "window", window, create=True)):
        patch.start()
        test.addCleanup(patch.stop)
    return window


def win_run(defn):
    """A real proof for the editor's flat new map: hold right until the door."""
    world, run = World(defn, "normal"), bytearray()
    while world.state == "play" and len(run) < 5000:
        world.step(FIXED_DT, 1, False, False)
        run.append(ghosts.pack(1, False, False))
    assert world.state == "won"
    return ghosts.encode(run)


class TestWeb(unittest.TestCase):
    def setUp(self):
        self.window = fake_browser(self)
        self.folder = tempfile.mkdtemp()

    def test_the_save_lives_in_local_storage_and_a_broken_one_is_kept(self):
        path = os.path.join(self.folder, "save.json")
        save = utils.SaveManager(41, path=path)
        save.add_spite(7)
        save.save()
        self.assertEqual(json.loads(self.window.localStorage[utils.SAVE_KEY])["spite"], 7)
        self.assertEqual(utils.SaveManager(41, path=path).spite, 7)
        self.window.localStorage[utils.SAVE_KEY] = "{broken"
        self.assertEqual(utils.SaveManager(41, path=path).spite, 0)
        self.assertEqual(self.window.localStorage[utils.BACKUP_KEY], "{broken")
        self.assertEqual(os.listdir(self.folder), [])                          # never a file

    def test_editor_levels_live_in_local_storage(self):
        path = os.path.join(self.folder, packs.MY_LEVELS)
        defn = campaign.find(1)
        packs.save_level(defn, None, self.folder)
        packs.save_level(campaign.find(2), None, self.folder)
        self.assertEqual(len(json.loads(self.window.localStorage[packs.MY_KEY])["levels"]), 2)
        self.assertFalse(os.path.exists(path))
        found, skipped = packs.load_packs()                                    # the shipped folder, plus yours
        self.assertEqual(skipped, [])
        self.assertEqual([p.file for p in found], ["example.json", packs.MY_LEVELS])
        self.assertEqual([lv.rows for lv in found[1].levels], [defn.rows, campaign.find(2).rows])
        self.assertEqual(found[1].levels[0].number, found[0].levels[-1].number + 1)

    def test_a_broken_stored_pack_is_listed_as_skipped_then_set_aside(self):
        self.window.localStorage[packs.MY_KEY] = "{broken"
        _, skipped = packs.load_packs(self.folder)
        self.assertEqual(skipped, [(packs.MY_LEVELS, "it isn't readable JSON")])
        packs.save_level(campaign.find(1), None, self.folder)                  # nobody can fix localStorage by hand
        self.assertEqual(self.window.localStorage[packs.MY_KEY + "_backup"], "{broken")
        self.assertEqual(len(packs.load_packs(self.folder)[0][0].levels), 1)

    def test_a_full_browser_is_an_os_error(self):
        def refuse(*_):
            raise RuntimeError("QuotaExceededError")
        self.window.localStorage.setItem = refuse
        with self.assertRaises(OSError):
            packs.save_level(campaign.find(1), None, self.folder)

    def test_telemetry_and_livesplit_stay_quiet(self):
        path = os.path.join(self.folder, "log.jsonl")
        telemetry.Telemetry(path).log("death", level=1)
        self.assertFalse(os.path.exists(path))
        with mock.patch.object(speedrun.socket, "create_connection") as connect:
            speedrun.LiveSplit().send("split")
        connect.assert_not_called()

    def test_the_clipboard_goes_through_the_page(self):
        share = os.path.join(self.folder, "share_code.txt")
        self.window.answer = "DEB1L:abc"                                       # OK on the copy box
        self.assertEqual(packs.copy("DEB1L:abc", share), "manual")
        self.assertEqual(self.window.prompts[-1], (WEB_LINES["copy_prompt"], "DEB1L:abc"))
        self.window.answer = None                                              # Cancel
        self.assertIsNone(packs.copy("DEB1L:abc", share))
        self.window.prompt = None                                              # no box at all
        self.assertIsNone(packs.copy("DEB1L:xyz", share))

        del self.window.prompt                                                 # the class's own again
        for answer, pasted in ((None, None), ("", None), ("  DEB1L:abc \n", "DEB1L:abc"), ("junk", "junk")):
            self.window.answer = answer
            self.assertEqual(packs.paste(share), pasted)
        self.assertFalse(os.path.exists(share))                                # a browser never gets a file

class TestTaps(unittest.TestCase):
    """Real finger events through touch.py, the SceneManager and Controls, a frame at a time."""

    @classmethod
    def setUpClass(cls):
        pygame.mixer.pre_init(44100, -16, 2, 512)
        pygame.init()
        import main
        import scenes
        import editor
        cls.scenes, cls.editor = scenes, editor
        cls.game = main.Game(windowed=True, unlock_all=True, save_path=os.path.join(tempfile.mkdtemp(), "save.json"))

    def setUp(self):
        manager = self.game.scenes
        manager.pending, manager.fade_dir, manager.fade = None, 0, 0.0
        self.game.controls = Controls()
        self.game.controls.touch.active = True
        self.game.save.reset_progress()
        for key in ("assist_speed", "assist_shields", "assist_checkpoints", "tools", "streamer_mode"):
            self.game.save.settings[key] = DEFAULT_SETTINGS[key]
        self.game.save.set_difficulty("normal")
        pygame.event.clear()

    # ------------------------------------------------------------ helpers
    def start(self, scene):
        self.game.scenes.switch(scene, instant=True)
        self.game.scenes.draw(self.game.screen)
        return scene

    def frame(self):
        controls = self.game.controls
        controls.begin_frame()
        events = pygame.event.get()
        for event in events:
            controls.process_event(event)
        self.game.scenes.update(1 / 60, events)
        self.game.scenes.draw(self.game.screen)

    def tap(self, pos, echo=False):
        """A finger down and up at canvas `pos`. echo: with SDL's own mouse copy of it, as a phone sends."""
        win_w, win_h = pygame.display.get_window_size()
        scale = min(win_w / VIRTUAL_W, win_h / VIRTUAL_H)
        x = (pos[0] * scale + (win_w - VIRTUAL_W * scale) / 2) / win_w
        y = (pos[1] * scale + (win_h - VIRTUAL_H * scale) / 2) / win_h
        if echo:
            pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=pos, button=1, touch=True))
        for kind in (pygame.FINGERDOWN, pygame.FINGERUP):
            pygame.event.post(pygame.event.Event(kind, x=x, y=y, finger_id=1))
        for _ in range(3):          # the finger, then the click it becomes, then the key a button presses
            self.frame()

    def button(self, key):
        """The middle of this screen's tap button for `key`."""
        return next(rect.center for rect, k in self.game.scenes.top.taps if k == key)

    def choose(self, label):
        """A finger on the Actions button, then on one entry of the menu it opens."""
        self.tap(self.scenes.ACTION_BUTTON.center, echo=True)
        sheet = self.game.scenes.top
        self.assertIsInstance(sheet, self.scenes.ActionScene, "no Actions menu")
        self.game.scenes.draw(self.game.screen)
        self.tap(next(item for item in sheet.menu.items if item.label == label).rect.center, echo=True)

    def confirm(self):
        """A finger on the highlighted button of the dialog on screen."""
        self.game.scenes.draw(self.game.screen)
        self.tap(self.game.scenes.top.menu.current.rect.center, echo=True)

    def pad(self, window, action):
        """One press on the page's own touch pad, delivered the way the game gets it."""
        from browser_bridge import BrowserInput
        setattr(window, "__debReadControls", lambda: json.dumps([[], [action], None]))
        self.game.controls.begin_frame()
        BrowserInput(window).update(self.game)
        self.game.scenes.update(1 / 60, [])
        self.game.scenes.draw(self.game.screen)

    def next_scene(self):
        scene = self.game.scenes.pending
        self.game.scenes.pending, self.game.scenes.fade_dir, self.game.scenes.fade = None, 0, 0.0
        return scene

    def clear_all(self):
        for level in self.game.levels:
            self.game.save.level_stats(level.number)["completed"] = True

    def title(self):
        return lambda: self.scenes.TitleScene(self.game)

    # ------------------------------------------------------------ the screens
    def test_race_select_switches_by_tap(self):
        page = self.start(self.scenes.RaceSelectScene(self.game))
        self.choose("Switch rival")
        self.assertTrue(page.own)                                  # once: not twice and back again

    def test_mutator_chips_and_the_daily_are_tappable(self):
        self.clear_all()
        page = self.start(self.scenes.MutatorScene(self.game))
        self.tap(page._chips()[2].center, echo=True)
        self.assertEqual(page.mutators, {"dark"})
        self.tap(page._chips()[2].center, echo=True)
        self.assertEqual(page.mutators, set())
        self.choose("Play today's daily")
        self.assertEqual(self.next_scene().daily, page.today)

    def test_starting_mutators_with_none_picked_says_so(self):
        self.clear_all()
        page = self.start(self.scenes.MutatorScene(self.game))
        self.tap(page._layout()[0].center, echo=True)
        self.assertEqual(page.note[0], TOUCH_LINES["pick_mutator"])

    def test_mutator_chips_click_with_a_mouse_too(self):
        self.game.controls.touch.active = False
        page = self.start(self.scenes.MutatorScene(self.game))
        page.update(1 / 60, [pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=page._chips()[0].center)])
        self.assertEqual((page.mutators, page.taps), ({"one_hit"}, ()))       # and no phone buttons

    def test_level_select_practice_hint_is_a_button(self):
        page = self.start(self.scenes.LevelSelectScene(self.game, 1))
        self.assertIsNotNone(page._practice_room(1))
        self.choose("Practice this trap")
        self.assertEqual(self.next_scene().tag, "PRACTICE")

    def test_packs_copy_paste_and_make_by_tap(self):
        window = fake_browser(self)
        page = self.start(self.scenes.PacksScene(self.game))
        self.pad(window, "right")                                  # the pad has no "down"
        self.assertEqual(page.index, 1)
        window.answer = "ok"
        self.choose("Copy level code")
        self.confirm()
        code = window.prompts[-1][1]
        self.assertTrue(code.startswith(packs.LEVEL_PREFIX))
        self.assertEqual(self.game.scenes.top.title, "Copy code")
        self.confirm()
        window.answer = code
        self.choose("Paste code")
        self.confirm()
        self.assertEqual(self.game.scenes.top.title, "Code ready")
        self.confirm()
        self.assertEqual(self.next_scene().tag, "CUSTOM")
        self.start(page)
        self.choose("Open editor")
        self.assertIsInstance(self.next_scene(), self.editor.EditorScene)

    def test_gallery_buttons_and_no_gif_in_a_browser(self):
        window = fake_browser(self)
        clip = {"level": 1, "mode": "normal", "spawn": None, "code": "1:x", "cause": "spike", "date": "2026-12-03"}
        run = ghosts.encode(bytes(ghosts.pack(*s) for s in ghosts.steps(ghosts.load(1, "normal")["actions"])))
        self.game.save.data["gallery"] = [dict(clip, code=run) for _ in range(12)]
        page = self.start(self.scenes.GalleryScene(self.game))
        for _ in range(11):                                        # past the eight rows on screen
            self.pad(window, "right")
        self.assertEqual(page.index, 11)
        self.pad(window, "left")
        self.assertEqual(page.index, 10)
        window.answer = "ok"
        self.choose("Copy replay code")
        self.confirm()
        self.assertTrue(window.prompts[-1][1].startswith(packs.RUN_PREFIX))
        self.confirm()
        with mock.patch.object(self.scenes.gallery, "export_gif") as export:
            self.choose("Save GIF")
            self.frame()
        export.assert_not_called()
        self.assertEqual(page.note[0], WEB_LINES["no_gif"])

    def test_skins_titles_and_awards_scroll_by_tap(self):
        window = fake_browser(self)
        page = self.start(self.scenes.SkinsScene(self.game))
        self.tap(page._tab_rects()[1].center, echo=True)
        self.assertEqual(page.page, "awards")
        for _ in range(page.AWARD_COLS * page.AWARD_ROWS):
            self.pad(window, "right")
        self.assertEqual(page.award_top, min(1, page._award_scroll_max()))
        self.tap(page._tab_rects()[2].center)
        self.assertEqual(page.page, "tools")

    def test_accessibility_rebinding_on_a_phone(self):
        page = self.start(self.scenes.AccessibilityScene(self.game))
        index = next(i for i, item in enumerate(page.menu.items) if str(item.action).startswith("key:"))
        self.tap(page.menu.items[index].rect.center, echo=True)
        self.assertIsNotNone(page.listening)
        self.assertIn(page.note[0], [TOUCH_LINES["listening"].format(action=a.lower())
                                     for a in self.scenes.KEY_LABELS.values()])

    def test_a_replay_on_a_phone_draws_its_banner(self):
        scene = self.start(self.scenes.GameScene(self.game, 1, demo=[]))
        self.assertEqual(scene._demo_label(), TOUCH_LINES["replay"])

    def test_the_editor_is_all_buttons_and_saves_in_a_browser(self):
        window = fake_browser(self)
        page = self.start(self.editor.EditorScene(self.game, self.title()))
        self.assertEqual(self.game.controls.touch.mode, "none")       # no corner BACK over the map
        chip = self.editor.CHIPS[self.editor.PALETTE.index("#")]
        self.tap(chip.center, echo=True)
        self.assertEqual(page.tile, "#")
        cell = pygame.Rect(page.grid_rect().x + 10 * self.editor.CELL, page.grid_rect().y + 5 * self.editor.CELL,
                           self.editor.CELL, self.editor.CELL)
        self.tap(cell.center, echo=True)
        self.assertEqual(page.rows[page.cell[1]][page.cell[0]], "#")
        while page.width <= self.editor.VIEW_COLS:                    # wider than the screen
            self.choose("Widen map")
            if isinstance(self.game.scenes.top, self.scenes.ChoiceScene):
                self.confirm()
        start = page.view
        self.pad(window, "right")
        self.assertGreater(page.view, start)                          # the pad scrolls the map
        self.pad(window, "left")
        self.assertEqual(page.view, start)
        page._proved(win_run(page.level()), 5.0)
        self.assertEqual(page.note[0], TOUCH_LINES["proved"])
        self.choose("Save")
        self.assertEqual(page.note[0], WEB_LINES["saved"])
        listed = self.scenes.PacksScene(self.game)
        self.assertEqual([p.file for p, _ in listed.rows][-1], packs.MY_LEVELS)
        self.assertEqual(listed.rows[-1][0].verified, [True])
        self.assertIn(packs.MY_KEY, window.localStorage)
        window.answer = "ok"
        self.choose("Copy code")
        self.confirm()
        self.assertTrue(window.prompts[-1][1].startswith(packs.LEVEL_PREFIX))
        self.confirm()
        self.choose("Test play")
        self.assertIsInstance(self.next_scene(), self.scenes.SandboxScene)
        self.start(page)
        self.choose("Leave editor")                                   # saved: just leaves
        self.assertIsInstance(self.next_scene(), self.scenes.TitleScene)

    def test_unsaved_edits_warn_before_leaving(self):
        page = self.start(self.editor.EditorScene(self.game, self.title()))
        page.paint(10, 5, "#")
        self.choose("Leave editor")
        self.assertIsInstance(self.game.scenes.top, self.scenes.ChoiceScene)
        self.assertIsNone(self.game.scenes.pending)

    # ------------------------------------------------------------ in play
    def test_the_page_is_told_when_to_show_its_dash_button(self):
        import touch
        for tools in ((), ("dash",)):
            if tools:
                self.game.save.data["achievements"]["climb_done"] = True
                self.game.save.settings["tools"] = list(tools)
            self.game.controls.touch.mode = "menu"
            with mock.patch.object(touch, "tell_page") as told:
                scene = self.start(self.scenes.GameScene(self.game, 1))
            self.assertEqual(told.call_args.args[0], "deb-dash-on" if tools else "deb-dash-off")
            for _ in range(40):                                        # past the intro freeze
                self.frame()
            for kind in (pygame.KEYDOWN, pygame.KEYUP):                # the key the page's DASH button sends
                pygame.event.post(pygame.event.Event(kind, key=pygame.K_x, mod=0, unicode="x"))
                self.frame()
            self.assertEqual(sum(ghosts.unpack(v)[3] for v in scene.run), int(bool(tools)))

    def test_a_results_card_has_no_unseen_pad_under_it(self):
        scene = self.start(self.scenes.SandboxScene(self.game, 1, self.title()))
        scene._on_win()
        scene._open_complete()
        self.game.scenes.draw(self.game.screen)
        self.assertEqual(self.game.controls.touch.mode, "none")
        race = self.start(self.scenes.RaceScene(self.game, 1))
        race._on_win()
        self.game.scenes.draw(self.game.screen)
        self.assertEqual(self.game.controls.touch.mode, "none")

    def test_the_game_draws_no_pad_of_its_own(self):
        from touch import LAYOUTS                                      # the page's buttons sit beside the game
        self.assertEqual([b for layout in LAYOUTS.values() for b in layout], [])


class TestWebBuild(unittest.TestCase):
    def test_the_bundle_ships_the_packs_but_never_your_levels_or_save(self):
        import build_web
        root, stage = tempfile.mkdtemp(), os.path.join(tempfile.mkdtemp(), "stage")
        os.makedirs(os.path.join(root, "packs"))
        for name in ("main.py", "packs/example.json", "packs/my_levels.json", "packs/my_levels.json.tmp",
                     "packs/rage_save.json", "rage_save.json", "share_code.txt"):
            with open(os.path.join(root, name), "w") as f:
                f.write("{}")
        with mock.patch.object(build_web, "ROOT", root), mock.patch.object(build_web, "STAGE", stage):
            build_web.stage()
        shipped = sorted(os.path.relpath(os.path.join(r, f), stage).replace(os.sep, "/")
                         for r, _, files in os.walk(stage) for f in files)
        self.assertEqual(shipped, ["main.py", "packs/example.json"])


class TestFrozen(unittest.TestCase):
    def test_the_exe_writes_your_levels_beside_the_save_and_still_reads_the_shipped_ones(self):
        mine = os.path.join(tempfile.mkdtemp(), "DontEvenBother", "packs")      # not made yet
        shipped = os.path.join(packs.PACK_DIR, packs.MY_LEVELS)
        had = os.path.exists(shipped)
        with mock.patch.object(packs, "MY_DIR", mine):
            packs.save_level(campaign.find(1), None)
            found, _ = packs.load_packs()
        self.assertTrue(os.path.exists(os.path.join(mine, packs.MY_LEVELS)))
        self.assertEqual(os.path.exists(shipped), had)
        self.assertEqual([p.file for p in found], ["example.json", packs.MY_LEVELS])


if __name__ == "__main__":
    unittest.main()
