# Tower Defense Core

Fixed-path tower defense. Creeps walk a road you cannot change; you hold it with
six towers that fail in different ways, each upgradeable along three tracks you
choose between. Twenty stages, lives carrying between them, and the Warden at
the end.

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

**The route is traced out of the stage picture, not stored beside it.** A stage
is a grid of characters you can proofread by eye, and `core/path.py` walks S→X at
load time to produce the waypoints. A branch, a gap, two spawns or a stranded
corridor are all refused with the tile coordinates in the message. Storing the
waypoints alongside the picture would be faster to load and would eventually be a
lie.

Stage 3, exactly as `levels/stage03.json` holds it:

```
##############################
#####........................#     #  rock (scenery)
#####...T.....T.....T........#     .  grass
#.......,,,,,,,,,,,,,,,......#     ,  path
#.......,..T.....T....,T.....#     T  build plot
#.......,.............,......#     S  spawn
#.......,T............,..###.#     X  goal
#.......,............T,..###.#
#.......,.............,...T..#
#..T...T,.............,,,,,,,X
S,,,,,,,,..............T.....#
#.....T......................#
##############################
```

**The sim takes a `Command` and nothing else.** In the same way the sibling
projects' sim takes an `Intent` and never sees a keyboard, this one takes build /
sell / upgrade / start-wave and never sees a mouse. A test scripts a whole
defense as a list of commands, and `tools/balance.py`'s bots go through exactly
the code path a click does — so a bot cannot build off a plot or spend gold it
does not have.

## The six towers

The interest is entirely in how they fail.

| | | fails against |
| --- | --- | --- |
| **Arrow** 18 | cheap, fast, single target | armour. 4 damage into armour 7 is the 1-damage floor |
| **Cannon** 34 | splash at full strength inside its radius | runners — long cooldown, slow shells, it whiffs |
| **Ice** 26 | barely hurts; the slow is the product | the warded, which is immune |
| **Poison** 40 | a wound armour cannot stop | runners, which reach the goal before it finishes them, and shields, which blunt it |
| **Laser** 55 | hitscan, heavily piercing | its own price and cadence — it cannot also answer a swarm |
| **Chaos** 78 | every shot is a different one of the other four | being the tower you need on the tick you need it |

**The 1-damage floor is the most important number in the game.** Remove it and
armour makes creeps flatly invulnerable to whole towers; make it a percentage
and every tower becomes a slightly worse version of every other. Because it is a
flat floor, armour changes *which* tower you want rather than only how fast it
kills.

**Poison is the one thing that does not go through the armour step at all**, and
that is what it is *for* rather than an exemption bolted onto it: it is a wound
rather than an impact, so plate does nothing about it and a shield — a field over
the whole creep — still does. It is the cheap answer to a brute and no answer at
all to a runner, which walks the rest of the road while the dose is still
working.

Slows and wounds both **refresh rather than stack** — the strongest wins and its
duration is extended. Two ice towers buy coverage and time, never a deeper
freeze; two poison towers buy a longer wound, never a faster one. Four cheap
ones that multiplied would be an off switch rather than a defense.

**Chaos rotates instead of choosing.** Its shot cycles blast → lance → chill →
plague, one mode per bullet, indexed by a counter the tower keeps itself. Not the
rng: the sim consults that for nothing at all, and a wave that sometimes leaks
teaches nothing. Chaos is unpredictable to *plan around* and perfectly
reproducible to replay, which is the only kind of chaos a puzzle can afford.

## The three upgrade tracks

A tower is a base plus three tracks, and buying is a choice rather than a rung:

| | buys | costs |
| --- | --- | --- |
| **`D` damage** | whatever this tower's damage *is* — the number for an arrow, the slow for the ice, the wound for the poison — and a little range with it | rises steeply |
| **`F` fire rate** | cooldown, and nothing else | the cheapest first step on most towers |
| **`G` spread** | a second and third bullet, each at a *different* creep | dearest, and the laser sells only one level of it |

Three rules hold this up, and each is checked in `tests/test_towers.py` rather
than trusted, because each fails silently:

**An upgrade level is a stat table, never a multiplier.** Every level in
`data/towers.json` spells out the absolute numbers it sets. Multipliers make a
level's worth depend on what came before it, and let a rebalance quietly produce
an upgrade that is worse than the thing below it.

**Tracks own disjoint fields.** No two tracks of one tower write the same stat,
so the order they are applied in cannot matter — and two towers with the same
levels bought in a different order are the same weapon.

