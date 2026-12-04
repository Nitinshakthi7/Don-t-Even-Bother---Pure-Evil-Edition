# I am adding comments for me to easily understand the codes
# levels.py - all ten levels, drawn as text maps plus a list of "triggers".
#
# MAP LEGEND: see TILES in world.py - every map character, in one place (18 rows tall, 40x40 tiles).
# Levels can add their own characters with `legend`, e.g. a spike that
# belongs to group "1" so it falls together with the group's blocks, or a
# pressure plate ("plate", group, True, action) that drops / vanishes / reveals a group.
#
# TRIGGERS: when the player touches `area` (col, row, width, height in tiles)
# the `actions` run in order:
#   ("drop", g)                  group falls (and crushes)
#   ("move", g, dx, dy, secs)    group slides by dx, dy tiles
#   ("vanish", g) / ("appear", g)
#   ("say", text[, secs])        the narrator talks
#   ("goal", col, row)           the exit door runs away
#   ("saw", id)                  switch on a saw
#   ("fire", col, row, dx, dy[, speed])   shoot an arrow
#   ("reverse", True/False)      swap left and right
#   ("dark", True/False)         lights off / on
#   ("echo", secs)               your shadow starts chasing you, secs behind
#   ("shake", amount) ("sound", name) ("wait", secs) ("repeat", index)

import json
import math
from dataclasses import dataclass, field, fields, asdict, replace, MISSING


@dataclass
class Trigger:
    area: tuple
    actions: list
    once: bool = True
    grounded: bool = False      # only fires while the player is standing, never mid-jump


@dataclass
class SawDef:
    path: list
    speed: float = 4.0
    radius: float = 0.7
    active: bool = True
    mode: str = "pingpong"
    saw_id: str = None
    track: bool = True


@dataclass
class LaserDef:
    col: int
    row: int
    dx: int
    dy: int
    on: float = 1.0
    off: float = 1.5
    offset: float = 0.0


@dataclass
class CannonDef:
    col: int
    row: int
    dx: int
    dy: int
    period: float = 2.0
    speed: float = 6.0
    offset: float = 0.0


@dataclass
class WindDef:
    area: tuple                 # (col, row, width, height) in tiles
    fx: float = 0.0             # sideways drift in pixels per second (you can't out-run it easily)
    fy: float = 0.0             # vertical drift it pulls you to, in pixels per second (negative = updraft)


@dataclass
class LevelDef:
    number: int
    name: str
    tagline: str
    theme: str
    rows: list
    intro: str = ""
    legend: dict = field(default_factory=dict)
    triggers: list = field(default_factory=list)
    saws: list = field(default_factory=list)
    dark: bool = False
    music: str = "game"
    act: int = 1
    # extra map edits: {"normal": [...], "brutal": [...]} of (col, row, text).
    # Brutal gets the normal edits too, plus its own.
    edits: dict = field(default_factory=dict)
    brutal_triggers: list = field(default_factory=list)
    brutal_saws: list = field(default_factory=list)
    # route hints for the level-solver bot (tiles). Players never see these.
    waypoints: list = field(default_factory=list)
    lasers: list = field(default_factory=list)
    cannons: list = field(default_factory=list)
    winds: list = field(default_factory=list)
    blink_period: float = 1.3
    # seconds per attempt before the clock kills you ("time"); None = no clock (the finales have one)
    time_limit: float = None

    def __post_init__(self):
        width = max(len(r) for r in self.rows)
        for i, r in enumerate(self.rows):
            if len(r) != width:
                raise ValueError(f"Level {self.number}: row {i} is {len(r)} wide, expected {width}")
        if len(self.rows) < 18:
            raise ValueError(f"Level {self.number}: needs at least 18 rows, has {len(self.rows)}")
        for mode, edits in self.edits.items():
            for col, row, text in edits:
                if row >= len(self.rows) or col + len(text) > width:
                    raise ValueError(f"Level {self.number}: {mode} edit {text!r} at ({col},{row}) is off the map")


