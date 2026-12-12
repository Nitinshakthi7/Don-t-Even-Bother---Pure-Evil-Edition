# I am adding comments for me to easily understand the codes
# utils.py - small maths helpers, the save system and the camera

import datetime
import json
import math
import os
import random
import re
import shutil

import settings
from settings import (DEFAULT_SETTINGS, MAX_NAME, VIRTUAL_W, VIRTUAL_H, CAMERA_LOOKAHEAD,
                      CAMERA_SMOOTH, RANKS)


# ------------------------------------------------------------------ death spots
SPOT_KEY = re.compile(r"-?\d+,-?\d+")


def today():
    return datetime.date.today().isoformat()


# ------------------------------------------------------------------ what a well-formed record looks like
def _is_time(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def _valid_run(run):
    return isinstance(run, dict) and _is_time(run.get("time")) and isinstance(run.get("code"), str)


def _valid_entry(entry):
    return (isinstance(entry, dict) and _is_time(entry.get("time")) and isinstance(entry.get("name"), str)
            and isinstance(entry.get("date"), str))


DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _valid_tools(tools):
    return isinstance(tools, list) and all(t in settings.TOOLS for t in tools) and len(set(tools)) == len(tools)


def _valid_clip(clip):
    spawn = clip.get("spawn") if isinstance(clip, dict) else None
    return (isinstance(clip, dict) and type(clip.get("level")) is int and clip.get("mode") in settings.DIFFICULTIES
            and _valid_tools(clip.get("tools", []))
            and isinstance(clip.get("code"), str) and isinstance(clip.get("cause"), str)
            # the date ends up in a GIF's file name, so it has to look like a date and nothing else
            and isinstance(clip.get("date"), str) and DATE.fullmatch(clip["date"]) is not None
            and (spawn is None or (isinstance(spawn, list) and len(spawn) == 2 and all(map(_is_time, spawn)))))


def spot_key(col, row):
    """How the save names a tile in a level's "spots" (deaths per tile)."""
    return f"{col},{row}"


def spot_cells(spots):
    """A level's saved spots as (col, row, deaths). The save cleans them on load (see _clean_counts)."""
    return [(*map(int, key.split(",")), deaths) for key, deaths in spots.items()]


def heat_strip(spots, cols, rows, bars):
    """Saved deaths along a level's route, squeezed into `bars` counts: left to right for
    wide levels, bottom to top for tall ones (the Climb)."""
    out = [0] * bars
    tall = rows > cols
    for c, r, deaths in spot_cells(spots):
        along = (rows - 1 - r) / rows if tall else c / cols
        out[min(bars - 1, max(0, int(along * bars)))] += deaths
    return out


# ------------------------------------------------------------------ browser storage
SAVE_KEY = "dont_even_bother_save_v4"
BACKUP_KEY = SAVE_KEY + "_backup"      # the browser's copy of a save we couldn't use
NOTHING = object()                     # "there is no save", as opposed to a save holding "null"


def browser_store():
    """The browser's localStorage, or None when we are not in a browser.

    A packaged .exe writes a file and a browser cannot, so the save has to go
    somewhere the page can reach. localStorage survives refreshes and tab
    closes, which is the whole point.
    """
    if not settings.WEB:
        return None
    try:
        import platform
        return platform.window.localStorage
    except Exception:
        return None


# ------------------------------------------------------------------ maths helpers
def clamp(value, low, high):
    """Keep a value between low and high."""
    return max(low, min(high, value))


def lerp(a, b, t):
    """Blend from a to b by t (0..1)."""
    return a + (b - a) * t


def lerp_colour(c1, c2, t):
    """Blend two RGB colours."""
    t = clamp(t, 0.0, 1.0)
    return tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))


def approach(value, target, amount):
    """Move value towards target by at most amount (never overshoots)."""
    if value < target:
        return min(value + amount, target)
    return max(value - amount, target)


def damp(current, target, smoothing, dt):
    """Frame-rate independent smooth follow."""
    return current + (target - current) * (1.0 - math.exp(-smoothing * dt))


def ease_out_cubic(t):
    t = clamp(t, 0.0, 1.0)
    return 1 - (1 - t) ** 3


def ease_in_out(t):
    t = clamp(t, 0.0, 1.0)
    return 3 * t * t - 2 * t * t * t


