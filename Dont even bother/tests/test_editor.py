# I am adding comments for me to easily understand the codes
# tests/test_editor.py - the level editor, run headless: a new map is a real level, painting keeps
# one P and one G, test-play goes to the sandbox and back, and nothing is saved without a proof.
# Run from the game folder with:   python -m unittest tests.test_editor -v

import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
GAME = os.path.dirname(HERE)
sys.path.insert(0, GAME)
sys.path.insert(0, os.path.join(GAME, "dev_tools"))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame                       # noqa: E402

import ghosts                       # noqa: E402
import packs                        # noqa: E402
from levels import to_dict          # noqa: E402
from settings import DEFAULT_SETTINGS, EDITOR_LINES, FIXED_DT, BLOOD, VIRTUAL_W  # noqa: E402
from world import World             # noqa: E402


def key(k):
    return pygame.event.Event(pygame.KEYDOWN, key=k, mod=0, unicode="")


class TestEditor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.mixer.pre_init(44100, -16, 2, 512)
        pygame.init()
        import main
        import scenes
        import editor
        from render_replay import ReplayControls

        class Keys(ReplayControls):
            """The replay keyboard, plus menu presses (add an action to `pressed`, a screen consumes it)."""
            def consume(self, action):
                if action in self.pressed:
                    self.pressed.discard(action)
                    return True
                return False

        cls.scenes, cls.editor = scenes, editor
        cls.game = main.Game(windowed=True, unlock_all=True, save_path=os.path.join(tempfile.mkdtemp(), "save.json"))
        cls.game.controls = Keys()

    def setUp(self):
        scenes = self.game.scenes
        scenes.pending, scenes.fade_dir, scenes.fade = None, 0, 0.0
        scenes.switch(self.scenes.TitleScene(self.game), instant=True)
        for setting in ("assist_speed", "assist_shields", "assist_checkpoints"):
            self.game.save.settings[setting] = DEFAULT_SETTINGS[setting]      # Coward Mode off: runs prove
        c = self.game.controls
        c.move, c.jump, c.jump_edge = 0, False, False
        c.pressed.clear()
        self.folder = tempfile.mkdtemp()
        self.scene = self.editor.EditorScene(self.game, lambda: self.scenes.TitleScene(self.game), folder=self.folder)
        scenes.switch(self.scene, instant=True)

    def frame(self, *events):
        self.game.scenes.update(1 / 60, list(events))
        self.game.scenes.draw(self.game.screen)

    def win_run(self, defn):
        """A real proof: hold right on the flat new map until the door, one packed input per physics step."""
        world, run = World(defn, "normal"), bytearray()
        while world.state == "play" and len(run) < 5000:
            world.step(FIXED_DT, 1, False, False)
            run.append(ghosts.pack(1, False, False))
        self.assertEqual(world.state, "won")
        return ghosts.encode(run)

    # ------------------------------------------------------------ the map
    def test_grid_to_leveldef_validates(self):
        rows = self.editor.new_grid()
        self.assertEqual((len(rows), len(rows[0])), (18, 48))
        defn = self.editor.grid_to_level(rows, "Untitled Suffering", "ruins")
        self.assertEqual(defn.number, packs.CUSTOM)
        packs.parse_level(to_dict(defn), packs.CUSTOM)              # a brand-new map is already a level
        no_door = self.editor.grid_to_level([r.replace("G", ".") for r in rows], "x", "ruins")
        with self.assertRaisesRegex(ValueError, "'G'"):
            packs.parse_level(to_dict(no_door), packs.CUSTOM)
        scene = self.scene
        old = next((c, r) for r, row in enumerate(scene.rows) for c, ch in enumerate(row) if ch == "P")
        self.assertTrue(scene.paint(20, 10, "P"))
        spawns = [(c, r) for r, row in enumerate(scene.rows) for c, ch in enumerate(row) if ch == "P"]
        self.assertEqual(spawns, [(20, 10)])
        self.assertNotEqual(old, (20, 10))

    def test_test_play_refuses_a_broken_map(self):
        self.scene.paint(45, 14, ".")                               # erase the door
        self.frame(key(pygame.K_t))
        self.assertIs(self.game.scenes.top, self.scene)
        self.assertIsNone(self.game.scenes.pending)
        self.assertIn("'G'", self.scene.note[0])
        self.assertEqual(self.scene.note[2], BLOOD)

    def test_width_keeps_the_map_and_carries_the_ground_on(self):
        before = [list(r) for r in self.scene.rows]
        self.frame(key(pygame.K_EQUALS))
        rows = self.scene.rows
        self.assertEqual(self.scene.width, 52)
        self.assertEqual([r[:48] for r in rows], before)
        self.assertEqual({"".join(r[48:]) for r in rows[-3:]}, {"####"})
        self.assertEqual({"".join(r[48:]) for r in rows[:-3]}, {"...."})
        for _ in range(10):
            self.frame(key(pygame.K_MINUS))
            if isinstance(self.game.scenes.top, self.scenes.ChoiceScene):
                self.assertEqual(self.scene.width, 48)             # the door would be cropped
                self.game.scenes.top.menu.index = 1
                self.game.controls.pressed.add("confirm")
                self.frame()
        self.assertEqual(self.scene.width, 32)                       # and no narrower
        self.assertEqual(self.scene.note[2], BLOOD)

    # ------------------------------------------------------------ proofs, saving, leaving
    def test_save_requires_a_clear(self):
        path = os.path.join(self.folder, packs.MY_LEVELS)
        self.frame(key(pygame.K_s))
        self.assertFalse(os.path.exists(path))
        self.assertEqual(self.scene.note[0], EDITOR_LINES["beat_it"])
        self.scene._proved(self.win_run(self.scene.level()), 5.0)
        self.frame(key(pygame.K_s))
        self.assertEqual(self.scene.note[0], EDITOR_LINES["saved"].format(file=packs.MY_LEVELS))
        loaded, skipped = packs.load_packs(self.folder)
        self.assertEqual(skipped, [])
        self.assertEqual(loaded[0].verified, [True])
        self.assertEqual(loaded[0].levels[0].rows, self.scene.level().rows)
        self.frame(key(pygame.K_s))                                  # the same level twice is once too many
        self.assertEqual(len(packs.load_packs(self.folder)[0][0].levels), 1)

    def test_test_play_round_trip_and_an_edit_loses_the_proof(self):
        scene = self.scene
        grid = [list(r) for r in scene.rows]
        self.frame(key(pygame.K_t))
        sandbox = self.game.scenes.pending
        self.assertIsInstance(sandbox, self.scenes.SandboxScene)
        self.assertEqual((sandbox.difficulty, sandbox.defn.rows), ("normal", scene.level().rows))
        self.game.scenes.switch(sandbox, instant=True)
        self.game.scenes.pending, self.game.scenes.fade_dir = None, 0
        self.game.controls.move = 1                                  # hold right: the flat map is a straight walk
        for _ in range(3000):
            self.game.scenes.update(1 / 60, [])
            if scene.proof is not None:
                break
        self.game.controls.move = 0
        self.assertTrue(packs.proven(scene.level(), scene.proof))   # the sandbox's win is a real proof
        self.assertIs(sandbox.back(), scene)                         # back to this very editor...
        self.game.scenes.switch(sandbox.back(), instant=True)
        self.assertEqual(scene.rows, grid)                           # ...with its map intact
        scene.paint(10, 5, "#")
        self.assertIsNone(scene.proof)
        self.assertEqual(scene.note[0], EDITOR_LINES["proof_lost"])

    def test_unsaved_edits_warn_before_leaving(self):
        self.scene.paint(10, 5, "#")
        self.game.controls.pressed.add("back")
        self.frame()
        self.assertIsInstance(self.game.scenes.top, self.scenes.ChoiceScene)
        self.game.controls.pressed.add("confirm")
        self.frame()
        self.assertIs(self.game.scenes.top, self.scene)
        self.game.controls.pressed.add("back")
        self.frame()
        self.game.scenes.top.menu.index = 1
        self.game.controls.pressed.add("confirm")
        self.frame()
        self.assertIsInstance(self.game.scenes.pending, self.scenes.TitleScene)

    def test_copy_shares_a_code_that_reads_back(self):
        with mock.patch.object(packs, "copy", return_value="clipboard") as copy:
            self.frame(key(pygame.K_c))
            self.assertFalse(copy.called)
            self.game.controls.pressed.add("confirm")
            self.frame()
        defn, proof = packs.read_level_code(copy.call_args[0][0])
        self.assertEqual((defn.rows, proof), (self.scene.level().rows, None))

    def test_a_proof_must_fit_what_packs_will_replay(self):
        """Found by the UI check: a 3-minute win was kept as the proof, then shown as NOT PROVEN."""
        self.scene._proved("1:x", packs.MAX_PROOF_STEPS / 120 + 1)
        self.assertIsNone(self.scene.proof)
        self.assertEqual(self.scene.note[2], BLOOD)

    def test_a_test_play_has_no_main_menu_to_lose_your_work(self):
        self.frame(key(pygame.K_t))
        sandbox = self.game.scenes.pending
        self.game.scenes.pending, self.game.scenes.fade_dir = None, 0
        actions = [it.action for it in sandbox.pause_menu.items]
        self.assertNotIn("menu", actions)
        self.assertIn("levels", actions)                             # BACK: to the editor

    def test_keyboard_paints_and_the_screen_fits(self):
        scene = self.scene
        self.frame(key(pygame.K_e))                                   # next tile after "#"
        self.assertEqual(scene.tile, "~")
        self.frame(key(pygame.K_UP))
        self.game.controls.pressed.add("confirm")
        self.frame()
        self.assertEqual(scene.rows[scene.cell[1]][scene.cell[0]], "~")
        grid, cell = scene.grid_rect(), self.editor.CELL

        def at(col, row):
            return grid.left + col * cell + cell // 2, grid.top + row * cell + cell // 2

        self.frame(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=at(4, 13), button=3))      # right click erases
        self.assertEqual(scene.rows[13][4], ".")
        self.frame(*[pygame.event.Event(pygame.MOUSEMOTION, pos=at(c, 8), rel=(cell, 0), buttons=(1, 0, 0))
                     for c in range(6, 10)])                                                 # a drag paints
        self.assertEqual("".join(scene.rows[8][6:10]), "~~~~")
        for _ in range(30):                                          # a wide map scrolls to follow the cursor
            self.frame(key(pygame.K_EQUALS))
        for _ in range(130):
            self.frame(key(pygame.K_RIGHT))
        self.assertEqual(scene.cell[0], scene.width - 1)
        self.assertLessEqual(scene.view, scene.cell[0])
        self.assertGreater(scene.view + self.editor.VIEW_COLS, scene.cell[0])
        from graphics import font
        self.assertLess(font(18, "body", True).size(self.editor.FOOTER)[0], VIRTUAL_W - 40)


if __name__ == "__main__":
    unittest.main()
