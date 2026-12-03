# I am adding comments for me to easily understand the codes
# tests/test_packs.py - players' levels: the level codec, pack files and share codes. These read
# what strangers wrote, so most of this file feeds them junk and checks it is refused cleanly.
# Run from the game folder with:   python -m unittest discover tests

import copy
import json
import os
import random
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
GAME = os.path.dirname(HERE)
sys.path.insert(0, GAME)
sys.path.insert(0, os.path.join(GAME, "dev_tools"))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import ghosts                                     # noqa: E402
import packs                                      # noqa: E402
from campaign import LEVELS                       # noqa: E402
from bonus import PRACTICE, FINALES               # noqa: E402
from levels import to_dict, from_dict, ACTION_ARGS   # noqa: E402
from settings import FIXED_DT                     # noqa: E402
from world import World, TRIGGER_ACTIONS          # noqa: E402


def solver_code(number, mode="normal"):
    """The solver's recording for a level, as a run code."""
    return ghosts.encode(bytes(ghosts.pack(*s) for s in ghosts.steps(ghosts.load(number, mode)["actions"])))


def write(folder, name, data):
    with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
        f.write(data if isinstance(data, str) else json.dumps(data))


class TestCodec(unittest.TestCase):
    def test_every_shipped_level_roundtrips_and_its_recording_still_wins(self):
        for defn in LEVELS + FINALES + PRACTICE:                              # the finales carry a time limit
            back = from_dict(json.loads(json.dumps(to_dict(defn))), defn.number)
            self.assertEqual(back, defn, defn.number)
            for mode in ("normal", "brutal"):
                self.assertEqual(ghosts.verify(back, mode, solver_code(defn.number, mode))[0], "won",
                                 (defn.number, mode))

    def test_a_time_limit_is_checked(self):
        data = to_dict(LEVELS[0])
        self.assertIsNone(data["time_limit"])                                  # no clock unless a level asks
        for bad in (4, 601, "60", True, float("nan")):
            with self.assertRaisesRegex(ValueError, "time_limit"):
                packs.parse_level(dict(data, time_limit=bad), packs.CUSTOM)
        self.assertEqual(packs.parse_level(dict(data, time_limit=30), packs.CUSTOM).time_limit, 30)

    def test_the_codec_knows_every_trigger_action(self):
        self.assertEqual(set(ACTION_ARGS), TRIGGER_ACTIONS)

    def test_unknown_char_is_rejected(self):
        data = to_dict(LEVELS[0])
        data["rows"][3] = "@" + data["rows"][3][1:]
        with self.assertRaisesRegex(ValueError, "unknown map characters"):
            packs.parse_level(data, packs.CUSTOM)

    def test_a_laser_aimed_nowhere_is_refused(self):
        """Found by fuzzing: a laser with dx = dy = 0 searched forever for the end of its beam."""
        data = to_dict(PRACTICE[11])                                           # lasers and cannons
        for kind in ("lasers", "cannons"):
            broken = copy.deepcopy(data)
            broken[kind][0]["dx"] = broken[kind][0]["dy"] = 0
            with self.assertRaisesRegex(ValueError, "must point"):
                packs.parse_level(broken, packs.CUSTOM)

    def test_pressure_plates_in_a_legend(self):
        """("plate", group, True, action): the codec checks its shape, validation checks its group."""
        data = to_dict(PRACTICE[15])                                           # pressure plates
        self.assertEqual(packs.parse_level(copy.deepcopy(data), packs.CUSTOM).legend,
                         {ch: tuple(e) for ch, e in data["legend"].items()})
        plate = next(ch for ch, entry in data["legend"].items() if entry[0] == "plate")
        group = data["legend"][plate][1]
        for bad, why in ((["plate", group, False, "drop"], "must be true"),
                         (["plate", group, True, "explode"], "must be one of drop, vanish, appear"),
                         (["plate", group, True], "must be a list of 4"),
                         (["plate", "nowhere", True, "drop"], "plate .* works group 'nowhere', which is not on the map")):
            broken = copy.deepcopy(data)
            broken["legend"][plate] = bad
            with self.assertRaisesRegex(ValueError, why):
                packs.parse_level(broken, packs.CUSTOM)

    def test_junk_in_any_field_is_refused_and_never_crashes(self):
        """Random damage anywhere in a level: it either loads as a level the World can run, or is
        refused with ValueError. Nothing else may come out."""
        rng = random.Random(6)
        junk = [None, True, -1, 0, 7.5, 10 ** 9, float("inf"), float("nan"), "", "x" * 2000, "\x00", "\ud800",
                [], [[]], {}, {"a": 1}, ["drop"], ["move", "1", 1, 1, 0], ["spike", "1", True, "sideways"],
                {"col": 0, "row": 0, "dx": 0, "dy": 0}]
        # saws, triggers, a legend, lasers and cannons
        bases = [to_dict(lv) for lv in (LEVELS[3], LEVELS[9], LEVELS[13], PRACTICE[4], PRACTICE[11])]

        def spots(node, path=()):
            yield path
            children = node.items() if isinstance(node, dict) else enumerate(node) if isinstance(node, list) else ()
            for key, child in children:
                yield from spots(child, path + (key,))

        for trial in range(400):
            data = copy.deepcopy(rng.choice(bases))
            path = rng.choice(list(spots(data))[1:])
            parent = data
            for key in path[:-1]:
                parent = parent[key]
            parent[path[-1]] = copy.deepcopy(rng.choice(junk))
            try:
                defn = packs.parse_level(data, packs.CUSTOM)
            except ValueError:
                continue
            world = World(defn, "normal")
            for _ in range(240):
                world.step(FIXED_DT, 1, False, False)
                world.events.clear()


