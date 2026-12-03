# I am adding comments for me to easily understand the codes
# gallery.py - turns a death clip into a GIF you can share.
#
# A clip is a recorded run (see ghosts.py), so the GIF is the real death, replayed
# in a fresh World. Only the last few seconds are drawn: the level, you, and the
# moment it goes wrong. Pillow is optional; without it there is no GIF.

import os

import pygame

import ghosts
from renderer import WorldRenderer
from settings import FIXED_DT, PHYSICS_HZ, VIRTUAL_W, VIRTUAL_H, GIF_SECONDS, BLOOD
from utils import Camera
from world import World

FRAME_STEPS = 4                         # physics steps per GIF frame (120 Hz -> 30 fps)


def export_gif(level_def, clip, path):
    """Write the last GIF_SECONDS of a death clip to `path`. Raises ImportError without Pillow."""
    from PIL import Image                # optional: only needed here
    run = ghosts.decode(clip["code"])
    world = World(level_def, clip["mode"], tools=clip.get("tools", ()))      # the ones you died with
    if clip.get("spawn"):
        world.checkpoint_spawn = tuple(clip["spawn"])
        world.reset()
    renderer = WorldRenderer(world)
    camera = Camera(world.width, world.height)
    canvas = pygame.Surface((VIRTUAL_W, VIRTUAL_H))
    first = max(0, len(run) - GIF_SECONDS * PHYSICS_HZ)
    frames = []

    def snap():
        p = world.player
        camera.update(FRAME_STEPS * FIXED_DT, p.centerx, p.facing, p.bottom)
        renderer.update(FRAME_STEPS * FIXED_DT)
        cam = (camera.view_x(), camera.view_y())
        renderer.draw_back(canvas, cam, len(frames) / 30)
        renderer.draw_world(canvas, cam, len(frames) / 30)
        if world.state != "dead":
            p.draw(canvas, cam[0], cam[1])
        else:                            # the moment it went wrong
            shade = pygame.Surface((VIRTUAL_W, VIRTUAL_H), pygame.SRCALPHA)
            shade.fill((*BLOOD, 90))
            canvas.blit(shade, (0, 0))
        small = pygame.transform.smoothscale(canvas, (VIRTUAL_W // 2, VIRTUAL_H // 2))
        frames.append(Image.frombytes("RGB", small.get_size(), pygame.image.tobytes(small, "RGB")))

    for i, value in enumerate(run):
        if i == first:
            camera.snap(world.player.centerx, world.player.bottom)
        world.step(FIXED_DT, *ghosts.unpack(value))
        world.events.clear()
        world.player.animate(FIXED_DT)
        if i >= first and i % FRAME_STEPS == 0:
            snap()
        if world.state != "play":
            break
    for _ in range(15):                  # half a second of aftermath
        snap()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=33, loop=0, optimize=True)
    return path
