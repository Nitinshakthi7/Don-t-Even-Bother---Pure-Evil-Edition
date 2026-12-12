# I am adding comments for me to easily understand the codes
# settings.py - every tunable number, colour and line of text lives here,
# so the game can be balanced without digging through the other files.

import os
import sys as _sys

# ---------------------------------------------------------------- identity
GAME_TITLE = "DON'T EVEN BOTHER"
GAME_SUBTITLE = "PURE EVIL EDITION"
STUDIO_NAME = "LAZYHUNTER7"         # shown on the splash screen and title footer
DEVELOPER_NAME = "Nitin M"           # shown in the credits
VERSION = "2.0.0"

# ---------------------------------------------------------------- paths
# Packed into a single .exe, the code runs from a temporary folder that is
# deleted on exit. Bundled read-only data lives there quite happily; a save
# file does not, so that goes to the user's own AppData instead. Run from
# source, both stay where they always were.
if getattr(_sys, "frozen", False):
    BASE_PATH = getattr(_sys, "_MEIPASS", os.path.dirname(os.path.abspath(_sys.executable)))
    SAVE_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"),
                            "DontEvenBother")
else:
    BASE_PATH = os.path.dirname(os.path.abspath(__file__))
    SAVE_DIR = BASE_PATH
SAVE_FILE = os.path.join(SAVE_DIR, "rage_save.json")
TELEMETRY_FILE = os.path.join(SAVE_DIR, "rage_telemetry.jsonl")   # local only, see telemetry.py

# ---------------------------------------------------------------- display
# The whole game is drawn on a fixed 1280x720 canvas. pygame.SCALED then
# stretches it (with black bars) to whatever window or monitor we are on.
VIRTUAL_W, VIRTUAL_H = 1280, 720
FPS_CAP = 144
TILE = 40                      # one map character = 40x40 pixels
ROWS = VIRTUAL_H // TILE       # 18 rows, levels only scroll sideways

# ---------------------------------------------------------------- simulation
# Physics runs at a fixed 120 steps per second no matter the frame rate.
# That makes every trap perfectly repeatable, which is what makes a rage
# game fair: you can learn it.
PHYSICS_HZ = 120
FIXED_DT = 1.0 / PHYSICS_HZ
MAX_STEPS_PER_FRAME = 10

# ---------------------------------------------------------------- player
PLAYER_W, PLAYER_H = 26, 34
RUN_SPEED = 330
GROUND_ACCEL = 4200
GROUND_DECEL = 5200
AIR_ACCEL = 3000
AIR_DECEL = 1400
GRAVITY = 3000
FALL_GRAVITY_MULT = 1.35       # falling is faster than rising = snappy jumps
MAX_FALL_SPEED = 1150
JUMP_VELOCITY = 900            # about 3.4 tiles high
JUMP_CUT_MULT = 0.45           # let go of jump early = shorter hop
COYOTE_TIME = 0.09             # you can still jump just after leaving a ledge
JUMP_BUFFER_TIME = 0.12        # a jump pressed just before landing still counts
SPRING_VELOCITY = 1350
KILL_Y = VIRTUAL_H + 80        # fall below this and you are dead

# ---------------------------------------------------------------- traps
CRUMBLE_DELAY = 0.45           # cracked blocks
FAKE_BLOCK_DELAY = 0.16        # blocks that look 100% real
HIDDEN_SPIKE_RANGE = 0.6       # tiles between spike and player centre
HIDDEN_SPIKE_HEIGHT = 1.5      # tiles above the spike that still trigger it
DROP_GRAVITY = 4000
DEFAULT_ARROW_SPEED = 14       # tiles per second
# the trap pack (practice rooms 215+ only, for now)
MEMORY_SHOW_TIME = 1.5         # a memory floor shows itself this long after every (re)spawn. Then it doesn't
ORACLE_LEAD_CAP = 3            # tiles: the furthest ahead of you an oracle will aim
LEARNER_MEMORY = 3             # a learner listens to your last 3 jumps (so up to 2 gaps)
LEARNER_GAPS = (0.3, 2.0)      # seconds between two jumps that count as a rhythm; anything else is noise
LEARNER_HOP = 0.75             # a learner's jump, as a share of yours (about 2 tiles high)

