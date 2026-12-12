# I am adding comments for me to easily understand the codes
# enemies.py - things in the level that move by themselves and want you dead.
#
#   Hazard (from traps.py)
#   |-- Enemy (abstract)          walks / flies / watches, kills on touch
#   |   |-- Crawler              patrols a platform; jump on its head to squash it
#   |   |   `-- SpikeCrawler     same, but its back is spiky: DON'T jump on it
#   |   |-- Mimic                jumps every time YOU jump
#   |   |-- Swooper              hangs from the ceiling and dive-bombs you
#   |   |-- Sentry               a floating eye that shoots at where you are
#   |   |   `-- Oracle           ...at where you're going to be
#   |   |-- Learner              learns your jump rhythm and hops on it
#   |   `-- Echo                 your own shadow, replaying your moves a moment later
#   |-- Orb                      a shot from a Sentry or Cannon
#   |-- Laser                    fires a beam on a fixed rhythm (flickers first)
#   `-- Cannon                   fires cannonballs on a fixed rhythm
#
# Like everything else in the game, every enemy is fully deterministic: it
# only reacts to where you are and when, so it does the same thing every
# attempt and can be learned.

import math
from abc import abstractmethod

import pygame

from settings import (TILE, GRAVITY, JUMP_VELOCITY, MAX_FALL_SPEED, INK, PAPER, BLOOD, GOLD, STEEL, STEEL_DARK,
                      ORACLE_LEAD_CAP, LEARNER_MEMORY, LEARNER_GAPS, LEARNER_HOP)
from world_art import EDGE, SNOW, PLUM, polygon, warning
from traps import Hazard, rect_overlap


def _circle_hits(cx, cy, r, px, py, pw, ph):
    nx = min(max(cx, px), px + pw)
    ny = min(max(cy, py), py + ph)
    return (cx - nx) ** 2 + (cy - ny) ** 2 < r * r


# ================================================================== enemies
class Enemy(Hazard):
    cause = "enemy"
    stompable = False

    def __init__(self, x, y, w, h):
        super().__init__(int(x), int(y), w, h)
        self.x, self.y = float(x), float(y)
        self.alive = True
        self.anim = 0.0

    def _sync(self):
        self.rect.topleft = (int(self.x), int(self.y))

    def hits(self, px, py, pw, ph):
        return self.alive and rect_overlap(px, py, pw, ph, self.rect.inflate(-6, -4))

    def squash(self, world):
        self.alive = False
        world.emit("stomp", x=self.rect.centerx, y=self.rect.top)

    @abstractmethod
    def draw(self, surface, cam, art, t):
        ...


