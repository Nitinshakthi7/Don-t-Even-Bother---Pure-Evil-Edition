# I am adding comments for me to easily understand the codes
# speedrun.py - per-act splits for speedrunners.
#
# An act run starts on the act's title card and splits on every level you clear,
# straight through with NEXT LEVEL. Leaving, retrying or turning on Coward Mode
# cancels it. The time is game time: each level's own timer (deaths included),
# not the menus and fades in between.
#
# With the speedrun timer on, the run is also sent to LiveSplit's TCP server if it
# is listening (LiveSplit: right click > Control > Start TCP Server). If it isn't,
# nothing happens - a speedrun tool must never cost the game a frame.

import socket

import settings
from settings import LIVESPLIT_PORT


def clock(seconds):
    """LiveSplit's game-time format: h:mm:ss.fff."""
    return f"{int(seconds // 3600)}:{int(seconds % 3600 // 60):02d}:{seconds % 60:06.3f}"


class LiveSplit:
    def __init__(self, port=LIVESPLIT_PORT):
        self.port = port

    def send(self, *commands):
        if settings.WEB:
            return                          # a browser can't open sockets
        try:
            with socket.create_connection(("127.0.0.1", self.port), timeout=0.05) as link:
                link.sendall("".join(f"{c}\n" for c in commands).encode("ascii"))
        except OSError:
            pass                            # LiveSplit isn't listening: fine


class ActRun:
    """One attempt at a whole act in one go."""

    def __init__(self, act, mode, levels, best=None, livesplit=None):
        self.act = act
        self.mode = mode
        self.levels = list(levels)          # the act's level numbers, in order
        self.splits = []                    # each cleared level's time
        self.best = best                    # personal best {"total", "splits"} or None
        self.livesplit = livesplit
        if livesplit:
            livesplit.send("reset", "starttimer")

    @property
    def total(self):
        return sum(self.splits)

    @property
    def done(self):
        return len(self.splits) == len(self.levels)

    @property
    def next_level(self):
        return None if self.done else self.levels[len(self.splits)]

    def split(self, seconds):
        self.splits.append(seconds)
        if self.livesplit:
            self.livesplit.send(f"setgametime {clock(self.total)}", "split")

    def cancel(self):
        if self.livesplit:
            self.livesplit.send("reset")

    def delta(self, current):
        """How far ahead (negative) or behind the personal best you are, counting the level
        you're on at `current` seconds - or None without a best to compare with."""
        if not self.best or len(self.best["splits"]) != len(self.levels):
            return None
        done = len(self.splits)
        return self.total + current - sum(self.best["splits"][:done + 1])


def start(game, act):
    """Begin an act run (from the act card), or None when it can't count: autoplay, Coward Mode, tools."""
    import achievements
    import director
    save = game.save
    if game.demo or director.assists(save.settings, save.difficulty) or achievements.tools_on(save):
        return None
    levels = [lv.number for lv in game.levels if lv.act == act]
    best = save.data["speedrun"].get(save.difficulty, {}).get(str(act))
    return ActRun(act, save.difficulty, levels, best, LiveSplit() if save.settings.get("show_timer") else None)
