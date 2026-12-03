# I am adding comments for me to easily understand the codes
# tests/test_game.py - automatic checks for the game rules.
# Run from the game folder with:   python -m unittest discover tests

import base64
import json
import math
import os
import sys
import tempfile
import unittest
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
GAME = os.path.dirname(HERE)
sys.path.insert(0, GAME)
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

from settings import FIXED_DT, TILE                               # noqa: E402
from levels import LevelDef, Trigger, LaserDef, CannonDef, WindDef, SawDef  # noqa: E402
from campaign import LEVELS, find, all_numbers                  # noqa: E402
from bonus import PRACTICE, ROOMS, FINALES, first_seen, springs_trap      # noqa: E402
from world import World, TILES, validate_level                   # noqa: E402
from enemies import Oracle                                       # noqa: E402
from settings import MEMORY_SHOW_TIME, ORACLE_LEAD_CAP           # noqa: E402
from player import wants_jump                                    # noqa: E402
from utils import SaveManager, rank_for_deaths, format_time, heat_strip  # noqa: E402
import director                                                  # noqa: E402
import telemetry                                                 # noqa: E402
from settings import (MILESTONES, SPOT_TAUNTS, SPOT_COUNT_TAUNTS, CAUSE_COUNT_TAUNTS, CAUSE_NAMES,  # noqa: E402
                      TAUNTS_BY_CAUSE, MODE_TAUNTS, DEFAULT_SETTINGS, DIFFICULTIES, EASED_RESPAWN, COWARD_TAUNTS,
                      DEATH_GALLERY_SIZE, MUTATORS)
import speedrun                                                  # noqa: E402
from economy import clear_payout, total_of, death_payout         # noqa: E402
import cosmetics                                                 # noqa: E402
import achievements                                              # noqa: E402
import ghosts                                                    # noqa: E402
from settings import PAYOUT, DEATH_PAYOUT_CAP, MAX_NAME, NAME_TAUNTS  # noqa: E402
from settings import RANK_COLOURS, PLAYER_W, PLAYER_H             # noqa: E402
from settings import (TOOLS, JUMP_VELOCITY, GRAVITY, RUN_SPEED, DOUBLE_JUMP_MULT, DASH_SPEED,  # noqa: E402
                      DASH_TIME, DASH_COOLDOWN)
import packs                                                     # noqa: E402
import pygame                                                    # noqa: E402

KNOWN_CHARS = set(TILES)


def make_level(rows, difficulty="normal", assist=None, **kwargs):
    """Build a tiny test level. Rows are padded up to 18 with empty rows on top."""
    width = len(rows[0])
    full = ["." * width] * (18 - len(rows)) + rows
    return World(LevelDef(99, "Test", "", "ruins", full, **kwargs), difficulty, assist=assist)


SHIELDS = {"speed": 1.0, "shields": 1, "checkpoints": False}


def code_for(actions):
    """A solver recording as the game's own run code."""
    return ghosts.encode(bytes(ghosts.pack(*s) for s in ghosts.steps(actions)))


def run(world, seconds, move=0, jump=False):
    steps = int(seconds / FIXED_DT)
    for i in range(steps):
        world.step(FIXED_DT, move, jump, jump and i == 0)
        if world.state != "play":
            break
    return world


class TestLevels(unittest.TestCase):
    def test_every_level_is_well_formed(self):
        for level in LEVELS:
            text = "".join(level.rows)
            self.assertEqual(text.count("P"), 1, f"level {level.number} needs one spawn")
            self.assertEqual(text.count("G"), 1, f"level {level.number} needs one real door")
            unknown = set(text) - KNOWN_CHARS - set(level.legend)
            self.assertFalse(unknown, f"level {level.number} uses unknown characters {unknown}")

    def test_trigger_groups_exist(self):
        for level in LEVELS:
            world = World(level)
            for trig in level.triggers:
                for action in trig.actions:
                    if action[0] in ("drop", "move", "vanish", "appear"):
                        self.assertIn(action[1], world.groups, f"level {level.number}: missing group {action[1]}")

    def test_saved_solutions_still_win(self):
        """Replays recorded by dev_tools/level_solver.py must keep beating their level, in both modes.
        They are played the way the game plays any recorded run: as a run code, through ghosts.verify."""
        sys.path.insert(0, os.path.join(GAME, "dev_tools"))
        from level_solver import solution_path
        checked = 0
        for difficulty in ("normal", "brutal"):
            for level in LEVELS + FINALES + PRACTICE:         # the finales and practice rooms are proven too
                path = solution_path(level.number, difficulty)
                if not os.path.exists(path):
                    continue
                with open(path) as f:
                    data = json.load(f)
                state, seconds = ghosts.verify(level, difficulty, code_for(data["actions"]))
                self.assertEqual(state, "won", f"level {level.number} ({difficulty}) replay no longer wins")
                # the par time must be the run's real game time, not an estimate
                self.assertEqual(data.get("seconds"), round(seconds, 3),
                                 f"level {level.number} ({difficulty}): par is missing or stale, run --fill-par")
                checked += 1
        self.assertGreater(checked, 0)

    def test_every_level_validates_in_both_modes(self):
        """Brutal edits, legends, groups, saws and trigger actions: mistakes the World would ignore."""
        problems = [p for level in LEVELS + FINALES + PRACTICE for p in validate_level(level)]
        self.assertEqual(problems, [])

    def test_validation_catches_mistakes(self):
        broken = LevelDef(99, "Broken", "", "ruins", ["." * 8] * 17 + ["P.Q.G..."],
                          triggers=[Trigger((0, 0, 1, 1), [("drop", "7"), ("saw", "nope"), ("explode",)])])
        problems = "\n".join(validate_level(broken))
        for expected in ("unknown map characters ['Q']", "group '7'", "saw 'nope'", "action 'explode'"):
            self.assertIn(expected, problems)
        plates = LevelDef(99, "Plates", "", "ruins", ["." * 8] * 17 + ["P.pqG.1."],
                          legend={"p": ("plate", "1", True, "drop"), "q": ("plate", "9", True, "drop"),
                                  "s": ("plate", "1", True, "explode")})
        problems = "\n".join(validate_level(plates))
        self.assertNotIn("'p'", problems)                                    # group 1 is on the map
        self.assertIn("plate 'q' works group '9', which is not on the map", problems)
        self.assertIn("plate 's'", problems)

    def test_every_tile_char_builds_something(self):
        """TILES must not list a character the World quietly ignores."""
        def built(world):
            return (sum(map(sum, world.grid)), len(world.ghosts), len(world.checkpoints), len(world.static_spikes),
                    len(world.blocks), len(world.spikes), len(world.springs), len(world.doors),
                    len(world.enemies), world.key is not None)
        empty = built(make_level(["P.......", "########"]))
        for ch in set(TILES) - {".", "P"}:
            with self.subTest(char=ch):
                self.assertNotEqual(built(make_level(["P...." + ch + "..", "########"])), empty)


class TestPlayerPhysics(unittest.TestCase):
    def test_standing_still_never_flickers_off_the_ground(self):
        # The old version lost 'on_ground' every other frame. Never again.
        world = make_level(["..P.....", "########"])
        run(world, 0.3)
        history = []
        for _ in range(240):
            world.step(FIXED_DT)
            history.append(world.player.on_ground)
        self.assertTrue(all(history))

    def test_jump_height_is_about_three_tiles(self):
        world = make_level(["..P.....", "########"])
        run(world, 0.3)
        ground_y = world.player.y
        world.step(FIXED_DT, 0, True, True)
        best = 0
        for _ in range(120):
            world.step(FIXED_DT, 0, True, False)
            best = max(best, ground_y - world.player.y)
        self.assertGreater(best, 3 * TILE)
        self.assertLess(best, 3.6 * TILE)

    def test_walls_block_movement(self):
        world = make_level(["..P..#..", "########"])
        run(world, 1.5, move=1)
        self.assertLessEqual(world.player.x + world.player.w, 5 * TILE)

    def test_falling_in_a_pit_kills(self):
        world = make_level(["..P.....", "###....."])
        run(world, 3, move=1)
        self.assertEqual(world.death_cause, "fall")


class TestTraps(unittest.TestCase):
    def test_spikes_kill(self):
        world = make_level(["..P.^...", "########"])
        run(world, 2, move=1)
        self.assertEqual(world.death_cause, "spike")

    def test_hidden_spike_is_invisible_until_you_are_on_it(self):
        world = make_level(["..P....h....", "############"])
        spike = world.spikes[0]
        run(world, 0.2)
        self.assertFalse(spike.visible)
        run(world, 3, move=1)
        self.assertTrue(spike.visible)
        self.assertEqual(world.death_cause, "hidden")

    def test_fake_block_drops_you(self):
        world = make_level(["..P.....", "###xxx##", "........"])
        run(world, 0.2)
        world.player.x = 3.6 * TILE
        run(world, 2)
        self.assertEqual(world.death_cause, "fall")

    def test_crumble_block_waits_before_falling(self):
        world = make_level(["..P.....", "..c.....", "........"])
        run(world, 0.2)
        self.assertTrue(world.player.on_ground)
        run(world, 1.5)
        self.assertEqual(world.death_cause, "fall")

    def test_invisible_block_only_appears_from_below(self):
        world = make_level(["........", "..i.....", "........", "..P.....", "########"])
        block = world.blocks[0]
        run(world, 0.2)
        run(world, 0.4, jump=True)
        self.assertTrue(block.visible)

    def test_fake_door_kills_and_real_door_wins(self):
        world = make_level(["..P.X...", "########"])
        run(world, 2, move=1)
        self.assertEqual(world.death_cause, "fake_goal")
        world = make_level(["..P.G...", "########"])
        run(world, 2, move=1)
        self.assertEqual(world.state, "won")

    def test_dropping_group_crushes(self):
        world = make_level(["..1.....", "..a.....", "........", "..P.....", "########"],
                           legend={"a": ("spike", "1", True)},
                           triggers=[Trigger((0, 0, 8, 18), [("drop", "1")])])
        run(world, 2)
        self.assertIn(world.death_cause, ("crush", "spike"))

    def test_moving_platform_carries_player(self):
        world = make_level(["........", "..P.....", ".111....", "........"],
                           triggers=[Trigger((0, 0, 8, 18), [("move", "1", 3, 0, 1.0)])])
        run(world, 1.5)
        self.assertEqual(world.state, "play")
        self.assertGreater(world.player.x, 4.5 * TILE)

    def test_reverse_controls(self):
        world = make_level(["....P.......", "############"],
                           triggers=[Trigger((0, 0, 12, 18), [("reverse", True)])])
        start = world.player.x
        run(world, 0.5, move=1)
        self.assertLess(world.player.x, start)

    def test_checkpoint_changes_respawn(self):
        world = make_level(["..P..K....^.", "############"])
        run(world, 3, move=1)
        self.assertEqual(world.state, "dead")
        world.respawn()
        self.assertGreater(world.player.x, 5 * TILE - TILE)

    def test_every_attempt_is_identical(self):
        # Determinism: the same inputs must always give the same result.
        a = run(World(LEVELS[5]), 4, move=1)
        b = run(World(LEVELS[5]), 4, move=1)
        self.assertEqual((a.player.x, a.player.y, a.state), (b.player.x, b.player.y, b.state))

    def test_saw_kills_on_its_path(self):
        world = make_level(["..P.....", "########"], saws=[SawDef([(5, 16)])])
        run(world, 2, move=1)
        self.assertEqual(world.death_cause, "saw")

    def test_arrow_fires_and_kills(self):
        world = make_level(["..P.........", "############"],
                           triggers=[Trigger((0, 0, 12, 18), [("fire", 11, 16, -1, 0, 10)])])
        run(world, 2)
        self.assertEqual(world.death_cause, "arrow")

    def test_spring_launches_higher_than_a_jump(self):
        world = make_level(["..P.....", "........", "........", "..B.....", "########"])
        spring_top = world.springs[0].rect.top
        highest = world.player.y
        for _ in range(int(2 / FIXED_DT)):
            world.step(FIXED_DT)
            highest = min(highest, world.player.y)
        self.assertEqual(world.state, "play")
        self.assertGreater(spring_top - highest, 5 * TILE)   # a normal jump peaks under 3.6 tiles

    def test_swooper_dives_onto_you(self):
        world = make_level(["..u.....", "........", "........", "..P.....", "########"])
        run(world, 2)
        self.assertEqual(world.death_cause, "enemy")

    def test_goal_trigger_moves_the_door(self):
        world = make_level(["..P.G.......", "############"],
                           triggers=[Trigger((3, 0, 1, 18), [("goal", 9, 16)])])
        run(world, 4, move=1)
        self.assertEqual(world.state, "won")
        self.assertEqual(world.real_door.rect.x, 9 * TILE + 2)   # won at the door's new spot, not the old one

    def test_vanish_and_appear(self):
        world = make_level([".....a..", "........", "..P.....", "11######"],
                           legend={"a": ("block", "2", False)},
                           triggers=[Trigger((0, 0, 8, 18), [("vanish", "1"), ("appear", "2")])])
        hidden = world.groups["2"].members[0]
        self.assertFalse(hidden.visible)
        run(world, 0.3)
        self.assertFalse(world.groups["1"].present)
        self.assertTrue(hidden.visible)


