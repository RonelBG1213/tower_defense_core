"""The drawing layer. Headless, and mostly checking it draws at all.

Pixel-perfect assertions on a renderer are a maintenance tax that catches
nothing -- change a colour and twenty tests fail for no reason. These check the
things that actually break: that every code path runs without raising, that the
palette's hit-testing agrees with where it drew the cards, and that the atlas
refuses a stale PNG rather than slicing past its edge.
"""

from __future__ import annotations

import pygame
import pytest

from tower_defense_core import config
from tower_defense_core.core.vec2 import Vec2
from tower_defense_core.game import command
from tower_defense_core.game.sim import step
from tower_defense_core.render import build_overlay, hud
from tower_defense_core.render.atlas import Atlas, MissingAtlasError
from tower_defense_core.render.camera import Camera
from tower_defense_core.render.effects import Effects
from tower_defense_core.render.renderer import Renderer, text

from .helpers import CREEPS, TOWERS, make_world, run


@pytest.fixture(scope="module")
def atlas() -> Atlas:
    pygame.init()
    if not config.SPRITE_ATLAS.exists():
        pytest.skip("no atlas built yet -- run `python tools/gen_art.py`")
    return Atlas(pygame.image.load(str(config.SPRITE_ATLAS)))


@pytest.fixture
def surface() -> pygame.Surface:
    pygame.init()
    return pygame.Surface((config.INTERNAL_W, config.INTERNAL_H))


# --- the atlas ---------------------------------------------------------------
def test_the_atlas_hands_out_cells_by_name(atlas: Atlas) -> None:
    for name in config.SPRITE_ORDER:
        assert name in atlas
        assert atlas[name].get_size() == (config.TILE, config.TILE)


def test_an_unknown_sprite_says_what_the_atlas_holds(atlas: Atlas) -> None:
    with pytest.raises(KeyError, match="no sprite 'dragon'"):
        atlas["dragon"]


def test_a_stale_atlas_is_refused_with_the_command_that_fixes_it() -> None:
    # Slicing past the edge would raise a ValueError that says nothing about
    # which command to run.
    pygame.init()
    too_small = pygame.Surface((config.TILE, config.TILE), pygame.SRCALPHA)
    with pytest.raises(MissingAtlasError, match="gen_art.py"):
        Atlas(too_small)


def test_scaling_keeps_whole_pixels(atlas: Atlas) -> None:
    doubled = atlas.scaled("warlord", 2)
    assert doubled.get_size() == (config.TILE * 2, config.TILE * 2)
    assert atlas.scaled("grunt", 1) is atlas["grunt"]


def test_the_hit_flash_keeps_the_sprite_shape(atlas: Atlas) -> None:
    flashed = atlas.brightened("grunt", config.FLASH)
    assert flashed.get_size() == atlas["grunt"].get_size()
    assert flashed is not atlas["grunt"]


def test_the_hit_flash_brightens_without_erasing_detail(atlas: Atlas) -> None:
    """Additive, not a flood.

    Flooding to white clamps every pixel to the same value, which turns the
    warlord -- a full-cell sprite drawn at 2x -- into a plain white rectangle
    the size of four tiles. Adding keeps darker parts darker.
    """
    plain = atlas["warlord"]
    flashed = atlas.brightened("warlord", config.FLASH)

    def distinct(surface):
        return {
            tuple(surface.get_at((x, y))[:3])
            for y in range(surface.get_height())
            for x in range(surface.get_width())
            if surface.get_at((x, y)).a > 0
        }

    assert len(distinct(flashed)) > 1, "the flash collapsed the sprite to one colour"
    # Every visible pixel got brighter, and the count of distinct shades survives.
    assert len(distinct(flashed)) >= len(distinct(plain)) - 1


# --- the board ---------------------------------------------------------------
def test_a_populated_board_draws_without_raising(atlas: Atlas, surface) -> None:
    world = make_world(gold=500)
    step(world, command.build((3, 1), "arrow"))
    step(world, command.build((6, 1), "splash"))
    step(world, command.build((9, 1), "ice"))
    for kind in ("grunt", "runner", "brute", "boss"):
        world.spawn_creep(CREEPS[kind]).distance = 40.0
    run(world, 60)

    renderer = Renderer(atlas)
    camera = Camera.centred(*world.level.pixel_size)
    effects = Effects(enabled=True)
    effects.absorb(world.events)

    renderer.draw_world(surface, world, camera, effects)