# ------------------------------------------------------------------ the codec
# A level as plain JSON-able data and back, for level packs and share codes. from_dict is the
# trust boundary: that data comes from strangers, so every field is type- and range-checked here
# and anything off raises ValueError. (The map's characters, P/G and groups are checked after,
# by world.validate_level.) Limits sit a little above what the shipped levels use.
MAX_ROWS, MAX_WIDTH, MAX_TILES = 240, 600, 12000
DIRECTIONS = ("up", "down", "left", "right")
# a legend ("plate", group, True, action): a pressure plate that runs (action, group) once you stand on it
PLATE_ACTIONS = ("drop", "vanish", "appear")


def to_dict(defn):
    """A level as plain data: dicts, lists, strings and numbers (tuples become lists)."""
    return json.loads(json.dumps(asdict(defn)))


def _need(ok, what):
    if not ok:
        raise ValueError(what)


def _num(lo, hi, whole=False):
    def check(v, what):
        _need(type(v) is int or (type(v) is float and not whole and math.isfinite(v)),
              f"{what} must be a {'whole ' if whole else ''}number")
        _need(lo <= v <= hi, f"{what} must be between {lo} and {hi}")
        return v
    return check


def _text(limit, empty=True):
    def check(v, what):
        _need(type(v) is str and len(v) <= limit and (empty or v) and v.isprintable(),
              f"{what} must be printable text, up to {limit} characters")
        return v
    return check


def _flag(v, what):
    _need(type(v) is bool, f"{what} must be true or false")
    return v


def _one_of(*options):
    def check(v, what):
        _need(v in options and type(v) is str, f"{what} must be one of {', '.join(options)}")
        return v
    return check


def _items(v, what, limit, check, low=0):
    """A list of at most `limit` things, each passed through check(item, label)."""
    _need(type(v) is list and low <= len(v) <= limit, f"{what} must be a list of {low} to {limit}")
    return [check(item, f"{what}[{i}]") for i, item in enumerate(v)]


def _tuple(*checks, optional=()):
    """A fixed-length list (some trailing parts optional) -> a tuple, each part checked."""
    def check(v, what):
        _need(type(v) is list and len(checks) <= len(v) <= len(checks) + len(optional),
              f"{what} must be a list of {len(checks)}" + (f" to {len(checks) + len(optional)}" if optional else ""))
        return tuple(c(x, f"{what}[{i}]") for i, (c, x) in enumerate(zip(checks + optional, v)))
    return check


_COL, _ROW = _num(-5, MAX_WIDTH + 5, whole=True), _num(-5, MAX_ROWS + 5, whole=True)
_TILE_COL, _TILE_ROW = _num(0, MAX_WIDTH, whole=True), _num(0, MAX_ROWS, whole=True)
_SIZE = _num(1, MAX_WIDTH, whole=True)
_STEP, _SECS, _WAIT, _UNIT = _num(-100, 100), _num(0.05, 30), _num(0, 60), _num(-1, 1)
_GROUP, _NAME = _text(8, empty=False), _text(24, empty=False)
_AREA = _tuple(_TILE_COL, _TILE_ROW, _SIZE, _SIZE)

# trigger action -> (the arguments it needs, the ones it may add). Must match world.TRIGGER_ACTIONS.
ACTION_ARGS = {
    "drop": ((_GROUP,), ()), "vanish": ((_GROUP,), ()), "appear": ((_GROUP,), ()),
    "move": ((_GROUP, _STEP, _STEP, _SECS), ()),
    "say": ((_text(120, empty=False),), (_SECS,)),
    "shake": ((_num(0, 3),), ()),
    "sound": ((_NAME,), ()),
    "goal": ((_TILE_COL, _TILE_ROW), ()),
    "saw": ((_GROUP,), ()),
    "fire": ((_COL, _ROW, _UNIT, _UNIT), (_num(0.5, 40),)),
    "reverse": ((_flag,), ()), "dark": ((_flag,), ()),
    "echo": ((_num(0.1, 10),), ()),
    "wait": ((_WAIT,), ()),
    "repeat": ((), (_num(0, 63, whole=True),)),
}


def _action(v, what):
    _need(type(v) is list and v and type(v[0]) is str and v[0] in ACTION_ARGS, f"{what} is not a trigger action")
    need, extra = ACTION_ARGS[v[0]]
    return (v[0], *_tuple(*need, optional=extra)(v[1:], f"{what} ({v[0]})"))