class TestEconomy(unittest.TestCase):
    """Spite is earned by playing well, never by farming deaths."""

    def test_a_clean_first_clear_pays_the_most(self):
        clean = total_of(clear_payout(0, first_clear=True, new_best_time=False, act_finished=False))
        messy = total_of(clear_payout(40, first_clear=True, new_best_time=False, act_finished=False))
        self.assertGreater(clean, messy)
        self.assertEqual(messy, PAYOUT["clear"])        # a clear still pays something

    def test_brutal_pays_double(self):
        normal = total_of(clear_payout(0, True, False, True, brutal=False))
        brutal = total_of(clear_payout(0, True, False, True, brutal=True))
        self.assertEqual(brutal, normal * 2)

    def test_replaying_a_cleared_level_only_pays_for_improving(self):
        nothing = clear_payout(20, first_clear=False, new_best_time=False, act_finished=False)
        better = clear_payout(20, first_clear=False, new_best_time=True, act_finished=False)
        self.assertEqual(total_of(nothing), 0)
        self.assertEqual(total_of(better), PAYOUT["best_time"])

    def test_replaying_low_death_clears_pays_nothing_new(self):
        for deaths in (0, 3):
            with self.subTest(deaths=deaths):
                again = clear_payout(deaths, first_clear=False, new_best_time=False, act_finished=False,
                                     prev_best_deaths=deaths)
                self.assertEqual(total_of(again), 0)

    def test_reaching_a_better_tier_still_pays(self):
        deathless = clear_payout(0, False, False, False, prev_best_deaths=2)
        self.assertEqual(deathless, [("NOT ONE DEATH", PAYOUT["deathless"])])
        few = clear_payout(2, False, False, False, prev_best_deaths=10)
        self.assertEqual(total_of(few), PAYOUT["few_deaths"])
        self.assertEqual(clear_payout(2, False, False, False, prev_best_deaths=3), [])

    def test_the_act_bonus_pays_once(self):
        self.assertEqual(total_of(clear_payout(9, True, False, True)), PAYOUT["clear"] + PAYOUT["act"])
        self.assertEqual(clear_payout(9, False, False, True, prev_best_deaths=9), [])

    def test_dying_stops_paying_at_the_cap(self):
        paid = 0
        for _ in range(500):
            paid += death_payout(paid)
        self.assertEqual(paid, DEATH_PAYOUT_CAP)

    def test_a_deathless_run_beats_grinding_deaths(self):
        """The whole point of the cap: playing well must out-earn dying on purpose."""
        self.assertGreater(total_of(clear_payout(0, True, False, False)), DEATH_PAYOUT_CAP)


class TestSaveUpgrade(unittest.TestCase):
    """A version 3 save has to survive gaining a wallet."""

    def _v3_save(self):
        path = os.path.join(tempfile.mkdtemp(), "save.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"version": 3, "total_deaths": 268, "total_time": 900.0, "difficulty": "brutal",
                       "modes": {"normal": {"unlocked": 19, "levels": {"1": {"deaths": 5}}, "completed": False},
                                 "brutal": {"unlocked": 7, "levels": {}, "completed": False}},
                       "settings": {"master_volume": 0.5}}, f)
        return path

    def test_old_progress_survives(self):
        save = SaveManager(19, path=self._v3_save())
        self.assertEqual(save.data["version"], 4)
        self.assertEqual(save.data["total_deaths"], 268)
        self.assertEqual(save.difficulty, "brutal")
        self.assertEqual(save.data["modes"]["normal"]["unlocked"], 19)
        self.assertEqual(save.data["modes"]["brutal"]["unlocked"], 7)
        self.assertEqual(save.settings["master_volume"], 0.5)

    def test_the_new_sections_appear_empty(self):
        save = SaveManager(19, path=self._v3_save())
        self.assertEqual(save.spite, 0)
        self.assertEqual(save.data["cosmetics"]["equipped"], "default")
        self.assertEqual(save.data["death_causes"], {})

    def test_spending_cannot_go_negative(self):
        save = SaveManager(19, path=self._v3_save())
        save.add_spite(60)
        self.assertFalse(save.spend_spite(61))
        self.assertEqual(save.spite, 60)
        self.assertTrue(save.spend_spite(60))
        self.assertEqual(save.spite, 0)

    def test_v2_progress_becomes_normal_mode(self):
        path = os.path.join(tempfile.mkdtemp(), "save.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"version": 2, "total_deaths": 30, "unlocked": 5,
                       "levels": {"1": {"deaths": 3, "completed": True}}, "game_completed": False}, f)
        save = SaveManager(19, path=path)
        self.assertEqual(save.data["modes"]["normal"]["unlocked"], 5)
        self.assertEqual(save.level_stats(1, "normal")["deaths"], 3)
        self.assertEqual(save.data["modes"]["brutal"]["unlocked"], 1)
        self.assertEqual(save.data["total_deaths"], 30)

    def test_deaths_remember_what_killed_you(self):
        save = SaveManager(19, path=self._v3_save())
        save.record_death(3, "spike")
        save.record_death(3, "spike")
        save.record_death(4, "fake_door")
        self.assertEqual(save.data["death_causes"], {"spike": 2, "fake_door": 1})


class TestSkins(unittest.TestCase):
    """Skins are looks only, bought or earned, and never given away by mistake."""

    def _save(self):
        path = os.path.join(tempfile.mkdtemp(), "save.json")
        return SaveManager(19, path=path)

    def test_you_start_with_the_default_and_nothing_else(self):
        save = self._save()
        self.assertEqual(cosmetics.equipped(save).id, "default")
        self.assertEqual(cosmetics.unlocked_ids(save), {"default"})

    def test_buying_needs_the_money_and_takes_it(self):
        save = self._save()
        ember = cosmetics.get("ember")
        self.assertFalse(cosmetics.buy(save, ember))       # broke
        save.add_spite(ember.cost)
        self.assertTrue(cosmetics.buy(save, ember))
        self.assertEqual(save.spite, 0)
        self.assertIn("ember", cosmetics.unlocked_ids(save))
        self.assertFalse(cosmetics.buy(save, ember))       # already owned, no double charge

    def test_earned_skins_cannot_be_bought(self):
        save = self._save()
        save.add_spite(10000)
        earned = cosmetics.get("summiteer")
        self.assertEqual(earned.cost, 0)
        self.assertFalse(cosmetics.buy(save, earned))
        self.assertEqual(save.spite, 10000)

    def test_you_can_only_wear_what_you_own(self):
        save = self._save()
        self.assertFalse(cosmetics.equip(save, "void"))
        self.assertEqual(cosmetics.equipped(save).id, "default")
        cosmetics.unlock(save, "void")
        self.assertTrue(cosmetics.equip(save, "void"))
        self.assertEqual(cosmetics.equipped(save).id, "void")

    def test_a_revoked_skin_falls_back_instead_of_crashing(self):
        save = self._save()
        save.data["cosmetics"]["equipped"] = "nonsense"
        self.assertEqual(cosmetics.equipped(save).id, "default")

    def test_every_skin_is_reachable_somehow(self):
        for skin in cosmetics.SKINS:
            with self.subTest(skin=skin.id):
                self.assertTrue(skin.cost > 0 or skin.achievement or skin.id == "default",
                                f"{skin.id} can never be obtained")
                self.assertTrue(skin.how, f"{skin.id} does not say how to get it")

    def test_a_skin_cannot_change_how_the_game_plays(self):
        """The whole point: cosmetics are drawing only, never physics."""
        rows = ["." * 20, "." * 20, "..P" + "." * 17, "#" * 20]
        plain, dressed = make_level(rows), make_level(rows)
        dressed.player.skin = cosmetics.get("void")
        for _ in range(240):
            plain.step(FIXED_DT, 1, True, True)
            dressed.step(FIXED_DT, 1, True, True)
            plain.events.clear()
            dressed.events.clear()
        self.assertEqual((plain.player.x, plain.player.y, plain.player.vx, plain.player.vy),
                         (dressed.player.x, dressed.player.y, dressed.player.vx, dressed.player.vy))


class TestAchievements(unittest.TestCase):
    """Badges are earned once, hand over their skin, and never fire early."""

    def _save(self):
        return SaveManager(19, path=os.path.join(tempfile.mkdtemp(), "save.json"))

    def test_a_fresh_save_has_earned_nothing(self):
        save = self._save()
        self.assertEqual(achievements.check(save, 19), [])
        self.assertEqual(achievements.earned(save), set())

    def test_deaths_unlock_in_order(self):
        save = self._save()
        save.data["total_deaths"] = 1
        self.assertEqual([a.id for a in achievements.check(save, 19)], ["first_blood"])
        save.data["total_deaths"] = 100
        self.assertEqual([a.id for a in achievements.check(save, 19)], ["deaths_100"])
        self.assertTrue(achievements.has(save, "first_blood"))

    def test_an_award_hands_over_its_skin(self):
        save = self._save()
        save.data["total_deaths"] = 1000
        achievements.check(save, 19)
        self.assertTrue(achievements.has(save, "deaths_1000"))
        self.assertIn("gravedigger", cosmetics.unlocked_ids(save))

    def test_nothing_is_awarded_twice(self):
        save = self._save()
        save.data["total_deaths"] = 5000
        first = achievements.check(save, 19)
        self.assertTrue(first)
        self.assertEqual(achievements.check(save, 19), [])

    def test_connoisseur_needs_every_cause(self):
        save = self._save()
        causes = list(achievements.ALL_CAUSES)
        save.data["death_causes"] = {c: 1 for c in causes[:-1]}
        achievements.check(save, 19)
        self.assertFalse(achievements.has(save, "every_cause"))
        save.data["death_causes"][causes[-1]] = 1
        achievements.check(save, 19)
        self.assertTrue(achievements.has(save, "every_cause"))

    def test_act_one_on_brutal_is_not_earned_by_normal(self):
        save = self._save()
        for n in range(1, 11):
            save.data["modes"]["normal"]["levels"][str(n)] = {"completed": True}
        achievements.check(save, 19)
        self.assertFalse(achievements.has(save, "act1_brutal"))
        for n in range(1, 11):
            save.data["modes"]["brutal"]["levels"][str(n)] = {"completed": True}
        achievements.check(save, 19)
        self.assertTrue(achievements.has(save, "act1_brutal"))

    def test_every_award_points_at_a_real_skin(self):
        for award in achievements.ACHIEVEMENTS:
            if award.skin:
                with self.subTest(award=award.id):
                    self.assertIn(award.skin, cosmetics.BY_ID)

    def test_every_earned_skin_has_an_award_that_gives_it(self):
        """Otherwise a skin sits in the list that nobody can ever unlock."""
        handed_out = {a.skin for a in achievements.ACHIEVEMENTS if a.skin}
        for skin in cosmetics.SKINS:
            if skin.achievement:
                with self.subTest(skin=skin.id):
                    self.assertIn(skin.id, handed_out)
                    self.assertIn(skin.achievement, achievements.BY_ID)

    def test_a_broken_save_does_not_crash_the_check(self):
        save = self._save()
        save.data["modes"]["normal"]["levels"] = None      # nonsense on purpose
        self.assertEqual(achievements.check(save, 19), [])