**Spread doubles up rather than wasting a bullet.** A three-shot tower with one
creep in range puts all three into it. An upgrade that is sometimes a downgrade
is a trap rather than a choice.

## What attacks it

| | asks |
| --- | --- |
| **Runner** | can your towers hit anything fast? Ice is the honest answer, not more damage |
| **Grunt** | the baseline everything else is described against |
| **Swarm** | twenty at once — what makes the cannon, and the spread track, worth their cost |
| **Brute** | armour 7. Arrows bounce; pierce or poison is the answer |
| **Warded** | immune to the ice. The counter to the counter — and pointedly *not* immune to poison, or it would have no answer at all |
| **Warlord** | shields every 300 ticks for 120 of them, taking a third. It starts *on cooldown*, so the fight opens with a window you can hurt it in, and the rhythm from then on is five seconds of shield and five of opening. Leaking it costs five lives |

### The campaign

Twenty stages in four acts: 1–5 teach, 6–10 stretch the economy and end on the
first warlord, 11–15 crowd the board, 16–20 ask for everything at once. Stage 20
sends two warlords behind an escort.

**Lives carry, gold does not.** That one asymmetry is the whole progression
system: carrying lives makes the campaign a single arc, so a wave you nearly
leaked on stage one is still with you at the Warden; resetting gold means every
stage opens cold and a fortune banked on an easy stage cannot trivialise a hard
one. Clearing a stage refunds **one** life, capped at what you started with —
three was right for four maps and would refill the bar after every one of twenty.

`R` starts a new campaign, never a new stage.

## Difficulty

Three tiers, chosen on the title screen or with `--difficulty`.

| | lives | heal | creep hp | creep count | purse |
| --- | --- | --- | --- | --- | --- |
| **Easy** — room to learn | 30 | 3 | ×0.85 | ×0.85 | ×1.25 |
| **Normal** — as designed | 20 | 1 | ×1.00 | ×1.00 | ×1.00 |
| **Hard** — thin margins | 14 | 1 | ×1.05 | ×1.05 | ×1.00 |

**A difficulty is a pure transform, not three campaigns.** There is one
`campaign.json` and one `creeps.json`; `game/difficulty.py` scales the pair
before a run is built, and nothing downstream — `World`, `sim`, `Run`, the three
bots — learns that difficulties exist. So a stage tuned in `make_level.py` is
tuned on all three at once, adding a tier is five numbers in
`data/difficulty.json`, and the whole thing is testable without simulating a
tick.

**Normal is the identity**, checked rather than intended: every multiplier is
1.0 and the lives and heal match what the generator writes, so playing Normal is
bit-for-bit the game measured below. `test_normal_is_exactly_the_shipped_game`
compares the whole transformed campaign against the original, and
`test_normal_agrees_with_the_generator_about_lives_and_heal` names the drift if
someone edits `STARTING_LIVES` without editing the JSON.

Armour and speed are deliberately untouched. Armour and the 1-damage floor are
what make tower choice matter; scaling them would change *which tower answers a
brute* rather than how hard the brute is — a different game per tier rather than
a difficulty.

### Hard's numbers look timid, and are not

Every one of them is what survived measurement. The reference bot must clear
Hard on **every** seed, and that requirement is what caps the tier — the bot has
far less headroom on Normal than its 8/8 suggests. Its per-seed finishes there
are `[10, 15, 16, 18, 20, 20, 20, 20]`: four seeds untouched and one at half a
bar, and that one outlier is the whole constraint.

What was tried and rejected, all at eight seeds unless noted:

| change | reference | why it fails |
| --- | --- | --- |
| `heal 0`, creeps untouched | 3/5 | the refund very nearly cancels the attrition, so removing it is a far bigger change than it reads as |
| `gold ×0.95`, 16 lives | 4/8 | gold does not carry, so a cut lands hardest in act one where the board is smallest |
| `gold ×0.90`, 12 lives, hp ×1.25 | 0/2 | the first attempt. Died on stage 4 |
| `count ×1.10`, 16 lives | 3/5 | |
| `hp ×1.15` | 2/3 | |
| `hp ×1.25` | — | makes stage 18 unclearable *standalone*, not just in a campaign |

Two things that surprised me and are worth carrying:

*The heal is the dominant term, not the life bar.* Clearing a stage refunds one
life and the bot loses roughly one per stage, so it runs near its cap for most of
a campaign and the cap — not the total budget — is what a bad stage runs into.
That is why Hard cuts the bar to 14 and keeps the refund, rather than the
reverse.

