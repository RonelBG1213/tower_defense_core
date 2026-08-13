# Tower Defense Core

Fixed-path tower defense. Creeps walk a road you cannot change; you hold it with
four towers that fail in different ways. Four maps, lives carrying between them,
and the Warden at the end.

Python 3.14 + pygame-ce. No engine, no build step.

## Why Python

This genre ships on Unity and C#. Python is not a shipping language for it, and
this is not pretending otherwise — it is here to get the *placement design*
right cheaply, where changing a number and watching a wave leak takes seconds.

That only pays off if the design survives the move to a real engine, so the game
logic is kept engine-agnostic: `core/` and `game/` are plain arithmetic on plain
data and never import pygame. `tests/test_architecture.py` fails the build if
that stops being true. Porting means rewriting `render/` and `scenes/`, not the
game.

## The three decisions everything else follows from

**Creeps move along a scalar, not in free 2D.** A creep owns one float — how far
it has walked — and its position is `route.point_at(distance)`. Four things fall
out of that, and they are why the rest of the game is small: creeps never
collide with anything, so there is no separation pass and no wall sweep;
`distance` *is* the ordering along the path, so "the creep nearest the goal" is a
max rather than a search; a leak is exactly `distance >= route.length`; and two
creeps released N ticks apart stay N ticks apart forever, which is what makes a
wave schedule mean anything.

**The route is traced out of the map picture, not stored beside it.** A map is a
grid of characters you can proofread by eye, and `core/path.py` walks S→X at load
time to produce the waypoints. A branch, a gap, two spawns or a stranded corridor
are all refused with the tile coordinates in the message. Storing the waypoints
alongside the picture would be faster to load and would eventually be a lie.

```
##############################
#..,,,,,,,,,,,,,,,,,,,,,,,,T.#     #  rock (scenery)
#.T,..T...T...T...T...T...,..#     .  grass
#..,............######....,..#     ,  path
#..,..........T.......T...,..#     T  build plot
#..,...,,,,,,,,,,,,,,,,,,,,..#     S  spawn
#..,T.T,..T.......T.......T..#     X  goal
#..,...,.....T.......T.......#
#..,...,,,,,,,,,,,,,,,,,,,,,,X
#.T,.....T.......T.......T...#
#T.,.........................#
S,,,........########.........#
##############################
```

**The sim takes a `Command` and nothing else.** In the same way the sibling
projects' sim takes an `Intent` and never sees a keyboard, this one takes build /
sell / upgrade / start-wave and never sees a mouse. A test scripts a whole
defense as a list of commands, and `tools/balance.py`'s bots go through exactly
the code path a click does — so a bot cannot build off a plot or spend gold it
does not have.

## The four towers

The interest is entirely in how they fail.

| | | fails against |
| --- | --- | --- |
| **Arrow** | cheap, fast, single target | armour. 4 damage into armour 7 is the 1-damage floor |
| **Cannon** | splash at full strength inside its radius | runners — long cooldown, slow shells, it whiffs |
| **Frost** | barely hurts; the slow is the product | the warded, which is immune |
| **Tesla** | hitscan, heavily piercing | its own price and cadence — it cannot also answer a swarm |

**The 1-damage floor is the most important number in the game.** Remove it and
armour makes creeps flatly invulnerable to whole towers; make it a percentage
and every tower becomes a slightly worse version of every other. Because it is a
flat floor, armour changes *which* tower you want rather than only how fast it
kills.

Slows refresh rather than stack — the strongest wins and its duration is
extended. Two frost towers buy coverage and time, never a deeper freeze,
because four cheap ones that multiply are an off switch rather than a defense.

## What attacks it

| | asks |
| --- | --- |
| **Runner** | can your towers hit anything fast? Frost is the honest answer, not more damage |
| **Grunt** | the baseline everything else is described against |
| **Swarm** | twenty at once — what makes the cannon worth its cost |
| **Brute** | armour 7. Arrows bounce; the tesla's pierce is the answer |
| **Warded** | immune to frost. The counter to the counter |
| **Warlord** | shields every 300 ticks for 120 of them, taking a third. It starts *on cooldown*, so the fight opens with a window you can hurt it in, and the rhythm from then on is five seconds of shield and five of opening. Leaking it costs five lives |

### The campaign

Four maps. **Lives carry, gold does not.** That one asymmetry is the whole
progression system: carrying lives makes the campaign a single arc, so a wave you
nearly leaked on map one is still with you at the Warden; resetting gold means
every map opens cold and a fortune banked on an easy map cannot trivialise a hard
one. Clearing a map refunds three lives, capped at what you started with.

`R` starts a new campaign, never a new map.