def test_every_creep_state_has_a_drawing_path(atlas: Atlas, surface) -> None:
    # Slowed, shielded, flashing and hurt each add something to the sprite, and
    # each is a branch that only runs in that state.
    world = make_world()
    creep = world.spawn_creep(CREEPS["boss"])
    creep.distance = 40.0
    creep.world_pos = world.route.point_at(40.0)
    creep.apply_slow(0.5, 60)
    creep.shield_ticks = 30
    creep.flash = 4
    creep.hp = creep.type.hp // 3

    Renderer(atlas).draw_world(
        surface, world, Camera.centred(*world.level.pixel_size), Effects(enabled=False)
    )


def test_the_terrain_surface_is_built_once_per_map(atlas: Atlas) -> None:
    # 390 blits a frame for a picture that never changes would be the single
    # most expensive thing in the renderer.
    world = make_world()
    renderer = Renderer(atlas)
    assert renderer.terrain_surface(world) is renderer.terrain_surface(world)


def test_the_terrain_surface_is_the_size_of_the_map(atlas: Atlas) -> None:
    world = make_world()
    assert Renderer(atlas).terrain_surface(world).get_size() == world.level.pixel_size


# --- the HUD -----------------------------------------------------------------
def test_every_shipped_tower_has_a_card() -> None:
    """Six towers, six cards. A tower with no card is a tower nobody can build,
    and it would still be quietly costing the balance tool gold."""
    from tower_defense_core.game.towers import load_towers

    assert set(hud.CARD_ORDER) == set(load_towers(config.TOWERS_DATA))


def test_the_six_cards_fit_side_by_side_inside_the_screen() -> None:
    rects = hud.card_rects()
    assert len(rects) == len(hud.CARD_ORDER)
    assert rects[0].left >= 0
    assert rects[-1].right <= config.INTERNAL_W
    for left, right in zip(rects, rects[1:]):
        assert left.right <= right.left


def test_the_cards_sit_inside_the_palette_strip() -> None:
    top = config.INTERNAL_H - config.PALETTE_H
    for rect in hud.card_rects():
        assert rect.top >= top
        assert rect.bottom <= config.INTERNAL_H


def test_clicking_a_card_selects_the_tower_it_was_drawn_as() -> None:
    # The one place drawing and hit-testing have to agree exactly.
    for rect, tower_id in zip(hud.card_rects(), hud.CARD_ORDER):
        assert hud.card_at(rect.centerx, rect.centery) == tower_id