# ---------------------------------------------------------------- unlockable tools
# Extra moves, handed over by awards (achievements.py), never sold. No level needs one, and with
# none switched on the physics is exactly the game as designed.
TOOLS = ("double_jump", "dash")
DOUBLE_JUMP_MULT = 0.85        # the one extra mid-air jump, as a share of JUMP_VELOCITY
DASH_SPEED = RUN_SPEED * 2.5   # a short flat burst, gravity paused...
DASH_TIME = 0.15               # ...for this long (about 3 tiles)
DASH_COOLDOWN = 0.35           # from one dash's start to the next. One per airtime on top of that

# ---------------------------------------------------------------- difficulty
# Brutal changes the rules everywhere on top of extra traps in the maps.
DIFFICULTIES = {
    "normal": {
        "label": "NORMAL", "checkpoints": True, "saw_speed": 1.0, "crumble": 1.0, "fake": 1.0,
        "hidden_range": 1.0, "coyote": COYOTE_TIME, "buffer": JUMP_BUFFER_TIME, "arrow_speed": 1.0,
        "drop_speed": 1.0, "respawn": 0.8, "enemy_speed": 1.0, "fire_rate": 1.0,
    },
    "brutal": {
        "label": "BRUTAL", "checkpoints": False, "saw_speed": 1.3, "crumble": 0.65, "fake": 0.6,
        "hidden_range": 1.5, "coyote": 0.05, "buffer": 0.07, "arrow_speed": 1.25,
        "drop_speed": 1.25, "respawn": 0.45, "enemy_speed": 1.3, "fire_rate": 1.3,
    },
}

ACTS = {
    1: {"name": "ACT I", "title": "THE WARM-UP", "tagline": "You think you're ready."},
    2: {"name": "ACT II", "title": "THE GAUNTLET", "tagline": "You thought that was hard?"},
    3: {"name": "ACT III", "title": "THE CLIMB", "tagline": "Every step up is a step you can lose."},
}

# ---------------------------------------------------------------- the player
MAX_NAME = 12
# Used when the player has told us their name. "{name}" is filled in. These are
# kept apart from the other pools so a name never turns up twice in one line.
NAME_TAUNTS = [
    "{name}, that was pathetic.",
    "Nice one, {name}.",
    "{name}. Honestly.",
    "Was that on purpose, {name}?",
    "{name} is having a hard time.",
    "Try reading the level, {name}.",
    "Somewhere, {name}'s family is watching.",
    "{name}, the door is THAT way.",
    "This is the part where {name} gives up.",
    "{name} versus a rectangle. The rectangle is winning.",
]
NAME_TAUNT_CHANCE = 0.28

# ---------------------------------------------------------------- economy
# Spite is earned by playing and spent on cosmetics. It never touches the
# rules of the game: nothing you buy makes a level easier.
CURRENCY = "SPITE"
PAYOUT = {
    "clear": 25,            # first time you finish a level
    "few_deaths": 40,       # ...and you did it with FEW_DEATHS or fewer
    "deathless": 100,       # ...and you did it without dying at all
    "best_time": 15,        # a new personal best on a level you had already cleared
    "act": 150,             # finishing a whole act
    "death": 1,             # a pity payment, capped per session (see below)
    "bribe": 50,            # what it costs to shut the narrator up for the rest of a level (a sink)
}
BRIBE_LINES = {
    "offer": "BRIBE THE NARRATOR ({cost} {currency})",
    "paid": "NARRATOR BRIBED",
    "broke": "BRIBE: {need} {currency} SHORT. HA.",
}
FEW_DEATHS = 3
DEATH_PAYOUT_CAP = 30       # so farming deaths is never worth it
BRUTAL_PAYOUT = 2.0         # Brutal pays double, because Brutal costs double

# ---------------------------------------------------------------- heavy effects
# A browser draws every pixel on the CPU, and this game's look is built from
# stacked full-screen translucent layers: sky, two parallax hills drawn twice
# each for wrapping, a dim wash and a vignette. That is ~8 million pixels of
# alpha blending a frame, which a GPU shrugs off and a software renderer does
# not. LOW_FX bakes the background into one opaque image and drops the
# vignette, trading parallax motion for a playable frame rate.
WEB = _sys.platform == "emscripten"   # running inside a browser

