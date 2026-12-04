# I am adding comments for me to easily understand the codes
# director.py - the narrator's brain: which line it says when you die.
#
# Pure functions over plain numbers (no pygame, no save file), so the rules can
# be tested with a seeded random generator. The lines themselves live in settings.py.

from settings import (MILESTONES, SPOT_TAUNTS, SPOT_COUNT_TAUNTS, SPOT_COUNT_CHANCE, CAUSE_COUNT_TAUNTS,
                      CAUSE_COUNT_CHANCE, CAUSE_COUNT_FROM, CAUSE_NAMES, NAME_TAUNTS, NAME_TAUNT_CHANCE,
                      MODE_TAUNTS, TAUNTS_BY_CAUSE, TAUNTS_GENERAL, TILE, COWARD_SPEEDS, COWARD_SHIELDS,
                      COWARD_TAUNTS, COWARD_TAUNT_CHANCE, TROLL_TILES, TROLL_RADIUS, EASED_RESPAWN, MUTATORS)
from utils import spot_key


def assists(settings, difficulty):
    """Coward Mode for this difficulty: {"speed", "shields", "checkpoints"}, or None when it's off.
    Values a hand-edited save broke count as off."""
    speed = settings.get("assist_speed")
    shields = settings.get("assist_shields")
    # checked by type too: True == 1 and 1.0 == 1 would otherwise slip through as "1 shield"
    speed = speed if type(speed) in (int, float) and speed in COWARD_SPEEDS else COWARD_SPEEDS[0]
    shields = shields if type(shields) is int and shields in COWARD_SHIELDS else COWARD_SHIELDS[0]
    checkpoints = settings.get("assist_checkpoints") is True and difficulty == "brutal"
    if speed == COWARD_SPEEDS[0] and shields == COWARD_SHIELDS[0] and not checkpoints:
        return None
    return {"speed": speed, "shields": shields, "checkpoints": checkpoints}


def troll_targets(rows, x, y):
    """The troll tiles (TROLL_TILES) within TROLL_RADIUS of a spot, as {(col, row, char)}.
    rows is the level map as the World built it (edits applied)."""
    c0, r0 = int(x) // TILE, int(y) // TILE
    found = set()
    for r in range(max(0, r0 - TROLL_RADIUS), min(len(rows), r0 + TROLL_RADIUS + 1)):
        row = rows[r]
        for c in range(max(0, c0 - TROLL_RADIUS), min(len(row), c0 + TROLL_RADIUS + 1)):
            if row[c] in TROLL_TILES:
                found.add((c, r, row[c]))
    return found


def daily_pick(day, level_count):
    """Today's daily: the same level and mutator for everyone, from the date alone (no RNG,
    so it can't drift between Python versions). 7 shares no factor with 19, so every level comes round."""
    n = day.toordinal()
    return 1 + (n * 7) % level_count, MUTATORS[n % len(MUTATORS)]


def ease(quits, difficulty, coward):
    """How much the Director lets up on a level you keep rage-quitting. Brutal never gets any."""
    if difficulty == "brutal" or quits < 1:
        return {"respawn": 1.0, "jab": True, "offer_coward": False}
    return {"respawn": EASED_RESPAWN, "jab": False, "offer_coward": quits >= 2 and not coward}


def count_near(spots, x, y):
    """Saved deaths on this tile and the eight around it (spots is the save's {"col,row": deaths})."""
    c, r = int(x) // TILE, int(y) // TILE
    return sum(spots.get(spot_key(c + dc, r + dr), 0) for dc in (-1, 0, 1) for dr in (-1, 0, 1))


def pick_taunt(rng, cause, difficulty, total_deaths, session_here=0, saved_here=0, cause_here=0,
               name="", last=None, coward=False):
    """The line for this death. Priority: lifetime milestone, then this session's spot,
    then the saved spot / cause counts, then your name, then the general pools.

    rng          - anything with .random() and .choice() (the random module, or a seeded Random)
    session_here - deaths near this spot this session, this one included
    saved_here   - saved deaths near this spot, all sessions, this one included
    cause_here   - saved deaths to this cause on this level, this one included
    last         - the previous line, so the same one doesn't come up twice in a row
    coward       - Coward Mode is on, and the narrator knows
    """
    if total_deaths in MILESTONES:
        return MILESTONES[total_deaths]
    if session_here in SPOT_TAUNTS:
        return rng.choice(SPOT_TAUNTS[session_here])
    if saved_here >= 3 and rng.random() < SPOT_COUNT_CHANCE:
        return rng.choice(SPOT_COUNT_TAUNTS).format(n=saved_here)
    if cause in CAUSE_NAMES and cause_here >= CAUSE_COUNT_FROM and rng.random() < CAUSE_COUNT_CHANCE:
        line = rng.choice(CAUSE_COUNT_TAUNTS).format(n=cause_here, what=CAUSE_NAMES[cause])
        return line[0].upper() + line[1:]
    if coward and rng.random() < COWARD_TAUNT_CHANCE:
        return rng.choice([t for t in COWARD_TAUNTS if t != last] or COWARD_TAUNTS)
    if name and rng.random() < NAME_TAUNT_CHANCE:
        return rng.choice(NAME_TAUNTS).format(name=name)
    roll = rng.random()
    if roll < 0.15:
        pool = MODE_TAUNTS[difficulty]
    elif roll < 0.65:
        pool = TAUNTS_BY_CAUSE.get(cause, [])
    else:
        pool = []
    pool = pool or TAUNTS_GENERAL
    choice = rng.choice(pool)
    if choice == last and len(pool) > 1:
        choice = rng.choice([t for t in pool if t != last])
    return choice
