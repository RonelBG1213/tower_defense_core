"""One tick of the world. The heart of the game.

`step(world, command)` advances everything by exactly `config.DT` seconds' worth
of simulation and nothing else. It is called from a fixed-timestep accumulator,
never once per rendered frame, which is what makes a map reproducible: the same
map, the same seed and the same commands resolve identically on a machine
running at 30fps and on one running at 240.

The phase order below is not arbitrary. Each phase reads the results of the last
one, and moving any of them changes the game:

1. **timers** -- cooldowns, slows and boss shields expire, and poison bites,
   before anything consults them. Poison lands here rather than beside the
   shooting so a creep it finishes dies *before* the leak check: a dose landed a
   second ago can still stop something standing on the goal tile, which is what
   makes poison a real answer rather than a consolation prize
2. **spawn** -- the wave scheduler releases whatever is due, and the gap between
   waves counts down
3. **command** -- the player's one request for this tick is judged and applied
4. **move** -- creeps advance along the route, and `world_pos` is resolved once
5. **leak** -- anything past the end costs lives and leaves
6. **index** -- the broadphase is rebuilt *after* everything has moved, so no
   tower fires at last tick's positions
7. **fire** -- towers off cooldown acquire and shoot
8. **projectiles** -- shots fly, home, and land
9. **settle** -- the dead are removed and the map is judged

Two of those orderings are load-bearing enough to state outright. **Command
before move** means a tower bought this tick exists for this tick's creeps
(though it starts on cooldown, so it does not immediately fire). **Fire after
index** means a tower can never shoot at where a creep used to be.
"""

from __future__ import annotations

from .. import config
from . import combat, economy
from .command import NOTHING, Command, CommandKind
from .creeps import Creep
from .events import Event, EventKind
from .towers import TRACK_LABELS
from .world import INTERWAVE_TICKS, Outcome, World


def step(world: World, command: Command = NOTHING) -> None:
    """Advance the world by one fixed tick."""
    world.events = []
    world.tick += 1

    # One-shot mailboxes, cleared like the event list. The presentation layer
    # reads them after the step and runs the freeze on its own clock -- if the
    # sim counted them down instead, a scene that pauses stepping during hitstop
    # would freeze the very counter that ends the freeze.
    world.hitstop = 0
    world.shake = 0

    _tick_timers(world)
    _spawn(world)
    _apply_command(world, command)
    _move(world)
    _leak(world)

    world.rebuild_index()

    combat.fire_towers(world)
    combat.resolve_projectiles(world)

    _settle(world)


# --- phases ------------------------------------------------------------------
def _tick_timers(world: World) -> None:
    for tower in world.towers:
        if tower.cooldown > 0:
            tower.cooldown -= 1
        if tower.muzzle_flash > 0:
            tower.muzzle_flash -= 1

    for creep in world.creeps:
        if creep.slow_ticks > 0:
            creep.slow_ticks -= 1
            if creep.slow_ticks == 0:
                # Reset rather than leave the old factor lying around, so a
                # later weaker slow cannot inherit a stronger one's strength.
                creep.slow_factor = 1.0
        if creep.flash > 0:
            creep.flash -= 1
        _tick_shield(world, creep)

    combat.tick_poison(world)


def _tick_shield(world: World, creep: Creep) -> None:
    """The boss's rhythm: shielded, then open, then shielded again.

    Both counters live on the creep rather than on a global clock, so two
    warlords -- which no wave currently sends, but nothing forbids -- would
    shield on their own schedules rather than in lockstep.
    """
    if not creep.type.shields or not creep.is_alive:
        return

    if creep.shield_ticks > 0:
        creep.shield_ticks -= 1
        if creep.shield_ticks == 0:
            creep.shield_cooldown = creep.type.shield_period
            world.emit(Event(EventKind.SHIELD_DOWN, creep.world_pos, source_id=creep.id))
        return

    if creep.shield_cooldown > 0:
        creep.shield_cooldown -= 1
        if creep.shield_cooldown == 0:
            creep.shield_ticks = creep.type.shield_ticks
            world.emit(Event(EventKind.SHIELD_UP, creep.world_pos, source_id=creep.id))