# A phone is a much smaller CPU than a laptop, and the effects that make
# the game feel alive - drifting embers, clouds of debris - are per-particle
# Python work every frame. None of them change how the game plays, so they
# get cut right down there rather than costing frames.
MOBILE = False
if WEB:
    try:
        import platform as _pf
        _ua = str(_pf.window.navigator.userAgent).lower()
        MOBILE = any(k in _ua for k in ("android", "iphone", "ipad", "ipod", "mobile"))
        # an iPad reports itself as a Mac, so also ask whether the main pointer is a finger
        if not MOBILE:
            try:
                MOBILE = bool(_pf.window.matchMedia("(hover: none) and (pointer: coarse)").matches)
            except Exception:
                pass
    except Exception:
        MOBILE = False
LOW_FX = WEB

# Temporary: time the drawing primitives once on startup and print the
# results to the browser console. Guessing at what is slow in WASM has
# been wrong twice; this measures it. Set False once the numbers are in.
# Flip to LOW_FX to re-measure: it prints the cost of each drawing
# primitive and shows them on screen. The finding that shaped the web
# build: a full-screen translucent blit costs ~35ms here against ~0.6ms
# for an opaque one, so we bake static layers instead of stacking washes.
WEB_BENCH = False

# ---------------------------------------------------------------- game feel
RESPAWN_DELAY = 0.8
HITSTOP_TIME = 0.08
CAMERA_LOOKAHEAD = 90
CAMERA_SMOOTH = 7.0
MAX_DEATH_MARKERS = 400

# ---------------------------------------------------------------- colours
INK = (12, 11, 13)
NIGHT = (23, 22, 24)
PAPER = (255, 241, 213)
WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
BLOOD = (255, 81, 69)
DARK_BLOOD = (151, 42, 41)
EMBER = (255, 122, 48)
GOLD = (237, 190, 97)
TOXIC = (120, 255, 150)
ICE = (120, 210, 255)
MUTED = (193, 185, 170)
DIM = (149, 140, 129)
STEEL = (206, 208, 220)
STEEL_DARK = (116, 118, 136)

PLAYER_BODY = (250, 244, 232)
PLAYER_OUTLINE = (18, 14, 24)
PLAYER_SCARF = (226, 40, 60)

# Each "world" of levels gets its own palette.
THEMES = {
    "ruins": {
        "name": "The Ruins",
        "sky_top": (30, 16, 46), "sky_bottom": (206, 104, 84),
        "far": (92, 44, 82), "near": (54, 28, 60),
        "block": (92, 62, 80), "block_top": (238, 168, 112),
        "block_dark": (50, 32, 48), "block_detail": (74, 48, 64),
        "accent": (255, 128, 64), "ambient": (255, 190, 130),
        "stars": True,
    },
    "grove": {
        "name": "The Grove",
        "sky_top": (6, 22, 32), "sky_bottom": (34, 104, 104),
        "far": (16, 58, 66), "near": (10, 38, 44),
        "block": (40, 70, 60), "block_top": (132, 216, 118),
        "block_dark": (20, 38, 34), "block_detail": (32, 56, 48),
        "accent": (150, 255, 170), "ambient": (200, 255, 140),
        "stars": True,
    },
    "foundry": {
        "name": "The Foundry",
        "sky_top": (12, 12, 18), "sky_bottom": (78, 56, 46),
        "far": (44, 38, 42), "near": (30, 27, 32),
        "block": (74, 76, 88), "block_top": (250, 186, 60),
        "block_dark": (36, 36, 46), "block_detail": (60, 62, 74),
        "accent": (255, 186, 60), "ambient": (255, 160, 60),
        "stars": False,
    },
    "neon": {
        "name": "The Gauntlet",
        "sky_top": (8, 4, 24), "sky_bottom": (70, 20, 110),
        "far": (40, 14, 80), "near": (22, 8, 48),
        "block": (36, 26, 70), "block_top": (80, 240, 255),
        "block_dark": (18, 12, 36), "block_detail": (30, 20, 58),
        "accent": (255, 60, 220), "ambient": (120, 220, 255),
        "stars": True,
    },
    "frost": {
        "name": "The Gauntlet",
        "sky_top": (8, 18, 40), "sky_bottom": (90, 150, 200),
        "far": (50, 90, 140), "near": (30, 60, 100),
        "block": (60, 86, 120), "block_top": (220, 245, 255),
        "block_dark": (30, 44, 70), "block_detail": (52, 74, 104),
        "accent": (140, 220, 255), "ambient": (230, 245, 255),
        "stars": True,
    },
    "summit": {
        "name": "The Climb",
        "sky_top": (14, 20, 56), "sky_bottom": (240, 150, 110),
        "far": (80, 70, 120), "near": (50, 44, 84),
        "block": (84, 78, 96), "block_top": (250, 230, 200),
        "block_dark": (44, 40, 54), "block_detail": (70, 64, 82),
        "accent": (255, 200, 120), "ambient": (255, 240, 220),
        "stars": True,
    },
    "abyss": {
        "name": "The Abyss",
        "sky_top": (6, 0, 6), "sky_bottom": (96, 8, 22),
        "far": (44, 4, 14), "near": (26, 2, 8),
        "block": (58, 22, 30), "block_top": (255, 76, 76),
        "block_dark": (26, 6, 12), "block_detail": (44, 14, 22),
        "accent": (255, 70, 70), "ambient": (255, 90, 60),
        "stars": False,
    },
}