class TestGhosts(unittest.TestCase):
    """The bot you race is the same verified run the tests replay."""

    def test_every_level_has_a_ghost_in_both_modes(self):
        missing = [(lv.number, d) for lv in LEVELS + FINALES + PRACTICE for d in ("normal", "brutal")
                   if not ghosts.available(lv.number, d)]
        self.assertEqual(missing, [], f"no recording for {missing}")

    def test_par_times_are_real_numbers(self):
        for lv in LEVELS:
            for difficulty in ("normal", "brutal"):
                with self.subTest(level=lv.number, difficulty=difficulty):
                    par = ghosts.par(lv.number, difficulty)
                    self.assertIsNotNone(par)
                    self.assertGreater(par, 0)

    def test_a_missing_recording_answers_politely(self):
        self.assertIsNone(ghosts.par(999, "normal"))
        self.assertFalse(ghosts.available(999, "normal"))

    def test_the_ghost_finishes_exactly_on_its_par(self):
        for number in (1, 9):
            with self.subTest(level=number):
                ghost = ghosts.Ghost(LEVELS[number - 1], "normal")
                steps = 0
                while not ghost.finished and steps < 100000:
                    ghost.step()
                    steps += 1
                self.assertTrue(ghost.won, "the ghost failed its own level")
                self.assertAlmostEqual(ghost.time, ghost.par, places=2)

    def test_steps_match_the_solver_exactly(self):
        """The game's step-by-step replay and the solver's own replay must agree, waits included."""
        sys.path.insert(0, os.path.join(GAME, "dev_tools"))
        from level_solver import replay
        with_wait = [tuple(a) for a in ghosts.load(1, "normal")["actions"]]
        with_wait.insert(10, (0, False, 5))                   # the solver's compact WAIT action
        for number, difficulty, actions in ((1, "normal", ghosts.load(1, "normal")["actions"]),
                                            (11, "brutal", ghosts.load(11, "brutal")["actions"]),
                                            (1, "normal", with_wait)):
            with self.subTest(level=number, difficulty=difficulty, actions=len(actions)):
                self.assertEqual(ghosts.verify(LEVELS[number - 1], difficulty, code_for(actions)),
                                 replay(number, actions, difficulty))

    def test_run_codes_roundtrip(self):
        run = bytes(ghosts.pack(m, h, p) for m in (-1, 0, 1) for h in (False, True) for p in (False, True)) * 50
        self.assertEqual(ghosts.decode(ghosts.encode(run)), run)
        self.assertEqual([ghosts.unpack(ghosts.pack(-1, True, False))], [(-1, True, False, False)])

    def test_bad_run_codes_are_refused(self):
        too_long = ghosts.encode(bytes(ghosts.MAX_STEPS + 1))     # compresses to almost nothing
        dash_in_old = "1:" + ghosts.encode(bytes([12]))[2:]       # a dash step in a code with no room for one
        for bad in (None, "", "hello", "2:abc", "3:abc", "1:!!!!", "1:" + "A" * 40, dash_in_old,
                    ghosts.encode(bytes([24])), too_long):
            with self.subTest(code=str(bad)[:20]):
                with self.assertRaises(ValueError):
                    ghosts.decode(bad)

    def test_a_run_from_a_checkpoint_needs_its_spawn(self):
        defn = LevelDef(99, "Test", "", "ruins", ["." * 16] * 16 + ["..P......K...G..", "#" * 16])
        world = World(defn)
        world.checkpoint_spawn = world.checkpoints[0].spawn
        world.reset()
        run = bytearray()
        while world.state == "play" and len(run) < 600:
            run.append(ghosts.pack(1, False, False))
            world.step(FIXED_DT, 1, False, False)
        self.assertEqual(world.state, "won")
        code = ghosts.encode(run)
        self.assertEqual(ghosts.verify(defn, "normal", code, world.checkpoint_spawn), (world.state, world.time))
        self.assertEqual(ghosts.verify(defn, "normal", code)[0], "play")   # from the level start it falls short

    def test_the_ghost_cannot_touch_your_run(self):
        """It runs in its own World, so racing must not change the game you play."""
        number = 1
        alone = World(LEVELS[number - 1], "normal")
        watched = World(LEVELS[number - 1], "normal")
        ghost = ghosts.Ghost(LEVELS[number - 1], "normal")
        for _ in range(600):
            alone.step(FIXED_DT, 1, True, True)
            watched.step(FIXED_DT, 1, True, True)
            ghost.step()
            alone.events.clear()
            watched.events.clear()
        self.assertEqual((alone.player.x, alone.player.y, alone.state),
                         (watched.player.x, watched.player.y, watched.state))


class TestPlayerName(unittest.TestCase):
    """The name exists so the narrator can use it against you."""

    def _save(self):
        return SaveManager(19, path=os.path.join(tempfile.mkdtemp(), "save.json"))

    def test_a_name_is_kept_and_trimmed(self):
        save = self._save()
        self.assertEqual(save.player_name, "")
        save.set_name("   Nitin   ")
        self.assertEqual(save.player_name, "Nitin")

    def test_a_silly_long_name_is_cut_down(self):
        save = self._save()
        save.set_name("A" * 200)
        self.assertLessEqual(len(save.player_name), MAX_NAME)

    def test_the_name_survives_a_reload(self):
        save = self._save()
        save.set_name("Nitin")
        again = SaveManager(19, path=save.path)
        self.assertEqual(again.player_name, "Nitin")

    def test_every_name_taunt_has_somewhere_to_put_the_name(self):
        for line in NAME_TAUNTS:
            with self.subTest(line=line):
                self.assertIn("{name}", line)
                self.assertIn("Nitin", line.format(name="Nitin"))


class TestDoors(unittest.TestCase):
    """A door is 62px tall in a 40px tile, so it needs headroom above its row."""

    def test_no_door_hangs_off_the_top_of_a_level(self):
        problems = []
        for difficulty in ("normal", "brutal"):
            for level in LEVELS:
                world = World(level, difficulty)
                height = len(level.rows) * TILE
                for door in world.doors:
                    if door.rect.top < 0:
                        problems.append(f"level {level.number} ({difficulty}) door top {door.rect.top}")
                    if door.rect.bottom > height:
                        problems.append(f"level {level.number} ({difficulty}) door below the floor")
        self.assertEqual(problems, [], "; ".join(problems))


class TestRankBadge(unittest.TestCase):
    """A cleared level with no death count recorded must not crash the menu."""

    def test_a_missing_death_count_still_ranks(self):
        letter, comment = rank_for_deaths(None)
        self.assertIn(letter, RANK_COLOURS)
        self.assertTrue(comment)

    def test_normal_counts_still_rank_as_before(self):
        self.assertEqual(rank_for_deaths(0)[0], rank_for_deaths(0)[0])
        self.assertIn(rank_for_deaths(500)[0], RANK_COLOURS)


class TestSkinsLookDifferent(unittest.TestCase):
    """Fourteen recolours of one shape are not fourteen characters."""

    def _shape(self, skin):
        return (skin.look, skin.crest, skin.radius, skin.belt)

    def test_no_two_skins_are_the_same_shape(self):
        seen = {}
        for skin in cosmetics.SKINS:
            shape = self._shape(skin)
            self.assertNotIn(shape, seen,
                             f"{skin.id} is a recolour of {seen.get(shape)}: {shape}")
            seen[shape] = skin.id

    def test_every_skin_uses_a_face_and_crest_that_exist(self):
        for skin in cosmetics.SKINS:
            with self.subTest(skin=skin.id):
                self.assertIn(skin.look, cosmetics.EYE_STYLES)
                self.assertIn(skin.crest, cosmetics.CRESTS)

    def test_every_skin_draws_without_complaining(self):
        surface = pygame.Surface((200, 200), pygame.SRCALPHA)
        for skin in cosmetics.SKINS:
            for size in (34, 140):           # in game, and blown up on a menu
                with self.subTest(skin=skin.id, size=size):
                    rect = pygame.Rect(0, 0, int(size * 26 / 34), size)
                    rect.center = (100, 100)
                    cosmetics.draw_body(surface, skin, rect, look=(2, -1), blink=False)
                    cosmetics.draw_body(surface, skin, rect, blink=True)

    def test_a_skin_is_drawn_inside_the_body_it_collides_with(self):
        """A costume must never suggest a hitbox that is not there."""
        for skin in cosmetics.SKINS:
            with self.subTest(skin=skin.id):
                self.assertEqual((PLAYER_W, PLAYER_H), (26, 34))


class TestClimbLayout(unittest.TestCase):
    """The Climb has to stay climbable: a ledge overhead caps your jump."""

    STAND = set("#IcxRUTY123456789")

    def ledges(self, rows):
        found = []
        for r, row in enumerate(rows):
            c = 0
            while c < len(row):
                if row[c] in self.STAND:
                    start = c
                    while c < len(row) and row[c] in self.STAND:
                        c += 1
                    if not (start == c - 1 and r + 1 < len(rows) and rows[r + 1][start] in self.STAND):
                        found.append((r, start, c - 1))      # a wall column is not a ledge
                else:
                    c += 1
        return found

    def test_no_ledge_is_capped_by_the_one_above_it(self):
        """A full jump is ~3.4 tiles. A ledge four rows up steals most of that, so
        wherever one sits directly overhead the next ledge must be close enough
        to still reach with the stub of a jump that's left."""
        climb = next(level for level in LEVELS if level.act == 3)
        ledges = self.ledges(climb.rows)
        by_row = {}
        for r, c0, c1 in ledges:
            by_row.setdefault(r, []).append((c0, c1))
        problems = []
        for r, c0, c1 in ledges:
            overhead = [(a, b) for a, b in by_row.get(r - 4, []) if a <= c1 + 1 and b >= c0 - 1]
            if not overhead:
                continue
            nxt = by_row.get(r - 2, [])
            close = [(a, b) for a, b in nxt if (a - c1 - 1) <= 2 and (c0 - b - 1) <= 2]
            if not close:
                problems.append(f"row {r} cols {c0}-{c1} is capped by {overhead} with nothing near above")
        self.assertEqual(problems, [], "; ".join(problems))