class Crawler(Enemy):
    """Walks along its platform and turns round at walls and edges."""

    stompable = True
    body = (120, 200, 90)

    def __init__(self, col, row, speed=2.2, speed_mult=1.0):
        super().__init__(col * TILE + 5, (row + 1) * TILE - 24, 30, 24)
        self.direction = -1
        self.speed = speed * TILE * speed_mult
        self.vy = 0.0

    def update(self, world, dt):
        if not self.alive:
            return
        self.anim += dt * self.speed / 12
        # fall if nothing underneath (e.g. its floor collapsed)
        if not world.solids_touching(self.x, self.y + self.rect.h, self.rect.w, 1):
            self.vy = min(self.vy + GRAVITY * dt, MAX_FALL_SPEED)
            self.y += self.vy * dt
            for r in world.solids_touching(self.x, self.y, self.rect.w, self.rect.h):
                self.y = r.top - self.rect.h
                self.vy = 0.0
            if self.y > world.kill_y:
                self.alive = False
            self._sync()
            return
        step = self.direction * self.speed * dt
        front = self.x + (self.rect.w if self.direction > 0 else 0) + step
        wall = world.solids_touching(self.x + step, self.y + 2, self.rect.w, self.rect.h - 4)
        floor_ahead = world.solids_touching(front - self.direction * 2, self.y + self.rect.h + 2, 1, 4)
        if wall or not floor_ahead or not (0 < front < world.width):
            self.direction *= -1
        else:
            self.x += step
        self._sync()

    def draw(self, surface, cam, art, t):
        if not self.alive:
            return
        x, y = self.rect.x - cam[0], self.rect.y - cam[1]
        w, h = self.rect.size
        still = getattr(art, "reduce_motion", False)
        bob = 0 if still else int(abs(math.sin(self.anim)) * 2)
        body = pygame.Rect(x, y + bob, w, h - bob)
        shell = body.inflate(-2, -3)
        shell.bottom = body.bottom - 2
        pygame.draw.ellipse(surface, EDGE, shell)
        pygame.draw.ellipse(surface, self.body, shell.inflate(-4, -4))
        pygame.draw.arc(surface, SNOW, shell.inflate(-6, -5), .7, 2.7, 1)
        polygon(surface, (80, 43, 64), [(shell.left+3,shell.centery+3),(shell.centerx,shell.bottom-3),
                                        (shell.right-4,shell.centery+2),(shell.centerx,shell.bottom-1)], None)
        self._draw_back(surface, body)
        ex = shell.centerx + self.direction * 3
        pygame.draw.rect(surface, EDGE, (ex-9, shell.centery-4, 18, 7), border_radius=3)
        for i in (-1, 1):
            pygame.draw.line(surface, SNOW, (ex+i*4, shell.centery-2), (ex+i*4+self.direction, shell.centery), 2)
        for i, fx in enumerate((body.left+6, body.right-10)):
            lift = 0 if still else int(math.sin(self.anim * 2 + i * math.pi) * 2)
            foot = pygame.Rect(fx, body.bottom - 4 - lift, 5, 4)
            pygame.draw.rect(surface, EDGE, foot)
            surface.fill(PLUM, (foot.x+1, foot.y+1, 3, 1))

    def _draw_back(self, surface, body):
        pass


class SpikeCrawler(Crawler):
    """A crawler with spikes on its back. Stomping it is a very bad idea."""

    stompable = False
    body = (200, 90, 110)
    cause = "spike"

    def _draw_back(self, surface, body):
        for i in range(4):
            bx = body.x + 4 + i * 6
            polygon(surface, SNOW, [(bx, body.y + 6), (bx + 3, body.y - 5), (bx + 7, body.y + 6)], EDGE, 1)
            pygame.draw.line(surface, PLUM, (bx+3,body.y-2), (bx+5,body.y+5))


class Mimic(Enemy):
    """A spiky ball that jumps whenever you jump. Don't jump next to it. Or do. Once."""

    def __init__(self, col, row):
        super().__init__(col * TILE + 6, (row + 1) * TILE - 28, 28, 28)
        self.vy = 0.0
        self.on_ground = True

    def on_player_jump(self):
        if self.alive and self.on_ground:
            self.vy = -JUMP_VELOCITY * 0.95
            self.on_ground = False

    def update(self, world, dt):
        self.anim += dt * 6
        if self.on_ground:
            return
        self.vy = min(self.vy + GRAVITY * dt, MAX_FALL_SPEED)
        self.y += self.vy * dt
        for r in world.solids_touching(self.x, self.y, self.rect.w, self.rect.h):
            if self.vy > 0:
                self.y = r.top - self.rect.h
                self.on_ground = True
            else:
                self.y = r.bottom
            self.vy = 0.0
        self._sync()

    def hits(self, px, py, pw, ph):
        c = self.rect.center
        return self.alive and _circle_hits(c[0], c[1], 12, px, py, pw, ph)

    def draw(self, surface, cam, art, t):
        cx, cy = self.rect.centerx - cam[0], self.rect.centery - cam[1]
        for i in range(8):
            a = i * math.pi / 4 + (0 if getattr(art, "reduce_motion", False) else self.anim * .3)
            tip = (cx + math.cos(a) * 17, cy + math.sin(a) * 17)
            l = (cx + math.cos(a - 0.35) * 11, cy + math.sin(a - 0.35) * 11)
            r = (cx + math.cos(a + 0.35) * 11, cy + math.sin(a + 0.35) * 11)
            polygon(surface, SNOW, [l, tip, r], EDGE, 1)
        pygame.draw.circle(surface, INK, (cx, cy), 13)
        pygame.draw.circle(surface, (150, 90, 210), (cx, cy), 11)
        polygon(surface, (74, 37, 104), [(cx-10,cy+1),(cx-4,cy+8),(cx+6,cy+7),
                                          (cx+2,cy+10),(cx-6,cy+9)], None)
        pygame.draw.line(surface, (228, 202, 255), (cx-7,cy-5), (cx-3,cy-8))
        # a creepy grin that copies yours
        pygame.draw.arc(surface, PAPER, (cx - 7, cy - 4, 14, 10), math.pi + 0.3, 2 * math.pi - 0.3, 2)
        pygame.draw.circle(surface, PAPER, (cx - 4, cy - 4), 2)
        pygame.draw.circle(surface, PAPER, (cx + 4, cy - 4), 2)