# ---------------------------------------------------------------- default settings
DEFAULT_SETTINGS = {
    "master_volume": 0.8,
    "music_volume": 0.55,
    "sfx_volume": 0.8,
    "screen_shake": 1.0,
    "fullscreen": True,
    "show_timer": True,
    "death_markers": True,
    "film_grain": True,
    "reduce_motion": False,         # Settings > Accessibility: no shake, flash, glitch, pulse, wipe or animated grain
    "streamer_mode": False,
    "auto_hop": True,
    "show_hitboxes": False,         # pause menu: outline the player and what can kill you
    # Coward Mode (Settings > Coward Mode). Achievements still count; the narrator notices.
    "assist_speed": 1.0,            # one of COWARD_SPEEDS
    "assist_shields": 0,            # hits soaked per attempt, one of COWARD_SHIELDS
    "assist_checkpoints": False,    # Brutal keeps its checkpoints
    # Accessibility (Settings > Accessibility)
    "colorblind": False,            # shape cues on traps that only colour told apart
    "text_scale": 1.0,              # narrator lines and taunts, one of TEXT_SCALES
    "keys": {},                     # action -> key code, for the actions in controls.REBINDABLE
    "tools": [],                    # the TOOLS switched on (only honoured once their award is earned)
}
TEXT_SCALES = (1.0, 1.25, 1.5)
KEY_LABELS = {"left": "Move left", "right": "Move right", "jump": "Jump", "pause": "Pause",
              "restart": "Back to checkpoint", "dash": "Dash",
              "up": "Menu up", "down": "Menu down", "confirm": "Confirm"}   # menu keys: not rebindable, but taken
ACCESS_LINES = {
    "listening": "Press a key for {action}. ESC cancels.",
    "taken": "{key} already does {action}. Pick another.",
    "reserved": "Not that one. ESC, BACKSPACE and F11 belong to the game. Forever.",
    "unknown": "The game has no idea what that key is. Neither do you, probably.",
    "reset": "Keys back to normal. Like nothing happened.",
}

# ---------------------------------------------------------------- taunts
TAUNTS_GENERAL = [
    "Skill issue detected.", "Did you even try?", "Frame-perfect failure.",
    "Pro tip: don't die.", "Impressive. Impressively bad.", "Achievement unlocked: Instant Regret.",
    "Respawning. Again.", "A rock would have waited.", "Your keyboard deserves better.",
    "Bold strategy.", "Have you tried not doing that?", "Peak performance.",
    "That looked painful. Good.", "Maybe try the tutorial. Oh wait.",
    "I'd say 'nice try' but...", "Ouch. For you, not me.", "The game is winning.",
    "History repeats itself.", "Definitely lag.", "Stunning. Truly.",
]