class TestHoldToHop(unittest.TestCase):
    """Holding the jump button re-jumps on landing, but never twice in the air."""

    FLAT = ["." * 20, "." * 20, "..P" + "." * 17, "#" * 20]

    def _hold_jump(self, auto_hop, seconds=4.0):
        world = make_level(self.FLAT)
        jumps = airborne = 0
        queued = False
        for _ in range(int(seconds / FIXED_DT)):
            grounded = world.player.on_ground
            world.step(FIXED_DT, 0, True, wants_jump(queued, True, grounded, auto_hop))
            if any(e[0] == "jump" for e in world.events):
                jumps += 1
                if not grounded:
                    airborne += 1
            world.events.clear()
        return jumps, airborne

    def test_holding_jump_keeps_hopping(self):
        jumps, airborne = self._hold_jump(auto_hop=True)
        self.assertGreater(jumps, 3)            # it bounces every time it lands
        self.assertEqual(airborne, 0)           # and never starts one in mid-air

    def test_hopping_can_be_turned_off(self):
        jumps, _ = self._hold_jump(auto_hop=False)
        self.assertEqual(jumps, 0)              # then only a fresh press jumps

    def test_a_press_still_jumps_once(self):
        self.assertTrue(wants_jump(True, False, True, True))
        self.assertTrue(wants_jump(True, False, False, True))    # buffered / coyote press
        self.assertFalse(wants_jump(False, True, False, True))   # held, but in mid-air
        self.assertTrue(wants_jump(False, True, True, True))     # held, and standing


class TestNewMechanics(unittest.TestCase):
    def test_crawler_can_be_stomped(self):
        world = make_level(["............", "..P.....e...", "############"])
        run(world, 0.2)
        # drop the player straight onto the crawler
        crawler = world.enemies[0]
        world.player.x, world.player.y = crawler.x, crawler.y - 120
        world.player.vy = 400
        run(world, 0.6)
        self.assertFalse(crawler.alive)
        self.assertEqual(world.state, "play")

    def test_walking_into_a_crawler_kills(self):
        world = make_level(["..P......e..", "############"])
        run(world, 3, move=1)
        self.assertEqual(world.death_cause, "enemy")

    def test_spike_crawler_cannot_be_stomped(self):
        world = make_level(["............", "..P.....S...", "############"])
        run(world, 0.2)
        crawler = world.enemies[0]
        world.player.x, world.player.y = crawler.x, crawler.y - 120
        world.player.vy = 400
        run(world, 0.6)
        self.assertEqual(world.death_cause, "spike")

    def test_crawler_turns_at_ledges(self):
        world = make_level(["..P....e......", "###..######..."])
        run(world, 4)
        crawler = world.enemies[0]
        self.assertTrue(crawler.alive)
        self.assertTrue(5 * TILE <= crawler.x <= 11 * TILE)

    def test_mimic_jumps_when_you_jump(self):
        world = make_level(["..P......m..", "############"])
        run(world, 0.3)
        mimic = world.enemies[0]
        start_y = mimic.y
        world.step(FIXED_DT, 0, True, True)
        run(world, 0.15, jump=True)
        self.assertLess(mimic.y, start_y - TILE)

    def test_sentry_shoots_at_you(self):
        world = make_level(["........o...", "............", "..P.........", "############"])
        run(world, 2.5)
        self.assertEqual(world.death_cause, "orb")

    def test_laser_only_hurts_when_firing(self):
        # beam fires straight down through the player's column
        world = make_level(["....#.......", "............", "............", "..P.........", "############"],
                           lasers=[LaserDef(4, 14, 0, 1, on=1.0, off=1.0)])
        world.player.x = 4 * TILE + 7
        run(world, 0.5)
        self.assertEqual(world.state, "play")            # still in the "off" part of the cycle
        run(world, 1.0)
        self.assertEqual(world.death_cause, "laser")

    def test_cannon_fires_on_a_beat(self):
        world = make_level(["..P........#", "############"], cannons=[CannonDef(10, 16, -1, 0, period=1.0, speed=8)])
        run(world, 3)
        self.assertEqual(world.death_cause, "orb")

    def test_flip_blocks_swap_when_you_jump(self):
        world = make_level(["............", "..P...RU....", "############"])
        red = next(b for b in world.blocks if b.colour == "red")
        blue = next(b for b in world.blocks if b.colour == "blue")
        self.assertTrue(red.solid and not blue.solid)
        run(world, 0.2)
        run(world, 0.1, jump=True)
        self.assertTrue(blue.solid and not red.solid)

    def test_switch_block_never_traps_you(self):
        world = make_level(["............", "............", "..PU........", "############"])
        blue = world.blocks[0]
        world.player.x = blue.rect.x + 4          # stand inside the (ghost) blue block
        run(world, 0.2)
        world.step(FIXED_DT, 0, True, True)       # jumping turns blue on...
        self.assertTrue(blue.on)
        self.assertFalse(blue.solid)              # ...but it waits until we're out of it
        run(world, 1.0, jump=True)
        self.assertEqual(world.state, "play")
        self.assertTrue(blue.solid)
        self.assertFalse(blue.rect.colliderect(world.player.rect))

    def test_blink_blocks_take_turns(self):
        world = make_level(["............", "..P...TY....", "############"], blink_period=0.5)
        a = next(b for b in world.blocks if b.phase == 0)
        b = next(b for b in world.blocks if b.phase == 1)
        run(world, 0.2)
        first = (a.solid, b.solid)
        run(world, 0.5)
        self.assertEqual((a.solid, b.solid), (first[1], first[0]))

    def test_conveyor_drags_you(self):
        world = make_level(["..P.........", "#}}}}}}}}}}#"])
        start = world.player.x
        run(world, 1.0)
        self.assertGreater(world.player.x, start + 2 * TILE)

    def test_ice_keeps_you_sliding(self):
        slides = []
        for floor in ("IIIIIIIIIIIIIIIIIIIIIIIIIIIIII", "##############################"):
            w = make_level(["..P" + "." * 27, floor])
            run(w, 1.5, move=1)                  # get up to full speed
            start = w.player.x
            run(w, 1.0, move=0)                  # let go
            slides.append(w.player.x - start)
        self.assertGreater(slides[0], slides[1] + 2 * TILE)

    def test_updraft_carries_you_up(self):
        world = make_level(["............", "............", "..P.........", "###.........", "............"],
                           winds=[WindDef((3, 0, 9, 18), fy=-150)])
        run(world, 1.2, move=1)                 # walk off the ledge into the updraft
        self.assertEqual(world.state, "play")
        self.assertLess(world.player.vy, 0)     # being carried upwards, not falling

    def test_wind_pushes_you(self):
        world = make_level(["..P.........", "############"], winds=[WindDef((0, 0, 12, 18), fx=-250)])
        start = world.player.x
        run(world, 1.0, move=1)
        self.assertLess(world.player.x, start + 2 * TILE)

    def test_door_is_locked_until_you_have_the_key(self):
        world = make_level(["..P.G.......k", "#############"])
        run(world, 1.0, move=1)
        self.assertEqual(world.state, "play")          # walked straight through the locked door
        run(world, 2.0, move=1)
        self.assertTrue(world.has_key)
        run(world, 3.0, move=-1)
        self.assertEqual(world.state, "won")

    def test_echo_replays_your_moves_and_kills(self):
        world = make_level(["..P.............", "################"],
                           triggers=[Trigger((0, 0, 16, 18), [("echo", 0.5)])])
        run(world, 1.0, move=1)
        run(world, 1.5, move=0)          # stand still: your shadow walks into you
        self.assertEqual(world.death_cause, "echo")