class Swooper(Enemy):
    """Hangs from the ceiling. When you pass underneath it dives at where you were."""

    def __init__(self, col, row, speed_mult=1.0):
        super().__init__(col * TILE + 6, row * TILE + 2, 28, 22)
        self.home = (self.x, self.y)
        self.state = "rest"
        self.target = self.home
        self.cooldown = 0.0
        self.speed = 9 * TILE * speed_mult

    def update(self, world, dt):
        self.anim += dt * (14 if self.state != "rest" else 3)
        p = world.player
        self.cooldown = max(0.0, self.cooldown - dt)
        if self.state == "rest":
            below = 0 < p.y - self.y < 8 * TILE
            if self.cooldown <= 0 and p.alive and below and abs(p.centerx - self.rect.centerx) < 2.2 * TILE:
                self.state = "dive"
                self.target = (p.x, p.y + 4)
                world.emit("swoop", x=self.rect.centerx, y=self.rect.centery)
        elif self.state in ("dive", "return"):
            tx, ty = self.target if self.state == "dive" else self.home
            speed = self.speed if self.state == "dive" else self.speed * 0.45
            dx, dy = tx - self.x, ty - self.y
            dist = math.hypot(dx, dy)
            step = speed * dt
            blocked = self.state == "dive" and world.solids_touching(self.x, self.y, self.rect.w, self.rect.h)
            if dist <= step or blocked:
                if self.state == "dive":
                    self.state = "return"
                else:
                    self.x, self.y = self.home
                    self.state = "rest"
                    self.cooldown = 0.6
            else:
                self.x += dx / dist * step
                self.y += dy / dist * step
        self._sync()

    def draw(self, surface, cam, art, t):
        cx, cy = self.rect.centerx - cam[0], self.rect.centery - cam[1]
        reach = {"rest": 14, "dive": 24, "return": 21}.get(self.state, 20)
        flap = 0 if self.state == "rest" or getattr(art, "reduce_motion", False) else int(math.sin(self.anim) * 4)
        for d in (-1, 1):
            pts = [(cx+d*4,cy-3),(cx+d*reach,cy-9-flap),(cx+d*(reach-5),cy+5),
                   (cx+d*(reach-9),cy+1),(cx+d*8,cy+9),(cx+d*2,cy+4)]
            polygon(surface, (96, 60, 117), pts)
            pygame.draw.line(surface, (211, 163, 234), pts[0], pts[1])
        polygon(surface, (125, 78, 143), [(cx-9,cy+5),(cx-8,cy-10),(cx-2,cy-6),
                                            (cx+4,cy-6),(cx+9,cy-11),(cx+9,cy+5),(cx,cy+11)])
        for d in (-1, 1):
            pygame.draw.line(surface, SNOW, (cx+d*3,cy), (cx+d*6,cy-2), 2)
            polygon(surface, SNOW, [(cx+d*4,cy+4),(cx+d*2,cy+8),(cx,cy+4)], None)