TAUNTS_BY_CAUSE = {
    "spike": ["Pointy things are bad. Noted?", "You found the spikes!", "Spikes: 1. You: 0.",
              "That spike was there all along.", "Look before you leap. Oh, you can't."],
    "hidden": ["You didn't see that coming. Nobody does.", "Surprise!", "Invisible. Not imaginary.",
               "The floor had teeth.", "No warnings. As promised."],
    "saw": ["Sliced and diced.", "The saw sends its regards.", "Timing is a skill. Allegedly.",
            "Round and round it goes."],
    "crush": ["Flat as a pancake.", "Heavy lesson.", "You should look up more.",
              "Squished. Beautifully."],
    "fall": ["Gravity works. Congrats.", "The floor was a suggestion.", "Down you go.",
             "Trust issues: justified.", "That ground was fake. Like my sympathy."],
    "fake_goal": ["That door was a lie.", "Doors are not your friends.", "Did it look real? Good.",
                  "Welcome to the exit. Just kidding.", "Wrong door. Obviously."],
    "arrow": ["Should've heard that coming.", "Pew.", "Arrow to the everything.",
              "Duck. Or jump. Either, really."],
    "enemy": ["It was just walking. You walked into it.", "Beaten by a blob.", "Jump ON them. Not INTO them.",
              "The locals don't like you."],
    "orb": ["It saw you coming.", "Shot on sight.", "The eye never blinks.", "Dodge. It's a verb."],
    "laser": ["It flickered first. It always flickers first.", "Zapped.", "Timing. Look it up.", "Crispy."],
    "echo": ["Killed by your own past.", "Your shadow caught up.", "You were your own worst enemy. Literally.",
             "Should've moved faster than yourself."],
    # the finales' clock. Not part of the all-causes award (achievements.ALL_CAUSES leaves it out)
    "time": ["Time's up. So is your dignity.", "The clock won. The clock always wins.", "Too slow. Shocking.",
             "Out of time. Out of excuses.", "Tick tock. That was the sound of you losing."],
}

# The narrator remembers where you keep dying (deaths within ~1.5 tiles of each other)
SPOT_TAUNTS = {
    3: ["Third time. Same spot.", "This spot again? Really?", "You're getting good at dying HERE."],
    5: ["Five times right here. It's a tradition now.", "This tile knows your name."],
    10: ["Ten deaths on this exact spot. Moving in?", "We should put a plaque here."],
    20: ["Twenty. Here. Unbelievable.", "At this point it's a pilgrimage."],
    50: ["Fifty deaths on one spot. Streamers, clip this."],
}

MODE_TAUNTS = {
    "normal": ["Even on Normal? Wow.", "This is the easy mode, you know.", "Baby mode. Still dying.",
               "Brutal players are laughing at you."],
    "brutal": ["You chose Brutal. Remember that.", "No checkpoints. No mercy. No chance.",
               "Your ego wrote a cheque your hands can't cash.", "Brutal was a choice. A bad one."],
}

RETURN_LINES = [
    (100, "Back again? {n} deaths on this level. Impressive commitment."),
    (40, "Welcome back. {n} deaths here so far."),
    (15, "Oh, it's you again."),
]

# The narrator also remembers across sessions: deaths on the same tile (or the ones
# next to it), and what keeps killing you on this level. {n} is the real count.
SPOT_COUNT_TAUNTS = [
    "You've died here {n} times. The floor knows your name.",
    "{n} deaths on this exact spot. I'm keeping count. Obviously.",
    "That's {n} times right here. We could name the tile after you.",
    "{n}. Same spot. Have you considered... not?",
    "Death number {n} on this tile. It's basically your house now.",
]
SPOT_COUNT_CHANCE = 0.4            # how often a saved spot count beats the usual taunt
CAUSE_COUNT_TAUNTS = [
    "Score on this level: {what} {n}, you 0.",
    "That's {n} times {what} got you here. Learning is optional, I see.",
    "{n} deaths to {what} on this level. Is this a fan thing?",
    "{what}, {n} times. You'd think you'd notice by now.",
]
CAUSE_COUNT_CHANCE = 0.25
CAUSE_COUNT_FROM = 5               # only once a cause has got you this many times on the level
CAUSE_NAMES = {
    "spike": "spikes", "hidden": "hidden spikes", "saw": "saws", "crush": "falling blocks",
    "fall": "gravity", "fake_goal": "fake doors", "arrow": "arrows", "enemy": "the locals",
    "orb": "sentries", "laser": "lasers", "echo": "your own shadow", "restart": "the restart button",
    "time": "the clock",
}