*The outcome is chaotic in the multipliers, not smooth.* `hp ×1.05` finishes
*higher* than baseline on some seeds. The sim is deterministic, but a creep dying
one tick later shifts the gold, which shifts what the bot buys, which cascades —
so a three-seed reading of a small multiplier is noise, and the meaningful signal
is which configurations drop a campaign at all.

## Setup

```sh
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt   # Windows
# .venv/bin/python -m pip install -r requirements.txt     # macOS / Linux
```

The art and the stages are both generated, not committed. Build them once:

```sh
.venv/Scripts/python tools/gen_art.py       # assets/sprites.png
.venv/Scripts/python tools/make_level.py    # levels/stage01..20.json + campaign.json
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
| `python main.py --map 12` | Jump to a stage. For tuning: you arrive at that stage's own lives, so it is not the game a campaign gives you |
| `python main.py --difficulty hard` | Skip the title screen and start on a tier. Chosen on the title screen otherwise |
| `python main.py --watch` | Let the reference bot play it, through the same commands you would issue |
| `python main.py --no-effects` | Damage numbers and shake off. The game must play identically |
| `python main.py --smoke` | Pixel-fidelity check: every sprite must upscale with hard edges |
| `python -m pytest` | Full suite, headless, no window. About two and a quarter minutes — nearly all of it is `test_playthrough.py` playing whole campaigns on three difficulties |
| `python -m pytest -m "not slow"` | Everything except those, in about two seconds |

## Controls

| Input | Action |
| --- | --- |
| Title screen: `←` `→`, `1`–`3`, or click a chip | Choose a difficulty. Anything else begins |
| `1`–`6`, or click a card | Pick a tower |
| Left click a plot | Build it |
| `D` / `F` / `G` | On the tower under the cursor: buy damage, fire rate, spread |
| Click a row in its panel | The same three, for a hand already on the mouse |
| Left click a tower | Buy whichever of the three is cheapest |
| Right click, or `S` | Sell — 60% of everything sunk in, across every track |
| `T` | Cycle that tower's targeting: first / last / closest / strongest |
| Space | Call the next wave in early. It pays, by the second, capped at 25 |
| `P` pause · `R` restart the campaign · `Esc` menu |

Hover a plot to see what a tower would cover — the ring highlights the *stretch
of road* inside it, which is the only number a placement is really judged on.
Hover a tower instead and the panel lists all three prices at once, because
choosing between them is the decision and a menu you have to page through is not
a choice you can make during a wave.

## Layout

```
src/tower_defense_core/
  core/     vec2, level, path, spatial, save formats   <- no pygame
  game/     towers, creeps, waves, targeting, the tick  <- no pygame
  render/   atlas, camera, renderer, HUD, build overlay, effects
  scenes/   menu, play, smoke
data/       towers.json, creeps.json, difficulty.json  -- content, not code
levels/     stage01..20.json, campaign.json
tools/      art generator, stage builder, balance, headless screenshots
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
runs the same scripted stage with effects on and off and demands the two come out
identical. The one deliberate exception is the inspector panel, which is drawn
from the *unshaken* camera — its rows are buttons, and a button that moves
between being seen and being clicked spends gold on the wrong track.

A corollary that bites in practice: **towers fire in tower-id order.** Two towers
resolving in a different order kill different creeps — the first may finish
something the second would have wasted a shot on — so the order has to be a
decision rather than whatever the list happened to hold.

## Balance

```sh
python tools/balance.py                    # all three tiers, plus the ordering check
python tools/balance.py --seeds 16
python tools/balance.py --difficulty hard  # one tier, in a third of the time
python tools/balance.py --stages 11-15     # one act, in a fifth of the time
```

Three bots, because they fail independently. A suite of nothing but "must win"
cannot tell a balanced game from a game with no enemies in it.

| | must | on Normal (8 seeds) |
| --- | --- | --- |
| **reference** — buys the cheapest improvement on any track, calls waves in when there is nothing left to buy | clear the campaign on every seed, on every tier | 8/8, ~3540s, worst finish 10 of 20 lives |
| **greedy** — spends everything on arrows, never upgrades | lose, above the easiest tier | 0/8, dies on stage 8 wave 4 |
| **idle** — builds nothing | lose almost at once | 0/8, dies on stage 1 wave 4, 56s in |