def _spawn(world: World) -> None:
    """Release what is due, or count down toward the next wave."""
    if world.schedule is None:
        if world.wave_index >= world.waves_total:
            return
        world.interwave -= 1
        if world.interwave <= 0:
            _begin_wave(world)
        return

    for creep_id in world.schedule.advance():
        creep_type = world.creep_types.get(creep_id)
        if creep_type is None:
            # Unreachable through the loaders -- Level.problems() rejects a wave
            # naming an unknown creep before a world is ever built. Skipping
            # rather than raising keeps a hand-built test world from taking the
            # whole run down over a typo.
            continue
        world.spawn_creep(creep_type)


def _begin_wave(world: World) -> None:
    world.begin_wave()
    world.emit(
        Event(
            EventKind.WAVE_START,
            world.route.start,
            amount=world.wave_index + 1,
            reason=f"wave {world.wave_index + 1} of {world.waves_total}",
        )
    )


def _apply_command(world: World, command: Command) -> None:
    """Judge the player's one request and act on it.

    Every refusal emits a REFUSED event carrying the reason. A build that
    silently does nothing reads as a broken game; this is what lets the HUD say
    "that plot is taken" instead.
    """
    if command.is_nothing or world.outcome is not Outcome.RUNNING:
        return

    if command.kind is CommandKind.START_WAVE:
        _command_start_wave(world)
        return

    if command.tile is None:
        _refuse(world, "that command needs a plot")
        return

    tile = command.tile
    match command.kind:
        case CommandKind.BUILD:
            _command_build(world, tile, command.tower_id)
        case CommandKind.UPGRADE:
            _command_upgrade(world, tile, command.track)
        case CommandKind.SELL:
            _command_sell(world, tile)
        case CommandKind.SET_POLICY:
            _command_set_policy(world, tile, command.policy)


def _command_build(world: World, tile: tuple[int, int], tower_id: str) -> None:
    tower_type = world.tower_types.get(tower_id)
    refusal = economy.check_build(
        world.level, world.towers_by_tile, world.gold, tile, tower_type, tower_id
    )
    if refusal or tower_type is None:
        _refuse(world, refusal or "unknown tower", world.level.tile_center(*tile))
        return

    world.gold -= tower_type.build_cost
    tower = world.place_tower(tile, tower_type)
    world.emit(
        Event(
            EventKind.BUILD,
            tower.pos,
            source_id=tower.id,
            amount=tower_type.build_cost,
            reason=tower_type.name,
        )
    )


def _command_upgrade(world: World, tile: tuple[int, int], track: str = "") -> None:
    """Buy one level on one track.

    An empty track means "whatever is cheapest", which is what clicking a tower
    does. That keeps the one-click upgrade a player already knows while the
    keys and the inspector rows name a track outright -- and the tie-break is
    `TRACKS` order, so clicking twice is predictable rather than a lottery.
    """
    tower = world.tower_at(tile)
    if tower is not None and not track:
        track = tower.cheapest_upgrade() or ""

    refusal = economy.check_upgrade(tower, world.gold, track)
    if refusal or tower is None:
        _refuse(world, refusal or "no tower", world.level.tile_center(*tile))
        return

    cost = tower.upgrade_cost(track)
    assert cost is not None  # check_upgrade just proved it
    world.gold -= cost
    tower.levels[track] = tower.level(track) + 1
    tower.refresh()
    # The new cooldown is paid before the first shot at the new rate, for the
    # same reason a fresh tower starts on cooldown: an upgrade should not be an
    # instant extra shot.
    tower.cooldown = max(tower.cooldown, tower.stats.cooldown)
    world.emit(
        Event(
            EventKind.UPGRADE,
            tower.pos,
            source_id=tower.id,
            amount=cost,
            reason=f"{tower.type.name} {TRACK_LABELS.get(track, track)} "
            f"{tower.level(track)}",
        )
    )


def _command_sell(world: World, tile: tuple[int, int]) -> None:
    tower = world.tower_at(tile)
    refusal = economy.check_sell(tower)
    if refusal or tower is None:
        _refuse(world, refusal or "no tower", world.level.tile_center(*tile))
        return

    refund = tower.refund
    world.gold += refund
    world.remove_tower(tower)
    world.emit(
        Event(EventKind.SELL, tower.pos, source_id=tower.id, amount=refund)
    )
    # Shots already in the air are left alone deliberately: they were paid for,
    # and cancelling them would make selling mid-wave a way to un-fire a cannon.