# One-off lines the narrator says when something happens
CHECKPOINT_LINE = "Checkpoint. Don't get used to it."
FAKE_CHECKPOINT_LINE = "It lied. They do that now."
KEY_LINE = "Got the key. The door is open. Probably."
ECHO_LINE = "Something is following you."
QUIT_LINES = [                     # the title screen's quit dialog; {n} = lifetime deaths
    (10, "{n} deaths and you're giving up? Fair, honestly."),
    (0, "Leaving already? {n} deaths is barely a warm-up."),
]

# ---------------------------------------------------------------- coward mode
# Only the level gets easier: the World still steps at FIXED_DT, so a slow game is the same game.
COWARD_SPEEDS = (1.0, 0.85, 0.7, 0.5)
COWARD_SHIELDS = (0, 1, 2, 3)
SHIELD_TIME = 1.0                  # seconds you can't be hurt after a shield breaks
UNSHIELDED = {"fall", "crush", "restart", "fake_goal", "time"}   # a shield can't save you from these
COWARD_TAUNTS = [
    "Even with training wheels. Wow.",
    "Coward Mode, and still dying. Impressive.",
    "The baby gate didn't help, huh?",
    "Slow motion. Shields. Still this.",
]
COWARD_TAUNT_CHANCE = 0.3
COWARD_SUBTITLE = "Achievements still count. My respect doesn't."
COWARD_OFFER_LINE = "Want the baby gate? Settings, Coward Mode. No shame. Some shame."
COWARD_RESTART_LINE = "Coward Mode changed. Starting over. Obviously."
SHIELD_LINE = "Shield gone. {n} left. Coward."

# ---------------------------------------------------------------- the troll gives in
# After dying on the same spot three times in a session, the narrator marks the troll tiles
# near it (Normal only - Brutal doesn't do hints). Nothing about the trap changes.
TROLL_TILES = set("hxci~X")       # hidden spike, fake / cracked / invisible block, fake wall, fake door
TROLL_RADIUS = 3                   # tiles around the spot you keep dying on
TROLL_REVEAL_LINES = [
    "Fine. There. Happy?",
    "Okay, okay. It's right there. Look.",
    "One hint. Don't get used to it.",
    "Marked it for you. That's the most help you'll ever get.",
]

HIDDEN_AWARD_TEXT = "Hidden. Keep suffering and you'll find it."

# ---------------------------------------------------------------- tools (the awards screen's third page)
TOOL_NAMES = {"double_jump": "DOUBLE JUMP", "dash": "DASH"}
TOOL_HINTS = {"double_jump": "Press jump again in mid-air. Once per airtime. You'll waste it.",
              "dash": "{keys} or pad X: a short burst. One per airtime. Mostly into spikes."}
TOOL_LINES = {
    "subtitle": "Extra help, for people who clearly need it.",
    "rules": "Clears still count. Records don't: no bests, no ghost, no board, no medals. Races ignore tools.",
    "earned": "UNLOCKED BY {award}",
    "locked": "LOCKED  \u00b7  EARN {award}: {how}",
    "refused": "Earn {award} first. Nothing here is free.",
    "on": "{tool} ON. Training wheels with extra steps.",
    "off": "{tool} OFF. Brave. Stupid, but brave.",
    "hud": "TOOLS: {tools}",
    "reward": "UNLOCKS {tool}",
    "run": "TOOLS ON  \u00b7  NO BEST, NO GHOST, NO MEDAL. OBVIOUSLY.",
}

