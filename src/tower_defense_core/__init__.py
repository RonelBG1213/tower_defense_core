"""Fixed-path tower defense.

Layout, and the rule that holds it together:

    core/     vectors, the map grid, the route, save formats   <- no pygame
    game/     towers, creeps, waves, targeting, the tick        <- no pygame
    render/   atlas, camera, renderer, HUD, build overlay
    scenes/   menu, play, smoke

`core/` and `game/` are plain arithmetic on plain data and never import pygame.
tests/test_architecture.py fails the build if that stops being true.
"""