**The ceiling moves with the difficulty; the floor does not.** Greedy is allowed
to clear a tier easier than the identity — a wall of the cheapest tower
surviving is what Easy *means*, and failing the sweep on it would be reporting
the design working. Reference must clear all three, because a tier nothing can
be proven to finish is untested content rather than a difficulty.

Across the three tiers, at eight seeds each:

| | reference | greedy dies | idle dies |
| --- | --- | --- | --- |
| **Easy** | 8/8, worst finish 30 of 30 | stage 10 wave 9 | stage 1 wave 6, 83s |
| **Normal** | 8/8, worst finish 10 of 20 | stage 8 wave 4 | stage 1 wave 4, 56s |
| **Hard** | 8/8, worst finish 8 of 14 | stage 7 wave 8 | stage 1 wave 3, 45s |

Three tiers can each sit comfortably inside their own brackets while Hard is
easier than Normal, and no per-tier check can see it — so sweeping more than one
also checks that the tiers are **ordered**, on two independent measures: what the
reference bot has left at the end (30 → 10 → 8) and how far greedy gets
(10 → 8 → 7). Running Normal alone reproduces the row above exactly, which is
the identity claim holding end to end rather than only in a unit test.

Two scopes, because they also fail independently: a campaign can be unwinnable
while every stage is fine alone (the heal is too small), and every stage can be
fine while the campaign never gets tense (the heal is too large). Every stage is
currently 8/8 standalone. `tests/test_playthrough.py` pins all of it — two whole
campaigns, plus all twenty stages standalone at one seed each.

A whole campaign is roughly a quarter of a million ticks, which is why
`autoplay.play`'s stuck-detector had to be raised: a limit calibrated for four
maps reports a perfectly healthy twenty-stage run as a bug.

**A seed varies the bot, not the game.** The sim consults its rng for nothing —
no damage variance, no spawn jitter, and a chaos tower's rotation comes from a
counter it keeps itself — so a stage plus a list of commands always resolves the
same way. That is deliberate: a tower defense is a puzzle, and a wave that
sometimes leaks teaches nothing. But it means one bot over eight seeds would
measure the same run eight times, so the seed goes to the bot instead, shifting
its opening build and its plot choices. "Eight seeds cleared the campaign" means
eight different ordinary defenses held.

**Five findings worth knowing before you tune anything.**

*Filling the board before upgrading is the wrong policy, and it took the tool to
show it.* The reference bot originally bought a tower on every free plot before
improving any of them, on the reasoning that a second tower beats a better first
one. It does — early. But it made the bot **lose more often on stages with more
plots**: twenty unimproved towers and never a laser that could pierce, which is
the only thing that kills a warlord. More board was strictly worse, which is the
shape of result that means the policy is wrong rather than the game. Buying the
cheapest improvement fixes it with no threshold to pick: early on a new arrow
(18) undercuts every upgrade so the board fills; later the list reaches a laser
(55) while an arrow's first speed level is 20, so the money goes into depth. The
crossover falls out of the price list.

*Every stage must open able to afford the dearest tower and two cheap ones.* Gold
does not carry, so every stage starts cold. The rule used to be "the dearest plus
the cheapest", and that was enough while the dearest was the 55-gold laser. With a
78-gold chaos tower on the palette it stopped being enough: the reference seeds
whose shopping list happened to open a stage with a chaos bought one turret and
one arrow, held nothing, and **lost whole campaigns in the first act** — on
stages that every one of them cleared standalone. The purse, not the stage, was
the bug. `tools/make_level.py` refuses to write a stage that cannot cover
`dearest + 2 × cheapest`.

*A price list that only ever sells one track is not three tracks.* The reference
bot buys purely on price and never asks whether damage would help more than
cadence here, so which tracks it ends a campaign holding is a statement about the
**prices** rather than about the bot. `test_the_reference_bot_buys_more_than_one_kind_of_upgrade`
pins it: if a whole campaign of blind cheapest-first buying only ever reaches one
track, the other two are decoration.

*The between-stage heal is worth far more than the life bar, and the difficulty
work is what showed it.* Removing the refund entirely — no change to a single
creep — costs the reference bot two campaigns in five, while cutting the bar from
20 lives to 14 and making creeps tougher costs it none. It refunds one life per
stage and loses roughly one per stage, so it runs near its cap for most of a
campaign: the cap is what a bad stage runs into, and the total budget almost
never binds. See the difficulty section for the rest of the table.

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