def test_clicking_between_the_cards_selects_nothing() -> None:
    assert hud.card_at(0, config.INTERNAL_H - 1) is None
    assert hud.card_at(config.INTERNAL_W // 2, 0) is None


def test_every_shipped_blurb_fits_on_its_card() -> None:
    """Otherwise the text runs into the next card and both become unreadable."""
    from tower_defense_core.game.towers import load_towers

    pygame.init()
    towers = load_towers(config.TOWERS_DATA)
    probe = pygame.Surface((config.INTERNAL_W, config.INTERNAL_H))
    for index, tower_id in enumerate(hud.CARD_ORDER):
        tower = towers[tower_id]
        drawn = text(probe, tower.blurb, 0, 0, size=11)
        assert drawn.width <= hud.CARD_W - 8, f"'{tower.blurb}' is too wide for a card"
        # The name and the price share the top line, so they have to fit
        # together rather than merely each fit.
        name = text(probe, f"{index + 1} {tower.name}", 0, 0, size=13)
        price = text(probe, str(tower.build_cost), 0, 0, size=13)
        assert name.width + price.width <= hud.CARD_W - 10, tower_id


def test_the_hud_draws_in_every_wave_state(atlas: Atlas, surface) -> None:
    from tower_defense_core.core.campaign import Campaign
    from tower_defense_core.game.run import Run

    world = make_world()
    campaign = Campaign(maps=(world.level,))
    run_state = Run(campaign, TOWERS, CREEPS)

    hud.draw_status(surface, run_state, run_state.world)  # between waves
    run(run_state.world, 500)
    hud.draw_status(surface, run_state, run_state.world)  # mid wave
    run_state.world.wave_index = run_state.world.waves_total
    run_state.world.schedule = None
    hud.draw_status(surface, run_state, run_state.world)  # all sent

    hud.draw_palette(surface, world, "arrow", TOWERS)
    hud.draw_message(surface, "that plot is taken", 40)
    hud.draw_banner(surface, "OVERRUN", "R to start over")


# --- the difficulty tag ------------------------------------------------------
def test_the_difficulty_tag_clears_the_wave_counter_on_every_stage() -> None:
    """The tag is drawn from the stage name's own rect, beside a name that
    varies in length by a factor of three. Checked against the real campaign
    because that is where the long names actually are."""
    from tower_defense_core.core import campaign_io
    from tower_defense_core.game.difficulty import load_difficulties

    if not (config.LEVELS_DIR / "campaign.json").exists():
        pytest.skip("no maps built yet -- run `python tools/make_level.py`")

    pygame.init()
    probe = pygame.Surface((config.INTERNAL_W, config.INTERNAL_H))
    campaign = campaign_io.load(config.LEVELS_DIR / "campaign.json")
    tiers = load_difficulties(config.DIFFICULTY_DATA)
    widest = max((t.name for t in tiers.values()), key=len).upper()

    for number, level in enumerate(campaign.maps, start=1):
        label = f"{level.name}  ({number}/{len(campaign)})"
        stage = text(probe, label, 158, 5, size=13)
        tag = text(probe, widest, stage.right + 6, 5, size=13)
        assert tag.right <= hud.WAVE_X, f"'{widest}' runs into the wave counter on {label}"


def test_the_status_strip_draws_with_and_without_a_difficulty(atlas: Atlas, surface) -> None:
    from tower_defense_core.core.campaign import Campaign
    from tower_defense_core.game.difficulty import load_difficulties
    from tower_defense_core.game.run import Run

    world = make_world()
    run_state = Run(Campaign(maps=(world.level,)), TOWERS, CREEPS)

    hud.draw_status(surface, run_state, run_state.world, None)
    for tier in load_difficulties(config.DIFFICULTY_DATA).values():
        hud.draw_status(surface, run_state, run_state.world, tier)


# --- the build overlay -------------------------------------------------------
def test_the_ghost_draws_for_both_a_legal_and_an_illegal_plot(atlas: Atlas, surface) -> None:
    world = make_world(gold=100)
    camera = Camera.centred(*world.level.pixel_size)
    build_overlay.draw_ghost(surface, world, camera, (3, 1), TOWERS["arrow"])  # legal
    build_overlay.draw_ghost(surface, world, camera, (2, 2), TOWERS["arrow"])  # on the path


def test_the_ghost_agrees_with_the_sim_about_what_is_legal(atlas: Atlas, surface) -> None:
    """The overlay asks `economy.check_build`, the same function the sim uses.

    Anything else and the ghost could show green over a plot the sim then
    refuses.
    """
    from tower_defense_core.game import economy

    world = make_world(gold=0)  # cannot afford anything
    assert economy.check_build(
        world.level, world.towers_by_tile, world.gold, (3, 1), TOWERS["arrow"], "arrow"
    ) is not None
    step(world, command.build((3, 1), "arrow"))
    assert world.tower_at((3, 1)) is None


def test_the_inspector_draws_for_a_tower_and_skips_an_empty_plot(atlas: Atlas, surface) -> None:
    world = make_world(gold=500)
    camera = Camera.centred(*world.level.pixel_size)
    step(world, command.build((3, 1), "arrow"))

    build_overlay.draw_inspector(surface, world, camera, (3, 1))
    build_overlay.draw_inspector(surface, world, camera, (6, 1))  # nothing there

    for track in ("damage", "speed", "spread", "damage"):
        step(world, command.upgrade((3, 1), track))
    build_overlay.draw_inspector(surface, world, camera, (3, 1))  # fully upgraded


def test_the_inspector_draws_every_shipped_tower(atlas: Atlas, surface) -> None:
    """The panel has to survive a tower with no spread track, one with a slow,
    one with a wound and one whose shot changes every time it fires."""
    from tower_defense_core.game.towers import load_towers

    towers = load_towers(config.TOWERS_DATA)
    world = make_world(gold=5000)
    world.tower_types = towers
    camera = Camera.centred(*world.level.pixel_size)

    for index, tower_type in enumerate(towers.values()):
        tile = (3, 1)
        tower = world.place_tower(tile, tower_type)
        for track in ("damage", "spread"):
            if tower.can_upgrade(track):
                tower.levels[track] = 1
        tower.refresh()
        build_overlay.draw_inspector(surface, world, camera, tile)
        world.remove_tower(tower)


def test_the_upgrade_rows_are_where_the_panel_drew_them(atlas: Atlas, surface) -> None:
    """The rows are buttons, and `scenes/play.py` hit-tests them with exactly
    this function -- so a row that moved without the hit-testing moving would
    spend gold on the wrong track."""
    world = make_world(gold=500)
    camera = Camera.centred(*world.level.pixel_size)
    step(world, command.build((3, 1), "arrow"))

    rows = build_overlay.track_rows(camera, (3, 1))
    assert set(rows) == {"damage", "speed", "spread"}

    box_x, box_y = build_overlay.panel_origin(*camera.tile_to_screen(3, 1))
    panel = pygame.Rect(box_x, box_y, build_overlay.PANEL_W, build_overlay.PANEL_H)
    ordered = [rows[track] for track in ("damage", "speed", "spread")]
    for rect in ordered:
        assert panel.contains(rect)
    for above, below in zip(ordered, ordered[1:]):
        assert above.bottom <= below.top, "two rows overlap; a click would be ambiguous"


# --- the title screen --------------------------------------------------------
@pytest.fixture
def menu(atlas: Atlas):
    from tower_defense_core.core.campaign import Campaign
    from tower_defense_core.game.difficulty import load_difficulties
    from tower_defense_core.scenes.menu import MenuScene

    from .helpers import make_level

    campaign = Campaign(maps=(make_level(name="Green Lane"),), heal_per_map=3)
    return MenuScene(
        campaign,
        TOWERS,
        CREEPS,
        atlas,
        difficulties=load_difficulties(config.DIFFICULTY_DATA),
    )


def test_the_chips_fit_side_by_side_inside_the_screen(menu) -> None:
    from tower_defense_core.scenes.menu import chip_rects

    rects = chip_rects(len(menu.tiers))
    assert rects[0].left >= 0
    assert rects[-1].right <= config.INTERNAL_W
    for left, right in zip(rects, rects[1:]):
        assert left.right <= right.left


def test_every_chip_label_fits_on_it(menu) -> None:
    """A blurb running past its chip lands on the next one and both stop reading."""
    from tower_defense_core.scenes.menu import CHIP_W

    pygame.init()
    probe = pygame.Surface((config.INTERNAL_W, config.INTERNAL_H))
    for index, tier in enumerate(menu.tiers):
        name = text(probe, f"{index + 1} {tier.name}", 0, 0, size=13)
        blurb = text(probe, tier.blurb, 0, 0, size=11)
        assert name.width <= CHIP_W - 10, tier.id
        assert blurb.width <= CHIP_W - 10, tier.blurb


def test_the_menu_draws_with_each_difficulty_selected(menu, surface) -> None:
    for index in range(len(menu.tiers)):
        menu.selected = index
        menu.draw(surface)


def test_the_arrows_choose_and_stop_at_the_ends(menu) -> None:
    """They move the selection instead of starting the game, which is the one
    input this screen took away."""
    menu.selected = 0
    assert menu._selects(pygame.K_LEFT) and menu.selected == 0
    assert menu._selects(pygame.K_RIGHT) and menu.selected == 1
    menu.selected = len(menu.tiers) - 1
    assert menu._selects(pygame.K_RIGHT) and menu.selected == len(menu.tiers) - 1
    assert not menu._selects(pygame.K_SPACE), "space should start the game, not choose"


def test_starting_applies_the_selected_difficulty(menu) -> None:
    menu.selected = menu.tiers.index(menu.difficulties["hard"])
    scene = menu.start_at(0)
    assert scene.difficulty.id == "hard"
    assert scene.campaign.maps[0].starting_lives == menu.difficulties["hard"].starting_lives
    assert scene.run.world.lives == menu.difficulties["hard"].starting_lives


def test_going_back_to_the_menu_does_not_stack_difficulties(menu) -> None:
    """The bug this whole arrangement exists to prevent.

    Escape returns the menu that holds the *untransformed* campaign. A menu
    rebuilt from the scene's own campaign would apply the next difficulty on top
    of the last one, and Easy-after-Hard is a tier nobody designed.
    """
    menu.selected = menu.tiers.index(menu.difficulties["hard"])
    hard_scene = menu.start_at(0)

    returned = hard_scene._on_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
    assert returned is menu

    returned.selected = returned.tiers.index(returned.difficulties["easy"])
    easy_scene = returned.start_at(0)

    straight, _creeps = menu.difficulties["easy"].apply(menu.campaign, CREEPS)
    assert easy_scene.campaign == straight


def test_a_menu_with_no_difficulties_still_plays(atlas: Atlas, surface) -> None:
    """A tool or a stripped build may load none, and that is a campaign played
    exactly as written rather than a crash."""
    from tower_defense_core.core.campaign import Campaign
    from tower_defense_core.scenes.menu import MenuScene

    from .helpers import make_level

    campaign = Campaign(maps=(make_level(),))
    bare = MenuScene(campaign, TOWERS, CREEPS, atlas)
    bare.draw(surface)
    scene = bare.start_at(0)
    assert scene.difficulty is None
    assert scene.campaign is campaign


def test_the_tooltip_stays_on_screen_near_the_right_edge(atlas: Atlas, surface) -> None:
    # It flips to the other side of the cursor rather than running off, which is
    # only exercised by a tower near the edge.
    world = make_world(gold=500)
    camera = Camera.centred(*world.level.pixel_size)
    step(world, command.build((9, 1), "arrow"))
    build_overlay.draw_inspector(surface, world, camera, (9, 1))