def _record(cls, spec, v, what, **fixed):
    """A dataclass from a dict: `spec` maps each allowed field to its check; fields with a default may
    be left out; `fixed` fields come from the caller, not the data."""
    who = what or "the level"                         # the level itself has no path; its parts do
    _need(type(v) is dict, f"{who} must be an object")
    unknown = set(v) - set(spec)
    _need(not unknown, f"{who} has fields it doesn't know: {', '.join(sorted(unknown))}")
    missing = [f.name for f in fields(cls) if f.default is MISSING and f.default_factory is MISSING
               and f.name not in v and f.name not in fixed]
    _need(not missing, f"{who} needs {', '.join(missing)}")
    return cls(**fixed, **{key: spec[key](value, f"{what}.{key}" if what else key) for key, value in v.items()})


def _true(v, what):
    _need(v is True, f"{what} must be true")
    return v


def _legend_entry(v, what):
    _need(type(v) is list and v and v[0] in ("block", "spike", "plate"),
          f"{what} must start with \"block\", \"spike\" or \"plate\"")
    if v[0] == "spike":
        return _tuple(_one_of("spike"), _GROUP, _flag, optional=(_one_of(*DIRECTIONS),))(v, what)
    if v[0] == "plate":
        return _tuple(_one_of("plate"), _GROUP, _true, _one_of(*PLATE_ACTIONS))(v, what)
    return _tuple(_one_of("block"), _GROUP, _flag)(v, what)


def _legend(v, what):
    _need(type(v) is dict and len(v) <= 32, f"{what} must be an object of up to 32 characters")
    for ch in v:
        _need(len(ch) == 1 and not "\ud800" <= ch <= "\udfff", f"{what}: {ch!r} must be one character")
    return {ch: _legend_entry(entry, f"{what}[{ch!r}]") for ch, entry in v.items()}


def _rows_of(v, what):
    rows = _items(v, what, MAX_ROWS, lambda r, w: r, low=18)
    _need(all(type(r) is str and 18 <= len(r) <= MAX_WIDTH for r in rows), f"{what} must be text rows, 18 to "
                                                                          f"{MAX_WIDTH} wide")
    _need(len(rows) * len(rows[0]) <= MAX_TILES, f"{what}: the map is bigger than {MAX_TILES} tiles")
    _need(not any("\ud800" <= ch <= "\udfff" for r in rows for ch in r), f"{what} holds broken characters")
    return rows


def _edits(v, what):
    _need(type(v) is dict and set(v) <= {"normal", "brutal"}, f"{what} must be an object with normal / brutal")
    edit = _tuple(_TILE_COL, _TILE_ROW, _text(MAX_WIDTH, empty=False))
    return {mode: _items(lst, f"{what}.{mode}", 64, edit) for mode, lst in v.items()}


_TRIGGER = {"area": _AREA, "actions": lambda v, w: _items(v, w, 32, _action), "once": _flag, "grounded": _flag}
_POINT = _tuple(_num(-5, MAX_WIDTH + 5), _num(-5, MAX_ROWS + 5))          # saws can sit between tiles
_SAW = {"path": lambda v, w: _items(v, w, 16, _POINT, low=2), "speed": _num(0, 20),
        "radius": _num(0.2, 3), "active": _flag, "mode": _one_of("pingpong", "loop"),
        "saw_id": lambda v, w: None if v is None else _GROUP(v, w), "track": _flag}
_SHOOTER = {"col": _TILE_COL, "row": _TILE_ROW, "dx": _num(-1, 1, whole=True), "dy": _num(-1, 1, whole=True),
            "offset": _num(0, 60)}
_LASER = {**_SHOOTER, "on": _num(0.1, 10), "off": _num(0.1, 10)}
_CANNON = {**_SHOOTER, "period": _num(0.3, 20), "speed": _num(0.5, 40)}
_WIND = {"area": _AREA, "fx": _num(-2000, 2000), "fy": _num(-2000, 2000)}


def _many(cls, spec, limit=64):
    return lambda v, what: _items(v, what, limit, lambda item, w: _record(cls, spec, item, w))