# ---------------------------------------------------------------- runs, records and replays
BOARD_SIZE = 5                     # fastest clean runs kept per level (your local leaderboard)
# a clean run (from the level start, no Coward Mode) earns a medal against the bot's par
MEDALS = ((1.0, "GOLD"), (1.25, "SILVER"), (1.5, "BRONZE"))      # within par x this
DEATH_GALLERY_SIZE = 30            # latest deaths kept as replayable clips
GIF_SECONDS = 4                    # how much of a death clip goes in its GIF
GALLERY_LINES = {
    "empty": "Nothing here yet. Go die. You're good at it.",
    "damaged": "That clip is damaged. Like you.",
    "rendering": "Rendering your shame...",
    "code_saved": "Code copied. Go shame yourself publicly.",
    "code_file": "No clipboard here. The code is in share_code.txt. Go shame yourself publicly.",
    "gif_saved": "Saved gallery/{name}",
    "no_pillow": "No Pillow, no GIF. pip install pillow. Or don't.",
    "failed": "Couldn't do it. The universe is merciful.",
}
LIVESPLIT_PORT = 16834             # LiveSplit: right click > Control > Start TCP Server

# ---------------------------------------------------------------- mutators, the daily, practice
# Mutators replay a level you've cleared with one rule changed. None of them touches the
# simulation's rules (mirror flips your input and the picture, lights-out is drawing only,
# one life restarts the level when you die), so a mutator run is proven like any clean run.
MUTATORS = ("one_hit", "mirror", "dark")
MUTATOR_NAMES = {"one_hit": "ONE LIFE", "mirror": "MIRROR", "dark": "LIGHTS OUT"}
MUTATOR_HINTS = {"one_hit": "die once, start over. The clock too.",
                 "mirror": "left is right. Right is wrong.",
                 "dark": "you, a small light, and regret."}
MUTATOR_LINES = {
    "locked": "Today's daily is level {n}. You haven't beaten it yet. Embarrassing.",
    "none": "Pick a mutator first. 1, 2 or 3. It's not hard. Well. It is.",
    "empty": "Clear a level first. Mutators are for levels you've beaten. Allegedly.",
}
PRACTICE_HINT = "NEW HERE: {trap}  ·  P  practice it first"
# the act finales (bonus.FINALES): one timed level per act, off the books but for your best time
FINALE_LINES = {
    "menu": "beat the clock. You won't.",
    "subtitle": "One per act. One clock. It isn't on your side.",
    "card": "{act} FINALE",
    "limit": "LIMIT {time}",
    "best": "BEST {time}",
    "no_best": "BEST  -",
    "locked": "CLEAR LEVEL {n:02d} FIRST",
    "rules": "{mode}  ·  FROM THE START, NO COWARD MODE, NO TOOLS, OR IT DOESN'T COUNT",
    "record": "FINALE BEST {time}",
}

# ---------------------------------------------------------------- players' levels (packs.py, editor.py)
PACK_LINES = {
    "subtitle": "Levels other people made. Worse than ours. Somehow.",
    "empty": "No packs yet. Press E and build your own misery.",
    "skipped": "Skipped {file}: {why}.",
    "copied": "Code copied. Go ruin someone's evening.",
    "copied_file": "No clipboard here. The code is in share_code.txt. Spread the misery.",
    "copy_failed": "Couldn't copy it. The universe is merciful.",
    "nothing": "Nothing to paste. Copy a code first. Or don't.",
    "bad": "{why}. Nice try.",
}
# "proven": a recorded run really beats the level (the editor's test-play, or a pack's proof)
PROOF_LINES = {"kept": "PROVEN  ·  NOW YOU CAN SAVE IT",
               "none": "NOT PROVEN  ·  START TO FINISH, NO COWARD MODE, NO TOOLS",
               "saved": "PROVEN  ·  SAVED", "yes": "PROVEN", "no": "NOT PROVEN"}