class Sentry(Enemy):
    """A floating eye. It watches you, then fires where you're standing."""

    RANGE = 9 * TILE

    def __init__(self, col, row, period=1.7, rate_mult=1.0):
        super().__init__(col * TILE + 4, row * TILE + 4, 32, 32)
        self.period = period / rate_mult
        self.timer = self.period * 0.6
        self.look = (0.0, 0.0)

    def update(self, world, dt):
        p = world.player
        cx, cy = self.rect.center
        dx, dy = p.centerx - cx, p.centery - cy
        dist = math.hypot(dx, dy) or 1
        self.look = (dx / dist, dy / dist)
        if dist > self.RANGE or not p.alive:
            self.timer = min(self.timer, self.period)
            return
        self.timer -= dt
        if self.timer <= 0:
            self.timer = self.period
            speed = 7 * TILE
            world.orbs.append(Orb(cx + self.look[0] * 16, cy + self.look[1] * 16,
                                  self.look[0] * speed, self.look[1] * speed))
            world.emit("orb", x=cx, y=cy)

    @property
    def charging(self):
        return self.timer < 0.35

    def draw(self, surface, cam, art, t):
        cx, cy = self.rect.centerx - cam[0], self.rect.centery - cam[1]
        pygame.draw.circle(surface, EDGE, (cx, cy), 17)
        pygame.draw.circle(surface, (230, 226, 214), (cx, cy), 15)
        polygon(surface, (147, 136, 153), [(cx-13,cy-2),(cx-6,cy+8),(cx+6,cy+10),
                                            (cx+12,cy+7),(cx+5,cy+14),(cx-6,cy+13)], None)
        pygame.draw.lines(surface, SNOW, False, [(cx-10,cy-7),(cx-6,cy-11),(cx,cy-12)], 2)
        ix, iy = int(cx+self.look[0]*6), int(cy+self.look[1]*6)
        pygame.draw.circle(surface, EDGE, (ix, iy), 8)
        pygame.draw.circle(surface, BLOOD if self.charging else (70,150,230), (ix,iy), 7)
        pygame.draw.circle(surface, EDGE, (ix+1,iy+1), 4)
        pygame.draw.circle(surface, SNOW, (ix-2,iy-2), 2)
        if self.charging:
            pygame.draw.circle(surface, EDGE, (cx,cy), 21, 4)
            pygame.draw.circle(surface, GOLD, (cx,cy), 20, 2)
            warning(surface, cx, cy-29)
        for dx in (-9,0,9):
            pygame.draw.line(surface, EDGE, (cx+dx,cy+14), (cx+dx*.8,cy+21), 3)


class Oracle(Sentry):
    """A sentry that read ahead. Same eye, same fire rate - but it aims where you'll BE: your
    velocity times the shot's travel time, at most ORACLE_LEAD_CAP tiles ahead. Change speed."""

    SHOT_SPEED = 7 * TILE                      # a sentry's shot speed

    def __init__(self, col, row, period=1.7, rate_mult=1.0):
        super().__init__(col, row, period, rate_mult)
        self.aim = self.rect.center            # the spot it will shoot at (shown while it charges)

    def update(self, world, dt):
        p = world.player
        cx, cy = self.rect.center
        dist = math.hypot(p.centerx - cx, p.centery - cy) or 1
        travel = dist / self.SHOT_SPEED
        lead_x, lead_y = p.vx * travel, p.vy * travel
        lead = math.hypot(lead_x, lead_y)
        cap = ORACLE_LEAD_CAP * TILE
        if lead > cap:
            lead_x, lead_y = lead_x * cap / lead, lead_y * cap / lead
        self.aim = (p.centerx + lead_x, p.centery + lead_y)
        dx, dy = self.aim[0] - cx, self.aim[1] - cy
        length = math.hypot(dx, dy) or 1
        self.look = (dx / length, dy / length)
        if dist > self.RANGE or not p.alive:          # range is judged on where you are, like a sentry
            self.timer = min(self.timer, self.period)
            return
        self.timer -= dt
        if self.timer <= 0:
            self.timer = self.period
            world.orbs.append(Orb(cx + self.look[0] * 16, cy + self.look[1] * 16,
                                  self.look[0] * self.SHOT_SPEED, self.look[1] * self.SHOT_SPEED))
            world.emit("orb", x=cx, y=cy)

    def draw(self, surface, cam, art, t):
        super().draw(surface, cam, art, t)
        cx, cy = self.rect.centerx - cam[0], self.rect.centery - cam[1]
        # a ring of ticks like a scope: tells it from a plain sentry by shape, not colour
        for i in range(8):
            a = i * math.pi / 4
            inner = (cx + math.cos(a) * 20, cy + math.sin(a) * 20)
            outer = (cx + math.cos(a) * 26, cy + math.sin(a) * 26)
            pygame.draw.line(surface, INK, inner, outer, 5)
            pygame.draw.line(surface, STEEL, inner, outer, 3)
        if self.charging:                              # where the next shot goes: fair warning, technically
            tx, ty = int(self.aim[0] - cam[0]), int(self.aim[1] - cam[1])
            pygame.draw.circle(surface, BLOOD, (tx, ty), 11, 2)
            for ux, uy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                pygame.draw.line(surface, BLOOD, (tx + ux * 6, ty + uy * 6), (tx + ux * 15, ty + uy * 15), 2)