def _aimed(cls, spec):
    """Lasers and cannons point straight up, down, left or right (a laser aimed nowhere never
    finds the end of its beam, and the game hangs)."""
    def check(item, what):
        shooter = _record(cls, spec, item, what)
        _need(abs(shooter.dx) + abs(shooter.dy) == 1, f"{what} must point up, down, left or right")
        return shooter
    return lambda v, what: _items(v, what, 64, check)


_LEVEL = {
    "name": _text(40, empty=False), "tagline": _text(80), "intro": _text(160),
    "theme": _NAME, "music": _NAME, "rows": _rows_of, "legend": _legend,
    "triggers": _many(Trigger, _TRIGGER), "brutal_triggers": _many(Trigger, _TRIGGER),
    "saws": _many(SawDef, _SAW), "brutal_saws": _many(SawDef, _SAW),
    "lasers": _aimed(LaserDef, _LASER), "cannons": _aimed(CannonDef, _CANNON), "winds": _many(WindDef, _WIND),
    "dark": _flag, "act": _num(0, 9, whole=True), "edits": _edits,
    "waypoints": lambda v, w: _items(v, w, 256, _tuple(_TILE_COL, _TILE_ROW)),
    "blink_period": _num(0.3, 10),
    "time_limit": lambda v, w: None if v is None else _num(5, 600)(v, w),
}


def from_dict(data, number):
    """A LevelDef from untrusted data shaped like to_dict's. Raises ValueError for anything off.
    `number` is the caller's (a pack's levels get numbers when loaded); any number in the data is ignored."""
    _need(type(data) is dict, "a level must be an object")
    data = {k: v for k, v in data.items() if k != "number"}
    return _record(LevelDef, _LEVEL, data, "", number=number)


def _rows(*parts):
    """Helper so maps can repeat identical rows: _rows(("...", 5), "...#")."""
    out = []
    for p in parts:
        if isinstance(p, tuple):
            out.extend([p[0]] * p[1])
        else:
            out.append(p)
    return out