EDITOR_LINES = {
    "beat_it": "Beat it first. Coward.",
    "saved": "Saved to packs/{file}. Now nobody can stop you.",
    "too_long": "That took over {minutes} minutes. A proof can't. Be quicker.",
    "invalid": "{why}. Fix it.",
    "proof_lost": "You changed it. Prove it again.",
    "proved": "Fine. It's beatable. S saves it.",
    "already": "Already saved. Once is plenty.",
    "save_failed": "Couldn't save: {why}. Tragic.",
    "no_write": "the disk said no",
    "unsaved": "Unsaved changes. ESC again to bin them. Like your last attempt.",
    "width": "Between {lo} and {hi} wide. Rules are rules.",
    "title": "LEVEL EDITOR",
    "bar": "{theme}  ·  {width} WIDE",
    "cursor": "COL {col}  ROW {row}",
    "mouse": "MOUSE  left paint  ·  right erase  ·  wheel tile",
    "tagline": "HOMEMADE. NOT QUALITY CHECKED.",
    "intro": "Someone made this. On purpose.",
}
EDITOR_NAMES = ("Untitled Suffering", "Free Real Estate", "Pain, Mostly", "A Bad Idea", "Nobody Asked For This")

# ---------------------------------------------------------------- phones and the browser
# Said instead of the keyboard lines once a finger has touched the screen (touch.py)
TOUCH_LINES = {
    "practice": "NEW HERE: {trap}  ·  TAP HERE to practice it first",
    "race_bot": "RACE THE BOT INSTEAD", "race_own": "RACE YOUR GHOST INSTEAD",
    "daily": "PLAY TODAY'S DAILY",
    "pick_mutator": "Tap a mutator first. One of the three big boxes. Honestly.",
    "up": "UP", "down": "DOWN", "copy": "COPY CODE", "paste": "PASTE CODE", "make": "MAKE ONE", "gif": "SAVE GIF",
    "no_packs": "No packs yet. Tap MAKE ONE and build your own misery.",
    "tabs": "TAP A TITLE TO SWITCH",
    "replay": "REPLAY (PAUSE to leave)",
    "continue": "CONTINUE", "back": "BACK",
    "dash": "The DASH button: a short burst. One per airtime. Mostly into spikes.",
    "unsaved": "Unsaved changes. BACK again to bin them. Like your last attempt.",
    "proved": "Fine. It's beatable. SAVE saves it.",
    "listening": "A key for {action}? On a phone? Tap anywhere and let it go.",
}
EDITOR_TAP_LABELS = {"back": "BACK", "left": "<", "right": ">", "up": "UP", "down": "DOWN", "paint": "PAINT",
                     "erase": "ERASE", "prev": "TILE-", "next": "TILE+", "narrow": "NARROW", "wider": "WIDER",
                     "theme": "THEME", "name": "NAME", "test": "TEST", "save": "SAVE", "copy": "COPY CODE"}
# said instead in a browser, where there are no files and no Pillow
WEB_LINES = {
    "copy_prompt": "Copied. Probably. If it didn't, copy it out of this box yourself.",
    "paste_prompt": "Paste your code here. Then regret it.",
    "no_gif": "No GIFs in a browser. Screen record your shame like everyone else.",
    "saved": "Saved in this browser. Clear its data and it's gone. Like your dignity.",
    "no_write": "your browser said no",
}

# ---------------------------------------------------------------- the director
# A level you keep rage-quitting gets a shorter respawn and a quieter narrator. Never on Brutal.
EASED_RESPAWN = 0.5                # respawn delay multiplier once you've rage-quit a level

MILESTONES = {
    10: "10 deaths. Just warming up?",
    25: "25 deaths. Still here?",
    50: "50 deaths. Stubborn. I respect it.",
    100: "100 deaths. Seek help.",
    200: "200 deaths. The game is laughing.",
    300: "300 deaths. This is a lifestyle now.",
    500: "500 deaths. You're the real villain here.",
    1000: "1000 deaths. Legend. Tragic legend.",
}

# Rank letter from the number of deaths in a clear (letter, max deaths, comment).
RANKS = [
    ("S", 0, "Flawless. Suspicious."),
    ("A", 3, "Annoyingly competent."),
    ("B", 10, "Acceptable suffering."),
    ("C", 25, "Tragic, but it counts."),
    ("D", 60, "Deeply painful to watch."),
    ("F", 10 ** 9, "Should've read the title."),
]
RANK_COLOURS = {"S": GOLD, "A": TOXIC, "B": ICE, "C": PAPER, "D": EMBER, "F": BLOOD}
