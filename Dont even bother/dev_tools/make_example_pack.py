# I am adding comments for me to easily understand the codes
# dev_tools/make_example_pack.py - writes packs/example.json: three small levels, each with a proof
# (a run the level solver found, so the pack shows VERIFIED). Rerun after changing these maps.
#
#   py -3.11 dev_tools/make_example_pack.py

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
GAME = os.path.dirname(HERE)
sys.path.insert(0, GAME)
sys.path.insert(0, HERE)
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import ghosts                 # noqa: E402
import level_solver           # noqa: E402
import packs                  # noqa: E402
from levels import LevelDef   # noqa: E402


def level(name, tagline, theme, width, marks):
    """18 rows of air over two rows of ground, then `marks`: (col, row, text) written left to right."""
    rows = [["."] * width for _ in range(16)] + [["#"] * width for _ in range(2)]
    for col, row, text in marks:
        for i, ch in enumerate(text):
            rows[row][col + i] = ch
    return LevelDef(packs.CUSTOM, name, tagline, theme, ["".join(r) for r in rows],
                    intro="Someone made this for you. Be grateful.")


LEVELS = [
    level("Warm-Up Lie", "IT'S A WARM-UP. TRUST US.", "ruins", 44, [
        (2, 15, "P"), (10, 15, "h"), (16, 16, "..."), (16, 17, "..."), (24, 16, "x"),
        (31, 15, "X"), (35, 15, "^"), (41, 15, "G")]),
    level("Springs Of Regret", "UP IS A DIRECTION. SO IS DOWN.", "neon", 46, [
        (2, 15, "P"), (9, 15, "B"), (13, 11, "#"), (13, 12, "#"), (13, 13, "#"), (13, 14, "#"), (13, 15, "#"),
        (24, 16, "ccccccc"), (24, 17, "......."), (43, 15, "G")]),
    level("Ice To Meet You", "BRAKES ARE A STATE OF MIND.", "frost", 44, [
        (2, 15, "P"), (8, 16, "IIIIIIIIIIII"), (22, 15, "^"), (26, 16, "{{{{{{{"), (34, 15, "^"), (41, 15, "G")]),
]


def main():
    proofs = []
    for defn in LEVELS:
        level_solver.find = lambda number, d=defn: d          # the solver plays our map, not a campaign level
        result = level_solver.solve(defn.number, verbose=False)
        if not result["solved"]:
            sys.exit(f"{defn.name}: the solver couldn't beat it ({result}). Make it fairer.")
        proof = ghosts.encode(bytes(ghosts.pack(*s) for s in ghosts.steps(result["actions"])))
        assert packs.proven(defn, proof), defn.name
        proofs.append(proof)
        print(f"{defn.name}: solved in {result['time']:.2f}s of play")
    data = {"format": packs.FORMAT, "name": "Example Pack", "author": "The Developers (Sorry)",
            "levels": [packs._level_data(d) for d in LEVELS], "proofs": proofs}
    os.makedirs(packs.PACK_DIR, exist_ok=True)
    with open(os.path.join(packs.PACK_DIR, "example.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    print("wrote packs/example.json")


if __name__ == "__main__":
    main()