LEVELS = [
    # ------------------------------------------------------------------ 1
    LevelDef(
        1, "First Doubt", "WALK RIGHT. HOW HARD CAN IT BE?", "ruins",
        intro="Walk right. Touch the door. It's really that simple.",
        rows=_rows(
            ("." * 48, 14),
            "..P......^^...h.....X.....................G.....",
            "#" * 26 + "1111" + "#" * 18,
            ("#" * 26 + "1111" + "#" * 18, 2),
        ),
        triggers=[
            Trigger((26, 11, 4, 4), [("drop", "1"), ("sound", "rumble")]),
            Trigger((39, 9, 2, 6), [("goal", 45, 14), ("say", "Nope. Bit further.")]),
        ],
    ),
    # ------------------------------------------------------------------ 2
    LevelDef(
        2, "Trust Issues", "THE FLOOR HAS TRUST ISSUES", "ruins",
        intro="The floor has trust issues. So should you.",
        rows=_rows(
            ("." * 50, 10),
            "." * 32 + "i" + "." * 17,
            ("." * 50, 2),
            "." * 13 + "ccc" + ".." + "ccc" + ".." + "xxx" + ".." + "###" + "..." + "###" + "." * 13,
            "..P....." + "###" + "." * 35 + "G...",
            ("######" + "." * 33 + "#" * 11, 3),
        ),
    ),
    # ------------------------------------------------------------------ 3
    LevelDef(
        3, "Look Up", "NOTHING UP THERE. PROMISE.", "ruins",
        intro="Nothing up there. Promise.",
        rows=_rows(
            ("......" + "#" * 40 + "......", 8),
            "......" + "#####" + "11" + "#######" + "2" * 14 + "#" * 12 + "......",
            "..........." + "aa" + "......." + "b" * 14 + "." * 18,
            ("." * 52, 4),
            "..P" + "." * 24 + "^^" + "." * 20 + "G..",
            ("#" * 52, 3),
        ),
        legend={"a": ("spike", "1", True), "b": ("spike", "2", True)},
        triggers=[
            Trigger((9, 9, 2, 6), [("drop", "1")]),
            Trigger((18, 9, 2, 6), [("say", "Keep up."), ("sound", "rumble"), ("move", "2", 0, 4, 2.4)]),
            Trigger((40, 9, 2, 6), [("fire", 51, 14, -1, 0, 14)]),
        ],
    ),
    # ------------------------------------------------------------------ 4
    LevelDef(
        4, "Dead End", "SOME WALLS ARE JUST SUGGESTIONS", "grove",
        intro="Nature is beautiful. And sharp.",
        rows=_rows(
            ("." * 39 + "#" * 17, 7),
            "." * 42 + "#" * 14,
            "." * 41 + "X" + "#" * 14,
            ("." * 40 + "##" + "." * 14, 2),
            "." * 37 + "##" + "." + "##" + "." * 14,
            "." * 26 + "####" + "." * 10 + "##" + "." * 14,
            "." * 35 + "##" + "..." + "~~" + "." * 14,
            "..P" + "." * 18 + "B" + "." * 18 + "~~" + "." * 10 + "G...",
            ("#" * 22 + "." * 12 + "#" * 22, 3),
        ),
        saws=[
            SawDef([(6, 14), (12, 14)], speed=4),
            SawDef([(18, 16.5), (18, 14)], speed=5, active=False, saw_id="pop", track=False),
            SawDef([(24, 10), (29, 10)], speed=3),
        ],
        triggers=[
            Trigger((14, 9, 2, 6), [("saw", "pop")]),
            Trigger((38, 12, 1, 3), [("say", "Dead end. Might as well quit.")]),
        ],
    ),
    # ------------------------------------------------------------------ 5
    LevelDef(
        5, "Lights Out", "WHO TURNED OFF THE LIGHTS?", "grove",
        intro="Bit gloomy in here, isn't it?",
        rows=_rows(
            ("." * 50, 11),
            "." * 20 + "h" + "." * 29,
            "." * 19 + "###" + ".." + "ccc" + "." * 9 + "^" + "." * 13,
            "." * 14 + "#x#" + "." * 12 + "###" + ".." + "###" + "." * 13,
            "..P......" + "###" + "." * 27 + "###" + "...X.G..",
            ("#" * 8 + "." * 34 + "#" * 8, 3),
        ),
        triggers=[
            Trigger((5, 8, 2, 7), [("say", "Let me get the lights for you."), ("wait", 0.6), ("dark", True)]),
            Trigger((42, 8, 1, 7), [("dark", False), ("say", "Let there be light. And doors.")]),
        ],
    ),
    # ------------------------------------------------------------------ 6
    LevelDef(
        6, "Wrong Way", "LEFT IS RIGHT. RIGHT IS WRONG.", "foundry",
        intro="This one is straightforward. Mostly.",
        rows=_rows(
            ("." * 30 + "#" * 11 + "." * 13, 4),
            ("." * 32 + "11" + "..." + "22" + "." * 15, 5),
            ("." * 54, 3),
            "." * 17 + "###" + "." * 34,
            "." * 12 + "###" + "." * 7 + "###" + "." * 29,
            "..P" + "." * 48 + "G..",
            ("#" * 10 + "." * 18 + "#" * 26, 3),
        ),
        triggers=[
            Trigger((7, 9, 2, 6), [("say", "Controls are overrated."), ("reverse", True)]),
            Trigger((28, 9, 1, 6), [("reverse", False), ("say", "Better? Good. Now mind your head.")]),
            Trigger((29, 9, 1, 6), [("move", "1", 0, 6, 0.12), ("shake", 0.35), ("sound", "slam"), ("wait", 0.35),
                                    ("move", "1", 0, -6, 0.7), ("wait", 0.55), ("repeat", 0)]),
            Trigger((29, 9, 1, 6), [("wait", 0.8), ("move", "2", 0, 6, 0.12), ("shake", 0.35), ("sound", "slam"),
                                    ("wait", 0.35), ("move", "2", 0, -6, 0.7), ("wait", 0.55), ("repeat", 1)]),
            Trigger((45, 9, 1, 6), [("fire", 53, 14, -1, 0, 12)]),
        ],
    ),
    # ------------------------------------------------------------------ 7
    LevelDef(
        7, "Runaway", "JUST GRAB THE DOOR", "foundry",
        intro="Just grab the door. How hard can it be?",
        rows=_rows(
            ("." * 56, 6),
            "." * 50 + "######",
            "." * 56,
            "." * 47 + "##" + "." * 7,
            "." * 30 + "#" * 15 + "." * 11,
            "." * 56,
            "." * 27 + "cc" + "." * 27,
            "." * 56,
            "." * 14 + "111" + "." * 7 + "cc" + "." * 30,
            "..P......." + "G" + "." * 22 + "^" * 8 + "." * 15,
            ("#" * 13 + "." * 9 + "#" * 34, 3),
        ),
        triggers=[
            Trigger((0, 0, 4, 18), [("move", "1", 4, 0, 1.5), ("wait", 0.35), ("move", "1", -4, 0, 1.5),
                                    ("wait", 0.35), ("repeat", 0)]),
            Trigger((7, 10, 2, 5), [("goal", 53, 5), ("say", "Catch me if you can!")]),
            Trigger((38, 4, 2, 5), [("goal", 43, 14), ("say", "Actually, it's cosier down there.")]),
        ],
        waypoints=[(12, 14), (15, 12), (23, 14), (24, 12), (28, 10), (31, 8), (45, 14)],   # solver: platform, stairs, bridge, drop
    ),
    # ------------------------------------------------------------------ 8
    LevelDef(
        8, "Rising Tension", "UP IS THE ONLY WAY OUT", "foundry",
        intro="Up is the only way out.",
        rows=_rows(
            ("." * 40, 2),
            "." * 38 + "G.",
            "." * 32 + "###." + "####",
            "." * 29 + "h" + "." * 10,
            "." * 27 + "###" + "." * 10,
            "." * 40,
            "." * 23 + "##" + "." * 15,
            "." * 40,
            "." * 18 + "###" + "." * 19,
            "." * 13 + "ccc" + "." * 24,
            "." * 40,
            "." * 8 + "###" + "." * 29,
            "..P" + "." * 37,
            "######" + "." * 34,
            "." * 40,
            "l" * 40,
            "L" * 40,
        ),
        legend={"l": ("spike", "L", True), "L": ("block", "L", True)},
        triggers=[
            Trigger((4, 0, 2, 18), [("say", "Is it getting hot in here?"), ("sound", "rumble"), ("wait", 0.6),
                                    ("move", "L", 0, -6, 4.8), ("say", "Faster, maybe?"), ("move", "L", 0, -6, 3.6)]),
        ],
    ),
    # ------------------------------------------------------------------ 9
    LevelDef(
        9, "Deja Vu", "HAVEN'T WE BEEN HERE BEFORE?", "abyss",
        intro="Level 1 again? Lazy developers.", music="abyss",
        rows=_rows(
            ("." * 48, 14),
            "..P......^^.....hh..G.....................X..X..",
            ("#" * 48, 3),
        ),
        triggers=[
            Trigger((26, 8, 4, 5), [("fire", 47, 11, -1, 0, 18)]),
            Trigger((33, 9, 1, 6), [("say", "Almost there. Trust me.")]),
        ],
    ),
    # ------------------------------------------------------------------ 10
    LevelDef(
        10, "The Final Lie", "EVERYTHING. ALL AT ONCE.", "abyss",
        intro="Everything you've learned. All at once.", music="abyss",
        rows=_rows(
            ("." * 25 + "#" * 11 + "." * 28 + "#" * 6 + "..", 4),
            ("." * 27 + "11" + ".." + "22" + "." * 31 + "#" * 6 + "..", 5),
            "." * 66 + "99" + "....",
            "." * 66 + "zz" + "....",
            "." * 72,
            "." * 16 + "###" + "." * 53,
            "." * 11 + "ccc" + "." * 58,
            "..P" + "." * 19 + "K" + "." * 22 + "qq" + "." * 11 + "K" + ".." + "G" + "." * 10,
            ("#" * 9 + "." * 12 + "#" * 15 + "3333" + "4444" + "5555" + "6666" + "7777" + "#" * 16, 3),
        ),
        # its legend (z, q, w, r) lives in ACT1_EXTRAS below, which replaces the whole dict
        saws=[SawDef([(14.5, 9), (14.5, 13.5)], speed=4)],
        triggers=[
            Trigger((24, 9, 1, 6), [("move", "1", 0, 6, 0.12), ("shake", 0.35), ("sound", "slam"), ("wait", 0.35),
                                    ("move", "1", 0, -6, 0.7), ("wait", 0.55), ("repeat", 0)]),
            Trigger((24, 9, 1, 6), [("wait", 0.8), ("move", "2", 0, 6, 0.12), ("shake", 0.35), ("sound", "slam"),
                                    ("wait", 0.35), ("move", "2", 0, -6, 0.7), ("wait", 0.55), ("repeat", 1)]),
            Trigger((38, 9, 1, 6), [("say", "RUN."), ("sound", "rumble"), ("shake", 0.4), ("wait", 0.4),
                                    ("drop", "3"), ("wait", 0.5), ("drop", "4"), ("wait", 0.5), ("drop", "5"),
                                    ("wait", 0.5), ("drop", "6"), ("wait", 0.5), ("drop", "7")]),
            Trigger((60, 9, 1, 6), [("goal", 70, 14), ("say", "So close. So, so close.")]),
            Trigger((63, 10, 2, 5), [("drop", "9")]),
        ],
    ),
]