## Setup

```sh
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt   # Windows
# .venv/bin/python -m pip install -r requirements.txt     # macOS / Linux
```

The art and the maps are both generated, not committed. Build them once:

```sh
.venv/Scripts/python tools/gen_art.py       # assets/sprites.png
.venv/Scripts/python tools/make_level.py    # levels/map1..4.json + campaign.json
```

> **Use `pygame-ce`, not `pygame`.** On Python 3.14 the classic `pygame` package
> has no wheel and falls back to a source build that fails on Windows.
> `pygame-ce` is the maintained community fork and is API-compatible — the code
> still says `import pygame`. Never install both into one environment; they
> collide on the same import name.

## Run

| Command | What it does |
| --- | --- |
| `python main.py` | Play |
| `python main.py --map 4` | Jump to a map. For tuning: you arrive at that map's own lives, so it is not the game a campaign gives you |
| `python main.py --watch` | Let the reference bot play it, through the same commands you would issue |
| `python main.py --no-effects` | Damage numbers and shake off. The game must play identically |
| `python main.py --smoke` | Pixel-fidelity check: every sprite must upscale with hard edges |
| `python -m pytest` | Full suite, headless, no window |

## Controls

| Input | Action |
| --- | --- |
| `1`–`4`, or click a card | Pick a tower |
| Left click a plot | Build it |
| Left click a tower | Upgrade it |
| Right click, or `S` | Sell — 60% of everything sunk in |
| `T` | Cycle that tower's targeting: first / last / closest / strongest |
| Space | Call the next wave in early. It pays, by the second, capped at 25 |
| `P` pause · `R` restart the campaign · `Esc` menu |

Hover a plot to see what a tower would cover — the ring highlights the *stretch
of road* inside it, which is the only number a placement is really judged on.

## Layout

```
src/tower_defense_core/
  core/     vec2, level, path, spatial, save formats   <- no pygame
  game/     towers, creeps, waves, targeting, the tick  <- no pygame
  render/   atlas, camera, renderer, HUD, build overlay, effects
  scenes/   menu, play, smoke
data/       towers.json, creeps.json   -- content, not code
levels/     map1..4.json, campaign.json
tools/      art generator, map builder, balance, headless screenshots
```

`game/sim.py` is the heart of it: one function that advances the world by one
fixed tick, in nine phases whose order is documented because moving any of them
changes the game.

### The three rules worth keeping

**`core/` and `game/` never import pygame.** All the interesting logic — route
tracing, target acquisition, shot resolution, the economy — is plain Python, so
the whole suite runs headless with no window and no display driver.
`tests/test_architecture.py` imports every logic module with pygame blocked and
fails if any of them needs it. If you reach for pygame in `core/`, that is the
signal the code belongs in `render/`.

**The simulation runs on a fixed timestep, never on frame time.** Every speed is
pixels per tick and every duration is ticks, so a wave resolves identically at
30fps and at 240. `sim.Accumulator` banks real seconds and pays out whole ticks,
and clamps a long stall rather than replaying it — without that, dragging the
window for two seconds queues a hundred and twenty ticks and leaks a wave the
player never saw arrive.

**The feel pass cannot change a wave.** Screenshake, damage numbers and sparks
live in `render/effects.py`, fed by events the sim emits and never reads back,
ticking on the renderer's own clock and using their own rng. `tests/test_effects.py`
runs the same scripted map with effects on and off and demands the two come out
identical.

A corollary that bites in practice: **towers fire in tower-id order.** Two towers
resolving in a different order kill different creeps — the first may finish
something the second would have wasted a shot on — so the order has to be a
decision rather than whatever the list happened to hold.

## Balance

```sh
python tools/balance.py
python tools/balance.py --seeds 16
```

Three bots, because they fail independently. A suite of nothing but "must win"
cannot tell a balanced game from a game with no enemies in it.

| | must | currently (16 seeds) |
| --- | --- | --- |
| **reference** — buys the cheapest improvement, calls waves in when there is nothing left to buy | clear the campaign on every seed | 16/16, ~830s, worst finish 3 of 20 lives |
| **greedy** — spends everything on arrows, never upgrades | lose | 0/16, dies on map 4 wave 10 |
| **idle** — builds nothing | lose almost at once | 0/16, dies on map 1 wave 4 |

Two scopes, because they also fail independently: a campaign can be unwinnable
while every map is fine alone (the heal is too small), and every map can be fine
while the campaign never gets tense (the heal is too large). Every map is
currently 16/16 standalone. `tests/test_playthrough.py` pins all of it at a
lower seed count.

