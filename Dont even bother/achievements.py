# I am adding comments for me to easily understand the codes
# achievements.py - badges of suffering.
#
# Each one is a small function over the save file, so they can all be checked
# after any level without the rest of the game knowing what an achievement is.
# Most of them you get by accident, which is the point: they are a record of
# how you played, not a checklist to grind.

from dataclasses import dataclass

import cosmetics
import director
from settings import TAUNTS_BY_CAUSE

ALL_CAUSES = set(TAUNTS_BY_CAUSE) - {"time"}      # the finales' clock isn't needed for the all-causes award


@dataclass(frozen=True)
class Achievement:
    id: str
    name: str
    description: str
    check: callable
    skin: str = None        # the skin it hands over, if any
    progress: callable = None   # (save, level_count) -> (have, need), for the progress bar
    hidden: bool = False    # shown as "???" until you stumble into it
    tool: str = None        # the movement tool it unlocks, if any (settings.TOOLS)


def _levels(save, mode):
    return save.data["modes"][mode]["levels"]


def _cleared(save, mode, numbers):
    levels = _levels(save, mode)
    return all(levels.get(str(n), {}).get("completed") for n in numbers)


def _count_cleared(save, mode, numbers):
    levels = _levels(save, mode)
    return sum(1 for n in numbers if levels.get(str(n), {}).get("completed"))


def _most(save, value):
    """The biggest value(stats) over every level in both modes."""
    return max((value(stats) for mode in ("normal", "brutal") for stats in _levels(save, mode).values()),
               default=0)


def _any_level(save, test):
    for mode in ("normal", "brutal"):
        for stats in _levels(save, mode).values():
            if test(stats):
                return True
    return False


ACHIEVEMENTS = [
    Achievement("first_blood", "FIRST BLOOD", "Die once. It won't be the last.",
                lambda save, g: save.data["total_deaths"] >= 1),
    Achievement("deaths_100", "THE REGULAR", "Die 100 times.",
                lambda save, g: save.data["total_deaths"] >= 100, skin="regular",
                progress=lambda save, g: (save.data["total_deaths"], 100)),
    Achievement("deaths_1000", "GRAVEDIGGER", "Die 1,000 times.",
                lambda save, g: save.data["total_deaths"] >= 1000, skin="gravedigger",
                progress=lambda save, g: (save.data["total_deaths"], 1000)),
    Achievement("persistent", "PERSISTENT", "Die 50 times on a single level.",
                lambda save, g: _any_level(save, lambda s: s.get("deaths", 0) >= 50),
                progress=lambda save, g: (_most(save, lambda s: s.get("deaths", 0)), 50)),
    Achievement("deathless", "UNTOUCHABLE", "Clear any level without dying.",
                lambda save, g: _any_level(save, lambda s: s.get("best_deaths") == 0),
                skin="untouchable"),
    Achievement("fake_doors_10", "GULLIBLE", "Fall for ten fake doors.",
                lambda save, g: save.data["death_causes"].get("fake_goal", 0) >= 10,
                skin="gullible", progress=lambda save, g: (save.data["death_causes"].get("fake_goal", 0), 10)),
    Achievement("every_cause", "CONNOISSEUR", "Die to every cause at least once.",
                lambda save, g: ALL_CAUSES <= set(save.data["death_causes"]),
                skin="connoisseur",
                progress=lambda save, g: (len(ALL_CAUSES & set(save.data["death_causes"])), len(ALL_CAUSES))),
    Achievement("act1_brutal", "MASOCHIST", "Finish Act I on Brutal.",
                lambda save, g: _cleared(save, "brutal", range(1, 11)), skin="masochist",
                progress=lambda save, g: (_count_cleared(save, "brutal", range(1, 11)), 10)),
    Achievement("act2_done", "ENDURANCE", "Survive the whole Gauntlet.",
                lambda save, g: (_cleared(save, "normal", range(11, 19))
                                 or _cleared(save, "brutal", range(11, 19))),
                progress=lambda save, g: (max(_count_cleared(save, mode, range(11, 19))
                                              for mode in ("normal", "brutal")), 8),
                tool="double_jump"),
    Achievement("climb_done", "SUMMITEER", "Reach the top of the Climb.",
                lambda save, g: (_levels(save, "normal").get("19", {}).get("completed")
                                 or _levels(save, "brutal").get("19", {}).get("completed")),
                skin="summiteer", tool="dash"),
    Achievement("beat_ghost", "THE GHOST", "Beat the bot's time on any level.",
                lambda save, g: bool(save.data["ghost"]["beaten"]), skin="ghost"),
    Achievement("all_levels", "COMPLETIONIST", "Finish every level, in both modes.",
                lambda save, g: (_cleared(save, "normal", range(1, g + 1))
                                 and _cleared(save, "brutal", range(1, g + 1))),
                skin="completionist",
                progress=lambda save, g: (_count_cleared(save, "normal", range(1, g + 1))
                                          + _count_cleared(save, "brutal", range(1, g + 1)), 2 * g)),
    # hidden: "???" on the awards page until you stumble into them. No skins - just shame.
    Achievement("rage_quitter", "RAGE QUITTER", "Walk out on the same level three times.",
                lambda save, g: _any_level(save, lambda s: s.get("quits", 0) >= 3), hidden=True),
    Achievement("coward", "COWARD", "Turn on Coward Mode. We saw.",
                lambda save, g: director.assists(save.settings, "brutal") is not None, hidden=True),
    Achievement("homeowner", "HOMEOWNER", "Die 20 times on the same tile.",
                lambda save, g: _any_level(save, lambda s: max(s.get("spots", {}).values(), default=0) >= 20),
                hidden=True),
    Achievement("bribed", "BRIBED", "Pay the narrator to shut up. It worked. For once.",
                lambda save, g: save.data.get("bribes", 0) >= 1, hidden=True),
]

BY_ID = {a.id: a for a in ACHIEVEMENTS}
TOOL_AWARDS = {a.tool: a for a in ACHIEVEMENTS if a.tool}      # tool -> the award that unlocks it


def earned(save):
    return set(save.data["achievements"])


def has(save, achievement_id):
    return achievement_id in save.data["achievements"]


def tools_on(save):
    """The tools switched on in settings that you've actually unlocked."""
    on = save.settings.get("tools")
    on = on if isinstance(on, list) else []
    return frozenset(tool for tool, award in TOOL_AWARDS.items() if tool in on and has(save, award.id))


def check(save, level_count):
    """Award anything newly deserved. Returns the Achievements just earned.

    Safe to call as often as you like: an achievement is only ever handed over
    once, and it hands over its skin at the same time.
    """
    won = []
    for achievement in ACHIEVEMENTS:
        if has(save, achievement.id):
            continue
        try:
            passed = bool(achievement.check(save, level_count))
        except (AttributeError, KeyError, TypeError, ValueError):
            passed = False          # a half-written save must never crash the game
        if passed:
            save.data["achievements"][achievement.id] = True
            if achievement.skin:
                cosmetics.unlock(save, achievement.skin)
            won.append(achievement)
    if won:
        save.dirty = True
        save.save()
    return won


def progress(save, level_count):
    """How much of the set is done, for the credits screen."""
    return len(earned(save)), len(ACHIEVEMENTS)


def progress_of(award, save, level_count):
    """(have, need) toward one achievement, have capped at need - or None when it has no counter
    (or the save is too broken to count)."""
    if award is None or award.progress is None:
        return None
    try:
        have, need = award.progress(save, level_count)
        return min(int(have), need), need
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError):   # Infinity in a hand-edited save
        return None
