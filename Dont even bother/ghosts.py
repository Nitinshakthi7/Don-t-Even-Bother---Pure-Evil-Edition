# I am adding comments for me to easily understand the codes
# ghosts.py - the bot you race against.
#
# The solver in dev_tools/ proved every level beatable by actually playing it,
# and saved the exact inputs it used. Those recordings are shipped with the
# game, so every level comes with a time that is provably achievable - not a
# designer's guess - and with a ghost that can run the route beside you.
#
# The ghost runs its own World. It never touches yours: it cannot push you,
# kill you, or change a single thing about your run.
#
# Runs are recorded as one input per physics step: (move, jump held, jump pressed, dash pressed).
# Because the World is deterministic, replaying those inputs in a fresh World (with the same
# tools) ends exactly the same way - so a recorded run is its own proof (see verify()).

import base64
import json
import os
import zlib

from settings import BASE_PATH, FIXED_DT, PHYSICS_HZ, MEDALS
from world import World

SOLUTIONS = os.path.join(BASE_PATH, "dev_tools", "solutions")
STEPS_PER_ACTION = 6                # must match dev_tools/level_solver.py
CODE_PREFIX = "1:"                  # values 0-11: every run without a dash, exactly as always
DASH_PREFIX = "2:"                  # values 0-23: the same, plus 12 on the steps that pressed dash
LIMITS = {CODE_PREFIX: 11, DASH_PREFIX: 23}
MAX_STEPS = 30 * 60 * PHYSICS_HZ    # half an hour of play; longer codes are refused

_cache = {}


# ------------------------------------------------------------------ recorded runs
def steps(actions):
    """The solver's actions as one (move, jump_held, jump_pressed) per physics step, exactly
    the way dev_tools/level_solver.apply plays them. Takes (move, jump) and (move, jump, repeats)."""
    prev = False
    for action in actions:
        move, jump = action[0], bool(action[1])
        repeats = action[2] if len(action) > 2 else 1
        for r in range(repeats):
            for i in range(STEPS_PER_ACTION):
                yield move, jump, jump and not prev and i == 0 and r == 0
        prev = jump


def pack(move, held, pressed, dash=False):
    """One physics step of input as a single number 0-23 (a run is a bytearray of these)."""
    return (move + 1) * 4 + bool(held) * 2 + bool(pressed) + bool(dash) * 12


def unpack(value):
    """(move, held, pressed, dash): the arguments World.step takes after dt."""
    dash, value = divmod(value, 12)
    return value // 4 - 1, bool(value & 2), bool(value & 1), bool(dash)


def encode(run):
    """A recorded run (bytes of pack() values) as a short text code."""
    run = bytes(run)
    prefix = DASH_PREFIX if max(run, default=0) > LIMITS[CODE_PREFIX] else CODE_PREFIX
    return prefix + base64.urlsafe_b64encode(zlib.compress(run, 9)).decode("ascii")


def decode(code):
    """The run bytes back from a code. Raises ValueError for anything that isn't a valid code."""
    prefix = code[:2] if isinstance(code, str) else None
    if prefix not in LIMITS:
        raise ValueError("not a run code")
    try:
        packed = base64.b64decode(code[len(prefix):].encode("ascii"), altchars=b"-_", validate=True)
        stream = zlib.decompressobj()
        run = stream.decompress(packed, MAX_STEPS + 1)   # capped: a tiny code can't eat memory
    except (ValueError, zlib.error) as err:
        raise ValueError("not a run code") from err
    if not stream.eof or len(run) > MAX_STEPS or any(b > LIMITS[prefix] for b in run):
        raise ValueError("run code is cut short, too long or damaged")
    return run


def medal(seconds, par_seconds):
    """GOLD / SILVER / BRONZE for a clean run against the bot's par, or None."""
    if seconds is None or not par_seconds:
        return None
    return next((name for limit, name in MEDALS if seconds <= par_seconds * limit), None)


def verify(level_def, difficulty, code, spawn=None, tools=frozenset()):
    """Play a recorded run in a fresh World and return (final state, game time).
    `spawn` is the checkpoint the attempt started from (None = the level's start),
    `tools` the ones it was recorded with."""
    world = World(level_def, difficulty, tools=tools)
    if spawn is not None:
        world.checkpoint_spawn = tuple(spawn)
        world.reset()
    for value in decode(code):
        world.step(FIXED_DT, *unpack(value))
        world.events.clear()
        if world.state != "play":
            break
    return world.state, world.time


def path_for(level_number, difficulty):
    return os.path.join(SOLUTIONS, difficulty, f"level_{level_number:02d}.json")


def load(level_number, difficulty):
    """The recording for a level, or None when there isn't one."""
    key = (level_number, difficulty)
    if key not in _cache:
        path = path_for(level_number, difficulty)
        try:
            with open(path, encoding="utf-8") as f:
                _cache[key] = json.load(f)
        except (OSError, ValueError):
            _cache[key] = None
    return _cache[key]


def available(level_number, difficulty):
    return load(level_number, difficulty) is not None


def par(level_number, difficulty):
    """How long the bot took, in seconds, or None if it never ran this one."""
    data = load(level_number, difficulty)
    if not data:
        return None
    if "seconds" in data:
        return data["seconds"]
    # older recordings did not store the time; the action count is a close guess
    return round(len(data["actions"]) * STEPS_PER_ACTION * FIXED_DT, 3)


class Ghost:
    """Replays the bot's inputs in its own copy of the level, in real time.

    It steps exactly the way dev_tools/level_solver.py does, so what you watch
    is the same run that was verified, not an approximation of it.
    """

    def __init__(self, level_def, difficulty, run=None, tools=frozenset()):
        """run is one of your own saved runs ({"time", "code"}); without one it's the bot.
        Saved runs are clean ones, so `tools` stays empty unless a run was made with some."""
        if run is not None:
            try:
                self.steps = [unpack(value) for value in decode(run["code"])]
            except ValueError:
                self.steps = []             # a damaged code: the ghost just doesn't show up
            self.par = run["time"]
        else:
            data = load(level_def.number, difficulty)
            self.steps = list(steps(data["actions"])) if data else []
            self.par = par(level_def.number, difficulty) or 0.0
        self.world = World(level_def, difficulty, tools=tools)
        self.index = 0          # which physics step of the recording comes next
        self.finished = not self.steps
        self.time = 0.0

    @property
    def player(self):
        return self.world.player

    @property
    def won(self):
        return self.world.state == "won"

    def step(self, dt=FIXED_DT):
        """One physics step of the recording."""
        if self.finished or self.index >= len(self.steps):
            self.finished = True
            return
        self.world.step(dt, *self.steps[self.index])
        self.world.events.clear()
        self.time += dt
        self.index += 1
        if self.world.state != "play":
            self.finished = True

    def reset(self, level_def, difficulty):
        self.__init__(level_def, difficulty)