**A seed varies the bot, not the game.** The sim consults its rng for nothing —
no damage variance, no spawn jitter — so a map plus a list of commands always
resolves the same way. That is deliberate: a tower defense is a puzzle, and a
wave that sometimes leaks teaches nothing. But it means one bot over sixteen
seeds would measure the same run sixteen times, so the seed goes to the bot
instead, shifting its opening build and its plot choices. "Sixteen seeds cleared
the campaign" means sixteen different ordinary defenses held.

**Three findings worth knowing before you tune anything.**

*Filling the board before upgrading is the wrong policy, and it took the tool to
show it.* The reference bot originally bought a tower on every free plot before
improving any of them, on the reasoning that a second tower beats a better first
one. It does — early. But it made the bot **lose more often on maps with more
plots**: twenty tier-1 towers and never a tier-3 tesla, which is the only thing
that kills a warlord. More board was strictly worse, which is the shape of result
that means the policy is wrong rather than the game. Buying the cheapest
improvement fixes it with no threshold to pick: early on a new arrow (18)
undercuts every upgrade so the board fills; later the list reaches a tesla (55)
while an arrow upgrade is 26, so the money goes into depth. The crossover falls
out of the price list.

*Every map must open able to afford two towers.* Gold does not carry, so every
map starts cold. One reference seed in eight opened map 1 with a lone tesla —
55 of its 75 gold — faced wave 1 with a single turret and bled eleven lives for
it. That leak was caused by the price list, not by anything a player did.
`tools/make_level.py` now refuses to write a map whose purse cannot cover the
dearest tower plus the cheapest.

*Reach for creep count and wave spacing first when a bracket breaks*, then tower
cost, then damage. An enemy that dies before it gets near applies no pressure
however hard it hits. Raising damage makes one leak lethal, which is a harsher
game rather than a tighter one.

## Tuning

The numbers are data. To make brutes fairer, drop their armour in
`data/creeps.json`:

```json
"brute": { "hp": 140, "speed": 0.30, "armour": 7, "bounty": 10 }
```

To add a creep, append to `data/creeps.json`, add its sprite name to
`SPRITE_ORDER` in `config.py`, paint it in `tools/gen_art.py`, and regenerate.
`tests/test_atlas.py` fails if the data and the art disagree about which sprites
exist — in both directions, because a painter with no slot is a sprite that
never appears at all.

Maps are described in `tools/make_level.py` as a route of corner tiles plus a
plot stride. **Plot stride is the first dial for a map that is too easy** —
higher means a sparser board. Everything written goes through
`Level.problems()`, so a branching route or a wave naming a creep that does not
exist fails the tool rather than the game.

Targeting policies are code, not data — `game/targeting.py` has four, each about
five lines. A new one is an entry in `POLICIES` plus a name in the JSON.

## Tools

```sh
python tools/gen_art.py                              # rebuild assets/sprites.png
python tools/make_level.py                           # rebuild the four maps
python tools/balance.py                              # where the game sits
python tools/screenshot.py play out.png              # render a scene headlessly
python tools/screenshot.py play out.png --map 4 --ticks 19600 --hover 8,5
```

## Known limits

- **No flyers.** They would need a second route that ignores the path, and the
  scalar-distance movement model is what makes everything else cheap. It is the
  single biggest genre feature missing.
- **No maze building.** Towers sit on plots and never block the route, so there
  is no runtime pathfinding at all. Adding it means A* in `core/` and a repath
  for every live creep on every build — roughly doubling the core.
- **No level editor.** `tools/make_level.py` turns four short descriptions into
  validated grids. An editor is half a project on its own; a script is the
  honest trade for four maps.
- **The bots are not players.** They have perfect information, no sense of which
  plots cover the most road, and no reaction to what a wave is made of. Their
  numbers are a bracket the game must sit inside, not a verdict on how it plays.
  This is the claim in this README most likely to be overturned by hands on a
  keyboard.
- **A tower's range is a circle over a polyline, sampled every 4px** for the
  coverage highlight. Fine at this scale; a tower whose ring clips a corner by a
  pixel may highlight a dot the shot cannot quite reach.
- **Placeholder art.** Generated shapes, not drawn sprites. Replace
  `assets/sprites.png` with a PNG of the same cell layout to swap in real art.
- **No sound.** Nothing here would have to change to add it; hits already emit
  events carrying everything a cue would need.
- **Upgrades only go up.** A tier is read wholesale rather than derived, so
  nothing arithmetically stops a tier 2 being worse than a tier 1 — it is
  checked against the data in `tests/test_towers.py` instead.
- **One command per tick.** A player cannot click twice in a sixtieth of a
  second, and allowing a batch would let a bot sell and rebuild the whole board
  between two creeps.
