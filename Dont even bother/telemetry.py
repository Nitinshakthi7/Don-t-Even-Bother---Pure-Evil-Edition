# I am adding comments for me to easily understand the codes
# telemetry.py - a local diary of how runs go: where and why you die, clears, quits.
#
# One JSON object per line in rage_telemetry.jsonl, next to the save. Nothing is
# ever sent anywhere. Demo runs, tests and replays use a throwaway save, and a
# throwaway save logs nothing (see Game.__init__). Neither does the browser build.
#
#   python telemetry.py            -> a short report from your own log

import json
import os
import sys
import time
from collections import Counter, defaultdict

import settings

MAX_BYTES = 5 * 1024 * 1024        # past this the log is moved to *.old.jsonl and a new one starts


class Telemetry:
    def __init__(self, path):
        self.path = path            # None = log nothing

    def log(self, event, **data):
        if not self.path or settings.WEB:        # a browser tab keeps no diary
            return
        line = json.dumps({"at": round(time.time(), 2), "event": event, **data}) + "\n"
        try:
            if os.path.exists(self.path) and os.path.getsize(self.path) > MAX_BYTES:
                os.replace(self.path, os.path.splitext(self.path)[0] + ".old.jsonl")
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(line)
        except OSError:
            pass                    # a lost diary line must never cost the player a frame


def summarize(lines):
    """Per (mode, level): deaths, causes, clears, best clear time and rage quits."""
    rows = defaultdict(lambda: {"deaths": 0, "causes": Counter(), "clears": 0, "best": None, "quits": 0})
    for line in lines:
        try:
            e = json.loads(line)
            event, key = e["event"], (str(e["mode"]), int(e["level"]))
        except (ValueError, KeyError, TypeError):
            continue                # a torn or hand-edited line
        row = rows[key]
        if event == "death":
            row["deaths"] += 1
            row["causes"][str(e.get("cause"))] += 1
        elif event == "clear":
            row["clears"] += 1
            t = e.get("time")
            if isinstance(t, (int, float)) and (row["best"] is None or t < row["best"]):
                row["best"] = t
        elif event == "leave" and e.get("reason") == "quit":
            row["quits"] += 1
    return dict(rows)


def spite_summary(lines):
    """Where spite came from and went, and how much an hour of play earns - to check the
    payouts in settings.PAYOUT against how people actually play."""
    sources, seconds = Counter(), 0.0
    for line in lines:
        try:
            e = json.loads(line)
            event = e["event"]
        except (ValueError, KeyError, TypeError):
            continue
        amount = e.get("spite" if event in ("death", "bribe") else "earned", 0)
        if event in ("death", "clear", "bribe") and isinstance(amount, int):
            sources[event] += amount
        if event in ("clear", "leave") and isinstance(e.get("time"), (int, float)):
            seconds += e["time"]
    earned = sources["death"] + sources["clear"]
    hours = seconds / 3600
    return {"from_clears": sources["clear"], "from_deaths": sources["death"], "spent_on_bribes": sources["bribe"],
            "per_hour": round(earned / hours) if hours else None}


def main():
    from settings import TELEMETRY_FILE
    path = sys.argv[1] if len(sys.argv) > 1 else TELEMETRY_FILE
    if not os.path.exists(path):
        print(f"No telemetry yet at {path}. Go die a few times first.")
        return
    with open(path, encoding="utf-8") as f:
        lines = f.readlines()
    rows = summarize(lines)
    spite = spite_summary(lines)
    print(f"spite: {spite['from_clears']} from clears, {spite['from_deaths']} from deaths, "
          f"{spite['spent_on_bribes']} spent on bribes, {spite['per_hour'] or '-'} per hour of play\n")
    print(f"{'mode':8} {'lvl':>3} {'deaths':>6} {'clears':>6} {'best':>8} {'quits':>5}  top causes")
    for (mode, level), r in sorted(rows.items()):
        best = f"{r['best']:.2f}s" if r["best"] is not None else "-"
        causes = ", ".join(f"{c} {n}" for c, n in r["causes"].most_common(3))
        print(f"{mode:8} {level:>3} {r['deaths']:>6} {r['clears']:>6} {best:>8} {r['quits']:>5}  {causes}")


if __name__ == "__main__":
    main()