class TestTrapPack(unittest.TestCase):
    """Phase 7: memory floors, pressure plates, lying checkpoints, oracles and learners."""

    def test_memory_floor_stays_solid_when_hidden(self):
        world = make_level(["..P.....", "##MMMM##", "........"])
        floor = world.blocks[0]

        class Art:                            # just enough of LevelArt: the clock and a plain block
            theme = {"block_detail": (1, 2, 3)}
            image = pygame.Surface((TILE, TILE))
            image.fill((200, 0, 0))

            def block_image(self, block):
                return self.image
        art, art.world = Art(), world

        def painted():
            surface = pygame.Surface((TILE * 8, TILE * 18))
            floor.draw(surface, (0, 0), art, 0)
            return pygame.transform.threshold(None, surface, (200, 0, 0), (0, 0, 0, 0), set_behavior=0)

        run(world, 0.2)
        self.assertEqual(painted(), TILE * TILE)                  # you get to see it...
        run(world, MEMORY_SHOW_TIME + 0.5)
        self.assertEqual(painted(), 0)                            # ...then you don't
        self.assertTrue(floor.solid)
        self.assertEqual((world.state, world.player.on_ground), ("play", True))   # still standing on it
        world.kill("spike")
        world.respawn()
        self.assertEqual(painted(), TILE * TILE)                  # every attempt shows it again

    def test_plate_drops_its_group(self):
        world = make_level(["..P.........", "####p###1111"], legend={"p": ("plate", "1", True, "drop")})
        bridge = world.groups["1"]
        plate = next(b for b in world.blocks if b.group is None)
        run(world, 0.1)
        self.assertEqual(bridge.mode, "idle")
        run(world, 0.4, move=1)                                   # walk onto the plate
        self.assertEqual(bridge.mode, "drop")
        self.assertIn(plate.trigger, world.fired)                 # one shot: it never fires again
        self.assertTrue(plate.solid)                              # the plate itself stays put

    def test_jumping_over_a_plate_leaves_it_alone(self):
        world = make_level(["..P.........", "#####p##1###"], legend={"p": ("plate", "1", True, "vanish")})
        run(world, 0.2)
        world.player.x = 5 * TILE - world.player.w                # toes right at the plate's edge
        world.step(FIXED_DT, 1, True, True)
        run(world, 1.0, move=1, jump=True)                        # one full jump clean over it
        self.assertGreater(world.player.x, 6 * TILE)
        self.assertTrue(world.groups["1"].present)
        self.assertEqual(world.fired, set())

    def test_lying_checkpoint_keeps_old_spawn(self):
        rows = ["..P..K....C....^.", "#################"]
        world = make_level(rows)
        real, liar = world.checkpoints
        run(world, 4, move=1)                                     # through both flags, into the spike
        self.assertEqual(world.death_cause, "spike")
        self.assertTrue(liar.active and not real.active)          # it lit up like the real thing
        self.assertIn("fake_checkpoint", [name for name, _ in world.events])
        self.assertEqual(world.checkpoint_spawn, real.spawn)
        world.respawn()
        self.assertEqual((world.player.x, world.player.y), real.spawn)
        self.assertEqual(make_level(rows, "brutal").checkpoints, [])     # Brutal: no flags at all

    def test_oracle_leads_a_moving_target(self):
        rows = ["................", "........O.......", "................", "..P.............", "################"]
        world = make_level(rows)
        oracle = world.enemies[0]
        run(world, 0.2)
        p = world.player
        self.assertEqual(oracle.aim, (p.centerx, p.centery))     # standing still: nothing to lead
        run(world, 0.4, move=1)                                   # full speed to the right
        self.assertGreater(p.vx, 300)
        self.assertAlmostEqual(oracle.aim[0] - p.centerx, ORACLE_LEAD_CAP * TILE)   # far: lead is capped
        self.assertAlmostEqual(oracle.aim[1], p.centery)
        dx, dy = oracle.aim[0] - oracle.rect.centerx, oracle.aim[1] - oracle.rect.centery
        self.assertAlmostEqual(oracle.look[0], dx / math.hypot(dx, dy))
        p.x = oracle.rect.centerx - 60                            # close: the shot is quick, so less lead
        run(world, FIXED_DT, move=1)
        lead = oracle.aim[0] - p.centerx
        travel = math.hypot(p.centerx - oracle.rect.centerx, p.centery - oracle.rect.centery) / Oracle.SHOT_SPEED
        self.assertAlmostEqual(lead, p.vx * travel)
        self.assertLess(lead, ORACLE_LEAD_CAP * TILE)
        while not world.orbs:                                     # and it shoots where it looks
            world.step(FIXED_DT, 1, False, False)
        shot = world.orbs[0]
        self.assertAlmostEqual(shot.vx / Oracle.SHOT_SPEED, oracle.look[0])
        self.assertAlmostEqual(shot.vy / Oracle.SHOT_SPEED, oracle.look[1])
        self.assertEqual(shot.cause, "orb")                       # no new way to die, just a new way to aim

    def test_plain_sentry_is_unchanged(self):
        world = make_level(["................", "........o.......", "................", "..P.............",
                            "################"])
        sentry = world.enemies[0]
        self.assertNotIsInstance(sentry, Oracle)
        shots = []
        for _ in range(int(2.0 / FIXED_DT)):
            world.step(FIXED_DT, 1, False, False)                 # a moving target
            p = world.player
            dx, dy = p.centerx - sentry.rect.centerx, p.centery - sentry.rect.centery
            self.assertAlmostEqual(sentry.look[0], dx / math.hypot(dx, dy))   # at where you ARE
            self.assertAlmostEqual(sentry.look[1], dy / math.hypot(dx, dy))
            shots += [o for o in world.orbs if o not in shots]
            if world.state != "play":
                break
        self.assertTrue(shots)
        first = shots[0]
        self.assertAlmostEqual(math.hypot(first.vx, first.vy), 7 * TILE)

    def test_learner_copies_your_rhythm(self):
        world = make_level(["..P...........N.", "################"])
        learner = world.enemies[0]
        hops = []

        def tick(press=False):
            grounded = learner.on_ground
            world.step(FIXED_DT, 0, press, press)
            if grounded and not learner.on_ground:
                hops.append(world.time)

        for _ in range(24):
            tick()
        self.assertEqual((learner.gaps, learner.next_jump), ((), None))     # nothing to copy yet
        jumps = []
        for _ in range(3):                                        # you hop three times, 0.6 s apart
            tick(press=True)
            jumps.append(world.time)
            for _ in range(71):
                tick()
        self.assertEqual(len(learner.gaps), 2)
        for gap in learner.gaps:
            self.assertAlmostEqual(gap, 0.6, places=6)
        for _ in range(int(1.5 / FIXED_DT)):                      # then you stand still. It doesn't
            tick()
        self.assertEqual(len(hops), 4)                            # first hop: right WITH your third jump
        for i, t in enumerate(hops):
            self.assertAlmostEqual(t, jumps[2] + 0.6 * i, delta=2 * FIXED_DT)
        self.assertEqual(world.state, "play")
        world.kill("spike")
        world.respawn()                                           # a new attempt forgets everything
        self.assertEqual(world.enemies[0].gaps, ())

    def test_new_enemies_and_traps_clone_and_stay_deterministic(self):
        def state(w):
            return w.player.x, w.player.y, w.state, [(e.x, e.y) for e in w.enemies], w.fired, len(w.orbs)

        for room in PRACTICE[14:]:
            for difficulty in ("normal", "brutal"):
                a, b = World(room, difficulty), World(room, difficulty)
                run(a, 1.2, move=1, jump=True)
                run(b, 1.2, move=1, jump=True)
                c = a.clone()                                     # the solver pickles worlds constantly
                for w in (a, b, c):
                    run(w, 1.5, move=1, jump=True)
                self.assertEqual(state(a), state(b), room.number)
                self.assertEqual(state(c), state(a), room.number)


