# I am adding comments for me to easily understand the codes
# tests/test_scenes.py - the screens themselves, run headless: levels played through the
# real GameScene, their recorded runs proven by replay, quits counted, telemetry written.
# Run from the game folder with:   python -m unittest discover tests

import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
GAME = os.path.dirname(HERE)
sys.path.insert(0, GAME)
sys.path.insert(0, os.path.join(GAME, "dev_tools"))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame                       # noqa: E402

import ghosts                       # noqa: E402
from telemetry import Telemetry     # noqa: E402
from settings import (DEFAULT_SETTINGS, TILE, TROLL_TILES, TROLL_REVEAL_LINES, COWARD_OFFER_LINE,  # noqa: E402
                      COWARD_RESTART_LINE, COWARD_SPEEDS, FIXED_DT, FAKE_CHECKPOINT_LINE)
import speedrun                     # noqa: E402
import campaign                     # noqa: E402
import packs                        # noqa: E402
from controls import KEYMAP, Controls  # noqa: E402
from utils import format_time       # noqa: E402


class TestScenes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.mixer.pre_init(44100, -16, 2, 512)
        pygame.init()
        import main                                 # builds the sounds once for every test
        import scenes
        from render_replay import ReplayControls    # pretends to be the keyboard
        cls.scenes = scenes
        cls.folder = tempfile.mkdtemp()
        cls.game = main.Game(windowed=True, unlock_all=True, save_path=os.path.join(cls.folder, "save.json"))
        cls.game.controls = ReplayControls()

    def setUp(self):
        # park on the title screen with logging off, so the last test's level leaves quietly,
        # and drop any fade-switch a test left half done (it would replace the next test's scene)
        self.game.telemetry = Telemetry(None)
        scenes = self.game.scenes
        scenes.pending, scenes.fade_dir, scenes.fade = None, 0, 0.0
        scenes.switch(self.scenes.TitleScene(self.game), instant=True)
        self.game.save.reset_progress()
        for key in ("assist_speed", "assist_shields", "assist_checkpoints", "show_hitboxes", "colorblind",
                    "text_scale", "keys", "tools"):
            self.game.save.settings[key] = DEFAULT_SETTINGS[key]    # reset_progress keeps settings
        self.game.save.set_difficulty("normal")
        self.game.markers.clear()
        self.game.coward_offered.clear()
        self.game.act_run = None
        self.game.bribed = None
        self.log_path = os.path.join(self.folder, f"{self.id()}.jsonl")
        self.game.telemetry = Telemetry(self.log_path)
        c = self.game.controls
        c.move, c.jump, c.jump_edge, c.dash_edge = 0, False, False, False

    # ------------------------------------------------------------ helpers
    def start(self, scene):
        self.game.scenes.switch(scene, instant=True)
        return scene

    def play(self, until, frames, controls=None):
        """Run whole frames (update + draw) until until() is true or frames run out."""
        for i in range(frames):
            if controls:
                controls(i)
            self.game.scenes.update(1 / 60, [])
            self.game.scenes.draw(self.game.screen)
            if until():
                return

    def click_choice(self):
        scene = self.game.scenes.top
        scene.draw(self.game.screen)
        event = pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=scene.menu.current.rect.center)
        self.game.scenes.update(1 / 60, [event])

    def die(self, scene, cause="spike"):
        scene.world.kill(cause)
        scene._process_world_events()

    def events(self):
        if not os.path.exists(self.log_path):
            return []
        with open(self.log_path, encoding="utf-8") as f:
            return [json.loads(line) for line in f]

    # ------------------------------------------------------------ recorded runs
    def test_autoplay_wins_and_its_recording_is_proof(self):
        scene = self.start(self.scenes.GameScene(self.game, 1, demo=ghosts.load(1, "normal")["actions"]))
        self.play(lambda: scene.world.state == "won", 3000)
        self.assertEqual(scene.world.state, "won")
        proof = ghosts.verify(scene.defn, "normal", ghosts.encode(scene.run), scene.run_spawn)
        self.assertEqual(proof, ("won", scene.world.time))
        self.assertAlmostEqual(scene.world.time, ghosts.par(1, "normal"), places=2)
        self.assertEqual(self.events(), [])                     # autoplay never writes telemetry

    def test_keyboard_play_is_recorded_exactly(self):
        """Real input path: held keys, jump presses, auto-hop and the intro freeze all land in the run."""
        scene = self.start(self.scenes.GameScene(self.game, 1))
        keys = self.game.controls
        keys.move = 1

        def press_jump_now_and_then(frame):
            keys.jump = frame % 45 < 12
            keys.jump_edge = frame % 45 == 0

        self.play(lambda: scene.world.state == "dead", 3000, press_jump_now_and_then)
        self.assertEqual(scene.world.state, "dead")
        proof = ghosts.verify(scene.defn, "normal", ghosts.encode(scene.run), scene.run_spawn)
        self.assertEqual(proof, ("dead", scene.world.time))

    def test_autoplay_accepts_three_part_actions(self):
        scene = self.scenes.GameScene(self.game, 1, demo=[(1, False, 3)])     # the solver's compact form
        self.assertEqual(scene.demo, [(1, False, False)] * 18)

    # ------------------------------------------------------------ quits and telemetry
    def test_leaving_after_dying_is_a_quit_and_retrying_is_not(self):
        save = self.game.save
        first = self.start(self.scenes.GameScene(self.game, 2))
        self.die(first)
        again = self.start(self.scenes.GameScene(self.game, 2))                # RESTART LEVEL
        self.assertEqual(save.level_stats(2)["quits"], 0)
        self.die(again, "hidden")
        self.start(self.scenes.TitleScene(self.game))                         # rage quit
        self.assertEqual(save.level_stats(2)["quits"], 1)
        events = self.events()
        self.assertEqual([e["reason"] for e in events if e["event"] == "leave"], ["retry", "quit"])
        self.assertEqual([e["cause"] for e in events if e["event"] == "death"], ["spike", "hidden"])
        self.assertEqual(save.level_stats(2)["causes"], {"spike": 1, "hidden": 1})
        self.assertTrue(save.level_stats(2)["spots"])

    def test_leaving_without_dying_is_not_a_quit(self):
        self.start(self.scenes.GameScene(self.game, 3))
        self.start(self.scenes.TitleScene(self.game))
        self.assertEqual(self.game.save.level_stats(3)["quits"], 0)
        self.assertEqual([e["event"] for e in self.events()], ["start", "leave"])

    def test_closing_the_game_mid_level_counts(self):
        self.die(self.start(self.scenes.GameScene(self.game, 4)))
        self.game.scenes.leave_all(None)                                       # what Game.run does on exit
        self.assertEqual(self.game.save.level_stats(4)["quits"], 1)
        self.assertEqual(self.events()[-1]["reason"], "closed")

    def test_races_count_nothing(self):
        race = self.start(self.scenes.RaceScene(self.game, 1))
        self.die(race)
        self.start(self.scenes.TitleScene(self.game))
        self.assertEqual(self.events(), [])
        self.assertEqual(self.game.save.level_stats(1)["quits"], 0)

    # ------------------------------------------------------------ the heatmap draws
    def test_heatmap_draws_on_level_select_and_in_the_level(self):
        save = self.game.save
        for x, y, cause in ((400, 610, "spike"), (410, 615, "spike"), (2000, 9999, "fall"), (90, 610, "hidden")):
            save.record_death(1, cause, x, min(y, 18 * 40 - 1))
        select = self.start(self.scenes.LevelSelectScene(self.game, 1))
        self.play(lambda: False, 5)
        bars, suspects, _ = select.heat[1]
        self.assertEqual(sum(bars), 4)
        self.assertEqual(suspects, "USUAL SUSPECTS: SPIKES 2  ·  GRAVITY 1  ·  HIDDEN SPIKES 1")
        scene = self.start(self.scenes.GameScene(self.game, 1))
        self.play(lambda: False, 5)
        self.assertEqual(sorted(d for _, _, d in scene.renderer.heat), [1, 1, 2])   # two deaths share a tile
        self.assertTrue(scene.renderer.heat_tiles)                             # the saved spots were drawn
        self.die(scene)
        self.assertEqual(sum(d for _, _, d in scene.renderer.heat), 5)        # a new death shows at once


    # ------------------------------------------------------------ phase 3: mercy and mockery
    def _troll_level(self):
        """The first level with a troll tile on its Normal map, and that tile."""
        for number in range(1, len(self.game.levels) + 1):
            scene = self.scenes.GameScene(self.game, number)
            for r, row in enumerate(scene.world.rows):
                for c, ch in enumerate(row):
                    if ch in TROLL_TILES:
                        return number, c, r
        self.fail("no level has a troll tile")

    def _die_at(self, scene, c, r):
        scene.world.player.x, scene.world.player.y = c * TILE + 7, r * TILE + 3
        self.die(scene)
        scene.world.respawn()

    def test_third_death_on_a_spot_marks_the_trolls(self):
        number, c, r = self._troll_level()
        scene = self.start(self.scenes.GameScene(self.game, number))
        self._die_at(scene, c, r)
        self._die_at(scene, c, r)
        self.assertEqual(scene.renderer.revealed, set())
        self._die_at(scene, c, r)
        self.assertIn((c, r, scene.world.rows[r][c]), scene.renderer.revealed)
        self.assertIn(scene.taunt[0], TROLL_REVEAL_LINES)
        self.play(lambda: False, 3)                                            # and it draws

    def test_brutal_gets_no_hints(self):
        number, c, r = self._troll_level()
        self.game.save.set_difficulty("brutal")
        scene = self.start(self.scenes.GameScene(self.game, number))
        for _ in range(4):
            self._die_at(scene, c, r)
        self.assertEqual(scene.renderer.revealed, set())

    def test_changing_shields_restarts_the_attempt_but_speed_does_not(self):
        scene = self.start(self.scenes.GameScene(self.game, 1))
        first = scene.world
        self.game.save.set_setting("assist_speed", COWARD_SPEEDS[-1])
        scene.enter()                                                          # back from Settings
        self.assertIs(scene.world, first)
        self.assertEqual(scene.assist["speed"], COWARD_SPEEDS[-1])
        scene.renderer.revealed.add((1, 1, "h"))                               # a hint already given
        self.game.save.set_setting("assist_shields", 2)
        scene.enter()
        self.assertIsNot(scene.world, first)
        self.assertEqual((scene.world.max_shields, scene.subtitle[0]), (2, COWARD_RESTART_LINE))
        self.assertIn((1, 1, "h"), scene.renderer.revealed)                    # hints last the whole visit

    def test_races_ignore_coward_mode(self):
        self.game.save.set_setting("assist_shields", 2)
        race = self.start(self.scenes.RaceScene(self.game, 1))
        self.assertEqual((race.assist, race.world.max_shields), (None, 0))

    def test_the_director_offers_coward_mode_once_after_two_quits(self):
        self.game.save.record_quit(2)
        self.game.save.record_quit(2)
        first = self.start(self.scenes.GameScene(self.game, 2))
        self.assertEqual(first.subtitle[0], COWARD_OFFER_LINE)
        again = self.start(self.scenes.GameScene(self.game, 2))
        self.assertNotEqual(again.subtitle[0] if again.subtitle else None, COWARD_OFFER_LINE)

    def test_pause_shows_the_keys_and_hitboxes_draw(self):
        line = self.scenes.controls_line()
        for key in ("SPACE", "ESC", "R  back to checkpoint"):     # not "restart": that's RESTART LEVEL
            self.assertIn(key, line)
        scene = self.start(self.scenes.GameScene(self.game, 3))
        self.game.save.set_setting("show_hitboxes", True)
        self.assertEqual(scene._hitbox_label(), "HITBOXES: ON")
        scene.paused = True
        self.play(lambda: False, 3)

    def test_coward_screen_cycles_its_values(self):
        screen = self.scenes.CowardScene(self.game)
        screen._cycle("assist_speed", COWARD_SPEEDS)
        self.assertEqual((self.game.save.settings["assist_speed"], screen.menu.items[0].hint), (0.85, "85%"))
        screen._cycle("assist_speed", COWARD_SPEEDS, -1)
        screen._cycle("assist_speed", COWARD_SPEEDS, -1)                       # LEFT wraps round to the slowest
        self.assertEqual(screen.menu.items[0].hint, "50%")
        self.game.scenes.push(screen)
        self.play(lambda: False, 3)

    def test_awards_page_scrolls_and_keeps_secrets(self):
        page = self.start(self.scenes.SkinsScene(self.game))
        page.page = "awards"
        page.AWARD_ROWS = 2                                                   # a short screen: 16 awards don't fit
        page.award_top = page._award_scroll_max()
        self.assertGreater(page.award_top, 0)
        self.play(lambda: False, 3)


    # ------------------------------------------------------------ phase 4: runs and records
    def _play_solution(self, scene, number=1, process=True):
        """Feed the bot's winning inputs through a real GameScene's World, the way update() does."""
        for step in ghosts.steps(ghosts.load(number, "normal")["actions"]):
            scene.run.append(ghosts.pack(*step))
            scene.world.step(FIXED_DT, *step)
            if process and scene.world.events:
                scene._process_world_events()
            if scene.world.state != "play":
                break

    def _hold_right_until_dead(self, scene):
        while scene.world.state == "play" and len(scene.run) < 20000:
            scene.run.append(ghosts.pack(1, False, False))
            scene.world.step(FIXED_DT, 1, False, False)
            if scene.world.events:
                scene._process_world_events()
        self.assertEqual(scene.world.state, "dead")

    def test_a_clean_win_becomes_your_ghost_and_tops_your_board(self):
        scene = self.start(self.scenes.GameScene(self.game, 1))
        self._play_solution(scene)
        self.assertEqual(scene.complete_data["clean"], (scene.world.time, True))
        stats = self.game.save.level_stats(1)
        self.assertEqual((stats["run"]["time"], len(stats["top"])), (round(scene.world.time, 3), 1))
        race = self.start(self.scenes.RaceScene(self.game, 1, own=True))
        self.assertEqual(race.ghost.par, stats["run"]["time"])
        while not race.ghost.finished:
            race.ghost.step()
        self.assertTrue(race.ghost.won)                                       # your ghost runs your run

    def test_a_run_that_does_not_replay_or_used_coward_mode_is_not_kept(self):
        scene = self.start(self.scenes.GameScene(self.game, 1))
        self._play_solution(scene, process=False)
        honest = bytes(scene.run)
        scene.run[40:100] = bytes([ghosts.pack(-1, False, False)]) * 60       # doctored: half a second backwards
        self.assertIsNone(scene._record_clean_run())
        scene.run = bytearray(honest)
        scene.run_assisted = True
        self.assertIsNone(scene._record_clean_run())
        self.assertIsNone(self.game.save.level_stats(1)["run"])

    def test_a_death_lands_in_the_gallery_and_replays_to_the_same_death(self):
        scene = self.start(self.scenes.GameScene(self.game, 1))
        self._hold_right_until_dead(scene)
        clip = self.game.save.data["gallery"][0]
        self.assertEqual((clip["level"], clip["mode"], clip["cause"]), (1, "normal", scene.world.death_cause))
        self.assertEqual(ghosts.verify(scene.defn, "normal", clip["code"], clip["spawn"]),
                         ("dead", scene.world.time))

    def test_watching_a_clip_writes_nothing(self):
        scene = self.start(self.scenes.GameScene(self.game, 1))
        self._hold_right_until_dead(scene)
        save = self.game.save
        before = (save.data["total_deaths"], save.level_stats(1)["deaths"], len(save.data["gallery"]),
                  save.spite, list(self.game.markers.get(("normal", 1), [])))
        replay = self.start(self.scenes.SandboxScene(self.game, 1, lambda: self.scenes.TitleScene(self.game),
                                                     clip=save.data["gallery"][0]))
        self.play(lambda: replay.finish is not None, 3000)
        self.assertEqual(replay.world.state, "dead")                           # it played out the death...
        self.assertIs(self.game.scenes.top, replay)                           # ...and asked what next ("Replay finished")
        real, self.game.controls = self.game.controls, Controls()
        try:
            self.game.controls.begin_frame()
            esc = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE)
            self.game.controls.process_event(esc)
            self.game.scenes.update(1 / 60, [esc])
        finally:
            self.game.controls = real
        self.play(lambda: self.game.scenes.top is not replay, 600)
        self.assertIsInstance(self.game.scenes.top, self.scenes.TitleScene)   # Esc is Back
        self.assertEqual((save.data["total_deaths"], save.level_stats(1)["deaths"], len(save.data["gallery"]),
                          save.spite, list(self.game.markers.get(("normal", 1), []))), before)
        self.assertEqual(self.events()[-1]["event"], "leave")                 # only the real level was logged

    def test_the_gallery_saves_a_code_and_a_gif(self):
        scene = self.start(self.scenes.GameScene(self.game, 1))
        self._hold_right_until_dead(scene)
        folder = tempfile.mkdtemp()
        old_base, self.scenes.BASE_PATH = self.scenes.BASE_PATH, folder       # keep the game folder clean
        try:
            page = self.start(self.scenes.GalleryScene(self.game))
            self.play(lambda: False, 3)
            page._save_code(self.game.audio)                                  # no clipboard here: the file
            self.click_choice()
            self.assertEqual(self.game.scenes.top.title, "Code saved")
            self.game.scenes.pop()
            with open(os.path.join(folder, "share_code.txt"), encoding="utf-8") as f:
                clip, shared = self.game.save.data["gallery"][0], packs.read_run_code(f.read())
            self.assertEqual((shared["level"], shared["mode"], shared["code"]), (clip["level"], clip["mode"], clip["code"]))
            try:
                import PIL  # noqa: F401
            except ImportError:
                self.skipTest("Pillow isn't installed: the gallery says so instead of making a GIF")
            page._export(self.game.save.data["gallery"][0])
            gifs = os.listdir(os.path.join(folder, "gallery"))
            self.assertEqual(len(gifs), 1)
        finally:
            self.scenes.BASE_PATH = old_base

    def test_an_act_run_starts_on_the_act_card_and_dies_when_you_leave(self):
        card = self.scenes.ActCardScene(self.game, 1, 1)
        self.game.scenes.switch(card, instant=True)
        card.update(5.0, [])
        self.assertEqual(self.game.act_run.next_level, 1)
        self.start(self.scenes.GameScene(self.game, 1))
        self.start(self.scenes.TitleScene(self.game))                         # walked out mid-run
        self.assertIsNone(self.game.act_run)
        self.game.save.set_setting("assist_speed", COWARD_SPEEDS[1])
        card = self.scenes.ActCardScene(self.game, 1, 1)
        self.game.scenes.switch(card, instant=True)
        card.update(5.0, [])
        self.assertIsNone(self.game.act_run)                                  # no splits for Coward Mode

    def test_an_act_run_splits_each_clear_and_keeps_the_act_time(self):
        self.game.act_run = speedrun.ActRun(3, "normal", [19])                 # the Climb: a one-level act
        scene = self.start(self.scenes.GameScene(self.game, 19))
        self._play_solution(scene, 19)
        total, new_best, old = scene.complete_data["act_run"]
        self.assertEqual((round(total, 3), new_best, old), (round(scene.level_time, 3), True, None))
        self.assertIsNone(self.game.act_run)
        self.assertIn("3", self.game.save.data["speedrun"]["normal"])

    def test_bribing_the_narrator(self):
        scene = self.start(self.scenes.GameScene(self.game, 1))
        scene.pause_menu.index = next(i for i, it in enumerate(scene.pause_menu.items) if it.action == "bribe")
        scene._bribe()
        self.assertFalse(scene.bribed)                                         # you're broke
        self.game.save.add_spite(60)
        scene._bribe()
        self.assertEqual((scene.bribed, self.game.save.spite, self.game.save.data["bribes"]), (True, 10, 1))
        self.assertIn("bribed", self.game.save.data["achievements"])
        self.die(scene)
        self.assertIsNone(scene.taunt)                                         # money talks; the narrator doesn't
        again = self.start(self.scenes.GameScene(self.game, 1))               # RESTART LEVEL
        self.assertTrue(again.bribed)
        self.assertIsNone(again.subtitle)                                      # no intro line either
        self.assertFalse(self.start(self.scenes.GameScene(self.game, 2)).bribed)   # a new level, a new narrator

    def test_race_select_switches_to_your_ghost(self):
        self.game.save.record_run(1, ghosts.par(1, "normal"), "1:x")
        page = self.start(self.scenes.RaceSelectScene(self.game))
        page.update(1 / 60, [pygame.event.Event(pygame.KEYDOWN, key=pygame.K_TAB)])
        self.assertTrue(page.own)
        self.assertEqual([lv.number for lv in page.levels], [1])
        self.play(lambda: False, 3)


    # ------------------------------------------------------------ phase 5: modes and access
    def _back(self):
        return lambda: self.scenes.TitleScene(self.game)

    def test_mirror_flips_your_input_and_the_run_still_replays(self):
        scene = self.start(self.scenes.SandboxScene(self.game, 1, self._back(), mutators={"mirror"}))
        start = scene.world.player.x
        self.game.controls.move = -1                                           # holding LEFT...
        self.play(lambda: scene.world.state != "play" or scene.world.player.x > start + 200, 600)
        self.assertGreater(scene.world.player.x, start + 100)                  # ...runs right
        self.assertEqual(ghosts.verify(scene.defn, "normal", ghosts.encode(scene.run))[1], scene.world.time)

    def test_a_mutator_clear_keeps_its_own_best_and_leaves_your_board_alone(self):
        scene = self.start(self.scenes.SandboxScene(self.game, 1, self._back(), mutators={"dark"}, daily="2026-12-01"))
        self.assertTrue(scene.renderer.force_dark)
        self._play_solution(scene)
        label, seconds, new = scene.complete_data["mutator_best"]
        self.assertEqual((label, new), ("LIGHTS OUT", True))
        stats = self.game.save.level_stats(1)
        self.assertEqual(stats["mutators"], {"dark": round(seconds, 3)})
        self.assertEqual((stats["run"], stats["top"], stats["completed"]), (None, [], False))   # campaign untouched
        self.assertEqual(self.game.save.daily_best("2026-12-01"), round(seconds, 3))

    def test_one_life_sends_you_back_to_the_start_with_the_clock(self):
        scene = self.start(self.scenes.SandboxScene(self.game, 2, self._back(), mutators={"one_hit"}))
        scene.world.checkpoint_spawn = (600, 520)                              # as if you'd hit a checkpoint
        scene.level_time = 12.0
        self.die(scene)
        self.play(lambda: scene.world.state == "play", 300)
        self.assertEqual((scene.world.player.x, scene.world.player.y), scene.world.spawn)
        self.assertLess(scene.level_time, 1.0)

    def test_a_practice_room_writes_nothing(self):
        room = campaign.find(201)
        scene = self.start(self.scenes.SandboxScene(self.game, 201, self._back(), defn=room))
        self.die(scene)
        scene.world.respawn()
        self._play_solution(scene, 201)
        self.assertEqual(scene.world.state, "won")
        save = self.game.save
        self.assertNotIn("201", save.data["modes"]["normal"]["levels"])
        self.assertEqual((save.data["total_deaths"], save.data["gallery"]), (0, []))

    def test_a_lying_checkpoint_gets_called_out(self):
        scene = self.start(self.scenes.SandboxScene(self.game, 217, self._back(), defn=campaign.find(217)))
        world = scene.world
        liar = next(cp for cp in world.checkpoints if type(cp).__name__ == "FakeCheckpoint")
        world.player.x = float(liar.rect.x)
        world.step(FIXED_DT)
        scene._process_world_events()
        self.assertTrue(liar.active)
        self.assertIsNone(world.checkpoint_spawn)                              # nothing saved
        self.assertEqual(scene.subtitle[0], FAKE_CHECKPOINT_LINE)

    def test_the_sandbox_pause_menu_stays_off_the_books(self):
        scene = self.start(self.scenes.SandboxScene(self.game, 201, self._back(), defn=campaign.find(201)))
        self.assertNotIn("bribe", [it.action for it in scene.pause_menu.items])    # it spends real spite
        scene._set_paused(True)
        for action, lands_on in (("restart", self.scenes.SandboxScene), ("levels", self.scenes.TitleScene)):
            scene.pause_menu.update = lambda *args, picked=action: picked
            scene.update(1 / 60, [])                           # not levels[200], and not the real level select
            self.assertIsInstance(self.game.scenes.pending, lands_on)
            self.game.scenes.pending, self.game.scenes.fade_dir = None, 0
        self.play(lambda: False, 3)                            # draws "PRACTICE", not "201"

    def test_a_click_on_the_next_act_arrow_only_changes_act(self):
        """A click on NEXT ACT switches act and nothing else: it used to fall through to the card under the
        pointer and play "card 10" of the new, shorter act (IndexError). The act buttons now sit in the header,
        clear of the cards, and must stay that way."""
        page = self.start(self.scenes.LevelSelectScene(self.game, 1))
        self.assertFalse(any(page.arrows[1].colliderect(card) for card in page._layout()))
        page.update(1 / 60, [pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=page.arrows[1].center)])
        self.assertEqual((page.act, page.index), (2, 0))
        self.assertIsNone(self.game.scenes.pending)                           # and nothing started

    def test_level_select_offers_the_practice_room(self):
        select = self.start(self.scenes.LevelSelectScene(self.game, 1))
        room = select.practice[1]
        self.play(lambda: False, 3)                                            # draws the "NEW HERE" line
        select.update(1 / 60, [pygame.event.Event(pygame.KEYDOWN, key=pygame.K_p)])
        pending = self.game.scenes.pending
        self.assertIsInstance(pending, self.scenes.SandboxScene)
        self.assertIs(pending.defn, room)
        self.game.scenes.pending, self.game.scenes.fade_dir = None, 0
        self.game.save.record_death(1, "spike", 100, 100)                      # now USUAL SUSPECTS shows instead
        select = self.start(self.scenes.LevelSelectScene(self.game, 1))
        select.update(1 / 60, [pygame.event.Event(pygame.KEYDOWN, key=pygame.K_p)])
        self.assertIsNone(self.game.scenes.pending)                            # no hint on screen, no P

    def test_the_mutator_and_practice_screens(self):
        page = self.start(self.scenes.MutatorScene(self.game))
        self.assertEqual(page.levels, [])                                      # nothing cleared yet
        self.game.save.level_stats(1)["completed"] = True
        page = self.start(self.scenes.MutatorScene(self.game))
        page.update(1 / 60, [pygame.event.Event(pygame.KEYDOWN, key=pygame.K_2)])
        self.assertEqual(page.mutators, {"mirror"})
        daily = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_TAB)
        if page.daily[0] != 1:                                                 # today's daily isn't cleared
            page.update(1 / 60, [daily])
            self.assertIn(str(page.daily[0]), page.note[0])
        self.play(lambda: False, 3)
        self.game.save.level_stats(page.daily[0])["completed"] = True
        page = self.start(self.scenes.MutatorScene(self.game))
        mine = {next(m for m in self.scenes.MUTATORS if m != page.daily[1])}  # not today's, whatever the date
        page.mutators = set(mine)
        page.update(1 / 60, [daily])
        run = self.game.scenes.pending
        self.assertEqual((run.mutators, run.daily), ({page.daily[1]}, page.today))
        self.assertEqual(run.back().mutators, mine)                            # back to your own pick
        self.game.scenes.pending, self.game.scenes.fade_dir = None, 0
        self.start(self.scenes.PracticeScene(self.game))
        self.play(lambda: False, 3)

    def test_rebinding_keys(self):
        from controls import Controls
        stand_in, self.game.controls = self.game.controls, Controls()
        try:
            page = self.scenes.AccessibilityScene(self.game)
            self.game.scenes.push(page)
            page.listening = "jump"
            page.update(1 / 60, [pygame.event.Event(pygame.KEYDOWN, key=pygame.K_j)])
            self.assertEqual(self.game.save.settings["keys"], {"jump": pygame.K_j})
            self.assertEqual(self.game.controls.keymap["jump"], (pygame.K_j,))
            page.listening = "left"
            page.update(1 / 60, [pygame.event.Event(pygame.KEYDOWN, key=pygame.K_j)])    # J is jump's now
            page.listening = "right"
            page.update(1 / 60, [pygame.event.Event(pygame.KEYDOWN, key=pygame.K_BACKSPACE)])   # the game's
            self.assertEqual(self.game.save.settings["keys"], {"jump": pygame.K_j})
            page.listening = "pause"
            page.update(1 / 60, [pygame.event.Event(pygame.KEYDOWN, key=pygame.K_DOWN)])   # menus need DOWN
            self.assertEqual(self.game.save.settings["keys"], {"jump": pygame.K_j})
            self.game.save.settings["keys"] = ["junk"]                         # a hand-edited save
            page.listening = "left"
            page.update(1 / 60, [pygame.event.Event(pygame.KEYDOWN, key=pygame.K_h)])
            self.assertEqual(self.game.save.settings["keys"], {"left": pygame.K_h})
            self.assertEqual(self.game.controls.keymap["left"], (pygame.K_h, pygame.K_LEFT))   # arrows still work menus
            self.assertIsNone(page.note)                                       # "press a key" is gone
            page.listening = "right"
            page.update(1 / 60, [pygame.event.Event(pygame.JOYBUTTONDOWN, button=1, joy=0, instance_id=0)])
            self.assertIsNone(page.listening)                                  # a pad can back out
            self.play(lambda: False, 3)
            page._save_keys({})
            self.assertEqual(self.game.controls.keymap["jump"], KEYMAP["jump"])
        finally:
            self.game.controls = stand_in
            self.game.save.settings["keys"] = {}

    # ------------------------------------------------------------ phase 6: players' levels
    def _pack_folder(self):
        folder = tempfile.mkdtemp()
        code = ghosts.encode(bytes(ghosts.pack(*s) for s in ghosts.steps(ghosts.load(1, "normal")["actions"])))
        with open(os.path.join(folder, "mine.json"), "w", encoding="utf-8") as f:
            json.dump({"format": 1, "name": "Mine", "author": "me", "levels": [packs._level_data(campaign.find(1))],
                       "proofs": [code]}, f)
        with open(os.path.join(folder, "broken.json"), "w", encoding="utf-8") as f:
            f.write("{nope")
        return folder

    def test_level_packs_play_off_the_books(self):
        page = self.start(self.scenes.PacksScene(self.game, folder=self._pack_folder()))
        self.assertEqual(len(page.rows), 1)
        self.assertIn("broken.json", page.note[0])                             # a broken pack says why
        self.play(lambda: False, 3)
        row = page._layout()[0][1]
        page.update(1 / 60, [pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=row.center)])
        run = self.game.scenes.pending
        self.assertIsInstance(run, self.scenes.SandboxScene)
        self.assertEqual((run.number, run.tag, run.difficulty), (packs.CUSTOM + 1, "CUSTOM", "normal"))
        self.assertIsNone(run.back().note)                                     # coming back doesn't repeat it
        self.game.scenes.pending, self.game.scenes.fade_dir = None, 0
        self.start(run)
        self._play_solution(run, 1)
        self.assertEqual(self.game.save.level_stats(1)["completed"], False)    # off the books

    def test_pasting_codes_on_the_packs_page(self):
        folder = tempfile.mkdtemp()
        old_base, self.scenes.BASE_PATH = self.scenes.BASE_PATH, folder
        share = os.path.join(folder, "share_code.txt")
        v = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_v)
        try:
            page = self.start(self.scenes.PacksScene(self.game, folder=folder))
            self.assertEqual(page.rows, [])
            def read():
                page.update(1 / 60, [v])
                self.assertEqual(self.game.scenes.top.title, "Paste a code")
                self.click_choice()
            read()
            self.assertEqual(self.game.scenes.top.title, "Can't open this code")
            self.game.scenes.pop()
            self.assertIsNone(self.game.scenes.pending)
            for junk in ("DEB1L:garbage", "my shopping list"):
                with open(share, "w", encoding="utf-8") as f:
                    f.write(junk)
                read()
                self.assertEqual(self.game.scenes.top.title, "Can't open this code")
                self.game.scenes.pop()
            self.assertEqual(self.scenes.clip_text("X" * 80, 18, 290)[-3:], "...")   # long names stay in their column
            code = ghosts.encode(bytes(ghosts.pack(*s) for s in ghosts.steps(ghosts.load(201, "normal")["actions"])))
            with open(share, "w", encoding="utf-8") as f:
                f.write(packs.run_code(201, "normal", None, code))
            read()
            self.assertEqual(self.game.scenes.top.title, "Code ready")
            self.assertIsNone(self.game.scenes.pending)
            self.click_choice()
            watch = self.game.scenes.pending
            self.assertEqual((watch.number, watch.clip["code"], watch.tag), (201, code, "PRACTICE"))
            self.game.scenes.pending, self.game.scenes.fade_dir = None, 0
            with open(share, "w", encoding="utf-8") as f:
                f.write(packs.level_code(campaign.find(2)))
            read()
            self.click_choice()
            self.assertEqual(self.game.scenes.pending.defn.rows, campaign.find(2).rows)
            self.game.scenes.pending, self.game.scenes.fade_dir = None, 0
            page.update(1 / 60, [pygame.event.Event(pygame.KEYDOWN, key=pygame.K_e)])
            self.assertEqual(type(self.game.scenes.pending).__name__, "EditorScene")
            self.game.scenes.pending, self.game.scenes.fade_dir = None, 0
        finally:
            self.scenes.BASE_PATH = old_base

    def test_colorblind_cues_and_big_text_draw(self):
        self.game.save.set_setting("colorblind", True)
        self.game.save.set_setting("text_scale", 1.5)
        try:
            scene = self.start(self.scenes.GameScene(self.game, 11))           # flip blocks, a sentry or two
            self.play(lambda: False, 60)
            self.assertTrue(scene.renderer.art.colorblind)
        finally:
            self.game.save.set_setting("colorblind", False)
            self.game.save.set_setting("text_scale", 1.0)

    # ------------------------------------------------------------ phase 7: unlockable tools
    def _tools(self, *tools):
        """Both awards earned, these tools switched on."""
        self.game.save.data["achievements"].update(act2_done=True, climb_done=True)
        self.game.save.set_setting("tools", list(tools))

    def test_a_tool_run_makes_no_records(self):
        self._tools("dash")             # the bot never presses dash: the same winning run, flagged by the tool
        save, scenes = self.game.save, self.scenes
        self.assertIsNone(speedrun.start(self.game, 1))                        # no act run (so no splits)
        self.game.act_run = speedrun.ActRun(3, "normal", [19])                 # ...and one already going is dropped
        for number in (1, 19):
            scene = self.start(scenes.GameScene(self.game, number))
            self.assertEqual(scene.world.tools, {"dash"})
            self._play_solution(scene, number)
            self.assertEqual(scene.world.state, "won")
            self.assertEqual((scene.complete_data["clean"], scene.complete_data["act_run"]), (None, None))
            stats = save.level_stats(number)
            self.assertEqual((stats["run"], stats["top"], stats["completed"]), (None, [], True))
            # progress, yes; your bests and the skill bonuses, no
            self.assertEqual((stats["best_time"], stats["best_deaths"]), (None, None))
            paid = [reason for reason, _ in scene.complete_data["payout"]]
            self.assertEqual([r for r in paid if "DEATH" in r or "BEST" in r], [])
        self.assertIsNone(self.game.act_run)
        self.assertEqual(save.data["speedrun"], {})
        save.record_clear(1, 99.0, 5)                                          # your own best, no tools...
        again = self.start(scenes.GameScene(self.game, 1))
        self._play_solution(again)                                             # ...survives a faster tool run
        self.assertEqual((save.level_stats(1)["best_time"], save.level_stats(1)["best_deaths"]), (99.0, 5))
        scene = again
        for _ in range(60):
            scene.update(1 / 60, [])
        self.assertTrue(scene.complete["tools"])
        self.assertIn("TOOLS ON", scene._records_line(scene.complete)[0])
        self.play(lambda: False, 3)
        daily = self.start(scenes.SandboxScene(self.game, 1, self._back(), mutators={"mirror"}, daily="2026-12-03"))
        self._play_solution(daily)
        self.assertEqual((save.level_stats(1)["mutators"], save.data["daily"]), ({}, {}))
        finale = self.start(scenes.SandboxScene(self.game, 101, self._back(), defn=campaign.find(101)))
        self._play_solution(finale, 101)
        self.assertEqual((finale.world.state, save.data["finales"]), ("won", {}))
        proofs = []
        editor = self.start(scenes.SandboxScene(self.game, 1, self._back(), on_win=lambda *p: proofs.append(p)))
        self._play_solution(editor)
        self.assertEqual((editor.world.state, proofs), ("won", []))

    def test_races_and_autoplay_ignore_tools(self):
        self._tools("double_jump", "dash")
        self.assertEqual(self.scenes.RaceScene(self.game, 1).world.tools, frozenset())
        demo = self.scenes.GameScene(self.game, 1, demo=ghosts.load(1, "normal")["actions"])
        self.assertEqual(demo.world.tools, frozenset())

    def test_the_dash_key_is_only_read_with_the_tool_on(self):
        for tools, dashed in (((), False), (("dash",), True)):
            self._tools(*tools)
            scene = self.start(self.scenes.GameScene(self.game, 1))
            self.play(lambda: False, 40)                                       # past the intro freeze
            self.game.controls.dash_edge = True
            self.play(lambda: False, 1)
            self.game.controls.dash_edge = False
            self.play(lambda: False, 3)
            self.assertEqual(sum(ghosts.unpack(v)[3] for v in scene.run), int(dashed))
            self.assertEqual(ghosts.encode(scene.run)[:2], "2:" if dashed else "1:")

    def test_a_clip_recorded_with_tools_replays_to_the_same_end(self):
        self._tools("double_jump", "dash")
        scene = self.start(self.scenes.GameScene(self.game, 1))
        keys = self.game.controls
        keys.move = 1

        def hop_and_dash(frame):
            hopping = frame < 120                                              # then stop trying, and die
            keys.jump = hopping and frame % 40 < 15
            keys.jump_edge = hopping and frame % 40 in (0, 22)                 # the second is the mid-air one
            keys.dash_edge = frame % 40 == 30

        self.play(lambda: scene.world.state == "dead", 3000, hop_and_dash)
        end = (scene.world.state, scene.world.time)
        self.assertEqual(end[0], "dead")
        clip = self.game.save.data["gallery"][0]
        self.assertEqual((clip["tools"], clip["code"][:2]), (["dash", "double_jump"], "2:"))
        self.assertEqual(ghosts.verify(scene.defn, "normal", clip["code"], clip["spawn"], clip["tools"]), end)
        for partial in ((), ("dash",), ("double_jump",)):                      # each of them matters
            self.assertNotEqual(ghosts.verify(scene.defn, "normal", clip["code"], clip["spawn"], partial), end)
        self.game.save.set_setting("tools", [])                                # yours now don't matter
        shared = packs.read_run_code(packs.run_code(1, "normal", clip["spawn"], clip["code"], clip["tools"]))
        keys.move, keys.jump, keys.jump_edge, keys.dash_edge = 0, False, False, False
        for watched in (clip, shared):
            replay = self.start(self.scenes.SandboxScene(self.game, 1, self._back(), clip=watched))
            self.play(lambda: replay.world.state != "play", 3000)
            self.assertEqual((replay.world.state, replay.world.time), end)
        try:
            import PIL  # noqa: F401
        except ImportError:
            return
        import gallery
        worlds, real = [], gallery.World
        gallery.World = lambda *a, **k: worlds.append(real(*a, **k)) or worlds[-1]
        try:
            gallery.export_gif(scene.defn, clip, os.path.join(tempfile.mkdtemp(), "death.gif"))
        finally:
            gallery.World = real
        self.assertEqual((worlds[0].state, worlds[0].time), end)

    def test_the_tools_page_locks_toggles_and_leaves(self):
        save = self.game.save
        page = self.start(self.scenes.SkinsScene(self.game))
        real, self.game.controls = self.game.controls, Controls()
        try:
            def tap(kind, **event):
                self.game.controls.begin_frame()
                self.game.controls.process_event(pygame.event.Event(kind, **event))
                self.game.scenes.update(1 / 60, [pygame.event.Event(kind, **event)])
                self.game.scenes.draw(self.game.screen)

            tap(pygame.JOYBUTTONDOWN, button=4)                                # LB: one page back is TOOLS
            self.assertEqual(page.page, "tools")
            tap(pygame.KEYDOWN, key=pygame.K_RETURN)                           # locked
            self.assertEqual(save.settings["tools"], [])
            self.assertIn("ENDURANCE", page.note[0])
            save.data["achievements"]["climb_done"] = True
            tap(pygame.KEYDOWN, key=pygame.K_DOWN)
            tap(pygame.JOYBUTTONDOWN, button=0)                                # A: dash on
            self.assertEqual(save.settings["tools"], ["dash"])
            tap(pygame.KEYDOWN, key=pygame.K_RETURN)
            self.assertEqual(save.settings["tools"], [])
            tap(pygame.KEYDOWN, key=pygame.K_TAB)
            self.assertEqual(page.page, "skins")
            tap(pygame.KEYDOWN, key=pygame.K_TAB)
            tap(pygame.KEYDOWN, key=pygame.K_TAB)
            self.assertEqual(page.page, "tools")
            tap(pygame.JOYBUTTONDOWN, button=1)                                # B: out
            self.assertIsInstance(self.game.scenes.pending or self.game.scenes.top, self.scenes.TitleScene)
        finally:
            self.game.controls = real

    # ------------------------------------------------------------ phase 7: act finales
    def _click_card(self, page, index):
        page.update(1 / 60, [pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=page._layout()[index].center)])

    def test_the_finale_screen_locks_and_plays(self):
        play = self.start(self.scenes.PlayScene(self.game))
        self.assertEqual(len(play.menu.items), 10)
        self.play(lambda: False, 3)
        rows = [it.rect for it in play.menu.items]                             # between the title and the footer
        self.assertTrue(rows[0].top > 180 and rows[-1].bottom < 640, (rows[0], rows[-1]))
        page = self.start(self.scenes.FinaleScene(self.game))
        self.play(lambda: False, 3)                                            # draws the locks
        self._click_card(page, 0)
        self.assertIsNone(self.game.scenes.pending)                            # locked: a bump, and nowhere to go
        self.game.save.level_stats(10)["completed"] = True                     # Act I's last level, this difficulty
        page = self.start(self.scenes.FinaleScene(self.game))
        self.assertEqual([page._unlocked(f) for f in page.finales], [True, False, False])
        self.game.save.set_difficulty("brutal")
        self.assertFalse(page._unlocked(page.finales[0]))                      # Normal clears don't open Brutal's
        self.game.save.set_difficulty("normal")
        self.play(lambda: False, 3)
        self._click_card(page, 0)
        run = self.game.scenes.pending
        self.assertIsInstance(run, self.scenes.SandboxScene)
        self.assertEqual((run.number, run.tag, run.difficulty), (101, "FINALE", "normal"))
        self.assertIsInstance(run.back(), self.scenes.FinaleScene)
        self.game.scenes.pending, self.game.scenes.fade_dir = None, 0
        self.start(run)
        self.play(lambda: False, 3)                                            # the countdown draws

    def test_a_finale_win_keeps_only_its_best(self):
        save = self.game.save
        modes = json.dumps(save.data["modes"], sort_keys=True)
        scene = self.start(self.scenes.SandboxScene(self.game, 101, self._back(), defn=campaign.find(101)))
        self.die(scene, "time")                                                # the clock got you: nothing written
        self.assertEqual(scene.world.death_cause, "time")
        scene.world.respawn()
        self._play_solution(scene, 101)
        seconds, new = scene.complete_data["finale_best"]
        self.assertTrue(new)
        self.assertEqual(save.finale_best(101), round(seconds, 3))
        self.assertEqual(scene._records_line(scene.complete_data),
                         (f"FINALE BEST {format_time(seconds)}  NEW BEST", True))
        self.assertEqual(json.dumps(save.data["modes"], sort_keys=True), modes)   # the campaign never hears of it
        self.assertEqual((save.data["total_deaths"], save.data["gallery"], save.spite), (0, [], 0))
        save.data["finales"]["normal"]["101"] = 1.0                            # a better one already
        slower = self.start(self.scenes.SandboxScene(self.game, 101, self._back(), defn=campaign.find(101)))
        self._play_solution(slower, 101)                                       # BEST is the best, not this run
        self.assertEqual(slower._records_line(slower.complete_data), (f"FINALE BEST {format_time(1.0)}", False))


if __name__ == "__main__":
    unittest.main()
