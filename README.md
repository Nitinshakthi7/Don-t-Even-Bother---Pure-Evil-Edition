# Don't Even Bother: Pure Evil Edition

[![Python](https://img.shields.io/badge/python-3.11-blue.svg)](https://www.python.org/downloads/)
[![Pygame](https://img.shields.io/badge/pygame-2.6-green.svg)](https://www.pygame.org/)
[![Tests](https://img.shields.io/badge/tests-256%20passing-brightgreen.svg)](#quality-assurance)
[![License](https://img.shields.io/badge/license-All%20Rights%20Reserved-red.svg)](LICENSE)

> A merciless troll-platformer where the floor lies, the doors lie, and the narrator definitely lies.
> Every level is beatable. There is a bot that proves it, in both difficulties, and you can race it.

You are a small marshmallow in a scarf. You want to reach the door. The game does not want you to.

Nineteen levels across three acts, two difficulties, and a narrator that remembers how you died and
where. Every trap is **deterministic** — it happens the same way on every attempt, so you can learn it,
and it will still get you the first time. Around the campaign: timed finales, mutators, a daily
challenge, practice rooms, your own ghost to race, and a level editor so you can do this to your friends.

A game by **Nitin M** (LazyHunter7).

---

## Quick start

```bash
pip install -r "Dont even bother/requirements.txt"
cd "Dont even bother"
python main.py
```

`numpy` is optional: it powers the synthesized audio, and without it the game runs silently.
Pillow is optional too (`pip install pillow`): only the Death Gallery's GIF export needs it.

| Flag | Effect |
| --- | --- |
| `--windowed` | Start in a window instead of fullscreen |
| `--level N` | Jump straight into level N |
| `--unlock-all` | Unlock every level for this run |
| `--demo` | Watch the game play every level by itself, from verified solver replays |
| `--brutal` | With `--demo`: watch the Brutal runs |
| `--from N` | With `--demo`: start at level N |

---

## The campaign

| Act | Levels | What it is |
| --- | --- | --- |
| **I — The Warm-Up** | 1–10 | Hand-built troll levels, 40–72 tiles wide. Hard, but you will get through. |
| **II — The Gauntlet** | 11–18 | Endurance runs, 207–461 tiles. This is where you regret it. |
| **III — The Climb** | 19 | A 208-tile vertical tower. Falling does not kill you; it drops you back down, which is worse. |

Act I teaches you the traps. Act II adds things that move on their own and things that aim at you.
Act III stacks all of it into one tower with nothing underneath it.

### Ways to play

| Mode | What it is |
| --- | --- |
| **Campaign** | The 19 levels, in order, with checkpoints on Normal |
| **Finales** | One timed level per act, unlocked by clearing that act: *The Recap* (22 s), *Overtime* (24 s), *Last Call* (23 s). Only your best clean time is kept |
| **Race the Bot** | The solver's verified run, replayed live beside you as a ghost. Beat its time. `Tab` races your own ghost instead |
| **Mutators** | Cleared levels again with ONE LIFE, MIRROR or LIGHTS OUT, in any combination. `Tab` there plays the daily: one level and one mutator, the same for everyone that day, if you have cleared that level |
| **Practice** | 19 short rooms, one per kind of trap. Level select offers the right one (`P`) before a trap you have not met |
| **Death Gallery** | Your last 30 deaths as replays: watch one, copy it as a code, or save it as a GIF |
| **Level Packs** | Levels other people made, and the editor to make your own |
| **Story Mode** | Coming soon |

### Records

A **clean run** is a clear from the start of the level with no Coward Mode and no tools. The game replays
your inputs to check that they really produce that time, and only then keeps it:

- **Your ghost** — your fastest clean run of each level, ready to race.
- **Leaderboard** — your five fastest clean runs per level, per difficulty.
- **Medals** — gold for matching the bot's time, silver within 1.25×, bronze within 1.5×.
- **Act speedruns** — start at an act's first level, from its title card, and play it through for splits
  and a best whole-act time. With the speedrun timer on, the splits also go to LiveSplit's TCP server
  (port 16834) if it is running.

### Normal or Brutal

The mode screen is an ego trap: Normal is small and grey, Brutal is large, red and pulsing, and the
narrator judges whichever one you hover. Progress is stored separately for each.

| Rule | Normal | Brutal |
| --- | --- | --- |
| Checkpoints | Yes | **None, anywhere.** In the Climb, any death sends you to the bottom |
| Extra traps | – | Every level gets extra hidden spikes, fake blocks, arrows and creatures |
| Saws, arrows, crushers | ×1.0 | ×1.25–1.3 |
| Creatures | ×1.0 | ×1.3 |
| Turrets, cannons, lasers | ×1.0 | fire 30% more often |
| Cracked floors | 0.45 s | 0.29 s |
| Hidden-spike range | ×1.0 | ×1.5 |
| Coyote time | 0.09 s | 0.05 s |
| Jump buffer | 0.12 s | 0.07 s |

The coyote and buffer cuts matter more than any speed multiplier: they remove the invisible forgiveness
that makes platformers feel good, so Brutal jumps that *should* have worked simply do not.

---

## The things that kill you

### Traps

| Trap | Behaviour |
| --- | --- |
| Hidden spike | Invisible until you walk within 0.6 tiles, then pops up |
| Cracked block | Falls 0.45 s after you stand on it |
| Fake block | Looks exactly like ground, drops in 0.16 s |
| Invisible block | Nothing there until you hit it from below |
| Fake wall | Looks solid, you walk straight through |
| Fake door | The exit, except it kills you and plays a sad trombone |
| Runaway door | The real exit relocates as you approach |
| Crusher, rising spike floor, moving platform | Groups of blocks under trigger control |
| Reversed controls, lights out | For a whole section |
| Memory floor | You get 1.5 s to see it. Then it is invisible, and still solid |
| Pressure plate | Stand on it and something drops, vanishes or appears |
| Lying checkpoint | Waves, glows, saves nothing (Normal only) |

### Creatures

| Creature | Behaviour | What it tests |
| --- | --- | --- |
| **Crawler** | Patrols a ledge, turns at walls and drops. Stompable | Timing a landing |
| **Spike crawler** | The same, but spiked — stomping kills you | Unlearning the habit you just built |
| **Mimic** | Jumps exactly when you jump | Making it leap, then running underneath |
| **Swooper** | Hangs from ceilings, dives at where you were standing | Moving before it commits |
| **Sentry** | Tracks you and fires aimed orbs, with a readable wind-up | Staying unpredictable |
| **Echo** | A shadow replaying your own last few seconds, chasing you | Not hesitating |
| **Oracle** | A sentry that shoots where you are going | Changing speed |
| **Learner** | Picks up your jump rhythm, then hops on it | Breaking your own habit |

The memory floor, pressure plate, lying checkpoint, Oracle and Learner live in the practice rooms,
the third finale and players' levels. The campaign is unchanged by them.

### Machines

| Machine | Behaviour |
| --- | --- |
| **Laser** | Off → warning flicker → firing, placed in rolling waves |
| **Cannon** | Ceiling-mounted, drops heavy orbs on a beat |
| **Blink block** | Two groups alternating on a 1.3 s beat |
| **Flip block** | Red and blue swap every single time you jump |
| **Conveyor** | Drags you back toward what you just escaped |
| **Ice** | Grip drops to 0.08 — you will not stop in time |
| **Updraft** | Carries you up, over gaps too wide to jump |
| **Key and locked door** | The exit will not open until you have fetched the key |

---

## The narrator

It does not insult you at random; it notices things.

| Pool | Fires when |
| --- | --- |
| By cause of death | 12 causes: spike, hidden spike, saw, fall, crush, arrow, enemy, orb, laser, echo, fake door, and the finale clock |
| Spot memory | You die in roughly the same place again — *"Third time. Same spot."* |
| Your history | It quotes the deaths it saved: how often this spot, this cause |
| Return lines | You come back to a level you have failed a lot |
| Mode taunts | Different insults for Normal and Brutal players |
| **By name** | If you told it your name — *"Nitin versus a rectangle. The rectangle is winning."* |

On Normal it also takes pity, badly. Die three times in one spot and it outlines the trick tiles nearby.
Quit a level in frustration and the respawn gets quicker; keep quitting and it offers Coward Mode.
Brutal gets no pity. Either way, 50 spite from the pause menu buys its silence for the level.

---

## Help, if you must

All optional.

- **Coward Mode** (Settings) — game speed down to 85, 70 or 50%, up to three shields, and checkpoints on
  Brutal. The narrator will mention it. Often.
- **Tools** (Skins screen › TOOLS) — a **double jump**, unlocked by surviving the whole Gauntlet, and a
  **dash**, unlocked by topping the Climb. Never sold. A clear with a tool counts as progress but sets no
  best, ghost, medal or record.
- **Accessibility** (Settings) — rebind the keys, colour-blind shape cues, narrator text at 100, 125 or
  150%, and a switch for hold-jump-to-keep-hopping (on by default).
- **Hitboxes** (pause menu) — outlines what can kill you.

---

## Players' levels

**Play › Level Packs** lists every `.json` pack in `Dont even bother/packs/` (an example pack is
included). Levels run off the books on Normal; nothing they do touches your progress. A level marked
**PROVEN** carries a recorded run that really beats it.

- `C` copies a level as a share code; `V` pastes one. The Death Gallery's `C` shares a run the same way.
- `E` opens the **level editor**: arrows move, `Space` paints, `Del` erases, `Q`/`E` change tile, `-`/`+`
  width, `Tab` theme, `N` name, `T` test-play, `S` save, `C` copy code. You can only save a level you
  have beaten. Coward.
- The format is documented in [docs/level-format.md](Dont%20even%20bother/docs/level-format.md).

Packs and codes come from strangers, so they are checked field by field, capped in size, and never
executed.

---

## Earning things

### Spite

Earned by playing, spent on cosmetics (or on silencing the narrator). It never touches the rules:
nothing you buy makes a level easier.

| Source | Payout |
| --- | --- |
| First clear of a level | 25 |
| Clear with 3 deaths or fewer | +40, the first time you manage it |
| Deathless clear | +100, the first time you manage it |
| New personal best time | +15 |
| Finishing an act | 150, once |
| Beating the bot in a race | 50, the first time per level and difficulty |
| Brutal mode | **×2 on level clears** |
| Dying | 1, capped at 30 per session |

That cap is the important number. If dying paid well, the best strategy would be walking into a spike
for an hour, and the game would have been replaced by a slot machine.

### Fourteen characters

Not fourteen recolours. Each has its own corner shape (from a blocky ice cube to a pill), one of eleven
faces (tired, X-ed out, monocle, goggles, visor, ring, cyclops, angry…) and its own headgear (cap,
halo, horns, crown, top hat, flame, antenna…). Nine are earned, four are bought, one is free.

All of them are drawn inside the same 26×34 body the game collides with, so a costume never lies about
where you are.

### Sixteen awards

Badges of suffering, most of which you get by accident rather than by grinding: dying to every cause,
falling for ten fake doors, clearing a level without dying, finishing Act I on Brutal, beating the bot.
Four are hidden until you earn them. Nine hand over a character, and two unlock the tools.

---

## Controls

| Action | Keyboard | Gamepad |
| --- | --- | --- |
| Move | `A` `D` / arrows | Left stick, D-pad |
| Jump (hold for higher) | `Space` / `W` / `Up` / `Z` / `K` | A |
| Keep hopping | hold jump — re-jumps on landing, never in mid-air | A (hold) |
| Dash (once unlocked and on) | `Left Shift` / `X` | X |
| Restart from checkpoint | `R` | Y / Back |
| Pause | `Esc` / `P` | Start |
| Skins / awards / tools pages | `Tab` | LB / RB |
| Fullscreen | `F11` / `Alt+Enter` | – |

Move, jump, pause, restart and dash can be rebound in **Settings › Accessibility**. The level editor and
codes need a keyboard or mouse.

---

## Your data

Everything stays on your computer.

- Progress is saved to `rage_save.json`. A save that cannot be read is copied aside
  (`rage_save.backup-1.json`) before a fresh one replaces it.
- A local play log, `rage_telemetry.jsonl`, records deaths, quits and clears so you can see where you
  suffer (`python telemetry.py`). Nothing is sent anywhere.

---

## Built without loading a single asset

The game loads no image, sound or font files. Everything is generated at startup. (The `assets/` folder
holds old images that nothing uses.)

- **Graphics** — tiles drawn procedurally per theme with speckle and edge highlights, then cached to
  paged surfaces so a 461-tile level still blits in one pass. Seven themes, layered parallax
  backgrounds, ambient particle fields.
- **Audio** — sound effects synthesized with numpy, five music tracks built from generated waveforms.
- **Text** — pygame and the fonts already on your system, so no font files ship.

It started as a constraint and became the project's best feature: there are no licensing questions, and a
character is a few numbers rather than a sprite sheet.

---

## How it's built

The central decision: **the simulation knows nothing about presentation.** `World` runs the rules and
emits events; `GameScene` turns those events into particles, sound and screen shake. That split is what
makes the game deterministic, and determinism is what makes the solver bot, the ghosts, the replays and
the proofs possible: a run is just the list of inputs.

![Class diagram](UML%20Diagram.png)

*The diagram shows the core classes; it predates the newest modules.*

| Module | Lines | Responsibility |
| --- | --- | --- |
| `scenes.py` | 3699 | Every screen, the HUD, the per-frame game loop |
| `world.py` | 896 | The simulation: collision, triggers, deaths, events |
| `traps.py` | 705 | Block and hazard classes |
| `enemies.py` | 637 | Creatures, projectiles, lasers, cannons |
| `utils.py` | 616 | Camera, save manager, easing |
| `act2.py` + `act3.py` | 590 | The Gauntlet's chunks and the Climb |
| `levels.py` | 575 | Act I maps, level dataclasses, the level codec |
| `settings.py` | 515 | Every tunable constant and all the lines the game says |
| `editor.py` | 415 | The level editor |
| `graphics.py` | 362 | Procedural tiles, text, backgrounds |
| `audio.py` | 349 | Synthesized effects and music |
| `packs.py` + `bonus.py` | 388 | Level packs and share codes; finales and practice rooms |
| `cosmetics.py` | 277 | Skins, and the one function that draws a character |
| `renderer.py` | 265 | Level drawing, paged tile caching |
| `player.py` | 239 | Movement, coyote time, jump buffering, the tools |
| `ui.py` | 210 | Menu widgets |
| `main.py` + `controls.py` | 367 | Startup, the window, keyboard and gamepad |
| `ghosts.py` + `speedrun.py` + `gallery.py` | 335 | Recorded runs, act splits, GIF export |
| `builder.py` + `campaign.py` | 212 | Assembles chunks into levels |
| `director.py` + `telemetry.py` | 197 | The narrator's decisions, the local play log |
| `achievements.py` + `economy.py` | 217 | Awards and payouts |
| `particles.py` | 143 | Dust, blood, embers |

About **12,200 lines** of game code, plus 4,300 more in tests and tools.

### OOP structure

`Entity` is the abstract base; `Block` and `Hazard` derive from it, and specific traps derive from
those (`CrumbleBlock` → `FakeBlock`, `Spike` → `HiddenSpike`, `SwitchBlock` → `FlipBlock` /
`BlinkBlock`). Creatures follow the same pattern from `Enemy` (an `Oracle` is a `Sentry` that aims
ahead). Levels are dataclasses, so a Brutal variant is an overlay on top of the Normal map rather than a
second copy.

### Making levels

Four layers, each suited to a different job:

1. **ASCII maps** for Act I — one character per tile, 18 rows tall, readable and diffable.
2. **Triggers** — an area plus actions that run in order: move a group, fire an arrow, reverse the
   controls, kill the lights, spawn an echo. A trigger can be marked `grounded` so it only fires while
   the player is standing, because flipping someone's controls in mid-air is unfair rather than hard.
3. **Chunks** for Acts II and III — reusable sections assembled by `builder.py`, which offsets every
   trigger, saw, laser, cannon and wind area into place.
4. **Packs** — the same level data as JSON, from the in-game editor or written by hand.

```python
build_horizontal(12, "Saw Mill", "EVERYTHING SPINS.", "foundry", [
    start(), saw_runner(4.5), pit_saw(4), saw_ceiling_run(), rest(), ..., finish(),
])
```

Brutal variants are overlays, not copies: `edits={"brutal": [(col, row, "text")]}`. One map, two
difficulties, nothing to keep in sync.

---

## Quality assurance

A game whose selling point is unfairness has to prove it is not broken.

```bash
cd "Dont even bother"
python -m unittest discover tests                    # 256 tests
python dev_tools/level_solver.py                     # solve everything again on Normal (overwrites the saved runs)
python dev_tools/level_solver.py --brutal            # ...and on Brutal
python dev_tools/level_solver.py --verify --brutal   # re-check the saved winning replays
python dev_tools/render_replay.py 18 --brutal        # turn a winning run into a GIF
python dev_tools/make_uml.py                         # redraw the class diagram (needs matplotlib)
python dev_tools/unlock_all.py --all                 # unlock everything in your local save
python dev_tools/level_format.py                     # regenerate docs/level-format.md
python dev_tools/facts.py                            # count the headline numbers from the code
```

1. **Unit tests** — physics, traps, creature behaviour, level data, save migration and damaged saves,
   records, the economy, skins, awards, the screens (run without a window), and a replay of every saved
   solution.
2. **The solver bot** — because the simulation is deterministic, a best-first search can play the real
   game. Every winning input sequence is saved to `dev_tools/solutions/` and replayed by the tests, so
   a broken level fails a test instead of a player.
3. **Level checks** — every shipped level is validated in both difficulties (unknown characters, missing
   groups, bad triggers), no campaign door sticks out of the top of its level, and no ledge in the Climb
   is capped by the one above it.
4. **Hostile input** — damaged, oversized and randomly mangled packs and codes must be refused cleanly,
   never crash.

| Check | Result |
| --- | --- |
| Unit tests | 256 passing |
| Normal replays | 41 / 41 winning (19 levels, 3 finales, 19 practice rooms) |
| Brutal replays | 41 / 41 winning |

Every one of them has been beaten by a machine in both difficulties. The recordings ship with the game.

---

## License

All rights reserved. This code is proprietary — see [LICENSE](LICENSE). It is shared for viewing and
assessment only, and may not be reused or redistributed.
