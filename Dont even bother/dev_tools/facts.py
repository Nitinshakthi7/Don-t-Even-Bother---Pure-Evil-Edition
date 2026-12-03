# I am adding comments for me to easily understand the codes
# dev_tools/facts.py - the numbers people quote about the game (site, README, press),
# counted from the code so they can't go stale. Copy them from here instead of typing them.
#
#   python dev_tools/facts.py

import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
GAME = os.path.dirname(HERE)
sys.path.insert(0, GAME)
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

from campaign import LEVELS                  # noqa: E402
from settings import DIFFICULTIES            # noqa: E402
from world import TILES, TRIGGER_ACTIONS     # noqa: E402
import achievements                          # noqa: E402
import cosmetics                             # noqa: E402


def facts():
    acts = sorted({lv.act for lv in LEVELS})
    return {
        "levels": len(LEVELS),
        "levels_per_act": {str(a): sum(lv.act == a for lv in LEVELS) for a in acts},
        "difficulties": list(DIFFICULTIES),
        "achievements": len(achievements.ACHIEVEMENTS),
        "skins": len(cosmetics.SKINS),
        "map_characters": len(TILES),
        "trigger_actions": len(TRIGGER_ACTIONS),
        "solver_recordings": len(glob.glob(os.path.join(HERE, "solutions", "*", "level_*.json"))),
        # the game draws everything in code; these files exist but nothing loads them
        "unused_image_files": len(glob.glob(os.path.join(GAME, "assets", "**", "*.png"), recursive=True)),
    }


if __name__ == "__main__":
    print(json.dumps(facts(), indent=2))