# ---------------------------------------------------------------------------------------------
# Act I toughening. "normal" edits make every level a little meaner; "brutal" edits are added on
# top of those in Brutal mode. Each edit is (col, row, text) written over the map.
ACT1_EXTRAS = {
    1: dict(edits={"normal": [(33, 14, "^"), (38, 14, "e")],
                   "brutal": [(9, 14, "^^^"), (17, 14, "h"), (31, 14, "h"), (37, 14, "h"), (44, 14, "S")]},
            brutal_triggers=[Trigger((43, 9, 1, 6), [("goal", 47, 14), ("say", "Still no.")])]),
    2: dict(edits={"normal": [(42, 14, "^"), (47, 14, "e")],
                   "brutal": [(8, 14, "ccc"), (29, 13, "c"), (44, 14, "h"), (36, 9, "o")]}),
    3: dict(edits={"normal": [(36, 14, "^"), (34, 9, "u")],
                   "brutal": [(27, 14, "^^"), (15, 14, "h"), (42, 9, "u")]},
            waypoints=[(9, 14), (17, 14), (25, 14), (31, 14), (39, 14)],
            brutal_triggers=[Trigger((40, 9, 2, 6), [("wait", 0.35), ("fire", 51, 12, -1, 0, 14)])]),
    4: dict(edits={"normal": [(46, 14, "^"), (48, 10, "o")],
                   "brutal": [(49, 14, "h"), (28, 11, "h"), (44, 14, "e")]},
            brutal_saws=[SawDef([(43, 12), (50, 12)], speed=3)]),
    5: dict(edits={"normal": [(31, 12, "^"), (43, 14, "m")],
                   "brutal": [(10, 14, "x"), (40, 13, "h")]}),
    6: dict(edits={"normal": [(19, 11, "^"), (46, 10, "o")],
                   "brutal": [(12, 12, "h"), (40, 14, "h")]},
            brutal_triggers=[Trigger((36, 9, 1, 6), [("fire", 53, 13, -1, 0, 12)])]),
    7: dict(edits={"normal": [(35, 8, "^"), (40, 8, "e")],
                   "brutal": [(42, 8, "h"), (40, 8, "S"), (24, 13, "cx")]}),
    8: dict(edits={"normal": [(20, 8, "^"), (26, 1, "o")],
                   "brutal": [(8, 12, "ccc"), (24, 7, "x"), (10, 6, "o")]}),
    9: dict(edits={"normal": [(12, 14, "^")],
                   "brutal": [(19, 14, "h"), (6, 14, "h")]}),
    10: dict(legend={"z": ("spike", "9", True), "q": ("spike", "5", True), "w": ("spike", "6", True),
                     "r": ("spike", "4", True)},
             edits={"normal": [(50, 14, "w")],
                    "brutal": [(41, 14, "r"), (5, 14, "h"), (64, 14, "h"), (50, 8, "o")]},
             # your own shadow starts chasing you from the first checkpoint
             more_triggers=[Trigger((23, 9, 1, 6), [("echo", 1.6), ("say", "Don't look back.")])]),
}


def _toughen(level, extras):
    extras = dict(extras)
    more = extras.pop("more_triggers", [])
    return replace(level, triggers=list(level.triggers) + more, **extras)


LEVELS = [_toughen(level, ACT1_EXTRAS.get(level.number, {})) for level in LEVELS]