class Learner(Enemy):
    """A spiky lump that listens. It learns the gaps between your last LEARNER_MEMORY jumps and
    hops on that rhythm by itself, so it goes up right when you'd jump next. Break the beat.

    Its beat keeps its own phase: a new jump of yours only changes the gaps (and starts the clock
    if it had none), so jumping on the beat makes it jump WITH you. Fully deterministic: it only
    hears the World's clock at your jumps."""

    def __init__(self, col, row):
        super().__init__(col * TILE + 6, (row + 1) * TILE - 28, 28, 28)
        self.vy = 0.0
        self.on_ground = True
        self.heard = []            # world times of your last few jumps
        self.gaps = ()             # the rhythm it learned, in seconds (empty: nothing to copy)
        self.beat = 0              # which gap it is counting down
        self.next_jump = None      # world time of its next hop (None: silent)
        self.clock = 0.0           # world time at its last update, for drawing the countdown

    def hear_jump(self, now):
        self.heard = (self.heard + [now])[-LEARNER_MEMORY:]
        lo, hi = LEARNER_GAPS
        self.gaps = tuple(b - a for a, b in zip(self.heard, self.heard[1:]) if lo <= b - a <= hi)
        if not self.gaps:
            self.next_jump = None                     # no rhythm worth copying: it goes quiet
        elif self.next_jump is None:
            self.beat = 0
            self.next_jump = now + self.gaps[0]
        else:
            self.beat %= len(self.gaps)

    def update(self, world, dt):
        self.anim += dt * 6
        self.clock = world.time
        while self.next_jump is not None and world.time >= self.next_jump:
            if self.on_ground:                        # a beat that comes while it's airborne is skipped
                self.vy = -JUMP_VELOCITY * LEARNER_HOP
                self.on_ground = False
            self.beat = (self.beat + 1) % len(self.gaps)
            self.next_jump += self.gaps[self.beat]
        if self.on_ground:
            return
        self.vy = min(self.vy + GRAVITY * dt, MAX_FALL_SPEED)
        self.y += self.vy * dt
        for r in world.solids_touching(self.x, self.y, self.rect.w, self.rect.h):
            if self.vy > 0:
                self.y = r.top - self.rect.h
                self.on_ground = True
            else:
                self.y = r.bottom
            self.vy = 0.0
        self._sync()

    def hits(self, px, py, pw, ph):
        return self.alive and rect_overlap(px, py, pw, ph, self.rect.inflate(-6, -6))

    def draw(self, surface, cam, art, t):
        body = self.rect.move(-cam[0], -cam[1])
        for i in range(5):                            # a crest of spikes on its back
            bx = body.x + 1 + i * 5
            spike = [(bx, body.y + 2), (bx + 3, body.y - 10), (bx + 6, body.y + 2)]
            pygame.draw.polygon(surface, STEEL, spike)
            pygame.draw.polygon(surface, INK, spike, 1)
        pygame.draw.rect(surface, INK, body.inflate(4, 4), border_radius=7)
        pygame.draw.rect(surface, (40, 160, 150), body, border_radius=6)
        x, y = body.topleft
        polygon(surface, (22, 89, 100), [(x+2,body.bottom-6),(body.right-2,body.bottom-9),
                                         (body.right-4,body.bottom-2),(x+5,body.bottom-1)], None)
        pygame.draw.lines(surface, (143,247,232), False, [(x+2,y+12),(x+2,y+5),(x+6,y+2),(x+17,y+2)])
        for dx in (-5,0,5):
            surface.fill((143,247,232), (body.centerx+dx,body.bottom-5,2,2))
        for side in (-1, 1):
            pygame.draw.circle(surface, PAPER, (body.centerx + side * 6, body.y + 12), 4)
            pygame.draw.circle(surface, INK, (body.centerx + side * 6, body.y + 13), 2)
        # its metronome, above it: one pip per beat it learned, and a bar that fills up to its next hop
        top = body.y - 30
        if not self.gaps:
            for i in (-1, 0, 1):                      # "..." = nothing learned yet
                pygame.draw.circle(surface, STEEL_DARK, (body.centerx + i * 7, top + 4), 2)
            return
        for i in range(len(self.gaps)):               # the beat it's counting is the big one (not just gold)
            x = int(body.centerx + (i - (len(self.gaps) - 1) / 2) * 12)
            size = 5 if i == self.beat else 3
            pygame.draw.circle(surface, INK, (x, top), size + 1)
            pygame.draw.circle(surface, GOLD if i == self.beat else PAPER, (x, top), size)
        fill = 1.0 - max(0.0, min(1.0, (self.next_jump - self.clock) / self.gaps[self.beat]))
        bar = pygame.Rect(body.x - 2, top + 7, body.w + 4, 6)
        pygame.draw.rect(surface, INK, bar)
        pygame.draw.rect(surface, GOLD, (bar.x + 1, bar.y + 1, int((bar.w - 2) * fill), bar.h - 2))