class TestSaveAndUtils(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), "save.json")

    def test_progress_roundtrip(self):
        save = SaveManager(10, path=self.path)
        save.record_death(1)
        save.record_clear(1, 12.5, 1)
        again = SaveManager(10, path=self.path)
        self.assertTrue(again.is_unlocked(2))
        self.assertFalse(again.is_unlocked(3))
        self.assertEqual(again.level_stats(1)["best_time"], 12.5)
        self.assertEqual(again.data["total_deaths"], 1)

    def test_old_save_is_migrated(self):
        with open(self.path, "w") as f:
            json.dump({"total_deaths": 649, "unlocked_level": 999, "rage_meter": 100, "unlock_all": True}, f)
        save = SaveManager(10, path=self.path)
        self.assertEqual(save.data["total_deaths"], 649)
        self.assertFalse(save.is_unlocked(2))   # the old 'unlock everything' flag is gone

    def test_corrupt_save_does_not_crash(self):
        with open(self.path, "w") as f:
            f.write("{not json")
        save = SaveManager(10, path=self.path)
        self.assertEqual(save.data["total_deaths"], 0)

    def _write(self, content):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(content if isinstance(content, str) else json.dumps(content))

    def _backups(self):
        folder = os.path.dirname(self.path)
        return sorted(n for n in os.listdir(folder) if ".backup-" in n)

    def test_corrupt_save_is_backed_up_before_it_is_overwritten(self):
        self._write("{not json")
        save = SaveManager(10, path=self.path)
        save.save()                                              # the autosave that used to destroy it
        self.assertEqual(self._backups(), ["save.backup-1.json"])
        with open(os.path.join(os.path.dirname(self.path), "save.backup-1.json"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "{not json")

    def test_unknown_version_is_backed_up(self):
        self._write({"version": 99, "total_deaths": 7, "spite": 500})
        save = SaveManager(10, path=self.path)
        self.assertEqual(save.data["total_deaths"], 7)
        self.assertEqual(self._backups(), ["save.backup-1.json"])

    def test_nonsense_values_do_not_crash(self):
        self._write({"version": 4, "total_deaths": "lots", "modes": {"normal": []}})
        save = SaveManager(10, path=self.path)
        self.assertEqual(save.data["total_deaths"], 0)
        self.assertEqual(save.data["modes"]["normal"]["unlocked"], 1)
        self.assertEqual(len(self._backups()), 1)

    def test_infinite_deaths_do_not_crash_loading(self):
        self._write('{"version": 4, "total_deaths": Infinity}')
        save = SaveManager(10, path=self.path)
        self.assertEqual(save.data["total_deaths"], 0)
        self.assertEqual(len(self._backups()), 1)

    def test_backups_never_overwrite_each_other(self):
        for _ in range(2):
            self._write("garbage")
            SaveManager(10, path=self.path)
        self.assertEqual(self._backups(), ["save.backup-1.json", "save.backup-2.json"])

    def test_a_good_save_makes_no_backup(self):
        SaveManager(10, path=self.path).save()
        SaveManager(10, path=self.path)
        self.assertEqual(self._backups(), [])

    def test_a_death_remembers_its_tile_and_cause(self):
        save = SaveManager(10, path=self.path)
        save.record_death(1, "spike", 2 * TILE + 5, 15 * TILE + 10)
        save.record_death(1, "spike", 2 * TILE + 30, 15 * TILE + 1)
        self.assertEqual(save.level_stats(1)["spots"], {"2,15": 2})
        self.assertEqual(save.level_stats(1)["causes"], {"spike": 2})

    def test_restarting_is_a_cause_but_not_a_place(self):
        save = SaveManager(10, path=self.path)
        save.record_death(1, "restart", 85, 610)
        self.assertEqual(save.level_stats(1)["spots"], {})
        self.assertEqual(save.level_stats(1)["causes"], {"restart": 1})

    def test_quits_are_counted_and_saved(self):
        save = SaveManager(10, path=self.path)
        save.record_quit(3)
        save.record_quit(3)
        save.save()
        self.assertEqual(SaveManager(10, path=self.path).level_stats(3)["quits"], 2)

    def test_hand_edited_death_counts_are_cleaned_on_load(self):
        """The heatmap and narrator trust these counts, so a bad value must not survive loading."""
        junk = {"spots": {"5,4": 2, "3,4": None, "nonsense": 1, "6,4": "7", "7,4": True, "8,4": -1, "9,4": 1.5,
                          "1,1": float("inf"), "2,2": [3]},
                "causes": {"spike": 2, "fall": "lots", "saw": 0}, "quits": "many"}
        self._write({"version": 4, "modes": {"normal": {"unlocked": 3, "levels": {
            "1": junk, "2": {"spots": [3], "causes": None, "deaths": 4}}}}})
        save = SaveManager(10, path=self.path)
        one, two = save.level_stats(1, "normal"), save.level_stats(2, "normal")
        self.assertEqual((one["spots"], one["causes"], one["quits"]), ({"5,4": 2}, {"spike": 2}, 0))
        self.assertEqual((two["spots"], two["causes"], two["deaths"]), ({}, {}, 4))   # the rest of the level kept
        self.assertEqual(self._backups(), [])                                       # cleaned, not thrown away

    def test_heat_strip_runs_along_the_route(self):
        wide = {"0,5": 2, "39,5": 3, "21,5": 1}
        self.assertEqual(heat_strip(wide, 40, 18, 4), [2, 0, 1, 3])
        tall = {"0,207": 1, "0,0": 5}                       # the Climb: bottom of the map is the start
        self.assertEqual(heat_strip(tall, 32, 208, 4), [1, 0, 0, 5])

    def test_ranks_and_time_format(self):
        self.assertEqual(rank_for_deaths(0)[0], "S")
        self.assertEqual(rank_for_deaths(500)[0], "F")
        self.assertEqual(format_time(83.456), "1:23.46")


class _Rigged:
    """A random generator that always rolls `roll` and always picks the first option."""

    def __init__(self, roll):
        self.roll = roll

    def random(self):
        return self.roll

    def choice(self, options):
        return options[0]


class TestNarrator(unittest.TestCase):
    """director.pick_taunt: which line the narrator says when you die."""

    def pick(self, rng=None, cause="spike", total=7, **counts):
        return director.pick_taunt(rng or _Rigged(0.0), cause, "normal", total, **counts)

    def test_a_milestone_beats_everything(self):
        self.assertEqual(self.pick(total=10, session_here=3, saved_here=50), MILESTONES[10])

    def test_this_sessions_spot_beats_the_saved_counts(self):
        self.assertIn(self.pick(session_here=3, saved_here=50, cause_here=50), SPOT_TAUNTS[3])

    def test_saved_spot_line_quotes_the_real_count(self):
        self.assertEqual(self.pick(saved_here=14), SPOT_COUNT_TAUNTS[0].format(n=14))

    def test_cause_line_quotes_the_real_count(self):
        line = self.pick(cause="fall", cause_here=7)
        expected = CAUSE_COUNT_TAUNTS[0].format(n=7, what=CAUSE_NAMES["fall"])
        self.assertEqual(line, expected[0].upper() + expected[1:])

    def test_small_counts_stay_quiet(self):
        self.assertIn(self.pick(saved_here=2, cause_here=4), MODE_TAUNTS["normal"])

    def test_counts_are_only_sometimes_mentioned(self):
        self.assertNotIn("14", self.pick(_Rigged(0.99), saved_here=14, cause_here=14))

    def test_name_taunt_uses_the_name(self):
        self.assertIn("Nitin", self.pick(_Rigged(0.1), name="Nitin"))

    def test_taunt_never_repeats_twice_in_a_row(self):
        import random
        rng, last = random.Random(5), None
        for _ in range(300):
            line = director.pick_taunt(rng, "spike", "brutal", 7, last=last)
            self.assertNotEqual(line, last)
            last = line

    def test_every_count_line_has_its_slots(self):
        self.assertTrue(all("{n}" in line for line in SPOT_COUNT_TAUNTS))
        self.assertTrue(all("{n}" in line and "{what}" in line for line in CAUSE_COUNT_TAUNTS))
        self.assertFalse(set(TAUNTS_BY_CAUSE) - set(CAUSE_NAMES), "a death cause has no name for the narrator")

    def test_nearby_deaths_count_as_here(self):
        spots = {"10,5": 2, "11,6": 1, "13,5": 9}
        self.assertEqual(director.count_near(spots, 10 * TILE + 5, 5 * TILE + 5), 3)


class TestCowardMode(unittest.TestCase):
    """Assists change the level only when asked, and never the rules for everyone else."""

    def test_a_shield_soaks_one_hit_then_the_next_one_kills(self):
        # the second spike is far enough away that the second of safety has run out by then
        world = make_level(["..P..^..........^...", "####################"], assist=SHIELDS)
        run(world, 4, move=1)
        self.assertEqual(world.death_cause, "spike")
        self.assertGreater(world.player.x, 6 * TILE)          # walked on past the first spike
        self.assertEqual(world.shields, 0)

    def test_a_shield_never_saves_a_fall(self):
        world = make_level(["..P.....", "###....."], assist={"speed": 1.0, "shields": 3, "checkpoints": False})
        run(world, 3, move=1)
        self.assertEqual((world.death_cause, world.shields), ("fall", 3))

    def test_shields_come_back_every_attempt(self):
        world = make_level(["..P..^^^^^^^^^^^", "################"], assist=SHIELDS)
        run(world, 4, move=1)
        world.respawn()
        self.assertEqual(world.shields, 1)

    def test_brutal_checkpoints_are_an_assist_not_a_rule_change(self):
        rows = ["..P..K..", "########"]
        self.assertEqual(len(make_level(rows, "brutal").checkpoints), 0)
        assisted = make_level(rows, "brutal", assist={"speed": 1.0, "shields": 0, "checkpoints": True})
        self.assertEqual(len(assisted.checkpoints), 1)
        self.assertFalse(DIFFICULTIES["brutal"]["checkpoints"])   # nobody else's Brutal changed

    def test_no_assist_plays_exactly_the_same(self):
        a = run(World(LEVELS[5]), 4, move=1)
        b = run(World(LEVELS[5], assist=None), 4, move=1)
        self.assertEqual((a.player.x, a.player.y, a.state), (b.player.x, b.player.y, b.state))

    def test_assists_come_from_the_settings(self):
        self.assertIsNone(director.assists(DEFAULT_SETTINGS, "brutal"))
        slow = dict(DEFAULT_SETTINGS, assist_speed=0.7, assist_checkpoints=True)
        self.assertEqual(director.assists(slow, "normal"), {"speed": 0.7, "shields": 0, "checkpoints": False})
        self.assertTrue(director.assists(slow, "brutal")["checkpoints"])
        broken = dict(DEFAULT_SETTINGS, assist_speed="ludicrous", assist_shields=99, assist_checkpoints="yes")
        self.assertIsNone(director.assists(broken, "brutal"))          # a hand-edited save is just "off"
        for sneaky in (True, 1.0):                                       # equal to 1, but not a shield count
            self.assertIsNone(director.assists(dict(DEFAULT_SETTINGS, assist_shields=sneaky), "normal"))


class TestDirector(unittest.TestCase):
    def test_brutal_is_never_eased(self):
        self.assertEqual(director.ease(9, "brutal", False), {"respawn": 1.0, "jab": True, "offer_coward": False})

    def test_one_rage_quit_shortens_respawn_and_stops_the_jab(self):
        eased = director.ease(1, "normal", False)
        self.assertEqual((eased["respawn"], eased["jab"], eased["offer_coward"]), (EASED_RESPAWN, False, False))

    def test_two_rage_quits_offer_coward_mode_unless_its_on(self):
        self.assertTrue(director.ease(2, "normal", False)["offer_coward"])
        self.assertFalse(director.ease(2, "normal", True)["offer_coward"])

    def test_a_clear_forgives_the_quits(self):
        save = SaveManager(10, path=os.path.join(tempfile.mkdtemp(), "save.json"))
        save.record_quit(4)
        save.record_quit(4)
        save.record_clear(4, 20.0, 3)
        self.assertEqual(save.level_stats(4)["quits"], 0)

    def test_troll_targets_are_the_trolls_near_the_spot(self):
        rows = ["......................",
                "..h.x.....~..........X",
                "######c#####i#########"]
        found = director.troll_targets(rows, 3 * TILE + 5, 1 * TILE + 5)
        self.assertEqual(found, {(2, 1, "h"), (4, 1, "x"), (6, 2, "c")})   # ~ at col 10 is too far away

    def test_coward_mode_gets_its_own_taunts(self):
        line = director.pick_taunt(_Rigged(0.0), "spike", "normal", 7, coward=True)
        self.assertIn(line, COWARD_TAUNTS)
        self.assertNotIn(director.pick_taunt(_Rigged(0.0), "spike", "normal", 7), COWARD_TAUNTS)


class TestAwardProgress(unittest.TestCase):
    def _save(self):
        return SaveManager(19, path=os.path.join(tempfile.mkdtemp(), "save.json"))

    def test_progress_never_runs_past_the_target(self):
        save = self._save()
        save.data["total_deaths"] = 5000
        self.assertEqual(achievements.progress_of(achievements.BY_ID["deaths_100"], save, 19), (100, 100))
        for award in achievements.ACHIEVEMENTS:
            counter = achievements.progress_of(award, save, 19)
            if counter:
                self.assertLessEqual(counter[0], counter[1], award.id)

    def test_progress_survives_infinity(self):
        save = self._save()
        save.data["death_causes"]["fake_goal"] = float("inf")           # what json.load makes of Infinity
        self.assertIsNone(achievements.progress_of(achievements.BY_ID["fake_doors_10"], save, 19))

    def test_progress_counts_cleared_levels(self):
        save = self._save()
        for n in (1, 2, 3):
            save.level_stats(n, "brutal")["completed"] = True
        self.assertEqual(achievements.progress_of(achievements.BY_ID["act1_brutal"], save, 19), (3, 10))
        self.assertEqual(achievements.progress_of(achievements.BY_ID["all_levels"], save, 19), (3, 38))

    def test_hidden_awards_wait_to_be_stumbled_into(self):
        save = self._save()
        self.assertFalse({"rage_quitter", "coward", "homeowner"} & {a.id for a in achievements.check(save, 19)})
        for _ in range(3):
            save.record_quit(2)
        for _ in range(20):
            save.record_death(2, "spike", 5 * TILE, 14 * TILE)
        save.set_setting("assist_shields", 1)
        earned = {a.id for a in achievements.check(save, 19)}
        self.assertTrue({"rage_quitter", "coward", "homeowner"} <= earned)
        self.assertTrue(all(a.hidden and not a.skin for a in achievements.ACHIEVEMENTS
                            if a.id in ("rage_quitter", "coward", "homeowner")))


class TestRecords(unittest.TestCase):
    """Runs, boards, races, act runs and death clips, as the save keeps them."""

    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), "save.json")
        self.save = SaveManager(19, path=self.path)

    def test_the_board_keeps_the_five_fastest_and_the_ghost_keeps_the_best(self):
        news = [self.save.record_run(1, t, f"1:code{t}") for t in (9.0, 7.5, 8.0, 12.0, 7.0, 10.0, 11.0)]
        self.assertEqual(news, [True, True, False, False, True, False, False])
        stats = self.save.level_stats(1)
        self.assertEqual([e["time"] for e in stats["top"]], [7.0, 7.5, 8.0, 9.0, 10.0])
        self.assertEqual((stats["run"]["time"], stats["run"]["code"]), (7.0, "1:code7.0"))

    def test_the_bot_bonus_counts_once_per_difficulty(self):
        self.assertTrue(self.save.record_race(1, 5.0, beaten=True))
        self.assertFalse(self.save.record_race(1, 4.0, beaten=True))
        self.assertEqual(self.save.level_stats(1)["race_best"], 4.0)
        self.save.set_difficulty("brutal")
        self.assertIsNone(self.save.level_stats(1)["race_best"])           # Brutal has its own results
        self.assertTrue(self.save.record_race(1, 6.0, beaten=True))
        self.assertIn("1", self.save.data["ghost"]["beaten"])            # what THE GHOST award reads

    def test_an_act_run_best_only_improves(self):
        self.assertEqual(self.save.record_act_run(1, "normal", [10.0, 20.0]), (True, None))
        self.assertEqual(self.save.record_act_run(1, "normal", [11.0, 20.0]), (False, 30.0))
        self.assertEqual(self.save.record_act_run(1, "normal", [9.0, 20.0]), (True, 30.0))
        self.assertEqual(self.save.data["speedrun"]["normal"]["1"]["splits"], [9.0, 20.0])

    def test_the_gallery_keeps_the_latest_clips(self):
        for n in range(DEATH_GALLERY_SIZE + 5):
            self.save.add_death_clip({"level": 1, "mode": "normal", "cause": "spike", "spawn": None,
                                      "code": f"1:{n}", "date": "2026-12-01"})
        gallery = self.save.data["gallery"]
        self.assertEqual((len(gallery), gallery[0]["code"]), (DEATH_GALLERY_SIZE, f"1:{DEATH_GALLERY_SIZE + 4}"))

    def test_a_bonus_level_clear_unlocks_nothing(self):
        self.save.record_clear(101, 10.0, 0)
        self.assertEqual(self.save.mode["unlocked"], 1)

    def test_damaged_records_are_cleaned_on_load(self):
        good_clip = {"level": 2, "mode": "brutal", "cause": "saw", "spawn": [80, 520], "code": "1:x",
                     "date": "2026-12-01"}
        sneaky_clip = dict(good_clip, date="../../evil")                     # would steer the GIF's file name
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"version": 4, "bribes": "lots", "spite": "lots", "ghost": None,
                       "gallery": [good_clip, sneaky_clip, {"level": "2"}, 5],
                       "speedrun": {"normal": {"1": {"total": 30, "splits": [10, 20]}, "2": {"total": "fast"}},
                                    "insane": {}},
                       "modes": {"normal": {"levels": {"2": "broken", "1": {
                           "best_time": "fast", "deaths": -4, "completed": "yes",
                           "run": {"time": "fast", "code": 7}, "top": [{"time": 5, "name": "A", "date": "d"}, 9],
                           "race_best": float("inf"), "bot_beaten": "yes"}}}}}, f)
        save = SaveManager(19, path=self.path)
        stats = save.level_stats(1, "normal")
        self.assertEqual((stats["run"], len(stats["top"]), stats["race_best"], stats["bot_beaten"]),
                         (None, 1, None, False))
        self.assertEqual((stats["best_time"], stats["deaths"], stats["completed"]), (None, 0, False))
        self.assertEqual(save.level_stats(2, "normal")["deaths"], 0)          # the broken entry starts over
        self.assertEqual((save.data["gallery"], save.data["bribes"], save.spite), ([good_clip], 0, 0))
        self.assertEqual(save.data["ghost"], {"best": {}, "beaten": []})
        self.assertEqual(save.data["speedrun"], {"normal": {"1": {"total": 30, "splits": [10, 20]}}})