def _command_set_policy(world: World, tile: tuple[int, int], policy: str) -> None:
    tower = world.tower_at(tile)
    refusal = economy.check_policy(tower, policy)
    if refusal or tower is None:
        _refuse(world, refusal or "no tower", world.level.tile_center(*tile))
        return
    tower.policy = policy


def _command_start_wave(world: World) -> None:
    refusal = economy.check_start_wave(
        world.wave_index, world.waves_total, world.wave_running
    )
    if refusal:
        _refuse(world, refusal)
        return

    bonus = economy.early_bonus(world.interwave)
    world.gold += bonus
    world.interwave = 0
    _begin_wave(world)
    if bonus:
        world.emit(
            Event(
                EventKind.BUILD,
                world.route.start,
                amount=bonus,
                reason=f"+{bonus} for calling it early",
            )
        )


def _refuse(world: World, reason: str, pos=None) -> None:
    world.emit(Event(EventKind.REFUSED, pos or world.route.start, reason=reason))


def _move(world: World) -> None:
    """Walk everything forward along the route.

    This is also the one place `world_pos` is written. Every consumer --
    targeting, splash, the renderer -- reads the cached value, so `point_at`
    runs once per creep per tick rather than once per question asked about it.
    """
    for creep in world.creeps:
        if not creep.is_alive:
            continue
        creep.distance += creep.speed_now
        creep.world_pos = world.route.point_at(creep.distance)


def _leak(world: World) -> None:
    """Anything past the end of the route gets through, and it costs.

    Removed here rather than in `_settle` so a leaked creep cannot be shot on
    the tick it arrives -- a kill landing on something that has already cost the
    player a life would pay a bounty for nothing.
    """
    survivors: list[Creep] = []
    for creep in world.creeps:
        if creep.is_alive and creep.distance >= world.route.length:
            world.lives -= creep.type.leak_cost
            world.shake = max(world.shake, 8)
            world.emit(
                Event(
                    EventKind.LEAK,
                    world.route.end,
                    source_id=creep.id,
                    amount=creep.type.leak_cost,
                    reason=creep.type.name,
                )
            )
            continue
        survivors.append(creep)
    world.creeps = survivors


def _settle(world: World) -> None:
    """Remove the dead, close out a finished wave, and judge the map.

    Losing is checked before winning. A last wave whose final creep leaks and
    takes the last life must read as a loss, not as "the board is empty, well
    done".
    """
    world.creeps = [creep for creep in world.creeps if creep.is_alive]

    if world.schedule is not None and world.schedule.all_released and not world.creeps:
        _finish_wave(world)

    if world.outcome is not Outcome.RUNNING:
        return

    if world.lives <= 0:
        world.outcome = Outcome.LOST
        world.emit(Event(EventKind.MAP_LOST, world.route.end))
    elif world.all_waves_sent and not world.creeps and not world.projectiles:
        world.outcome = Outcome.WON
        world.emit(Event(EventKind.MAP_WON, world.route.end))


def _finish_wave(world: World) -> None:
    wave = world.level.waves[world.wave_index]
    world.gold += wave.bounty
    world.wave_index += 1
    world.schedule = None
    world.interwave = INTERWAVE_TICKS
    world.emit(
        Event(
            EventKind.WAVE_CLEAR,
            world.route.end,
            amount=wave.bounty,
            reason=f"wave {world.wave_index} cleared",
        )
    )


# --- driving the sim from real time ------------------------------------------
class Accumulator:
    """Turns wall-clock frame times into a whole number of fixed ticks.

    The sim must never see a variable timestep, and the renderer must never be
    blocked waiting for one. This is the piece between them: it banks real
    elapsed seconds and pays out whole ticks.

    A long stall -- dragging the window, a breakpoint -- is clamped rather than
    replayed. In a tower defense that clamp is not a nicety: without it, dragging
    the window for two seconds queues a hundred and twenty ticks and leaks a
    wave the player never saw arrive.
    """

    def __init__(
        self, dt: float = config.DT, max_frame: float = config.MAX_FRAME_TIME
    ) -> None:
        self.dt = dt
        self.max_frame = max_frame
        self._banked = 0.0

    def ticks_for(self, elapsed_seconds: float) -> int:
        self._banked += min(elapsed_seconds, self.max_frame)
        ticks = int(self._banked / self.dt)
        self._banked -= ticks * self.dt
        return ticks