class TestPacks(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()

    def test_example_pack_loads_and_proof_wins(self):
        found, skipped = packs.load_packs()                      # the shipped packs/ folder
        example = next(p for p in found if p.file == "example.json")
        self.assertEqual(skipped, [])
        self.assertTrue(all(example.verified))
        self.assertEqual([lv.number for lv in example.levels], [1001, 1002, 1003])

    def test_broken_pack_is_skipped(self):
        good = {"format": 1, "name": "Fine", "levels": [to_dict(LEVELS[0])], "proofs": [solver_code(1)]}
        write(self.folder, "a_good.json", good)
        write(self.folder, "b_not_json.json", "{nope")
        write(self.folder, "c_wrong_format.json", {**good, "format": 2})
        write(self.folder, "d_bad_level.json", {**good, "levels": [{"name": "x", "theme": "ruins", "rows": []}]})
        write(self.folder, "e_huge.json", " " * (packs.MAX_PACK_BYTES + 1))
        write(self.folder, "f_deep.json", "[" * 100000 + "]" * 100000)
        write(self.folder, "g_fake_proof.json", {**good, "proofs": [solver_code(2)]})   # level 2's run on level 1
        found, skipped = packs.load_packs(self.folder)
        self.assertEqual([p.file for p in found], ["a_good.json", "g_fake_proof.json"])
        self.assertEqual([p.verified for p in found], [[True], [False]])          # a proof has to really win
        self.assertEqual([name for name, _ in skipped], ["b_not_json.json", "c_wrong_format.json",
                                                         "d_bad_level.json", "e_huge.json", "f_deep.json"])

    def test_saving_a_level_appends_and_never_overwrites_a_broken_file(self):
        packs.save_level(LEVELS[0], solver_code(1), self.folder)
        packs.save_level(LEVELS[1], None, self.folder)
        found, _ = packs.load_packs(self.folder)
        self.assertEqual((len(found[0].levels), found[0].verified), (2, [True, False]))
        write(self.folder, packs.MY_LEVELS, "{broken")
        with self.assertRaises(ValueError):
            packs.save_level(LEVELS[0], None, self.folder)
        with open(os.path.join(self.folder, packs.MY_LEVELS), encoding="utf-8") as f:
            self.assertEqual(f.read(), "{broken")                          # your file, untouched

    def test_level_code_roundtrip(self):
        for defn in LEVELS:
            code = packs.level_code(defn, solver_code(defn.number))
            back, proof = packs.read_level_code(code[:40] + "\n" + code[40:])   # pasted with a line break
            self.assertEqual(back.rows, defn.rows)
            self.assertTrue(packs.proven(back, proof))

    def test_run_code_roundtrip(self):
        code = packs.run_code(3, "brutal", [120.0, 520], solver_code(3, "brutal"))
        clip = packs.read_run_code(code)
        self.assertEqual((clip["level"], clip["mode"], clip["spawn"]), (3, "brutal", [120.0, 520]))
        self.assertEqual(packs.read_run_code(packs.run_code(201, "normal", None, solver_code(201)))["level"], 201)

    def test_garbage_code_rejected(self):
        good = packs.level_code(LEVELS[0])
        for text in ["", "hello", "DEB1L:", "DEB1L:!!!!", good[:-6], good.replace("DEB1L", "DEB1R"),
                     packs._pack_code("DEB1L:", ["a list"]), packs._pack_code("DEB1L:", {"level": {}, "x": 1}),
                     packs.run_code(99, "normal", None, solver_code(1)),
                     packs.run_code(1, "nightmare", None, solver_code(1)),
                     packs.run_code(1, "normal", [1, 2, 3], solver_code(1)),
                     packs.run_code(1, "normal", None, "1:broken")]:
            with self.assertRaises(ValueError, msg=text[:30]):
                (packs.read_run_code if text.startswith("DEB1R") else packs.read_level_code)(text)

    def test_oversized_code_rejected(self):
        bomb = packs._pack_code("DEB1L:", {"level": {"name": "x" * (packs.MAX_CODE_BYTES * 4)}})   # tiny, unpacks big
        self.assertLess(len(bomb), packs.MAX_CODE_CHARS)
        with self.assertRaisesRegex(ValueError, "too big"):
            packs.read_level_code(bomb)
        with self.assertRaises(ValueError):
            packs.read_level_code("DEB1L:" + "A" * (packs.MAX_CODE_CHARS + 1))

    def test_paste_finds_a_code_in_the_share_file(self):
        path = os.path.join(self.folder, "share_code.txt")
        self.assertIsNone(packs.paste(path))
        write(self.folder, "share_code.txt", "  " + packs.level_code(LEVELS[0]) + "\n")
        self.assertTrue(packs.paste(path).startswith("DEB1L:"))
        write(self.folder, "share_code.txt", "my shopping list")
        self.assertEqual(packs.paste(path), "my shopping list")              # junk too: reading it says so

    def test_messages_name_the_field_not_a_python_path(self):
        data = to_dict(LEVELS[0])
        data["colour"] = "red"
        with self.assertRaisesRegex(ValueError, "^the level has fields it doesn't know: colour$"):
            packs.parse_level(data, packs.CUSTOM)
        del data["colour"]
        data["rows"] = ["#"]
        with self.assertRaisesRegex(ValueError, "^rows must be"):
            packs.parse_level(data, packs.CUSTOM)

    def test_an_unprintable_file_name_is_shown_safely(self):
        write(self.folder, "bad​.json", "{nope")                    # a zero-width space: not printable
        _, skipped = packs.load_packs(self.folder)
        self.assertEqual(skipped, [("bad?.json", "it isn't readable JSON")])

    def test_the_level_format_doc_is_up_to_date(self):
        import level_format
        with open(level_format.DOC, encoding="utf-8") as f:
            self.assertEqual(f.read(), level_format.render(), "run py -3.11 dev_tools/level_format.py")


if __name__ == "__main__":
    unittest.main()
