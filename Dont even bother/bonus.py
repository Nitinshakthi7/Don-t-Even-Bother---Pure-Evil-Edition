# I am adding comments for me to easily understand the codes
# bonus.py - practice rooms: one short room per kind of trap, to learn it before
# the level that springs it on you. Built from the same Act II chunks (act2.py),
# numbered from 201 so they never collide with the campaign, and proven beatable
# by the solver like every other level (dev_tools/solutions/*/level_2NN.json).
#
# Rooms are played in the sandbox: nothing you do in one touches your save.

import act2 as a
from builder import build_horizontal

FIRST_ROOM = 201


def _room(number, name, tagline, theme, chunks):
    return build_horizontal(number, name, tagline, theme, [a.start(), *chunks, a.finish()],
                            intro="Practice. It won't help. But sure.", act=0, music="game")


# (name, tagline, theme, chunks, how to spot it in a level: map characters and/or features)
ROOMS = [
    ("Hidden Spikes", "THEY'RE THERE. YOU JUST CAN'T SEE THEM.", "ruins",
     [a.hidden_runway(), a.double_pit()], "h", ()),
    ("Crumbling Floors", "STAND STILL AND FIND OUT.", "frost",
     [a.crumble_bridge(6), a.collapse_bridge(4)], "c", ()),
    ("Fakes", "IF IT LOOKS LIKE AN EXIT, IT ISN'T.", "abyss",
     [a.fake_door(), a.collapse_bridge(3)], "xX~", ()),
    ("Invisible Blocks", "MIND YOUR HEAD. LITERALLY.", "frost",
     [a.invisible_bonk(), a.pit(3)], "i", ()),
    ("Saws", "TIMING. LOOK IT UP.", "foundry",
     [a.saw_runner(4), a.pit_saw(4)], "", ("saws",)),
    ("Arrows", "DUCK. OR JUMP. EITHER, REALLY.", "ruins",
     [a.arrow_volley()], "", ("arrows",)),
    ("Crawlers", "JUMP ON THEM. NOT THE SPIKY ONES.", "grove",
     [a.crawler_patrol(), a.spike_crawlers()], "eS", ()),
    ("Things That Jump", "THEY COPY YOU. THEY DIVE AT YOU.", "grove",
     [a.mimic_gate(), a.swooper_cave()], "mu", ()),
    ("Sentries", "IT WATCHES. IT SHOOTS. KEEP MOVING.", "neon",
     [a.sentry_alley()], "o", ()),
    ("Switch Blocks", "COUNT YOUR JUMPS. FEEL THE BEAT.", "neon",
     [a.flip_bridge(), a.blink_bridge()], "RUTY", ()),
    ("Slippery Floors", "YOU WILL NOT STOP IN TIME.", "frost",
     [a.conveyor_run(), a.ice_slide()], "{}I", ()),
    ("Lasers And Cannons", "IT FLICKERS FIRST. IT ALWAYS FLICKERS FIRST.", "foundry",
     [a.laser_hall(), a.mortar_rain()], "", ("lasers", "cannons")),
    ("Wind", "DON'T JUMP INTO IT. LET IT CARRY YOU.", "summit",
     [a.updraft_gap()], "", ("winds",)),
    ("Keys", "THE EXIT IS LOCKED. THE KEY IS UP THERE.", "summit",
     [a.key_ledge()], "k", ()),
    # the trap pack: no campaign level uses these yet, so their cards say so
    ("Memory Floors", "YOU SAW IT. NOW REMEMBER IT. YOU WON'T.", "frost",
     [a.memory_bridge(), a.memory_island()], "M", ()),
    ("Pressure Plates", "STEP ON IT. STEP ON IT. DON'T STEP ON IT.", "foundry",
     [a.plate_wall(), a.plate_bridge(), a.plate_drop()], "", ("plates",)),
    ("Lying Checkpoints", "IT WAVES. IT GLOWS. IT LIES.", "ruins",
     [a.rest(), a.liar(), a.liar()], "C", ()),
    ("Oracles", "IT SHOOTS WHERE YOU'RE GOING. GO SOMEWHERE ELSE.", "neon",
     [a.oracle_alley()], "O", ()),
    ("Learners", "IT LISTENS TO YOUR JUMPS. THEN IT JOINS IN.", "grove",
     [a.learner_lane()], "N", ()),
]

PRACTICE = [_room(FIRST_ROOM + i, name, tagline, theme, chunks)
            for i, (name, tagline, theme, chunks, _, _) in enumerate(ROOMS)]


# ---------------------------------------------------------------------------------------------
# Act finales (101-103): one timed level per act, unlocked by clearing the act's last level. Played
# in the sandbox like the rooms; only your best clean time is kept (save["finales"]). No real
# checkpoints, so a death sends you - and the clock - back to the start. time_limit is about 1.5x
# the slower of the bot's two pars (dev_tools/solutions/*/level_10N.json), rounded up.
FIRST_FINALE = 101
FINALES = [
    build_horizontal(101, "The Recap", "ACT ONE AGAIN. NOW WITH A DEADLINE.", "ruins", [
        a.start(), a.hidden_runway(), a.collapse_bridge(4), a.invisible_bonk(), a.thwomps(),
        a.crumble_bridge(6), a.arrow_volley(), a.fake_door(), a.double_pit(), a.finish(),
    ], intro="Act One, but timed. You were slow the first time too.", act=1, music="game",
        time_limit=22),                     # par 14.225 Normal, 14.225 Brutal
    build_horizontal(102, "Overtime", "THE GAUNTLET. ON A CLOCK. NOBODY ASKED FOR THIS.", "foundry", [
        a.start(), a.saw_runner(5.5), a.flip_bridge(), a.laser_hall(), a.spring_gap(), a.conveyor_run(),
        a.pistons(), a.pit_saw(5), a.finish(),
    ], intro="Same traps. Less time. More of you, dying.", act=2, music="gauntlet",
        time_limit=24),                     # par 14.958 Normal, 15.467 Brutal
    build_horizontal(103, "Last Call", "IT REMEMBERS. IT LEARNS. IT LIES. THE CLOCK DOESN'T CARE.", "summit", [
        a.start(), a.memory_bridge(), a.plate_bridge(), a.liar(), a.oracle_alley(), a.learner_lane(),
        a.updraft_gap(), a.finish(),
    ], intro="Everything new, all at once, against the clock. Good luck. Not really.", act=3, music="climb",
        time_limit=23),                     # par 15.108 Normal, 15.017 Brutal
]


def springs_trap(level_def, room_index):
    """Does this level use the room's trap (Normal map, edits included)?"""
    _, _, _, _, chars, features = ROOMS[room_index]
    text = "".join(level_def.rows) + "".join(t for _, _, t in level_def.edits.get("normal", []))
    if any(ch in text for ch in chars):
        return True
    has = {"saws": bool(level_def.saws), "lasers": bool(level_def.lasers), "cannons": bool(level_def.cannons),
           "winds": bool(level_def.winds),
           "plates": any(entry[0] == "plate" for entry in level_def.legend.values()),
           "arrows": any(act[0] == "fire" for trig in level_def.triggers for act in trig.actions)}
    return any(has[f] for f in features)


def first_seen(levels):
    """{room number: the first campaign level that springs that room's trap on you}."""
    seen = {}
    for i, room in enumerate(PRACTICE):
        seen[room.number] = next((lv.number for lv in levels if springs_trap(lv, i)), None)
    return seen
