# I am adding comments for me to easily understand the codes
# campaign.py - every level in the game, in order, across all three acts.
#
#   Act I   (levels 1-10)   levels.py   hand-drawn troll levels
#   Act II  (levels 11-18)  act2.py     long gauntlet runs built from chunks
#   Act III (level 19)      act3.py     the vertical Climb

from levels import LEVELS as ACT1
from act2 import ACT2
from act3 import ACT3
from bonus import PRACTICE, FINALES

LEVELS = ACT1 + ACT2 + ACT3

for _i, _level in enumerate(LEVELS, start=1):
    assert _level.number == _i, f"level numbers must run 1..N in order (found {_level.number} at {_i})"


def find(number):
    """Any level by number: the campaign (1..N), an act finale (101+) or a practice room (201+, see bonus.py)."""
    if 1 <= number <= len(LEVELS):
        return LEVELS[number - 1]
    return next((lv for lv in FINALES + PRACTICE if lv.number == number), None)


def all_numbers():
    """Every level the solver proves beatable: the campaign, the finales, then the practice rooms."""
    return [lv.number for lv in LEVELS + FINALES + PRACTICE]


def last_of_act(act, levels=LEVELS):
    """The number of an act's last campaign level (clearing it unlocks that act's finale)."""
    return max(lv.number for lv in levels if lv.act == act)