A tower is `cost` + `base` + `upgrades`, and every upgrade level names the
absolute stats it sets. To make the arrow's spread reachable, drop one number:

```json
"spread": [ { "cost": 44, "shots": 2 }, { "cost": 80, "shots": 3 } ]
```

To add a creep or a tower, append to the JSON, add its sprite name to
`SPRITE_ORDER` in `config.py`, paint it in `tools/gen_art.py`, and regenerate.
`tests/test_atlas.py` fails if the data and the art disagree about which sprites
exist — in both directions, because a painter with no slot is a sprite that
never appears at all. A new tower also needs a slot in `hud.CARD_ORDER`, and
`test_every_shipped_tower_has_a_card` will say so.

**Stages are a shape plus a number.** `tools/make_level.py` holds twenty routes
of corner tiles and a plot stride; the waves come out of `stage_waves`, a curve
rather than a list. That split is deliberate: twenty stages of hand-written waves
is two hundred numbers nobody can keep consistent, and the twelfth stage ends up
easier than the eighth with no way to notice. Retuning the whole campaign is
`BESTIARY`'s growth rates, `waves_in_stage`, and `stage_gold`. **Plot stride is
still the first dial for a single stage that is too easy** — higher means a
sparser board. Everything written goes through `Level.problems()`, so a branching
route or a wave naming a creep that does not exist fails the tool rather than the
game.

**A difficulty is a transform, not a campaign.** `data/difficulty.json` holds
three entries of five numbers each, and `game/difficulty.py` applies one to the
loaded campaign and bestiary before a run starts. Adding a fourth tier is an
entry in that file and nothing else — no code, no new stages, no regeneration.
The one rule: **Normal must stay the identity**, so tune the stages in
`tools/make_level.py` rather than nudging Normal's multipliers.

Targeting policies are code, not data — `game/targeting.py` has four, each about
five lines. A new one is an entry in `POLICIES` plus a name in the JSON.

## Tools

```sh
python tools/gen_art.py                              # rebuild assets/sprites.png
python tools/make_level.py                           # rebuild the twenty stages
python tools/balance.py                              # where the game sits, all three tiers
python tools/balance.py --difficulty hard            # one tier, in a third of the time
python tools/screenshot.py play out.png              # render a scene headlessly
python tools/screenshot.py play out.png --map 12 --ticks 5000 --hover 10,2
python tools/screenshot.py play out.png --difficulty hard --map 12
```

## Known limits

- **No flyers.** They would need a second route that ignores the path, and the
  scalar-distance movement model is what makes everything else cheap. It is the
  single biggest genre feature missing.
- **No maze building.** Towers sit on plots and never block the route, so there
  is no runtime pathfinding at all. Adding it means A* in `core/` and a repath
  for every live creep on every build — roughly doubling the core.
- **No level editor.** `tools/make_level.py` turns twenty short descriptions into
  validated grids. An editor is half a project on its own; a script is the
  honest trade at this scale — though twenty stages is roughly where the trade
  starts to feel like one, and the routes are the part still written by hand.
- **The stages are a curve, not twenty authored fights.** Every stage's waves
  come from one function of the stage number, so no stage has a set piece of its
  own beyond which creeps happen to be unlocked and where its road bends. It
  makes the campaign consistent and re-tunable; it also means stage 14 is not
  *about* anything the way a hand-built one could be.
- **Hard is capped by the reference bot, not by taste.** It is exactly as hard
  as something that buys purely on price can still clear on every seed, which is
  less hard than a player who has cleared Normal will want. The lever is that
  requirement rather than the numbers: allowing the bot to lose some seeds on
  the hardest tier would buy a lot of room, at the cost of the only automated
  proof that the tier is finishable at all. Worth revisiting with real play data.
- **A difficulty scales content; it cannot add any.** No tier introduces a creep,
  changes a route, or moves a plot, because all three would mean authoring
  twenty stages again. Hard is the same twenty fights with less margin, not
  twenty harder fights.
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
- **Upgrades only go up.** A level is a table of absolute stats rather than a
  multiplier, so nothing arithmetically stops level 2 being worse than level 1 —
  it is checked against the data in `tests/test_towers.py` instead, per track.
- **You cannot refund one track.** Selling returns 60% of everything sunk into a
  tower and there is no way to undo a single level, so a spread bought in front
  of the wrong wave is sunk cost until the whole turret goes.
- **One command per tick.** A player cannot click twice in a sixtieth of a
  second, and allowing a batch would let a bot sell and rebuild the whole board
  between two creeps.