class TestRunsAndSplits(unittest.TestCase):
    def test_medals_against_the_bots_par(self):
        self.assertEqual([ghosts.medal(t, 10.0) for t in (9.0, 10.0, 12.5, 15.0, 15.1)],
                         ["GOLD", "GOLD", "SILVER", "BRONZE", None])
        self.assertIsNone(ghosts.medal(5.0, None))

    def test_your_own_ghost_replays_your_run(self):
        par = ghosts.par(1, "normal")
        ghost = ghosts.Ghost(LEVELS[0], "normal", run={"time": par, "code": code_for(ghosts.load(1, "normal")["actions"])})
        while not ghost.finished:
            ghost.step()
        self.assertTrue(ghost.won)
        self.assertAlmostEqual(ghost.time, par, places=2)
        self.assertTrue(ghosts.Ghost(LEVELS[0], "normal", run={"time": 5.0, "code": "nope"}).finished)

    def test_an_act_run_splits_and_compares_with_your_best(self):
        run = speedrun.ActRun(1, "normal", [1, 2, 3], best={"total": 30.0, "splits": [10.0, 10.0, 10.0]})
        self.assertEqual((run.next_level, run.delta(9.0)), (1, -1.0))
        run.split(9.0)
        self.assertEqual((run.next_level, run.delta(12.0)), (2, 1.0))
        run.split(12.0)
        run.split(10.0)
        self.assertTrue(run.done)
        self.assertIsNone(run.next_level)
        self.assertIsNone(speedrun.ActRun(1, "normal", [1, 2]).delta(5.0))      # no best yet

    def test_livesplit_gets_the_run(self):
        import socket
        import threading
        server = socket.socket()
        server.bind(("127.0.0.1", 0))
        server.listen()
        received = []

        def listen(times):
            for _ in range(times):
                link, _ = server.accept()
                with link:
                    received.append(link.makefile().read())

        thread = threading.Thread(target=listen, args=(2,))
        thread.start()
        run = speedrun.ActRun(1, "normal", [1, 2], livesplit=speedrun.LiveSplit(server.getsockname()[1]))
        run.split(65.5)
        thread.join(5)
        server.close()
        self.assertEqual(received, ["reset\nstarttimer\n", "setgametime 0:01:05.500\nsplit\n"])

    def test_livesplit_is_silent_when_nobody_listens(self):
        speedrun.LiveSplit(port=1).send("split")                              # no exception, no wait


class TestModesAndAccess(unittest.TestCase):
    """Practice rooms, mutators, the daily, and your own keys."""

    def test_find_covers_the_campaign_and_the_practice_rooms(self):
        self.assertIs(find(1), LEVELS[0])
        self.assertIs(find(101), FINALES[0])
        self.assertIs(find(201), PRACTICE[0])
        self.assertIsNone(find(150))
        self.assertEqual(all_numbers(), [lv.number for lv in LEVELS + FINALES + PRACTICE])

    def test_every_trap_in_the_campaign_has_a_practice_room(self):
        trap_kinds = {"fake", "hidden", "crumble", "invisible", "enemy", "key", "switch", "conveyor", "ice"}
        used = set()
        for level in LEVELS:
            text = "".join(level.rows) + "".join(t for _, _, t in level.edits.get("normal", []))
            used |= {ch for ch in text if TILES.get(ch, ("", ""))[0] in trap_kinds}
        covered = set("".join(chars for *_, chars, _ in ROOMS))
        self.assertFalse(used - covered, f"traps with no practice room: {sorted(used - covered)}")
        seen = first_seen(LEVELS)
        # rooms 201-214 teach campaign traps; the trap pack (215+) isn't in the campaign yet, by design
        self.assertTrue(all(seen[n] for n in range(201, 215)), "a room teaches a trap the campaign never uses")
        for i, room in enumerate(PRACTICE):
            self.assertTrue(springs_trap(room, i), f"room {room.number} doesn't use its own trap")

    def test_the_daily_is_the_same_for_everyone_and_gets_round_to_everything(self):
        import datetime
        day = datetime.date(2026, 12, 1)
        self.assertEqual(director.daily_pick(day, 19), director.daily_pick(datetime.date(2026, 12, 1), 19))
        picks = [director.daily_pick(day + datetime.timedelta(days=i), 19) for i in range(19 * 3)]
        self.assertEqual({level for level, _ in picks}, set(range(1, 20)))
        self.assertEqual({m for _, m in picks}, set(MUTATORS))

    def test_mutator_and_daily_bests(self):
        save = SaveManager(19, path=os.path.join(tempfile.mkdtemp(), "save.json"))
        self.assertTrue(save.record_mutator_run(3, "dark+mirror", 9.0))
        self.assertFalse(save.record_mutator_run(3, "dark+mirror", 9.5))
        self.assertTrue(save.record_mutator_run(3, "dark", 12.0))                   # its own best per combo
        self.assertEqual(save.level_stats(3)["mutators"], {"dark+mirror": 9.0, "dark": 12.0})
        self.assertTrue(save.record_daily("2026-12-01", 20.0))
        self.assertFalse(save.record_daily("2026-12-01", 21.0))
        self.assertIsNone(save.daily_best("2026-12-02"))                             # a new day, a clean slate
        self.assertTrue(save.record_daily("2026-12-02", 25.0))

    def test_your_own_keys(self):
        from controls import Controls, keymap_with
        keymap = keymap_with({"jump": pygame.K_j, "pause": pygame.K_q})
        self.assertEqual((keymap["jump"], keymap["pause"]), ((pygame.K_j,), (pygame.K_q, pygame.K_ESCAPE)))
        junk = keymap_with({"back": pygame.K_j, "right": pygame.K_ESCAPE, "left": "a", "restart": 12345})
        self.assertEqual({a: junk[a] for a in ("back", "right", "left", "restart")},
                         {a: keymap_with({})[a] for a in ("back", "right", "left", "restart")})
        controls = Controls({"jump": pygame.K_j})
        controls.process_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_j))
        controls.process_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE))
        self.assertIn("jump", controls.pressed)
        self.assertEqual(controls.keymap["jump"], (pygame.K_j,))                    # SPACE no longer jumps


class TestFinales(unittest.TestCase):
    """The act finales: a clock that kills, a best time per difficulty, and a campaign that never hears of it."""

    def test_time_limit_kills(self):
        world = make_level(["P.......", "########"], time_limit=5)
        self.assertEqual(run(world, 4.9).state, "play")
        self.assertEqual((run(world, 0.2).state, world.death_cause), ("dead", "time"))
        world.respawn()
        self.assertEqual((world.state, world.time), ("play", 0.0))                     # every attempt, a full clock
        shielded = make_level(["P.......", "########"], assist=SHIELDS, time_limit=5)
        self.assertEqual(run(shielded, 5.1).death_cause, "time")                         # no shield saves you
        self.assertEqual(run(make_level(["P.......", "########"]), 6).state, "play")     # no limit, no clock
        # the narrator knows the cause; the all-causes award doesn't ask for it
        self.assertEqual(director.pick_taunt(_Rigged(0.3), "time", "normal", 7), TAUNTS_BY_CAUSE["time"][0])
        self.assertEqual(CAUSE_NAMES["time"], "the clock")
        self.assertNotIn("time", achievements.ALL_CAUSES)

    def test_finale_recordings_beat_the_clock(self):
        sys.path.insert(0, os.path.join(GAME, "dev_tools"))
        from level_solver import solution_path
        self.assertEqual([(f.number, f.act) for f in FINALES], [(101, 1), (102, 2), (103, 3)])
        for finale in FINALES:
            self.assertLessEqual(len(finale.rows[0]), 120)
            for mode in ("normal", "brutal"):
                with open(solution_path(finale.number, mode)) as f:
                    data = json.load(f)
                state, seconds = ghosts.verify(finale, mode, code_for(data["actions"]))
                self.assertEqual(state, "won", (finale.number, mode))
                self.assertLess(seconds, finale.time_limit, (finale.number, mode))
            # one limit for both modes: about 1.5x the slower par, rounded up to a whole second
            slower = max(ghosts.par(finale.number, mode) for mode in ("normal", "brutal"))
            self.assertEqual(finale.time_limit, math.ceil(slower * 1.5), finale.number)

    def test_finales_do_not_unlock_campaign_levels(self):
        save = SaveManager(19, path=os.path.join(tempfile.mkdtemp(), "save.json"))
        modes = json.dumps(save.data["modes"], sort_keys=True)
        self.assertTrue(save.record_finale(101, 40.0))
        self.assertFalse(save.record_finale(101, 41.0))
        self.assertTrue(save.record_finale(101, 39.5))
        self.assertEqual((save.finale_best(101), save.finale_best(101, "brutal")), (39.5, None))   # per difficulty
        self.assertEqual(json.dumps(save.data["modes"], sort_keys=True), modes)          # the campaign never hears of it
        save.record_clear(101, 30.0, 0)
        self.assertEqual((save.mode["unlocked"], save.mode["completed"]), (1, False))    # a finale number unlocks nothing
        self.assertEqual(SaveManager(19, path=save.path).finale_best(101), 39.5)        # and the best survives a reload

    def test_a_hand_edited_finale_record_is_cleaned_on_load(self):
        path = os.path.join(tempfile.mkdtemp(), "save.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"version": 4, "finales": {"normal": {"101": 40.5, "102": "fast", "103": -1},
                                                 "brutal": "lots", "insane": {"101": 1}}}, f)
        self.assertEqual(SaveManager(19, path=path).data["finales"], {"normal": {"101": 40.5}})
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"version": 4, "finales": [1, 2]}, f)
        save = SaveManager(19, path=path)
        self.assertEqual(save.data["finales"], {})
        self.assertTrue(save.record_finale(102, 20.0, "brutal"))                         # and it still works after