class Echo(Enemy):
    """Your own shadow. It replays exactly what you did a moment ago."""

    cause = "echo"

    def __init__(self, x, y):
        super().__init__(x, y, 26, 34)
        self.visible = False

    def follow(self, pos):
        if pos is None:
            self.visible = False
            return
        self.visible = True
        self.x, self.y = pos
        self._sync()

    def hits(self, px, py, pw, ph):
        return self.visible and rect_overlap(px, py, pw, ph, self.rect.inflate(-8, -8))

    def update(self, world, dt):
        self.anim += dt

    def draw(self, surface, cam, art, t):
        if not self.visible:
            return
        body = self.rect.move(-cam[0], -cam[1])
        pygame.draw.rect(surface, EDGE, body, border_radius=8)
        pygame.draw.rect(surface, (33, 18, 46), body.inflate(-4, -4), border_radius=7)
        pygame.draw.rect(surface, (204,137,255), body.inflate(-2,-2), 1, border_radius=7)
        for d in (-1, 1):
            x, y = body.centerx + d*5, body.y + 12
            polygon(surface, BLOOD, [(x-3,y-d*2),(x+3,y+d*2),(x+2,y+d*2+3),(x-2,y-d*2+3)], None)


# ================================================================== projectiles & emitters
class Orb(Hazard):
    cause = "orb"

    def __init__(self, x, y, vx, vy, radius=8, colour=(255, 90, 120)):
        super().__init__(int(x) - radius, int(y) - radius, radius * 2, radius * 2)
        self.x, self.y = float(x), float(y)
        self.vx, self.vy = vx, vy
        self.radius = radius
        self.colour = colour
        self.dead = False
        self.age = 0.0

    def update(self, world, dt):
        self.age += dt
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.rect.center = (int(self.x), int(self.y))
        if self.age > 0.08 and world.static_solid_at(self.x, self.y):
            self.dead = True
            world.emit("arrow_hit", x=self.x, y=self.y)
        if not (-100 < self.x < world.width + 100 and -100 < self.y < world.height + 100) or self.age > 8:
            self.dead = True

    def hits(self, px, py, pw, ph):
        return not self.dead and _circle_hits(self.x, self.y, self.radius * 0.8, px, py, pw, ph)

    def draw(self, surface, cam, art, t):
        if self.dead:
            return
        cx, cy = int(self.x - cam[0]), int(self.y - cam[1])
        r = self.radius
        pygame.draw.circle(surface, EDGE, (cx,cy), r+1)
        pygame.draw.circle(surface, self.colour, (cx,cy), r)
        pygame.draw.arc(surface, SNOW, (cx-r+1,cy-r+1,2*r-2,2*r-2), .15, 2.8, 1)
        polygon(surface, PLUM, [(cx-r*.6,cy+r*.5),(cx+r*.6,cy+r*.18),(cx+r*.53,cy+r*.69),(cx,cy+r*.84)], None)
        pygame.draw.circle(surface, SNOW, (cx-r//3,cy-r//3), max(1,r//4))


class Cannon(Hazard):
    """Fires a heavy ball in a fixed direction on a fixed beat."""

    cause = "orb"

    def __init__(self, col, row, dx, dy, period=2.0, speed=6.0, offset=0.0, rate_mult=1.0):
        super().__init__(col * TILE, row * TILE, TILE, TILE)
        self.dx, self.dy = dx, dy
        self.period = period / rate_mult
        self.speed = speed * TILE * rate_mult
        self.timer = offset % self.period if offset else self.period
        self.recoil = 0.0

    def update(self, world, dt):
        self.recoil = max(0.0, self.recoil - dt * 4)
        self.timer -= dt
        if self.timer <= 0:
            self.timer += self.period
            cx, cy = self.rect.center
            world.orbs.append(Orb(cx + self.dx * 24, cy + self.dy * 24, self.dx * self.speed, self.dy * self.speed,
                                  radius=12, colour=(60, 60, 70)))
            self.recoil = 1.0
            world.emit("cannon", x=cx, y=cy)

    def hits(self, px, py, pw, ph):
        return False          # the barrel itself is safe to stand on

    def draw(self, surface, cam, art, t):
        r = self.rect.move(-cam[0], -cam[1])
        body = r.inflate(-5, -5)
        emitter(surface, body)
        kick = int(self.recoil * 5)
        mouth = (r.centerx + self.dx * (12-kick), r.centery + self.dy * (12-kick))
        pygame.draw.circle(surface, EDGE, mouth, 13)
        pygame.draw.circle(surface, STEEL, mouth, 11)
        pygame.draw.circle(surface, (30,28,36), mouth, 8)
        if self.recoil:
            pygame.draw.arc(surface, SNOW, (mouth[0]-8,mouth[1]-8,16,16), 0, math.pi, 2)
        elif self.timer < .4:
            warning(surface, r.centerx, r.top-5)


def emitter(surface, rect):
    pygame.draw.rect(surface, EDGE, rect, border_radius=5)
    pygame.draw.rect(surface, (60,58,70), rect.inflate(-4,-4), border_radius=4)
    x, y = rect.topleft
    pygame.draw.lines(surface, STEEL, False, [(x+3,y+rect.h-6),(x+3,y+6),(x+6,y+3),(rect.right-6,y+3)])
    for dx in (8,13,18):
        pygame.draw.line(surface, EDGE, (x+dx,y+rect.h-8), (x+dx+3,y+rect.h-15), 2)


class Laser(Hazard):
    """An emitter on a wall. Off... flicker... BEAM. Always on the same rhythm."""

    cause = "laser"
    WARNING = 0.45

    def __init__(self, col, row, dx, dy, on=1.0, off=1.5, offset=0.0, rate_mult=1.0):
        super().__init__(col * TILE, row * TILE, TILE, TILE)
        self.col, self.row = col, row
        self.dx, self.dy = dx, dy
        self.on_time = on
        self.off_time = off / rate_mult
        self.clock = offset
        self.beam = None           # worked out on first update (needs the level)
        self.was_on = False

    def _make_beam(self, world):
        c, r = self.col + self.dx, self.row + self.dy
        while 0 <= c < world.cols and 0 <= r < world.nrows and not world.grid[r][c]:
            c += self.dx
            r += self.dy
        # (c, r) is the first solid tile (or off the map)
        cx, cy = self.rect.center
        ex, ey = (c + 0.5) * TILE - self.dx * TILE / 2, (r + 0.5) * TILE - self.dy * TILE / 2
        thick = 12
        if self.dx:
            left, right = sorted((cx + self.dx * TILE / 2, ex))
            self.beam = pygame.Rect(int(left), int(cy - thick / 2), int(right - left), thick)
        else:
            top, bottom = sorted((cy + self.dy * TILE / 2, ey))
            self.beam = pygame.Rect(int(cx - thick / 2), int(top), thick, int(bottom - top))

    @property
    def phase(self):
        cycle = self.on_time + self.off_time
        return self.clock % cycle

    @property
    def firing(self):
        return self.phase >= self.off_time

    @property
    def warning(self):
        return self.off_time - self.WARNING <= self.phase < self.off_time

    def update(self, world, dt):
        if self.beam is None:
            self._make_beam(world)
        self.clock += dt
        if self.firing and not self.was_on:
            world.emit("laser", x=self.rect.centerx, y=self.rect.centery)
        self.was_on = self.firing

    def hits(self, px, py, pw, ph):
        return self.beam is not None and self.firing and rect_overlap(px, py, pw, ph, self.beam.inflate(-2, -2))

    def draw(self, surface, cam, art, t):
        r = self.rect.move(-cam[0], -cam[1])
        emitter(surface, r.inflate(-4,-4))
        lens = BLOOD if (self.firing or self.warning) else (90, 40, 50)
        lens_at = (r.centerx + self.dx * 10, r.centery + self.dy * 10)
        pygame.draw.circle(surface, EDGE, lens_at, 8)
        pygame.draw.circle(surface, lens, lens_at, 6)
        if self.firing or self.warning:
            pygame.draw.circle(surface, (255, 255, 255), lens_at, 9, 2)    # armed, without relying on red
        if self.warning:
            warning(surface, lens_at[0], min(r.top, lens_at[1]-10))
        if self.beam is None:
            return
        b = self.beam.move(-cam[0], -cam[1])
        if not b.width or not b.height:
            return
        if self.firing:
            pygame.draw.rect(surface, EDGE, b.inflate(6 if self.dy else 0, 6 if self.dx else 0))
            pygame.draw.rect(surface, (255, 70, 90), b)
            core = b.inflate(-8 if self.dy else 0, -8 if self.dx else 0)
            pygame.draw.rect(surface, (255, 230, 235), core)
        elif self.warning:
            length = b.width if self.dx else b.height
            for offset in range(0, length, 20):
                end = min(offset + 11, length)
                start_point = (b.left + offset, b.centery) if self.dx else (b.centerx, b.top + offset)
                end_point = (b.left + end, b.centery) if self.dx else (b.centerx, b.top + end)
                pygame.draw.line(surface, INK, start_point, end_point, 5)
                pygame.draw.line(surface, GOLD, start_point, end_point, 2)


class KeyItem:
    """The exit is locked until you grab this. Plain object: it can't hurt you."""

    def __init__(self, col, row):
        self.rect = pygame.Rect(col * TILE + 8, row * TILE + 6, 24, 28)
        self.taken = False

    def draw(self, surface, cam, art, t):
        if self.taken:
            return
        bob = 0 if getattr(art, "reduce_motion", False) else int(math.sin(t * 3) * 4)
        x, y = self.rect.x - cam[0], self.rect.y - cam[1] + bob
        pygame.draw.circle(surface, INK, (x + 12, y + 8), 9)
        pygame.draw.circle(surface, GOLD, (x + 12, y + 8), 7)
        pygame.draw.circle(surface, INK, (x + 12, y + 8), 3)
        pygame.draw.rect(surface, EDGE, (x + 8, y + 12, 8, 16))
        pygame.draw.rect(surface, EDGE, (x + 13, y + 20, 8, 8))
        pygame.draw.rect(surface, GOLD, (x + 10, y + 14, 4, 14))
        pygame.draw.line(surface, SNOW, (x+10,y+16), (x+10,y+24))
        pygame.draw.rect(surface, GOLD, (x + 14, y + 22, 5, 3))
        pygame.draw.rect(surface, GOLD, (x + 14, y + 26, 4, 2))