def ease_in_cubic(t):
    t = clamp(t, 0.0, 1.0)
    return t * t * t


def ease_out_back(t):
    t = clamp(t, 0.0, 1.0)
    c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2


def format_time(seconds):
    """Turn 83.456 into '1:23.45'."""
    if seconds is None:
        return "--:--.--"
    minutes = int(seconds // 60)
    secs = seconds - minutes * 60
    return f"{minutes}:{secs:05.2f}"


def rank_for_deaths(deaths):
    """Return (letter, comment) for the number of deaths in a clear.

    A cleared level with no recorded death count gets the bottom rank rather
    than crashing: a save can say "completed" without a number beside it.
    """
    if deaths is None:
        return RANKS[-1][0], RANKS[-1][2]
    for letter, limit, comment in RANKS:
        if deaths <= limit:
            return letter, comment
    return RANKS[-1][0], RANKS[-1][2]


# ------------------------------------------------------------------ save system
class SaveManager:
    """Stores progress, stats and settings in a JSON file next to the game.

    Progress is kept separately for each difficulty ("modes"), so beating
    Normal doesn't unlock anything in Brutal. Lifetime deaths are shared.
    """

    VERSION = 4

    def __init__(self, level_count, path=None, unlock_all=False):
        self.path = path or settings.SAVE_FILE
        self.level_count = level_count
        self.unlock_all = unlock_all
        self.dirty = False
        self.recovery = None
        self.write_blocked = False
        self.data = self._fresh_data()
        self.load()

    @staticmethod
    def _fresh_mode():
        return {"unlocked": 1, "levels": {}, "completed": False}

    @staticmethod
    def _fresh_extras():
        """Everything that is not campaign progress: currency, cosmetics, records."""
        return {
            "player_name": "",                # what the narrator calls you
            "spite": 0,                       # the currency, spent on cosmetics
            "cosmetics": {"unlocked": ["default"], "equipped": "default"},
            "achievements": {},               # id -> True once earned
            "death_causes": {},               # cause -> how many times it got you
            "ghost": {"best": {}, "beaten": []},   # old race results (before they were per difficulty)
            "gallery": [],                    # your latest deaths as replayable clips, newest first
            "speedrun": {},                   # mode -> act -> best whole-act run {"total", "splits"}
            "bribes": 0,                      # times you paid the narrator to shut up
            "daily": {},                      # {"date", "best"}: today's daily mutator, reset every day
            "finales": {},                    # mode -> {"101": best clean time}: the act finales, off the books
        }

    def _fresh_data(self):
        data = {
            "version": self.VERSION,
            "total_deaths": 0,
            "total_time": 0.0,
            "difficulty": None,
            "modes": {"normal": self._fresh_mode(), "brutal": self._fresh_mode()},
            "settings": dict(DEFAULT_SETTINGS),
        }
        data.update(self._fresh_extras())
        return data

    # -------------------------------------------------------------- disk
    def _read_raw(self):
        """The saved data, from wherever this platform keeps it, or NOTHING when there is none (or
        it couldn't be read). A save that isn't valid JSON is backed up before anything replaces it."""
        store = browser_store()
        if store is not None:
            try:
                text = store.getItem(SAVE_KEY)
            except Exception as err:
                print(f"[save] browser storage unreadable: {err}")
                return NOTHING
            if not text:
                return NOTHING
            try:
                return json.loads(text)
            except ValueError:
                self._start_fresh("is not valid JSON")
                return NOTHING
        if not os.path.exists(self.path):
            return NOTHING
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                return json.load(f)
        except OSError:
            self.recovery = ("The save could not be read.", None)
            self.write_blocked = True
            print(f"[save] Could not read '{self.path}', starting fresh.")
            return NOTHING
        except ValueError:
            self._start_fresh("is not valid JSON")
            return NOTHING

    def load(self):
        raw = self._read_raw()
        if raw is NOTHING:
            return
        if not isinstance(raw, dict):
            self._start_fresh("is not a save file")
            return
        try:
            self._migrate(raw)
            self._clean_counts()
        except (TypeError, ValueError, AttributeError, KeyError, OverflowError):   # OverflowError: Infinity
            self._start_fresh("holds values that make no sense")

    def _clean_counts(self):
        """What a hand-edited save may have broken in the records the game reads every frame or
        replays - death counts, runs, race results, act runs, death clips. Keep what's well-formed,
        drop the rest, once, here, so nothing downstream has to guess."""
        for mode in self.data["modes"].values():
            mode["levels"] = {key: stats for key, stats in mode["levels"].items() if isinstance(stats, dict)}
            for stats in mode["levels"].values():
                if not (type(stats.get("deaths", 0)) is int and stats.get("deaths", 0) >= 0):
                    stats["deaths"] = 0
                if not _is_time(stats.get("best_time")):
                    stats["best_time"] = None
                if not (type(stats.get("best_deaths")) is int and stats["best_deaths"] >= 0):
                    stats["best_deaths"] = None
                stats["completed"] = stats.get("completed") is True
                for field in ("spots", "causes"):
                    counts = stats.get(field, {})
                    if not isinstance(counts, dict):
                        counts = {}
                    stats[field] = {key: n for key, n in counts.items() if type(n) is int and n > 0
                                    and (field == "causes" or SPOT_KEY.fullmatch(key))}
                if type(stats.get("quits", 0)) is not int:
                    stats["quits"] = 0
                if not _valid_run(stats.get("run")):
                    stats["run"] = None
                top = stats.get("top")
                stats["top"] = [e for e in top if _valid_entry(e)][:settings.BOARD_SIZE] if isinstance(top, list) else []
                if not _is_time(stats.get("race_best")):
                    stats["race_best"] = None
                stats["bot_beaten"] = stats.get("bot_beaten") is True
                bests = stats.get("mutators")
                stats["mutators"] = ({k: t for k, t in bests.items() if _is_time(t)}
                                     if isinstance(bests, dict) else {})
        gallery = self.data.get("gallery")
        self.data["gallery"] = [c for c in gallery if _valid_clip(c)] if isinstance(gallery, list) else []
        tools = self.data["settings"].get("tools")
        self.data["settings"]["tools"] = ([t for t in settings.TOOLS if t in tools]   # a new list, never the default
                                          if isinstance(tools, list) else [])
        for key in ("bribes", "spite"):
            if not (type(self.data.get(key)) is int and self.data[key] >= 0):
                self.data[key] = 0
        daily = self.data.get("daily")
        if not (isinstance(daily, dict) and isinstance(daily.get("date"), str) and _is_time(daily.get("best"))):
            self.data["daily"] = {}
        old = self.data.get("ghost")                     # race results from before they were per difficulty
        old = old if isinstance(old, dict) else {}
        best, beaten = old.get("best"), old.get("beaten")
        self.data["ghost"] = {
            "best": {k: v for k, v in best.items() if _is_time(v)} if isinstance(best, dict) else {},
            "beaten": [n for n in beaten if isinstance(n, str)] if isinstance(beaten, list) else []}
        runs, clean = self.data.get("speedrun"), {}
        for mode, acts in (runs.items() if isinstance(runs, dict) else ()):
            if mode in settings.DIFFICULTIES and isinstance(acts, dict):
                clean[mode] = {act: run for act, run in acts.items() if isinstance(run, dict)
                               and _is_time(run.get("total")) and isinstance(run.get("splits"), list)
                               and all(_is_time(s) for s in run["splits"])}
        self.data["speedrun"] = clean
        finales = self.data.get("finales")
        self.data["finales"] = {mode: {key: t for key, t in bests.items() if _is_time(t)}
                                for mode, bests in (finales.items() if isinstance(finales, dict) else ())
                                if mode in settings.DIFFICULTIES and isinstance(bests, dict)}

    def _backup(self):
        """Copy a save we can't use before the next autosave overwrites it. Returns where the copy is."""
        store = browser_store()
        if store is not None:                  # one backup key in a browser: the latest broken save
            try:
                text = store.getItem(SAVE_KEY)
                if not text:
                    return None
                store.setItem(BACKUP_KEY, text)
            except Exception:
                return None
            return f"browser storage key {BACKUP_KEY}"
        base, ext = os.path.splitext(self.path)
        n = 1
        while os.path.exists(f"{base}.backup-{n}{ext}"):
            n += 1
        backup = f"{base}.backup-{n}{ext}"
        try:
            shutil.copyfile(self.path, backup)
        except OSError:
            return None
        return backup

    def _start_fresh(self, problem):
        backup = self._backup()
        self.recovery = (f"The save {problem}.", backup)
        self.write_blocked = backup is None
        self.data = self._fresh_data()
        kept = f" Kept a copy at '{backup}'." if backup else ""
        print(f"[save] '{self.path}' {problem}, starting fresh.{kept}")

    def _migrate(self, raw):
        version = raw.get("version")
        self.data["total_deaths"] = int(raw.get("total_deaths", 0))
        self.data["total_time"] = float(raw.get("total_time", 0.0))
        merged = dict(DEFAULT_SETTINGS)
        merged.update(raw.get("settings", {}))
        self.data["settings"] = merged
        if version in (3, self.VERSION):
            # v3 is v4 without the currency and cosmetics, so it just gains them
            self.data["difficulty"] = raw.get("difficulty")
            for mode in ("normal", "brutal"):
                self.data["modes"][mode].update(raw.get("modes", {}).get(mode, {}))
            for key, default in self._fresh_extras().items():
                value = raw.get(key, default)
                if isinstance(default, dict) and isinstance(value, dict):
                    merged_extra = dict(default)
                    merged_extra.update(value)
                    value = merged_extra
                self.data[key] = value
            self.dirty = version != self.VERSION
        elif version == 2:
            # v2 had one set of progress: it becomes Normal-mode progress
            self.data["modes"]["normal"] = {"unlocked": raw.get("unlocked", 1), "levels": raw.get("levels", {}),
                                            "completed": raw.get("game_completed", False)}
            self.dirty = True
        else:
            backup = self._backup()  # v1 or unknown (possibly from a newer build)
            self.recovery = ("The save uses an unsupported format. Lifetime deaths were retained.", backup)
            self.write_blocked = backup is None
            self.dirty = True     # only lifetime deaths survive

    def save(self):
        """Write to a temp file first, then swap it in, so a crash can't corrupt the save."""
        if self.write_blocked:
            return
        store = browser_store()
        if store is not None:
            try:
                store.setItem(SAVE_KEY, json.dumps(self.data))
                self.dirty = False
            except Exception as err:
                print(f"[save] Could not write browser save: {err}")
            return
        tmp_path = self.path + ".tmp"
        try:
            # packaged as an .exe the save lives in AppData, which may not
            # exist yet the first time someone runs the game
            folder = os.path.dirname(self.path)
            if folder:
                os.makedirs(folder, exist_ok=True)
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2)
            os.replace(tmp_path, self.path)
            self.dirty = False
        except OSError as err:
            print(f"[save] Could not write save file: {err}")

    def flush(self):
        if self.dirty:
            self.save()

    # -------------------------------------------------------------- settings
    @property
    def settings(self):
        return self.data["settings"]

    def set_setting(self, key, value):
        self.data["settings"][key] = value
        self.dirty = True

    # -------------------------------------------------------------- difficulty
    @property
    def difficulty(self):
        return self.data["difficulty"] or "normal"

    @property
    def difficulty_chosen(self):
        return self.data["difficulty"] is not None

    def set_difficulty(self, mode):
        self.data["difficulty"] = mode
        self.save()

    @property
    def mode(self):
        return self.data["modes"][self.difficulty]

    # -------------------------------------------------------------- progress (current difficulty)
    def level_stats(self, level_num, mode=None):
        levels = self.data["modes"][mode or self.difficulty]["levels"]
        stats = levels.setdefault(str(level_num), {})
        stats.setdefault("deaths", 0)
        stats.setdefault("best_time", None)
        stats.setdefault("best_deaths", None)
        stats.setdefault("completed", False)
        stats.setdefault("spots", {})      # spot_key(col, row) -> deaths on that tile
        stats.setdefault("causes", {})     # cause -> deaths on this level
        stats.setdefault("quits", 0)       # times you left it unfinished after dying on it
        stats.setdefault("run", None)      # your fastest verified clean run {"time", "code", "name", "date"}
        stats.setdefault("top", [])        # the fastest clean runs {"time", "name", "date"}, best first
        stats.setdefault("race_best", None)    # your best time racing the bot
        stats.setdefault("bot_beaten", False)
        stats.setdefault("mutators", {})   # mutator combo ("dark+mirror") -> your best clean time with it
        return stats

    def is_unlocked(self, level_num):
        return self.unlock_all or level_num <= self.mode["unlocked"]

    def highest_unlocked(self):
        if self.unlock_all:
            return self.level_count
        return min(self.mode["unlocked"], self.level_count)

    def record_death(self, level_num, cause=None, x=None, y=None):
        """Count a death: lifetime, per level, per cause, and (with a position) on its tile."""
        self.data["total_deaths"] += 1
        stats = self.level_stats(level_num)
        stats["deaths"] += 1
        if cause:
            causes = self.data["death_causes"]
            causes[cause] = causes.get(cause, 0) + 1
            stats["causes"][cause] = stats["causes"].get(cause, 0) + 1
        if x is not None and y is not None and cause != "restart":   # pressing R is not a place
            key = spot_key(int(x) // settings.TILE, int(y) // settings.TILE)
            stats["spots"][key] = stats["spots"].get(key, 0) + 1
        self.dirty = True
        return self.data["total_deaths"]

    def record_quit(self, level_num):
        self.level_stats(level_num)["quits"] += 1
        self.dirty = True

    # ------------------------------------------------------------------ name
    @property
    def player_name(self):
        return self.data.get("player_name", "")

    def set_name(self, name):
        self.data["player_name"] = name.strip()[:MAX_NAME]
        self.save()

    # -------------------------------------------------------------- currency
    @property
    def spite(self):
        return self.data["spite"]

    def add_spite(self, amount):
        if amount <= 0:
            return 0
        self.data["spite"] += int(amount)
        self.dirty = True
        return self.data["spite"]

    def spend_spite(self, amount):
        """Returns False and changes nothing if you cannot afford it."""
        if amount > self.data["spite"]:
            return False
        self.data["spite"] -= int(amount)
        self.save()
        return True

    def add_play_time(self, seconds):
        self.data["total_time"] += seconds
        self.dirty = True

    def record_clear(self, level_num, clear_time, deaths, bests=True):
        """Save a finished level. Returns (new best time?, new best deaths?).
        bests=False (a clear with a movement tool on): it counts as progress, your bests stay as they were."""
        stats = self.level_stats(level_num)
        stats["completed"] = True
        stats["quits"] = 0              # beating it forgives the rage quits (the Director stops easing)
        new_time = bests and (stats["best_time"] is None or clear_time < stats["best_time"])
        new_deaths = bests and (stats["best_deaths"] is None or deaths < stats["best_deaths"])
        if new_time:
            stats["best_time"] = round(clear_time, 3)
        if new_deaths:
            stats["best_deaths"] = deaths
        if level_num <= self.level_count and level_num + 1 > self.mode["unlocked"]:   # bonus levels unlock nothing
            self.mode["unlocked"] = min(level_num + 1, self.level_count)
        if level_num == self.level_count:
            self.mode["completed"] = True
        self.save()
        return new_time, new_deaths

    # -------------------------------------------------------------- records (current difficulty)
    def record_run(self, level_num, seconds, code):
        """A clean run that replayed to the same time (from the level start, no Coward Mode).
        The fastest is kept as your ghost, the fastest few as the level's board. True for a new best."""
        stats = self.level_stats(level_num)
        entry = {"time": round(seconds, 3), "name": self.player_name or "YOU", "date": today()}
        new_best = stats["run"] is None or seconds < stats["run"]["time"]
        if new_best:
            stats["run"] = {**entry, "code": code}
        stats["top"] = sorted(stats["top"] + [entry], key=lambda e: e["time"])[:settings.BOARD_SIZE]
        self.save()
        return new_best

    def record_race(self, level_num, seconds, beaten):
        """A race against the bot. True only the first time you beat it on this level and difficulty."""
        stats = self.level_stats(level_num)
        if stats["race_best"] is None or seconds < stats["race_best"]:
            stats["race_best"] = round(seconds, 3)
        first = beaten and not stats["bot_beaten"]
        if beaten:
            stats["bot_beaten"] = True
            if str(level_num) not in self.data["ghost"]["beaten"]:   # the THE GHOST award reads this list
                self.data["ghost"]["beaten"].append(str(level_num))
        self.save()
        return first

    def record_act_run(self, act, mode, splits):
        """A whole act in one go. Returns (new personal best?, the old best total or None)."""
        runs = self.data["speedrun"].setdefault(mode, {})
        old = runs.get(str(act))
        total = round(sum(splits), 3)
        new_best = old is None or total < old["total"]
        if new_best:
            runs[str(act)] = {"total": total, "splits": [round(s, 3) for s in splits]}
        self.save()
        return new_best, (old["total"] if old else None)

    def record_mutator_run(self, level_num, combo, seconds):
        """A proven clean run with mutators on. True for a new best with that combination."""
        bests = self.level_stats(level_num)["mutators"]
        new_best = combo not in bests or seconds < bests[combo]
        if new_best:
            bests[combo] = round(seconds, 3)
            self.save()
        return new_best

    def finale_best(self, number, mode=None):
        """Your best clean time on an act finale on this difficulty, or None."""
        return self.data["finales"].get(mode or self.difficulty, {}).get(str(number))

    def record_finale(self, number, seconds, mode=None):
        """A proven clean finale win. Off the books: nothing else is touched. True for a new best."""
        old = self.finale_best(number, mode)
        if old is not None and seconds >= old:
            return False
        self.data["finales"].setdefault(mode or self.difficulty, {})[str(number)] = round(seconds, 3)
        self.save()
        return True

    def daily_best(self, day):
        """Today's best on the daily mutator, or None (yesterday's best doesn't count)."""
        daily = self.data["daily"]
        return daily["best"] if daily.get("date") == day else None

    def record_daily(self, day, seconds):
        best = self.daily_best(day)
        if best is not None and seconds >= best:
            return False
        self.data["daily"] = {"date": day, "best": round(seconds, 3)}
        self.save()
        return True

    def add_death_clip(self, clip):
        """Keep a death as a replayable clip; only the latest few are kept, newest first."""
        self.data["gallery"].insert(0, clip)
        del self.data["gallery"][settings.DEATH_GALLERY_SIZE:]
        self.dirty = True

    def reset_progress(self):
        settings_copy = self.data["settings"]
        self.data = self._fresh_data()
        self.data["settings"] = settings_copy
        self.save()


# ------------------------------------------------------------------ camera
class Camera:
    """Follows the player (sideways, and up/down in tall levels) with look-ahead,
    and handles screen shake. Shake uses a 'trauma' value: hits add trauma,
    it fades out over time, and the shake is trauma squared so small hits stay subtle.
    """

    MAX_SHAKE = 22

    def __init__(self, level_width, level_height=VIRTUAL_H):
        self.level_width = level_width
        self.level_height = level_height
        self.x = 0.0
        self.y = float(max(0, level_height - VIRTUAL_H))
        self.look = 0.0
        self.trauma = 0.0
        self.time = random.uniform(0, 100)
        self.shake_scale = 1.0

    def _clamp_x(self, x):
        return clamp(x, 0, max(0, self.level_width - VIRTUAL_W))

    def _clamp_y(self, y):
        return clamp(y, 0, max(0, self.level_height - VIRTUAL_H))

    def _target_y(self, focus_y):
        # keep the player a bit below the middle so you can see what's coming from above
        return self._clamp_y(focus_y - VIRTUAL_H * 0.58)

    def snap(self, focus_x, focus_y=None):
        self.look = 0.0
        self.x = self._clamp_x(focus_x - VIRTUAL_W / 2)
        if focus_y is not None:
            self.y = self._target_y(focus_y)

    def update(self, dt, focus_x, facing, focus_y=None):
        self.time += dt
        self.look = damp(self.look, CAMERA_LOOKAHEAD * facing, 3.0, dt)
        target = self._clamp_x(focus_x + self.look - VIRTUAL_W / 2)
        self.x = damp(self.x, target, CAMERA_SMOOTH, dt)
        if focus_y is not None:
            self.y = damp(self.y, self._target_y(focus_y), CAMERA_SMOOTH * 0.9, dt)
        self.trauma = max(0.0, self.trauma - dt * 1.6)

    def add_trauma(self, amount):
        self.trauma = min(1.0, self.trauma + amount)

    def shake_offset(self):
        """Smooth pseudo-random shake built from layered sine waves."""
        power = (self.trauma ** 2) * self.MAX_SHAKE * self.shake_scale
        if power < 0.3:
            return 0, 0
        t = self.time * 38
        ox = math.sin(t * 1.1) * 0.6 + math.sin(t * 2.3 + 1.7) * 0.4
        oy = math.sin(t * 1.7 + 4.2) * 0.6 + math.sin(t * 2.9 + 0.3) * 0.4
        return int(ox * power), int(oy * power)

    def view_x(self):
        return int(round(self.x))

    def view_y(self):
        return int(round(self.y))