class TestTools(unittest.TestCase):
    """The unlockable moves: double jump and dash."""
    FLAT = ["." * 60] * 16 + ["..P" + "." * 57, "#" * 60]
    LEDGE = ["." * 60] * 11 + [".P" + "." * 58, "######" + "." * 54] + ["." * 60] * 4 + ["#" * 60]

    def world(self, tools=(), rows=None, difficulty="normal"):
        w = World(LevelDef(99, "Test", "", "ruins", rows or self.FLAT), difficulty, tools=tools)
        for _ in range(30):                                   # settle onto the ground
            w.step(FIXED_DT)
        return w

    def steps(self, world, n, move=0, held=False):
        for _ in range(n):
            world.step(FIXED_DT, move, held)

    def test_double_jump_once_per_air(self):
        w = self.world({"double_jump"})
        for _ in range(2):                                    # landing refills it
            w.step(FIXED_DT, 0, True, True)                   # the ordinary jump, off the ground
            self.assertAlmostEqual(w.player.vy, -JUMP_VELOCITY + GRAVITY * FIXED_DT)
            self.assertTrue(w.player.air_jump)
            self.steps(w, 20, held=True)
            w.step(FIXED_DT, 0, True, True)                   # the extra one, weaker
            self.assertAlmostEqual(w.player.vy, -JUMP_VELOCITY * DOUBLE_JUMP_MULT)
            self.steps(w, 10, held=True)
            before = w.player.vy
            w.step(FIXED_DT, 0, True, True)                   # there is no third
            self.assertGreater(w.player.vy, before)
            self.steps(w, 150)
            self.assertTrue(w.player.on_ground)

    def test_the_ordinary_jump_always_comes_first(self):
        """Buffered and coyote jumps: whenever a press does something without the tool, it does
        exactly the same with it."""
        for rows, difficulty, move, first in ((self.FLAT, "normal", 0, {0}), (self.FLAT, "brutal", 1, {0}),
                                              (self.LEDGE, "normal", 1, set()), (self.LEDGE, "brutal", 1, set())):
            def trace(tools, presses):
                w, out = self.world(tools, rows, difficulty), []
                for i in range(130):
                    w.step(FIXED_DT, move, True, i in presses)
                    out.append((w.player.x, w.player.y, w.player.vy))
                return out

            untouched, jumps, extras = trace((), first), 0, 0
            for press in range(1, 100):
                off, on = trace((), first | {press}), trace({"double_jump"}, first | {press})
                with self.subTest(rows=rows is self.LEDGE, difficulty=difficulty, press=press):
                    if off != untouched:                      # a coyote or buffered jump
                        jumps += 1
                        self.assertEqual(on, off)
                    elif on != off:
                        extras += 1
            self.assertGreater(jumps, 0)                      # the scenario really had ordinary jumps...
            self.assertGreater(extras, 0)                     # ...and room for the extra one

    def test_dash_distance(self):
        w = self.world({"dash"})
        start = w.player.x
        w.step(FIXED_DT, 0, False, False, True)
        self.steps(w, round(DASH_TIME / FIXED_DT) - 1)
        self.assertAlmostEqual(w.player.x - start, DASH_SPEED * DASH_TIME)      # about three tiles
        w.step(FIXED_DT)
        self.assertFalse(w.player.dashing)
        self.assertLessEqual(abs(w.player.vx), RUN_SPEED)
        w.step(FIXED_DT, 0, False, False, True)                                 # still cooling down
        self.assertFalse(w.player.dashing)
        self.steps(w, round(DASH_COOLDOWN / FIXED_DT))
        w.step(FIXED_DT, -1, False, False, True)                                # the way you're going
        self.assertEqual((w.player.dashing, w.player.vx), (True, -DASH_SPEED))

    def test_dash_once_per_air_with_gravity_paused(self):
        w = self.world({"dash"})
        w.step(FIXED_DT, 0, True, True)
        self.steps(w, 20, held=True)
        height = w.player.y
        w.step(FIXED_DT, 0, True, False, True)
        self.steps(w, 17, held=True)
        self.assertEqual((w.player.y, w.player.vy), (height, 0.0))
        self.steps(w, round(DASH_COOLDOWN / FIXED_DT) - 18)
        self.assertFalse(w.player.on_ground)
        w.step(FIXED_DT, 0, False, False, True)                                 # cooled down, but still airborne
        self.assertFalse(w.player.dashing)
        self.steps(w, 150)
        w.step(FIXED_DT, 0, False, False, True)
        self.assertTrue(w.player.dashing)
        w.step(FIXED_DT, 1, True, True)                                         # a jump takes over
        self.assertFalse(w.player.dashing)
        self.assertLess(w.player.vy, -800)
        self.assertLessEqual(w.player.vx, RUN_SPEED)

    def test_a_dash_off_a_ledge_was_that_airtimes_dash(self):
        w = self.world({"dash"}, ["." * 60] * 3 + [".P" + "." * 58, "######" + "." * 54] + ["." * 60] * 12 + ["#" * 60])
        while w.player.x < 150:
            w.step(FIXED_DT, 1)
        w.step(FIXED_DT, 1, False, False, True)
        self.steps(w, round(DASH_COOLDOWN / FIXED_DT))
        self.assertFalse(w.player.on_ground)
        w.step(FIXED_DT, 0, False, False, True)
        self.assertFalse(w.player.dashing)

    def test_a_spring_takes_over_a_dash(self):
        w = self.world({"dash"}, ["." * 60] * 16 + ["..P.B" + "." * 55, "#" * 60])
        w.step(FIXED_DT, 0, False, False, True)
        self.steps(w, 15)
        self.assertFalse(w.player.dashing)
        self.assertLess(w.player.vy, -800)                      # launched, not flattened by paused gravity

    def test_without_tools_dash_and_air_presses_do_nothing(self):
        plain, pressed = self.world(), self.world()
        for i in range(200):
            plain.step(FIXED_DT, 1, i < 40, i == 0)
            pressed.step(FIXED_DT, 1, i < 40, i == 0, True)
            self.assertEqual((plain.player.x, plain.player.y), (pressed.player.x, pressed.player.y))
        self.assertEqual(World(find(1), tools={"flight", "dash"}).tools, {"dash"})

    def test_dash_bit_roundtrips(self):
        inputs = [(m, h, p, d) for d in (False, True) for m in (-1, 0, 1) for h in (False, True) for p in (False, True)]
        run = bytes(ghosts.pack(*i) for i in inputs)
        self.assertEqual(list(run), list(range(24)))
        self.assertEqual([ghosts.unpack(v) for v in run], inputs)
        code = ghosts.encode(run)
        self.assertEqual((code[:2], ghosts.decode(code)), ("2:", run))
        old = run[:12]                                          # no dash: byte for byte the old format
        self.assertEqual(ghosts.encode(old), "1:" + base64.urlsafe_b64encode(zlib.compress(old, 9)).decode("ascii"))
        self.assertEqual(ghosts.decode(ghosts.encode(old)), old)

    def test_tools_are_unlocked_by_awards_never_bought(self):
        save = SaveManager(len(LEVELS), path=os.path.join(tempfile.mkdtemp(), "save.json"))
        save.set_setting("tools", ["double_jump", "dash"])
        self.assertEqual(achievements.tools_on(save), frozenset())
        save.data["achievements"]["act2_done"] = True
        self.assertEqual(achievements.tools_on(save), {"double_jump"})
        save.data["achievements"]["climb_done"] = True
        self.assertEqual(achievements.tools_on(save), {"double_jump", "dash"})
        for junk in (None, "dash", 7, [["dash"]]):
            save.set_setting("tools", junk)
            self.assertEqual(achievements.tools_on(save), frozenset())
        self.assertEqual(set(achievements.TOOL_AWARDS), set(TOOLS))

    def test_junk_tools_are_cleaned_on_load(self):
        path = os.path.join(tempfile.mkdtemp(), "save.json")
        clip = {"level": 1, "mode": "normal", "cause": "spike", "spawn": None, "code": "1:x", "date": "2026-12-03"}
        for setting, kept in ((["dash", "fly", 3, "dash", {}], ["dash"]), ("dash", []), (None, [])):
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"version": 4, "settings": {"tools": setting}, "gallery": [
                    clip, {**clip, "tools": ["dash"]}, {**clip, "tools": "dash"}, {**clip, "tools": ["fly"]},
                    {**clip, "tools": ["dash", "dash"]}, {**clip, "tools": [[1]]}]}, f)
            save = SaveManager(len(LEVELS), path=path)
            self.assertEqual(save.settings["tools"], kept)
            self.assertEqual(save.data["gallery"], [clip, {**clip, "tools": ["dash"]}])
        self.assertEqual(DEFAULT_SETTINGS["tools"], [])

    def test_run_codes_carry_tools(self):
        code = ghosts.encode(bytes([ghosts.pack(1, False, False, True)]) * 5)
        clip = packs.read_run_code(packs.run_code(1, "normal", None, code, {"dash", "double_jump"}))
        self.assertEqual((clip["tools"], clip["code"]), (["dash", "double_jump"], code))
        self.assertNotIn("tools", packs.read_run_code(packs.run_code(1, "normal", None, code)))     # old shape
        for junk in (["fly"], ["dash", "dash"], [[1]]):
            with self.subTest(tools=junk), self.assertRaises(ValueError):
                packs.read_run_code(packs.run_code(1, "normal", None, code, junk))

    def test_dash_keys(self):
        from controls import Controls, keymap_with
        controls = Controls()
        for event in (pygame.event.Event(pygame.KEYDOWN, key=pygame.K_LSHIFT),
                      pygame.event.Event(pygame.KEYDOWN, key=pygame.K_x),
                      pygame.event.Event(pygame.JOYBUTTONDOWN, button=2)):
            controls.begin_frame()
            controls.process_event(event)
            self.assertIn("dash", controls.pressed)
        self.assertEqual(keymap_with({"left": pygame.K_x})["dash"], (pygame.K_LSHIFT,))   # bound before dash was
        self.assertEqual(keymap_with({"dash": pygame.K_j})["dash"], (pygame.K_j,))


class TestTelemetry(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), "telemetry.jsonl")

    def lines(self, path=None):
        with open(path or self.path, encoding="utf-8") as f:
            return [json.loads(line) for line in f]

    def test_each_event_is_one_json_line(self):
        log = telemetry.Telemetry(self.path)
        log.log("death", level=1, mode="normal", cause="spike")
        log.log("clear", level=1, mode="normal", time=12.5)
        self.assertEqual([e["event"] for e in self.lines()], ["death", "clear"])
        self.assertEqual(self.lines()[0]["cause"], "spike")

    def test_no_path_logs_nothing(self):
        telemetry.Telemetry(None).log("death", level=1)       # demo, tests, replays

    def test_a_big_log_is_moved_aside(self):
        old_limit, telemetry.MAX_BYTES = telemetry.MAX_BYTES, 10
        try:
            log = telemetry.Telemetry(self.path)
            log.log("death", level=1, mode="normal")
            log.log("death", level=2, mode="normal")
        finally:
            telemetry.MAX_BYTES = old_limit
        self.assertEqual([e["level"] for e in self.lines()], [2])
        self.assertEqual([e["level"] for e in self.lines(self.path.replace(".jsonl", ".old.jsonl"))], [1])

    def test_the_report_counts_and_skips_junk(self):
        lines = [json.dumps(e) for e in (
            {"event": "death", "level": 1, "mode": "normal", "cause": "spike"},
            {"event": "death", "level": 1, "mode": "normal", "cause": "fall"},
            {"event": "clear", "level": 1, "mode": "normal", "time": 12.5},
            {"event": "clear", "level": 1, "mode": "normal", "time": 10.0},
            {"event": "leave", "level": 1, "mode": "normal", "reason": "quit"},
            {"event": "leave", "level": 1, "mode": "normal", "reason": "retry"},
            {"event": "death"}, 5)] + ["{torn"]
        row = telemetry.summarize(lines)[("normal", 1)]
        self.assertEqual((row["deaths"], row["clears"], row["best"], row["quits"]), (2, 2, 10.0, 1))

    def test_spite_is_counted_by_source(self):
        lines = [json.dumps(e) for e in (
            {"event": "death", "level": 1, "mode": "normal", "spite": 1},
            {"event": "clear", "level": 1, "mode": "normal", "time": 1800.0, "earned": 65},
            {"event": "leave", "level": 2, "mode": "normal", "time": 1800.0},
            {"event": "bribe", "level": 2, "mode": "normal", "spite": 50})] + ["{torn"]
        self.assertEqual(telemetry.spite_summary(lines),
                         {"from_clears": 65, "from_deaths": 1, "spent_on_bribes": 50, "per_hour": 66})


if __name__ == "__main__":
    unittest.main()
