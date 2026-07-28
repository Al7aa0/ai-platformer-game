import pygame
import sys
import requests
import threading
import json
import random

# start up all of pygame's internal parts, this must run before using pygame for anything
pygame.init()

# the size of the game window in pixels, width first then height
WIDTH, HEIGHT = 900, 600
screen = pygame.display.set_mode((WIDTH, HEIGHT))
pygame.display.set_caption("My Platformer - Full Game")

# the clock helps us control how fast the game runs, so it feels the same speed on any computer
clock = pygame.time.Clock()
FPS = 60  # how many times per second we update and redraw the game

# ---- basic physics and combat numbers, used across every level ----
GRAVITY = 0.8          # how much downward speed is added to the player every single frame
JUMP_STRENGTH = -15    # how strong a jump is, negative because "up" is a negative number in pygame
PLAYER_SPEED = 5       # how many pixels the player moves per frame when walking
PUNCH_RANGE = 60       # how far in front of the player the punch can reach
PUNCH_DURATION = 15    # how many frames the punch hitbox stays active after pressing punch
PUNCH_COOLDOWN = 25    # how many frames must pass before the player can punch again
DEATH_Y_OFFSET = 300   # how far below the bottom of the level the player must fall to count as dead

# ---- colors used for text and UI elements, written as (Red, Green, Blue) ----
WHITE_COLOR = (255, 255, 255)
LOADING_COLOR = (200, 180, 60)   # yellowish color shown while waiting for the AI
CORRECT_COLOR = (100, 255, 100)  # green, shown when a puzzle answer is right
WRONG_COLOR = (255, 100, 100)    # red, shown when a puzzle answer is wrong

# the web address where Ollama (the AI) is running on this same computer
# this never goes out to the internet - it's a local address only this machine can reach
OLLAMA_URL = "http://localhost:11434/api/generate"

# load the player's sprite image once, so we don't reload it every single frame
player_image = pygame.image.load("assets/images/alien.png").convert_alpha()
# resize it to match the player's hitbox size (50x50), so it lines up with collisions correctly
player_image = pygame.transform.scale(player_image, (50, 50))
# pre-make a flipped copy for when the player faces left, since the original image faces right
player_image_flipped = pygame.transform.flip(player_image, True, False)

# load the panther enemy's sprite the same way
panther_image = pygame.image.load("assets/images/panther.png").convert_alpha()
# resize it a bit bigger than its hitbox, since the source image has extra empty space around it
panther_image = pygame.transform.scale(panther_image, (100, 60))
# a flipped copy for when the panther is patrolling toward the left side
panther_image_flipped = pygame.transform.flip(panther_image, True, False)

# yeti sprite (ice level chase enemy)
yeti_image = pygame.image.load("assets/images/Yeti.png").convert_alpha()
# made bigger than the hitbox on purpose, same reason as the panther above
yeti_image = pygame.transform.scale(yeti_image, (110, 150))
yeti_image_flipped = pygame.transform.flip(yeti_image, True, False)

# scorpion sprite (desert swarm enemy)
scorpion_image = pygame.image.load("assets/images/Scorpion.png").convert_alpha()
scorpion_image = pygame.transform.scale(scorpion_image, (60, 45))
scorpion_image_flipped = pygame.transform.flip(scorpion_image, True, False)

# boss sprite
boss_image = pygame.image.load("assets/images/Boss.png").convert_alpha()
boss_image = pygame.transform.scale(boss_image, (80, 100))

# coin sprite
coin_image = pygame.image.load("assets/images/Coin.png").convert_alpha()
coin_image = pygame.transform.scale(coin_image, (50, 50))

# reward item sprites - one image per item, shown when picked up in each level
vine_image = pygame.image.load("assets/images/Vine.png").convert_alpha()
vine_image = pygame.transform.scale(vine_image, (60, 60))

boots_image = pygame.image.load("assets/images/Boots.png").convert_alpha()
boots_image = pygame.transform.scale(boots_image, (60, 60))

cloak_image = pygame.image.load("assets/images/Cloak.png").convert_alpha()
cloak_image = pygame.transform.scale(cloak_image, (60, 60))


def ask_ollama(prompt, model="llama3.2"):
    # sends a question (called a "prompt") to the AI and waits for its answer
    # stream=False means we want the AI's full answer in one go, not typed out letter by letter
    response = requests.post(OLLAMA_URL, json={
        "model": model,
        "prompt": prompt,
        "stream": False
    })
    # the AI's answer comes back as data in a dictionary, we just want the "response" part of it
    data = response.json()
    return data["response"]


def wrap_text(text, font, max_width):
    # AI answers come back as one long line of text
    # this function breaks that long line into several shorter lines
    # so the text fits inside the game window instead of running off the edge
    words = text.split(" ")   # split the sentence into separate words
    lines = []
    current_line = ""
    for word in words:
        test_line = current_line + word + " "
        # check if adding this word would make the line too wide to fit
        if font.size(test_line)[0] < max_width:
            current_line = test_line   # still fits, keep adding to this line
        else:
            lines.append(current_line)  # line is full, save it and start a new one
            current_line = word + " "
    lines.append(current_line)  # don't forget to save the very last line
    return lines


# fonts used to draw text, "None" means use the computer's default font, the number is the text size
font = pygame.font.SysFont(None, 24)       # used for puzzle text and small labels
hud_font = pygame.font.SysFont(None, 28)   # used for the coin/health counter and end screens


# ======================================================
# PLAYER CLASS
# This holds everything about the character the user controls:
# position, movement, health, punching, jumping, and which reward items they've collected.
# The same Player object is reused across every level and the boss fight.
# ======================================================
class Player:
    def __init__(self, x, y):
        # rect is the player's invisible box - it stores position (x, y) and size (width, height)
        # pygame uses this box for both drawing the player and checking collisions
        self.rect = pygame.Rect(x, y, 50, 50)

        self.vel_x = 0   # current sideways speed, used mainly for sliding on ice
        self.vel_y = 0   # current up/down speed, changes because of gravity and jumping

        self.on_ground = False    # True only during frames the player is standing on something solid
        self.on_ice = False       # True if the surface currently stood on is slippery
        self.in_quicksand = False  # True if the player's box is currently overlapping a quicksand zone

        self.alive = True
        self.health = 3
        self.facing_right = True  # tracks last movement direction, used to aim the punch correctly

        # timers that count down frame by frame - explained more where they're used below
        self.punch_timer = 0
        self.punch_cooldown_timer = 0
        self.invincible_timer = 0

        self.coins = 0

        # these two timers exist purely to make jumping feel fair and forgiving
        # (explained in detail inside the jump-related methods below)
        self.coyote_timer = 0
        self.jump_buffer_timer = 0

        # reward items start as False (not collected) and get set to True when picked up in a level
        # these stay True for the rest of the game once collected, carried into later levels and the boss
        self.has_grapple_vine = False
        self.has_spike_boots = False
        self.has_sand_veil_cloak = False

    def handle_input(self, keys, ice_friction=False, quicksand_slow=False):
        # this method reads which arrow keys are currently held down and moves the player accordingly
        # "keys" is a list-like object where each entry tells us if a specific key is pressed right now

        speed = PLAYER_SPEED
        # quicksand slows the player down a lot, unless they've already collected the cloak that protects them
        if quicksand_slow and self.in_quicksand and not self.has_sand_veil_cloak:
            speed = PLAYER_SPEED * 0.4

        if ice_friction:
            # on ice, instead of moving the player directly, we push their velocity (speed) a little bit
            # this is what makes ice sliding possible - momentum builds up and takes time to stop
            if keys[pygame.K_LEFT]:
                self.vel_x -= 1.2
                self.facing_right = False
            if keys[pygame.K_RIGHT]:
                self.vel_x += 1.2
                self.facing_right = True
            # stop the sideways speed from building up past our normal max speed
            if self.vel_x > PLAYER_SPEED:
                self.vel_x = PLAYER_SPEED
            if self.vel_x < -PLAYER_SPEED:
                self.vel_x = -PLAYER_SPEED
        else:
            # normal (non-ice) movement - move the player's box directly left or right
            if keys[pygame.K_LEFT]:
                self.rect.x -= speed
                self.facing_right = False
            if keys[pygame.K_RIGHT]:
                self.rect.x += speed
                self.facing_right = True

    def apply_friction(self):
        # friction slowly reduces sideways speed every frame, like real-world resistance
        # different situations (in the air, on ice, on normal ground) slow the player down differently
        if not self.on_ground:
            friction = 0.98   # almost no resistance in the air, so jumps keep your sideways momentum
        elif self.has_spike_boots:
            friction = 0.6    # spike boots make even icy ground behave like normal grippy ground
        else:
            friction = 0.92 if self.on_ice else 0.6   # ice barely slows you down, normal ground stops you fast

        self.vel_x *= friction   # multiplying by a number less than 1 makes the speed shrink toward 0
        # once the speed is tiny, just snap it to exactly 0 instead of sliding forever at a crawl
        if abs(self.vel_x) < 0.1:
            self.vel_x = 0
        self.rect.x += int(self.vel_x)   # actually move the player based on this speed

    def jump(self, weak=False):
        # this does NOT make the player jump right away
        # instead, it just remembers "the player wants to jump" for a few frames
        # this is called jump buffering - explained fully in try_consume_jump below
        self.jump_buffer_timer = 8
        self.jump_weak = weak  # some situations (like quicksand) give a weaker jump than normal

    def update_jump_timers(self):
        # coyote time: even after walking off a ledge, keep allowing a jump for a few extra frames
        # this matches what feels fair to a player, since reacting in the exact single correct frame is hard
        if self.on_ground:
            self.coyote_timer = 8   # refill this timer every frame we're actually touching ground
        elif self.coyote_timer > 0:
            self.coyote_timer -= 1  # count down while in the air, giving a short grace period

        # count down the jump buffer timer too, regardless of ground status
        if self.jump_buffer_timer > 0:
            self.jump_buffer_timer -= 1

    def try_consume_jump(self):
        # this is where the actual jump happens, but only if BOTH of these are true at the same time:
        # 1) the player recently pressed the jump button (jump_buffer_timer still counting down)
        # 2) the player was recently on the ground (coyote_timer still counting down)
        # combining both of these makes jumping feel reliable even with small timing mismatches
        if self.coyote_timer > 0 and self.jump_buffer_timer > 0:
            weak = getattr(self, "jump_weak", False)
            self.vel_y = JUMP_STRENGTH * (0.6 if weak else 1)  # weak jumps (like in quicksand) go less high
            self.coyote_timer = 0        # use up both timers so we don't double-jump accidentally
            self.jump_buffer_timer = 0
            self.on_ground = False

    def punch(self):
        # only start a new punch if the cooldown from the last punch has fully finished
        if self.punch_cooldown_timer <= 0:
            self.punch_timer = PUNCH_DURATION
            self.punch_cooldown_timer = PUNCH_COOLDOWN

    def get_punch_hitbox(self):
        # returns a rectangle representing where the punch can currently hit something
        # returns None if the player isn't punching right now, so other code knows to skip hit-checking
        if self.punch_timer <= 0:
            return None
        if self.facing_right:
            # the hitbox appears just to the right of the player, extending outward by PUNCH_RANGE
            return pygame.Rect(self.rect.right, self.rect.y, PUNCH_RANGE, self.rect.height)
        # if facing left, the hitbox appears to the left instead
        return pygame.Rect(self.rect.left - PUNCH_RANGE, self.rect.y, PUNCH_RANGE, self.rect.height)

    def take_damage(self, amount=1):
        # only actually take damage if not currently in the short invincible window after the last hit
        if self.invincible_timer <= 0:
            self.health -= amount
            self.invincible_timer = 60   # about 1 second (60 frames) of safety before you can be hurt again
            if self.health <= 0:
                self.alive = False

    def update_timers(self):
        # every frame, count down all these small timers by 1, as long as they're still above 0
        if self.punch_timer > 0:
            self.punch_timer -= 1
        if self.punch_cooldown_timer > 0:
            self.punch_cooldown_timer -= 1
        if self.invincible_timer > 0:
            self.invincible_timer -= 1

    def apply_gravity(self):
        # gravity adds a little more downward speed every single frame
        # this is why falling looks like it "speeds up" instead of falling at a constant rate
        self.vel_y += GRAVITY
        self.rect.y += int(self.vel_y)

    def check_fall_death(self, level_height):
        # if the player has fallen far enough below the bottom of the level (missed all platforms),
        # count that as a death, same as falling into a pit
        if self.rect.top > level_height + DEATH_Y_OFFSET:
            self.alive = False

    def clamp_to_level(self, level_width):
        # stop the player from walking past the left or right edges of the level
        if self.rect.left < 0:
            self.rect.left = 0
            self.vel_x = 0   # also stop any sliding speed so they don't get stuck pushing at the wall
        if self.rect.right > level_width:
            self.rect.right = level_width
            self.vel_x = 0

    def respawn(self, x, y, reset_health=True):
        # move the player back to a specific spot, used after dying or moving to a new level
        self.rect.x = x
        self.rect.y = y
        self.vel_x = 0
        self.vel_y = 0
        self.alive = True
        if reset_health:
            self.health = 3

    def draw(self, surface, camera_x=0):
        draw_rect = pygame.Rect(self.rect.x - camera_x, self.rect.y, self.rect.width, self.rect.height)

        # only draw the sprite if not currently in the "invisible" part of the invincibility flicker
        if self.invincible_timer <= 0 or self.invincible_timer % 10 < 5:
            # pick the flipped or normal image depending on which way the player is facing
            image_to_draw = player_image_flipped if self.facing_right else player_image
            surface.blit(image_to_draw, draw_rect)

        punch_rect = self.get_punch_hitbox()
        if punch_rect:
            draw_punch = pygame.Rect(punch_rect.x - camera_x, punch_rect.y, punch_rect.width, punch_rect.height)

            # instead of a plain colored box, draw a simple sword shape to represent the punch/slash
            # the sword points in whichever direction the player is currently facing
            mid_y = draw_punch.y + draw_punch.height // 2
            if self.facing_right:
                blade_points = [(draw_punch.x, mid_y - 4), (draw_punch.x + draw_punch.width - 10, mid_y - 10),
                                (draw_punch.x + draw_punch.width, mid_y), (draw_punch.x + draw_punch.width - 10, mid_y + 10),
                                (draw_punch.x, mid_y + 4)]
            else:
                blade_points = [(draw_punch.x + draw_punch.width, mid_y - 4), (draw_punch.x + 10, mid_y - 10),
                                (draw_punch.x, mid_y), (draw_punch.x + 10, mid_y + 10),
                                (draw_punch.x + draw_punch.width, mid_y + 4)]
            pygame.draw.polygon(surface, (220, 220, 230), blade_points)          # the silver blade shape
            pygame.draw.polygon(surface, (120, 80, 40), blade_points, width=2)   # a brown outline around it


# ======================================================
# WORLD OBJECTS
# Platforms, hazards, coins, checkpoints, and other simple pieces of the levels.
# ======================================================
class Platform:
    # a normal solid platform - the player can stand on it, and it never changes or breaks
    def __init__(self, x, y, w, h, is_ice=False, color=(100, 140, 60), texture="grass"):
        self.rect = pygame.Rect(x, y, w, h)
        self.is_vine = False       # used elsewhere to check if this is a breakable jungle vine
        self.is_thin_ice = False   # used elsewhere to check if this is breakable ice
        self.is_ice = is_ice       # whether standing here makes the player slide (slippery)
        self.color = color
        self.texture = texture     # "grass", "ice", "sand" - controls what pattern gets drawn on top

    def update(self):
        pass  # normal platforms don't need to do anything every frame, so this does nothing

    def draw(self, surface, camera_x):
        draw_rect = pygame.Rect(self.rect.x - camera_x, self.rect.y, self.rect.width, self.rect.height)
        pygame.draw.rect(surface, self.color, draw_rect)

        # add a themed top strip so platforms don't look like flat plain blocks
        # each level gets its own simple decoration instead of a real image, since this is the fast/no-art version
        if self.texture == "grass":
            top_strip = pygame.Rect(draw_rect.x, draw_rect.y, draw_rect.width, 6)
            pygame.draw.rect(surface, (90, 170, 70), top_strip)
            # a few little grass tufts poking up along the top
            for tuft_x in range(draw_rect.x + 5, draw_rect.x + draw_rect.width - 5, 20):
                pygame.draw.polygon(surface, (60, 140, 50), [(tuft_x, draw_rect.y), (tuft_x + 4, draw_rect.y - 6), (tuft_x + 8, draw_rect.y)])

        elif self.texture == "ice":
            top_strip = pygame.Rect(draw_rect.x, draw_rect.y, draw_rect.width, 5)
            pygame.draw.rect(surface, (220, 245, 255), top_strip)
            # a few simple sparkle dots to make the ice look shiny
            for sparkle_x in range(draw_rect.x + 8, draw_rect.x + draw_rect.width - 8, 25):
                pygame.draw.circle(surface, (255, 255, 255), (sparkle_x, draw_rect.y + 10), 2)

        elif self.texture == "sand":
            top_strip = pygame.Rect(draw_rect.x, draw_rect.y, draw_rect.width, 5)
            pygame.draw.rect(surface, (235, 200, 140), top_strip)
            # a few small dots to look like little clumps of sand
            for dot_x in range(draw_rect.x + 6, draw_rect.x + draw_rect.width - 6, 18):
                pygame.draw.circle(surface, (200, 165, 100), (dot_x, draw_rect.y + 8), 1)


class BreakablePlatform:
    # a platform that cracks and disappears if the player stands on it too long
    # used for both jungle vines and ice's thin ice, just with different colors
    def __init__(self, x, y, w, h, normal_color, breaking_color, is_ice=False):
        self.rect = pygame.Rect(x, y, w, h)
        self.is_vine = True
        self.is_thin_ice = True
        self.is_ice = is_ice
        self.normal_color = normal_color      # color while safe to stand on
        self.breaking_color = breaking_color  # color once it starts cracking, as a warning
        self.being_stood_on = False  # set to True each frame the player is currently standing on it
        self.timer = 0            # counts up while being stood on
        self.break_delay = 40     # how many frames of standing on it before it actually breaks
        self.broken = False       # once True, this platform is gone forever

    def update(self):
        # count up the timer only while the player is actually standing on this platform
        if self.being_stood_on and not self.broken:
            self.timer += 1
            if self.timer >= self.break_delay:
                self.broken = True
        # reset this every frame - it will be set back to True next frame only if still stood on
        self.being_stood_on = False

    def draw(self, surface, camera_x):
        if self.broken:
            return
        color = self.breaking_color if self.timer > 0 else self.normal_color
        draw_rect = pygame.Rect(self.rect.x - camera_x, self.rect.y, self.rect.width, self.rect.height)
        pygame.draw.rect(surface, color, draw_rect)

        # draw a few crack lines across the middle of the platform, so it visually reads as
        # "this is breakable" in every level, not just relying on the color change
        # once cracking has started (timer > 0), the cracks turn white to stand out as a warning
        crack_color = (60, 40, 30) if self.timer <= 0 else (255, 255, 255)
        mid_x = draw_rect.x + draw_rect.width // 2
        mid_y = draw_rect.y + draw_rect.height // 2
        pygame.draw.line(surface, crack_color, (mid_x - 15, draw_rect.y), (mid_x, mid_y), 2)
        pygame.draw.line(surface, crack_color, (mid_x, mid_y), (mid_x + 12, draw_rect.y + draw_rect.height), 2)
        pygame.draw.line(surface, crack_color, (mid_x - 25, mid_y + 3), (mid_x - 5, mid_y - 4), 2)


def check_platform_collisions(player, platforms):
    # goes through every platform in the level and checks if the player has landed on any of them
    player.on_ground = False   # assume not grounded until we find proof otherwise this frame

    for plat in platforms:
        # skip any platform that has already broken - it no longer exists, so ignore it completely
        if getattr(plat, "broken", False):
            continue

        if player.rect.colliderect(plat.rect):
            # only count this as "landing" if the player is falling (or standing still)
            # and their center point is above the platform's top edge
            # this avoids weird landings from the side or from underneath
            if player.vel_y >= 0 and player.rect.centery < plat.rect.top:
                player.rect.bottom = plat.rect.top   # snap the player to sit exactly on top
                player.vel_y = 0                      # stop any downward falling speed
                player.on_ground = True
                player.on_ice = plat.is_ice
                if getattr(plat, "is_thin_ice", False):
                    plat.being_stood_on = True   # tell the breakable platform it's currently being stood on


class QuicksandZone:
    # an invisible-ish area (drawn as sand-colored) that the player can walk into
    # standing inside it slows the player's walking speed and weakens their jump
    def __init__(self, x, y, w, h):
        self.rect = pygame.Rect(x, y, w, h)

    def draw(self, surface, camera_x):
        draw_rect = pygame.Rect(self.rect.x - camera_x, self.rect.y, self.rect.width, self.rect.height)
        pygame.draw.rect(surface, (190, 150, 80), draw_rect)


def check_quicksand(player, zones):
    # checks if the player's box is currently overlapping any quicksand zone
    player.in_quicksand = False
    for z in zones:
        if player.rect.colliderect(z.rect):
            player.in_quicksand = True


class Coin:
    # a simple collectible, disappears once touched
    def __init__(self, x, y):
        self.rect = pygame.Rect(x, y, 24, 24)
        self.collected = False

    def draw(self, surface, camera_x):
        if self.collected:
            return
        draw_rect = pygame.Rect(self.rect.x - camera_x, self.rect.y, self.rect.width, self.rect.height)
        surface.blit(coin_image, draw_rect)


class Checkpoint:
    # touching this updates where the player will respawn if they die later in the level
    def __init__(self, x, y):
        self.rect = pygame.Rect(x, y, 20, 60)
        self.activated = False   # turns True once the player has touched it

    def draw(self, surface, camera_x):
        # color changes once activated, so the player can visually tell it's been reached
        flag_color = (0, 255, 150) if self.activated else (200, 60, 60)
        pole_x = self.rect.x - camera_x
        pole_top = self.rect.y
        pole_bottom = self.rect.y + self.rect.height

        # draw the checkpoint as a little flag on a pole, instead of a plain colored rectangle
        pygame.draw.line(surface, (90, 70, 50), (pole_x, pole_top), (pole_x, pole_bottom), 4)   # the pole
        # a small triangular flag near the top of the pole
        flag_points = [(pole_x, pole_top), (pole_x + 30, pole_top + 10), (pole_x, pole_top + 20)]
        pygame.draw.polygon(surface, flag_color, flag_points)


class RewardItem:
    # a special item found once per level (Grapple Vine, Spike Boots, Sand Veil Cloak)
    def __init__(self, x, y, color, image=None):
        self.rect = pygame.Rect(x, y, 30, 30)
        self.collected = False
        self.color = color
        self.image = image   # if given, this sprite is used instead of a plain colored box

    def draw(self, surface, camera_x):
        if self.collected:
            return
        draw_rect = pygame.Rect(self.rect.x - camera_x, self.rect.y, self.rect.width, self.rect.height)
        if self.image is not None:
            surface.blit(self.image, draw_rect)
        else:
            pygame.draw.rect(surface, self.color, draw_rect)


class ParallaxLayer:
    # a background strip that scrolls slower than the actual camera movement
    # having multiple layers move at different speeds tricks the eye into seeing depth (parallax effect)
    def __init__(self, color, speed, height_on_screen):
        self.color = color
        self.speed = speed   # how much slower this layer moves compared to true camera movement
                              # (e.g. 0.2 means it moves at only 20% of the camera's actual speed)
        self.height_on_screen = height_on_screen   # how tall this background strip is

    def draw(self, surface, camera_x):
        # figure out how far this specific layer should be shifted, based on its own speed
        shifted_x = -(camera_x * self.speed) % WIDTH
        # draw two copies side-by-side, so as one scrolls off screen, the other is already lined up
        # this creates a smooth, endless-looking scroll with no visible seams or gaps
        r1 = pygame.Rect(shifted_x - WIDTH, HEIGHT - self.height_on_screen, WIDTH, self.height_on_screen)
        r2 = pygame.Rect(shifted_x, HEIGHT - self.height_on_screen, WIDTH, self.height_on_screen)
        pygame.draw.rect(surface, self.color, r1)
        pygame.draw.rect(surface, self.color, r2)


def draw_sky_decorations(surface, camera_x, style, cloud_color, sun_color):
    # draws simple decorative shapes in the sky (sun, clouds, distant mountains) using only basic
    # pygame shapes - no image files needed. this makes the flat colored backgrounds feel less empty.
    # "style" tells us which level we're in, so colors and heights can differ slightly per level

    # a sun/moon circle, barely moves as the camera scrolls (it's meant to feel very far away)
    sun_x = 700 - (camera_x * 0.05) % 200
    pygame.draw.circle(surface, sun_color, (int(sun_x), 80), 40)

    # a handful of simple cloud shapes, each made of 3 overlapping ellipses so it looks like a puffy cloud
    # these move a bit faster than the sun, but still much slower than the actual gameplay elements
    cloud_positions = [150, 500, 850, 1200, 1550]
    for base_x in cloud_positions:
        cloud_x = (base_x - camera_x * 0.15) % (WIDTH + 400) - 200
        cloud_y = 60 if style == "jungle" else (50 if style == "ice" else 70)
        pygame.draw.ellipse(surface, cloud_color, (cloud_x, cloud_y, 90, 30))
        pygame.draw.ellipse(surface, cloud_color, (cloud_x + 25, cloud_y - 12, 70, 30))
        pygame.draw.ellipse(surface, cloud_color, (cloud_x + 50, cloud_y, 80, 28))

    # a row of simple triangle shapes acting as distant mountains or sand dunes
    # these move faster than the clouds, giving a sense of layered distance
    mountain_positions = [100, 400, 700, 1000, 1300, 1600]
    for base_x in mountain_positions:
        mountain_x = (base_x - camera_x * 0.3) % (WIDTH + 300) - 150
        if style == "jungle":
            color = (25, 70, 35)
            height = 140
        elif style == "ice":
            color = (160, 200, 230)
            height = 160
        else:  # desert
            color = (210, 160, 90)
            height = 100
        points = [(mountain_x, HEIGHT - 250), (mountain_x + 100, HEIGHT - 250 - height), (mountain_x + 200, HEIGHT - 250)]
        pygame.draw.polygon(surface, color, points)


def draw_level_door(surface, rect, solved):
    # draws a simple door shape at the level's exit: a colored panel, a frame outline, and a doorknob
    # green means the puzzle is solved and the door is open, brown means it's still locked
    color = (90, 200, 90) if solved else (110, 75, 45)
    pygame.draw.rect(surface, color, rect)
    pygame.draw.rect(surface, (50, 35, 20), rect, width=3)   # the door's frame outline
    knob_x = rect.right - 10
    knob_y = rect.y + rect.height // 2
    pygame.draw.circle(surface, (255, 215, 0), (knob_x, knob_y), 4)   # a small doorknob


def get_camera_x(player_rect, level_width):
    # works out how far everything should be shifted so the player appears centered on screen
    camera_x = player_rect.centerx - WIDTH // 2

    # don't let the camera scroll past the level's edges and show empty space beyond them
    if camera_x < 0:
        camera_x = 0
    if camera_x > level_width - WIDTH:
        camera_x = level_width - WIDTH

    return camera_x


# ======================================================
# ENEMIES
# ======================================================
class PatrolEnemy:
    # an enemy that walks back and forth between two fixed points
    # can optionally stay hidden until the player gets close (the jungle panther)
    # also reused for the desert scorpions, just without the "hidden" behavior
    def __init__(self, x, y, w, h, patrol_left, patrol_right, speed, health, color, reveal_distance=None, image=None, image_flipped=None):
        self.rect = pygame.Rect(x, y, w, h)
        self.patrol_left = patrol_left
        self.patrol_right = patrol_right
        self.speed = speed
        self.moving_right = True
        self.health = health
        self.alive = True
        self.color = color
        self.reveal_distance = reveal_distance
        self.revealed = reveal_distance is None
        # optional sprite images - if not given, this enemy just draws as a colored rectangle instead
        self.image = image
        self.image_flipped = image_flipped

    def update(self, player_rect):
        if not self.alive:
            return
        if self.reveal_distance is not None:
            distance = abs(player_rect.centerx - self.rect.centerx)
            self.revealed = distance < self.reveal_distance
        if not self.revealed:
            return
        if self.moving_right:
            self.rect.x += self.speed
            if self.rect.right >= self.patrol_right:
                self.moving_right = False
        else:
            self.rect.x -= self.speed
            if self.rect.left <= self.patrol_left:
                self.moving_right = True

    def take_hit(self):
        self.health -= 1
        if self.health <= 0:
            self.alive = False

    def draw(self, surface, camera_x):
        if not self.alive:
            return
        draw_rect = pygame.Rect(self.rect.x - camera_x, self.rect.y, self.rect.width, self.rect.height)

        # if this enemy has sprite images, use those instead of a plain rectangle
        if self.image is not None:
            # pick the flipped or normal image depending on which way it's currently walking
            image_to_draw = self.image_flipped if self.moving_right else self.image
            surface.blit(image_to_draw, draw_rect)
        else:
            pygame.draw.rect(surface, self.color, draw_rect)


class ChaseEnemy:
    # an enemy that actively walks toward the player once it notices them, and never stops chasing
    # used for the ice level's yeti
    def __init__(self, x, y, w, h, speed, health, color, chase_distance, image=None, image_flipped=None):
        self.rect = pygame.Rect(x, y, w, h)
        self.speed = speed
        self.health = health
        self.alive = True
        self.color = color
        self.chase_distance = chase_distance
        self.chasing = False
        self.facing_right = True
        self.image = image
        self.image_flipped = image_flipped

    def update(self, player_rect):
        if not self.alive:
            return
        distance = player_rect.centerx - self.rect.centerx
        if abs(distance) < self.chase_distance:
            self.chasing = True
        if self.chasing:
            self.facing_right = distance > 0
            self.rect.x += self.speed if distance > 0 else -self.speed

    def take_hit(self):
        self.health -= 1
        if self.health <= 0:
            self.alive = False

    def draw(self, surface, camera_x):
        if not self.alive:
            return
        draw_rect = pygame.Rect(self.rect.x - camera_x, self.rect.y, self.rect.width, self.rect.height)
        if self.image is not None:
            image_to_draw = self.image_flipped if self.facing_right else self.image
            # the yeti's source image has the actual character positioned a bit differently than
            # the hitbox expects, so we nudge the drawn picture up/down a little without touching
            # the real hitbox - this way collisions still work correctly, only the visual shifts
            visual_offset_y = -45
            visual_rect = pygame.Rect(draw_rect.x, draw_rect.y + visual_offset_y, draw_rect.width, draw_rect.height)
            surface.blit(image_to_draw, visual_rect)
        else:
            pygame.draw.rect(surface, self.color, draw_rect)


# ======================================================
# AI PUZZLE
# A riddle generated by the AI, used to lock the door in both the Jungle and Desert levels.
# Same mechanism reused for both, just with different flavor text describing the theme.
# ======================================================
class AIPuzzle:
    def __init__(self, x, y, theme_prompt, fallback_riddle, fallback_answer):
        self.pos = (x, y)
        self.theme_prompt = theme_prompt
        self.fallback_riddle = fallback_riddle
        self.fallback_answer = fallback_answer
        self.state = "idle"
        self.riddle = None
        self.answer = None
        self.error = None
        self.player_input = ""
        self.result_message = ""
        self.result_color = WHITE_COLOR
        self.solved = False
        self.thread = None
        self.hint_loading = False
        self.hint_text = None
        self.hint_thread = None

        # keeps track of how many times the player has typed a wrong answer for the current riddle
        self.wrong_attempts = 0
        self.max_attempts_before_choices = 5   # after this many wrong tries, switch to multiple choice

        # multiple choice mode - kicks in once the player has struggled with typing for too long
        self.choices = []          # will hold 4 answer options (1 correct, 3 wrong) once generated
        self.showing_choices = False

    def start(self):
        # begin generating a new riddle, but only if it hasn't already been solved or already loading
        if self.solved or self.state != "idle":
            return
        self.state = "loading"
        self.wrong_attempts = 0
        self.showing_choices = False
        self.thread = threading.Thread(target=self._generate)
        self.thread.start()

    def _generate(self):
        # this runs on a background thread so the game doesn't freeze while waiting for the AI
        # the prompt is written carefully to get riddles that are clever but still fair -
        # not so vague that many answers could work, and not so simple that it feels boring
        prompt = (
            f"{self.theme_prompt} "
            "Write a riddle that fits this exact theme, using simple English a casual player can understand. "
            "Make it a little clever and tricky, like a real classic riddle, but make sure the clues logically "
            "and clearly point to ONE single correct answer - don't make it so abstract or poetic that multiple "
            "different answers could reasonably fit. Avoid repeating the same riddle idea every time - be creative "
            "within the theme. "
            "Reply with ONLY valid JSON, no other text, no markdown, "
            'in this exact format: {"riddle": "the riddle text here", "answer": "a single simple word"} '
            "Keep the answer a single common lowercase word."
        )
        try:
            raw_response = ask_ollama(prompt)
            # clean up the AI's reply in case it wrapped the JSON in code fences even when told not to
            cleaned = raw_response.strip().replace("```json", "").replace("```", "").strip()
            data = json.loads(cleaned)
            self.riddle = data["riddle"]
            self.answer = data["answer"].strip().lower()
        except Exception:
            # if the AI fails for any reason, fall back to a safe, fixed riddle instead of crashing
            self.error = "(AI unavailable, using fallback puzzle)"
            self.riddle = self.fallback_riddle
            self.answer = self.fallback_answer
        self.state = "waiting_input"

    def _generate_choices(self):
        # asks the AI for 3 wrong-but-believable answers to pair with the real one
        # this way, after too many failed typed attempts, we can show 4 clickable-style options instead
        prompt = (
            f'The correct answer to this riddle is "{self.answer}". '
            "Give me 3 other simple, single words that could plausibly be wrong answers to a similar riddle, "
            "same general theme, but clearly different from the correct answer. "
            'Reply with ONLY valid JSON in this exact format: {"wrong_options": ["word1", "word2", "word3"]}'
        )
        try:
            raw_response = ask_ollama(prompt)
            cleaned = raw_response.strip().replace("```json", "").replace("```", "").strip()
            data = json.loads(cleaned)
            wrong_options = [w.strip().lower() for w in data["wrong_options"]][:3]
        except Exception:
            # if this AI call fails, still show something reasonable instead of breaking the puzzle
            wrong_options = ["shadow", "wind", "stone"]

        # mix the real answer in with the 3 wrong ones, then shuffle so the correct one
        # isn't always sitting in the same spot in the list
        self.choices = wrong_options + [self.answer]
        random.shuffle(self.choices)
        self.showing_choices = True

    def request_hint(self):
        # only allow requesting a hint while the puzzle is actively waiting for an answer
        if self.state != "waiting_input" or self.hint_loading:
            return
        self.hint_loading = True
        self.hint_thread = threading.Thread(target=self._generate_hint)
        self.hint_thread.start()

    def _generate_hint(self):
        # we tell the AI the real answer but instruct it not to say it outright, just point toward it
        prompt = (
            f'This is a riddle in a video game: "{self.riddle}" '
            f'The answer is "{self.answer}", but do NOT say the answer directly. '
            "Give a short, clear hint, one sentence, in simple English, that meaningfully narrows down the answer "
            "without being so vague it could apply to many things."
        )
        try:
            self.hint_text = ask_ollama(prompt).strip()
        except Exception:
            self.hint_text = "Think carefully about the riddle's wording."
        self.hint_loading = False

    def handle_key(self, event):
        # handles the player typing an answer, one key press at a time
        # once we've switched to multiple-choice mode, typing is ignored - number keys take over instead
        if self.state != "waiting_input" or self.showing_choices:
            return
        if event.key == pygame.K_RETURN:
            # pressing Enter checks the typed answer, ignoring case and extra spacing
            if self.player_input.strip().lower() == self.answer:
                self.result_message = "Correct! Door unlocked."
                self.result_color = CORRECT_COLOR
                self.solved = True
                self.state = "success"
            else:
                self.wrong_attempts += 1
                if self.wrong_attempts >= self.max_attempts_before_choices:
                    # too many wrong tries in a row - switch over to multiple choice instead of typing
                    self.result_message = "Still stuck? Pick from the choices below."
                    self.result_color = WRONG_COLOR
                    self._generate_choices()
                else:
                    remaining = self.max_attempts_before_choices - self.wrong_attempts
                    self.result_message = f"Wrong, try again. ({remaining} tries left before hints appear as choices)"
                    self.result_color = WRONG_COLOR
            self.player_input = ""
        elif event.key == pygame.K_BACKSPACE:
            self.player_input = self.player_input[:-1]
        else:
            # accept letters AND spaces now, since some answers are more than one word (like "a promise")
            if event.unicode.isalpha() or event.key == pygame.K_SPACE:
                self.player_input += event.unicode

    def handle_choice_click(self, chosen_word):
        # called when the player presses a number key (1-4) to pick one of the multiple choice options
        if chosen_word == self.answer:
            self.result_message = "Correct! Door unlocked."
            self.result_color = CORRECT_COLOR
            self.solved = True
            self.state = "success"
        else:
            # picking the wrong option generates a brand new riddle instead of just letting them retry -
            # this way multiple-choice mode isn't just easier, it's a real "fresh start" if truly stuck
            self.result_message = "Wrong choice - here's a new riddle."
            self.result_color = WRONG_COLOR
            self.showing_choices = False
            self.wrong_attempts = 0
            self.state = "loading"
            self.thread = threading.Thread(target=self._generate)
            self.thread.start()

    def draw(self, surface, camera_x):
        draw_x = self.pos[0] - camera_x
        draw_y = self.pos[1]

        if self.state == "idle":
            hint = font.render("Walk here and press E to start the puzzle", True, WHITE_COLOR)
            surface.blit(hint, (draw_x, draw_y))
            return
        if self.state == "loading":
            loading_text = font.render("AI is creating your puzzle...", True, LOADING_COLOR)
            surface.blit(loading_text, (draw_x, draw_y))
            return

        # the box is a bit taller when showing multiple choice, since there's more content to fit
        box_height = 260 if self.showing_choices else 190
        box_rect = pygame.Rect(draw_x - 10, draw_y - 10, 480, box_height)
        pygame.draw.rect(surface, (30, 30, 30), box_rect)

        riddle_y = draw_y
        if self.error:
            err_text = font.render(self.error, True, (255, 180, 120))
            surface.blit(err_text, (draw_x, draw_y))
            riddle_y = draw_y + 25

        lines = wrap_text(self.riddle, font, 440)
        for i, line in enumerate(lines):
            surface.blit(font.render(line, True, WHITE_COLOR), (draw_x, riddle_y + i * 25))

        content_y = riddle_y + len(lines) * 25 + 15

        if self.showing_choices:
            # draw each of the 4 answer options as its own little box, numbered 1 through 4
            self.choice_rects = []
            for i, choice in enumerate(self.choices):
                choice_rect = pygame.Rect(draw_x, content_y + i * 35, 300, 30)
                pygame.draw.rect(surface, (80, 70, 50), choice_rect)
                label = font.render(f"{i + 1}. {choice}", True, WHITE_COLOR)
                surface.blit(label, (choice_rect.x + 5, choice_rect.y + 5))
                self.choice_rects.append((choice_rect, choice))
            hint_y = content_y + len(self.choices) * 35 + 10
            hint = font.render("Press 1-4 to select your answer", True, (150, 150, 150))
            surface.blit(hint, (draw_x, hint_y))
        else:
            # normal typing mode - draw the text box where the player's answer appears as they type
            pygame.draw.rect(surface, (80, 70, 50), (draw_x, content_y, 300, 30))
            surface.blit(font.render(self.player_input, True, WHITE_COLOR), (draw_x + 5, content_y + 5))

            hint_y = content_y + 35
            if self.hint_loading:
                surface.blit(font.render("Getting hint...", True, LOADING_COLOR), (draw_x, hint_y))
            elif self.hint_text:
                hint_lines = wrap_text(f"Hint: {self.hint_text}", font, 440)
                for i, line in enumerate(hint_lines):
                    surface.blit(font.render(line, True, (180, 220, 255)), (draw_x, hint_y + i * 22))

        # the result message position shifts depending on whether choices are showing or not,
        # since the content above it takes up a different amount of space in each mode
        if self.result_message:
            msg_y = content_y + (len(self.choices) * 35 + 40 if self.showing_choices else 90)
            surface.blit(font.render(self.result_message, True, self.result_color), (draw_x, msg_y))


# ======================================================
# AI BOSS
# The final enemy of the game. Instead of following a fixed attack pattern,
# it asks the AI to choose its next move based on the player's health, distance, and reward items.
# ======================================================
class AIBoss:
    def __init__(self, x, y):
        self.rect = pygame.Rect(x, y, 80, 100)
        self.health = 10
        self.max_health = 10
        self.alive = True

        # this is the ONLY list of attacks the AI is ever allowed to choose from
        # we never let the AI invent new attacks, only pick among ones we've already built
        self.available_attacks = ["ground_slam", "charge", "sand_throw", "ice_spikes"]

        # tracks what the boss is currently doing:
        # idle = about to decide, thinking = waiting on the AI, telegraphing = warning the player,
        # attacking = the attack is actually happening, cooldown = resting before the next decision
        self.state = "idle"
        self.chosen_attack = None
        self.thinking_thread = None
        self.state_timer = 0

        self.telegraph_duration = 45   # how long the boss "warns" the player before attacking, giving reaction time
        self.attack_duration = 20      # how long the attack itself lasts
        self.cooldown_duration = 60    # how long the boss rests before deciding its next move

    def start_thinking(self, player):
        # ask the AI to pick the next attack, running this on a background thread
        # so the game doesn't freeze while waiting for the AI's response
        self.state = "thinking"
        self.state_timer = 0
        self.thinking_thread = threading.Thread(target=self._decide_attack, args=(player,))
        self.thinking_thread.start()

    def _decide_attack(self, player):
        # describe the current battle situation to the AI in plain text, so it has real info to work with
        distance = abs(player.rect.centerx - self.rect.centerx)
        situation = (
            f"Player health: {player.health}/3. Distance from boss: {distance} pixels "
            f"(close if under 150, far if over 400). "
            f"Player has grapple vine: {player.has_grapple_vine}. "
            f"Player has spike boots: {player.has_spike_boots}. "
            f"Player has sand veil cloak: {player.has_sand_veil_cloak}. "
            f"Boss health: {self.health}/{self.max_health}."
        )
        prompt = (
            f"You control a boss in a 2D platformer game. Situation: {situation} "
            f"Choose ONE attack from this exact list: {self.available_attacks}. "
            "Pick the attack that makes the most strategic sense. "
            "Reply with ONLY valid JSON in this exact format: {\"attack\": \"one_of_the_options\"}"
        )
        try:
            raw_response = ask_ollama(prompt)
            cleaned = raw_response.strip().replace("```json", "").replace("```", "").strip()
            data = json.loads(cleaned)
            chosen = data["attack"]
            # safety check: if the AI somehow returns something not in our list, pick randomly instead
            if chosen not in self.available_attacks:
                chosen = random.choice(self.available_attacks)
        except Exception:
            # if the AI call fails completely, still keep the fight going with a random pick
            chosen = random.choice(self.available_attacks)

        self.chosen_attack = chosen
        self.state = "telegraphing"
        self.state_timer = 0

    def take_hit(self):
        self.health -= 1
        if self.health <= 0:
            self.alive = False

    def update(self, player):
        if not self.alive:
            return

        # move through the boss's cycle of states, one step at a time
        if self.state == "idle":
            self.start_thinking(player)

        elif self.state == "telegraphing":
            self.state_timer += 1
            if self.state_timer >= self.telegraph_duration:
                self.state = "attacking"
                self.state_timer = 0
                self._apply_attack_damage(player)

        elif self.state == "attacking":
            self.state_timer += 1
            if self.state_timer >= self.attack_duration:
                self.state = "cooldown"
                self.state_timer = 0

        elif self.state == "cooldown":
            self.state_timer += 1
            if self.state_timer >= self.cooldown_duration:
                self.state = "idle"

    def _apply_attack_damage(self, player):
        # each attack type can be avoided in a different way, tied to the 3 reward items
        distance = abs(player.rect.centerx - self.rect.centerx)

        if self.chosen_attack == "ground_slam":
            if distance < 150 and player.on_ground:
                player.take_damage(1)

        elif self.chosen_attack == "charge":
            if distance < 400:
                player.take_damage(1)

        elif self.chosen_attack == "sand_throw":
            if not player.has_sand_veil_cloak:
                player.take_damage(1)

        elif self.chosen_attack == "ice_spikes":
            if not player.has_spike_boots:
                player.take_damage(1)

    def draw(self, surface):
        if not self.alive:
            return

        surface.blit(boss_image, self.rect)

        # health bar above the boss
        bar_width = 200
        bar_x = self.rect.centerx - bar_width // 2
        bar_y = self.rect.top - 30
        pygame.draw.rect(surface, (80, 20, 80), (bar_x, bar_y, bar_width, 15))
        ratio = self.health / self.max_health
        pygame.draw.rect(surface, (255, 60, 60), (bar_x, bar_y, int(bar_width * ratio), 15))

        if self.state == "thinking":
            surface.blit(font.render("Boss is thinking...", True, LOADING_COLOR), (self.rect.x - 20, self.rect.top - 55))
        elif self.state == "telegraphing":
            surface.blit(font.render(f"Incoming: {self.chosen_attack}!", True, (255, 80, 80)), (self.rect.x - 20, self.rect.top - 55))
        elif self.state == "attacking":
            surface.blit(font.render(f"{self.chosen_attack}!", True, (255, 255, 0)), (self.rect.x - 20, self.rect.top - 55))

            # draw a simple flying effect toward the player, matching whichever attack is currently active
            # "progress" goes from 0 to 1 across the attack's duration, so the effect visibly travels
            progress = self.state_timer / self.attack_duration
            travel_x = self.rect.left - int(progress * 300)

            if self.chosen_attack == "ground_slam":
                # an expanding ring on the ground, like a shockwave spreading outward
                pygame.draw.circle(surface, (200, 100, 40), (self.rect.centerx, self.rect.bottom), int(10 + progress * 60), width=4)
            elif self.chosen_attack == "charge":
                # a fast streak line showing the boss rushing forward
                pygame.draw.line(surface, (255, 255, 255), (self.rect.left, self.rect.centery), (travel_x, self.rect.centery), 6)
            elif self.chosen_attack == "sand_throw":
                # a small ball of sand flying toward the player
                pygame.draw.circle(surface, (220, 180, 100), (travel_x, self.rect.centery), 12)
            elif self.chosen_attack == "ice_spikes":
                # a spike shooting up from the ground, traveling toward the player
                spike_x = self.rect.left - int(progress * 250)
                pygame.draw.polygon(surface, (150, 220, 255), [(spike_x, self.rect.bottom), (spike_x + 10, self.rect.bottom - 30), (spike_x + 20, self.rect.bottom)])


# ======================================================
# LEVEL SETUP
# All the level layouts, hazards, enemies, coins, and puzzles are built once here,
# before the game loop starts, then reused throughout the game.
# ======================================================
JUNGLE_WIDTH = 3200
ICE_WIDTH = 3400
DESERT_WIDTH = 3400
LEVEL_HEIGHT = 600
ground_y = LEVEL_HEIGHT - 50   # the y-position where the ground sits in every level

# ---- JUNGLE LEVEL ----
# the ground is built from separate short sections instead of one giant strip
# the gaps between these sections act as pits the player can fall into
jungle_ground = [Platform(s, ground_y, e - s, 50, color=(80, 60, 40)) for s, e in
                  [(0, 380), (460, 900), (1000, 1450), (1550, 2050), (2150, 3200)]]

jungle_platforms = jungle_ground + [
    BreakablePlatform(500, 400, 140, 20, (140, 200, 90), (200, 160, 80)),   # a vine, breaks if stood on too long
    Platform(750, 460, 140, 20),                                             # a regular safe platform
    BreakablePlatform(1050, 380, 140, 20, (140, 200, 90), (200, 160, 80)),
    Platform(1300, 450, 140, 20),
    BreakablePlatform(1600, 400, 140, 20, (140, 200, 90), (200, 160, 80)),
    Platform(1900, 350, 140, 20),
    BreakablePlatform(2200, 450, 140, 20, (140, 200, 90), (200, 160, 80)),
    Platform(2500, 400, 140, 20),
    Platform(2600, 560, 500, 20),   # this platform holds the secret bonus coin area below the main path
]

# one panther enemy that stays hidden (invisible-ish) until the player walks within 220 pixels of it
jungle_enemies = [PatrolEnemy(1150, ground_y - 40, 50, 40, 1000, 1450, 2, 2, (40, 40, 40), reveal_distance=220,
                                image=panther_image, image_flipped=panther_image_flipped)]

# coins placed along the main path, plus 5 extra bonus coins hidden in the secret area below
jungle_coins = [Coin(x, y) for x, y in [(300, 430), (340, 430), (380, 430), (800, 420), (840, 420),
                                          (1350, 410), (1390, 410), (1950, 310), (1990, 310), (2550, 360),
                                          (2650, 520), (2700, 520), (2750, 520), (2800, 520), (2850, 520)]]

jungle_checkpoints = [Checkpoint(1500, ground_y - 60)]

# a tall solid door that blocks the path forward until the puzzle is solved
# this stays invisible now - we draw a proper door shape at the exit instead, see draw_level_door
jungle_door = pygame.Rect(2950, ground_y - 200, 5, 200)

# the AI riddle puzzle for this level, with a jungle-themed prompt and a safe backup riddle
jungle_puzzle = AIPuzzle(2700, ground_y - 250,
    "Create one short riddle for a jungle-themed video game puzzle door.",
    "I have leaves but I am not a tree, I let you climb but might break free. What am I?", "vine")

jungle_exit = pygame.Rect(3120, ground_y - 80, 40, 80)   # reaching this box moves the player to the Ice level

# two background layers that scroll at different speeds to create a fake sense of depth
jungle_bg = [ParallaxLayer((40, 80, 50), 0.2, 320), ParallaxLayer((30, 100, 40), 0.5, 200)]

# ---- ICE LEVEL ----
ice_ground = [Platform(s, ground_y, e - s, 50, is_ice=True, color=(90, 140, 180), texture="ice") for s, e in
              [(0, 500), (500, 900), (1000, 1800), (1800, 2400), (2500, 3400)]]

ice_platforms = ice_ground + [
    Platform(600, 430, 120, 20, is_ice=True, color=(70, 120, 165), texture="ice"),
    BreakablePlatform(950, 380, 100, 20, (120, 200, 255), (255, 190, 90), is_ice=True),
    Platform(1200, 420, 120, 20, is_ice=True, color=(70, 120, 165), texture="ice"),
    BreakablePlatform(1500, 350, 100, 20, (120, 200, 255), (255, 190, 90), is_ice=True),
    Platform(1900, 400, 120, 20, is_ice=True, color=(70, 120, 165), texture="ice"),
    BreakablePlatform(2200, 450, 100, 20, (120, 200, 255), (255, 190, 90), is_ice=True),
]

# one yeti enemy that starts chasing once the player is within 400 pixels, and never stops
ice_enemies = [ChaseEnemy(700, ground_y - 60, 55, 60, 2.3, 3, (240, 240, 245), 400,
                            image=yeti_image, image_flipped=yeti_image_flipped)]

ice_coins = [Coin(x, y) for x, y in [(300, 430), (340, 430), (650, 400), (690, 400),
                                       (1250, 390), (1290, 390), (1950, 370), (1990, 370)]]

ice_checkpoints = [Checkpoint(1600, ground_y - 60)]


class SlidingBlock:
    # a pushable block used in the Sokoban-style ice puzzle
    def __init__(self, x, y):
        self.rect = pygame.Rect(x, y, 40, 40)

    def on_target(self, targets):
        # checks if this block is currently sitting exactly on top of any of the goal spots
        return any(self.rect.colliderect(t) for t in targets)


class BlockPuzzle:
    # manages a set of sliding blocks and the target spots they need to be pushed onto
    def __init__(self, blocks, targets, walls):
        self.blocks, self.targets, self.walls = blocks, targets, walls
        self.solved = False

    def try_push(self, player, dx):
        # dx tells us which way the player is currently walking: -1 for left, 1 for right, 0 for standing still
        if dx == 0:
            return

        # imagine where the player's box would be if they moved one more small step in that direction
        push_rect = player.rect.copy()
        push_rect.x += dx * 5

        for block in self.blocks:
            # if the player's next position would touch this block, try to push it
            if push_rect.colliderect(block.rect):
                new_rect = block.rect.copy()
                new_rect.x += dx * 5   # imagine where the block would end up if pushed

                # a block cannot be pushed into a wall, or into another block that's in the way
                blocked = any(new_rect.colliderect(w) for w in self.walls) or \
                          any(new_rect.colliderect(o.rect) for o in self.blocks if o is not block)

                if not blocked:
                    block.rect.x += dx * 5   # the push is allowed, actually move the block
                else:
                    # the block can't move, so stop the player from walking through it either
                    if dx > 0:
                        player.rect.right = block.rect.left
                    else:
                        player.rect.left = block.rect.right
                    player.vel_x = 0

    def check_solved(self):
        # the puzzle counts as solved only once every single block is sitting on a target
        self.solved = all(b.on_target(self.targets) for b in self.blocks)

    def draw(self, surface, camera_x):
        # draw the outline of each target spot, so the player can see where blocks need to go
        for t in self.targets:
            draw_t = pygame.Rect(t.x - camera_x, t.y, t.width, t.height)
            pygame.draw.rect(surface, WHITE_COLOR, draw_t, width=3)

        # draw each block, turning green once it's correctly sitting on a target
        for block in self.blocks:
            color = (100, 220, 130) if block.on_target(self.targets) else (150, 180, 210)
            draw_b = pygame.Rect(block.rect.x - camera_x, block.rect.y, block.rect.width, block.rect.height)
            pygame.draw.rect(surface, color, draw_b)


# walls that keep the sliding blocks contained inside the puzzle area
ice_puzzle_walls = [pygame.Rect(2500, ground_y - 200, 20, 200), pygame.Rect(2980, ground_y - 200, 20, 200),
                     pygame.Rect(2500, ground_y, 500, 50)]

ice_puzzle = BlockPuzzle(
    blocks=[SlidingBlock(2650, ground_y - 40), SlidingBlock(2800, ground_y - 40)],
    targets=[pygame.Rect(2600, ground_y - 40, 40, 40), pygame.Rect(2900, ground_y - 40, 40, 40)],
    walls=ice_puzzle_walls,
)

ice_door = pygame.Rect(3050, ground_y - 200, 5, 200)
ice_reward = RewardItem(3080, ground_y - 60, (255, 180, 60), image=boots_image)   # the Spike Boots reward for this level
ice_exit = pygame.Rect(3300, ground_y - 80, 40, 80)
ice_bg = [ParallaxLayer((220, 240, 250), 0.2, 320), ParallaxLayer((190, 220, 240), 0.5, 200)]

# ---- DESERT LEVEL ----
# the desert ground is one single solid strip (no pits) - the hazard here is quicksand ON the ground, not gaps
desert_ground = [Platform(0, ground_y, DESERT_WIDTH, 50, color=(220, 180, 110), texture="sand")]

desert_platforms = desert_ground + [
    Platform(600, 430, 120, 20, color=(200, 160, 100), texture="sand"),
    Platform(1000, 400, 120, 20, color=(200, 160, 100), texture="sand"),
    Platform(1500, 420, 120, 20, color=(200, 160, 100), texture="sand"),
    Platform(2000, 380, 120, 20, color=(200, 160, 100), texture="sand"),
]

# three patches of quicksand placed along the ground the player walks across
desert_quicksand = [QuicksandZone(750, ground_y, 200, 50), QuicksandZone(1650, ground_y, 250, 50),
                     QuicksandZone(2400, ground_y, 200, 50)]

# a swarm of small, weak scorpions instead of one strong enemy - danger comes from being surrounded
desert_enemies = [PatrolEnemy(1050, ground_y - 25, 30, 25, 950, 1300, 1.5, 1, (120, 60, 40),
                                image=scorpion_image, image_flipped=scorpion_image_flipped),
                  PatrolEnemy(1150, ground_y - 25, 30, 25, 950, 1300, 1.5, 1, (120, 60, 40),
                                image=scorpion_image, image_flipped=scorpion_image_flipped),
                  PatrolEnemy(2600, ground_y - 25, 30, 25, 2500, 2900, 1.5, 1, (120, 60, 40),
                                image=scorpion_image, image_flipped=scorpion_image_flipped)]

desert_coins = [Coin(x, y) for x, y in [(300, 530), (340, 530), (650, 400), (1050, 370), (1550, 390), (2050, 350)]]

desert_checkpoints = [Checkpoint(1700, ground_y - 60)]

desert_puzzle = AIPuzzle(2750, ground_y - 250,
    "Create one short riddle for a desert temple hieroglyph-themed video game puzzle door.",
    "I bring danger from beneath the sand, always following your step. What am I?", "scorpion")

desert_door = pygame.Rect(3050, ground_y - 200, 5, 200)
desert_reward = RewardItem(3080, ground_y - 60, (200, 100, 255), image=cloak_image)  # the Sand Veil Cloak reward for this level
desert_exit = pygame.Rect(3300, ground_y - 80, 40, 80)
desert_bg = [ParallaxLayer((245, 210, 150), 0.2, 320), ParallaxLayer((235, 195, 130), 0.5, 200)]

# these two mark where the sandstorm used to be limited to a middle section - now unused since the
# sandstorm covers the whole level, kept here only in case we ever want to bring back a limited zone
SANDSTORM_START, SANDSTORM_END, VISIBILITY_RADIUS = 1300, 2300, 220

# ---- BOSS ----
# create the boss object now, it gets reset (health refilled, position reset) once the player reaches it
boss = AIBoss(650, ground_y - 100)

# ======================================================
# GAME START
# ======================================================
player = Player(100, 100)

# tracks which "screen" or level is currently active
# possible values: jungle, ice, desert, boss, gameover, win
game_state = "jungle"

# where the player respawns if they die, updated whenever a checkpoint is touched or a new level starts
SPAWN_POINT = [100, 100]

# ======================================================
# MAIN GAME LOOP
# this block of code repeats over and over, roughly 60 times per second (once per frame),
# for as long as the game window is open
# ======================================================
running = True
while running:

    # ---- STEP 1: handle input events (key presses, closing the window) ----
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False   # the player clicked the window's close button

        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                running = False   # Esc always quits, no matter what screen we're on

            # each game_state has its own set of key actions that make sense for that screen
            if game_state == "jungle":
                if event.key == pygame.K_SPACE:
                    player.jump()
                if event.key == pygame.K_f:
                    player.punch()
                if event.key == pygame.K_e:
                    # only actually start the puzzle if the player is standing close enough to it
                    if abs(player.rect.centerx - jungle_puzzle.pos[0]) < 300:
                        jungle_puzzle.start()
                if event.key == pygame.K_h:
                    jungle_puzzle.request_hint()
                # if the puzzle is showing multiple choice, number keys 1-4 pick an answer instead of typing
                if jungle_puzzle.showing_choices:
                    for i, key_const in enumerate([pygame.K_1, pygame.K_2, pygame.K_3, pygame.K_4]):
                        if event.key == key_const and i < len(jungle_puzzle.choices):
                            jungle_puzzle.handle_choice_click(jungle_puzzle.choices[i])
                else:
                    jungle_puzzle.handle_key(event)

            elif game_state == "ice":
                if event.key == pygame.K_SPACE:
                    player.jump()
                if event.key == pygame.K_f:
                    player.punch()

            elif game_state == "desert":
                if event.key == pygame.K_SPACE:
                    player.jump()
                if event.key == pygame.K_f:
                    player.punch()
                if event.key == pygame.K_e:
                    if abs(player.rect.centerx - desert_puzzle.pos[0]) < 300:
                        desert_puzzle.start()
                if event.key == pygame.K_h:
                    desert_puzzle.request_hint()
                if desert_puzzle.showing_choices:
                    for i, key_const in enumerate([pygame.K_1, pygame.K_2, pygame.K_3, pygame.K_4]):
                        if event.key == key_const and i < len(desert_puzzle.choices):
                            desert_puzzle.handle_choice_click(desert_puzzle.choices[i])
                else:
                    desert_puzzle.handle_key(event)

            elif game_state == "boss":
                if event.key == pygame.K_SPACE:
                    player.jump()
                if event.key == pygame.K_f:
                    player.punch()

    # keys currently being held down right now, checked every frame for smooth continuous movement
    keys = pygame.key.get_pressed()

    # ================= JUNGLE LEVEL =================
    if game_state == "jungle":
        # ---- update the player's movement and status ----
        player.handle_input(keys)
        player.apply_gravity()
        check_platform_collisions(player, jungle_platforms)
        player.update_jump_timers()
        player.try_consume_jump()
        player.clamp_to_level(JUNGLE_WIDTH)
        player.check_fall_death(LEVEL_HEIGHT)
        player.update_timers()

        # ---- check if the current punch is hitting any enemy ----
        punch_rect = player.get_punch_hitbox()
        if punch_rect:
            for e in jungle_enemies:
                if e.alive and punch_rect.colliderect(e.rect):
                    e.take_hit()

        # ---- update enemies, and check if any of them are touching the player ----
        for e in jungle_enemies:
            e.update(player.rect)
            if e.alive and e.revealed and player.rect.colliderect(e.rect):
                player.take_damage()

        # ---- collect any coins the player is currently touching ----
        for c in jungle_coins:
            if not c.collected and player.rect.colliderect(c.rect):
                c.collected = True
                player.coins += 1

        # ---- activate checkpoints on touch, remembering this spot as the new respawn location ----
        for cp in jungle_checkpoints:
            if not cp.activated and player.rect.colliderect(cp.rect):
                cp.activated = True
                SPAWN_POINT[0], SPAWN_POINT[1] = cp.rect.x, cp.rect.y

        # ---- block the player at the door until the puzzle has been solved ----
        door_open = jungle_puzzle.solved
        if not door_open and player.rect.colliderect(jungle_door):
            # push the player back out on whichever side they touched the door from
            if player.rect.centerx < jungle_door.centerx:
                player.rect.right = jungle_door.left
            else:
                player.rect.left = jungle_door.right

        # ---- reaching the exit moves the player on to the next level ----
        if player.rect.colliderect(jungle_exit):
            game_state = "ice"
            player.respawn(100, 100)
            SPAWN_POINT[0], SPAWN_POINT[1] = 100, 100

        # ---- if the player died (fell into a pit or ran out of health), send them back to spawn ----
        if not player.alive:
            player.respawn(SPAWN_POINT[0], SPAWN_POINT[1])

        # ---- let breakable platforms count their crack timers forward ----
        for p in jungle_platforms:
            p.update()

        # ---- DRAWING: everything the player actually sees this frame ----
        camera_x = get_camera_x(player.rect, JUNGLE_WIDTH)
        screen.fill((60, 110, 60))   # clear the screen with the jungle sky color first

        for layer in jungle_bg:
            layer.draw(screen, camera_x)
        draw_sky_decorations(screen, camera_x, "jungle", cloud_color=(255, 255, 255), sun_color=(255, 230, 150))
        for p in jungle_platforms:
            p.draw(screen, camera_x)
        for c in jungle_coins:
            c.draw(screen, camera_x)
        for cp in jungle_checkpoints:
            cp.draw(screen, camera_x)

        jungle_puzzle.draw(screen, camera_x)

        # the invisible blocking door (jungle_door) still exists purely for collision checking above -
        # we no longer draw it separately. instead, the exit itself now visually LOOKS like a door,
        # showing locked/brown or open/green depending on whether the puzzle has been solved
        exit_draw_rect = pygame.Rect(jungle_exit.x - camera_x, jungle_exit.y, jungle_exit.width, jungle_exit.height)
        draw_level_door(screen, exit_draw_rect, jungle_puzzle.solved)

        for e in jungle_enemies:
            e.draw(screen, camera_x)

        player.draw(screen, camera_x)

    # ================= ICE LEVEL =================
    elif game_state == "ice":
        player.handle_input(keys, ice_friction=True)
        player.apply_friction()
        player.apply_gravity()
        check_platform_collisions(player, ice_platforms)
        player.update_jump_timers()
        player.try_consume_jump()
        player.clamp_to_level(ICE_WIDTH)
        player.check_fall_death(LEVEL_HEIGHT)
        player.update_timers()

        # figure out which way the player is currently trying to walk, needed for pushing blocks
        move_dx = -1 if keys[pygame.K_LEFT] else (1 if keys[pygame.K_RIGHT] else 0)
        ice_puzzle.try_push(player, move_dx)
        ice_puzzle.check_solved()

        punch_rect = player.get_punch_hitbox()
        if punch_rect:
            for e in ice_enemies:
                if e.alive and punch_rect.colliderect(e.rect):
                    e.take_hit()
        for e in ice_enemies:
            e.update(player.rect)
            if e.alive and player.rect.colliderect(e.rect):
                player.take_damage()

        for c in ice_coins:
            if not c.collected and player.rect.colliderect(c.rect):
                c.collected = True
                player.coins += 1
        for cp in ice_checkpoints:
            if not cp.activated and player.rect.colliderect(cp.rect):
                cp.activated = True
                SPAWN_POINT[0], SPAWN_POINT[1] = cp.rect.x, cp.rect.y

        # picking up the Spike Boots means ice will no longer make the player slide, for the rest of the game
        if not ice_reward.collected and player.rect.colliderect(ice_reward.rect):
            ice_reward.collected = True
            player.has_spike_boots = True

        if not ice_puzzle.solved and player.rect.colliderect(ice_door):
            if player.rect.centerx < ice_door.centerx:
                player.rect.right = ice_door.left
            else:
                player.rect.left = ice_door.right
            player.vel_x = 0

        if player.rect.colliderect(ice_exit):
            game_state = "desert"
            player.respawn(100, 100)
            SPAWN_POINT[0], SPAWN_POINT[1] = 100, 100

        if not player.alive:
            player.respawn(SPAWN_POINT[0], SPAWN_POINT[1])

        camera_x = get_camera_x(player.rect, ICE_WIDTH)
        screen.fill((200, 230, 250))

        for layer in ice_bg:
            layer.draw(screen, camera_x)
        draw_sky_decorations(screen, camera_x, "ice", cloud_color=(255, 255, 255), sun_color=(255, 255, 220))
        for p in ice_platforms:
            p.update()   # ice platforms also need to update their break timers
            p.draw(screen, camera_x)
        for c in ice_coins:
            c.draw(screen, camera_x)
        for cp in ice_checkpoints:
            cp.draw(screen, camera_x)

        ice_puzzle.draw(screen, camera_x)

        ice_reward.draw(screen, camera_x)
        # same idea as the jungle level - the exit itself is drawn as a proper door shape now
        exit_draw_rect = pygame.Rect(ice_exit.x - camera_x, ice_exit.y, ice_exit.width, ice_exit.height)
        draw_level_door(screen, exit_draw_rect, ice_puzzle.solved)

        for e in ice_enemies:
            e.draw(screen, camera_x)

        player.draw(screen, camera_x)

    # ================= DESERT LEVEL =================
    elif game_state == "desert":
        player.handle_input(keys, quicksand_slow=True)
        player.apply_gravity()
        check_platform_collisions(player, desert_platforms)
        check_quicksand(player, desert_quicksand)
        player.update_jump_timers()
        player.try_consume_jump()
        player.clamp_to_level(DESERT_WIDTH)
        player.check_fall_death(LEVEL_HEIGHT)
        player.update_timers()

        punch_rect = player.get_punch_hitbox()
        if punch_rect:
            for e in desert_enemies:
                if e.alive and punch_rect.colliderect(e.rect):
                    e.take_hit()
        for e in desert_enemies:
            e.update(player.rect)
            if e.alive and player.rect.colliderect(e.rect):
                player.take_damage()

        for c in desert_coins:
            if not c.collected and player.rect.colliderect(c.rect):
                c.collected = True
                player.coins += 1
        for cp in desert_checkpoints:
            if not cp.activated and player.rect.colliderect(cp.rect):
                cp.activated = True
                SPAWN_POINT[0], SPAWN_POINT[1] = cp.rect.x, cp.rect.y

        # picking up the Sand Veil Cloak removes both quicksand slowdown and the sandstorm fog effect
        if not desert_reward.collected and player.rect.colliderect(desert_reward.rect):
            desert_reward.collected = True
            player.has_sand_veil_cloak = True

        if not desert_puzzle.solved and player.rect.colliderect(desert_door):
            if player.rect.centerx < desert_door.centerx:
                player.rect.right = desert_door.left
            else:
                player.rect.left = desert_door.right

        # reaching the exit moves the player into the boss fight, and fully resets the boss for this attempt
        if player.rect.colliderect(desert_exit):
            game_state = "boss"
            player.respawn(150, 100)
            boss.rect.x, boss.rect.y = 650, ground_y - 100
            boss.health = boss.max_health
            boss.alive = True
            boss.state = "idle"

        if not player.alive:
            player.respawn(SPAWN_POINT[0], SPAWN_POINT[1])

        camera_x = get_camera_x(player.rect, DESERT_WIDTH)
        screen.fill((250, 220, 150))

        for layer in desert_bg:
            layer.draw(screen, camera_x)
        draw_sky_decorations(screen, camera_x, "desert", cloud_color=(255, 245, 220), sun_color=(255, 200, 100))
        for p in desert_platforms:
            p.draw(screen, camera_x)
        for z in desert_quicksand:
            z.draw(screen, camera_x)
        for c in desert_coins:
            c.draw(screen, camera_x)
        for cp in desert_checkpoints:
            cp.draw(screen, camera_x)

        desert_puzzle.draw(screen, camera_x)

        desert_reward.draw(screen, camera_x)
        exit_draw_rect = pygame.Rect(desert_exit.x - camera_x, desert_exit.y, desert_exit.width, desert_exit.height)
        draw_level_door(screen, exit_draw_rect, desert_puzzle.solved)

        for e in desert_enemies:
            e.draw(screen, camera_x)

        player.draw(screen, camera_x)

        # ---- sandstorm visual effect ----
        # darkens the whole screen with a sand-colored overlay, except for a clear circle around the player
        # the fog now covers the entire desert level (not just a small section) so it's a real hazard
        # throughout the level, but it turns off while the puzzle is open so the player can actually read it
        puzzle_active = desert_puzzle.state != "idle"
        if not player.has_sand_veil_cloak and not puzzle_active:
            fog = pygame.Surface((WIDTH, HEIGHT))
            fog.fill((230, 200, 140))
            # draw a black circle around the player's screen position - this circle will become see-through
            pygame.draw.circle(fog, (0, 0, 0), (player.rect.centerx - camera_x, player.rect.centery), VISIBILITY_RADIUS)
            fog.set_colorkey((0, 0, 0))   # tells pygame "treat pure black as invisible" on this surface
            screen.blit(fog, (0, 0))      # draw this fog layer over everything else already drawn this frame

    # ================= BOSS FIGHT =================
    elif game_state == "boss":
        player.handle_input(keys)
        # keep the player inside the boss arena's left and right edges
        player.rect.left = max(0, player.rect.left)
        player.rect.right = min(WIDTH, player.rect.right)
        player.apply_gravity()

        # the boss arena uses one simple flat ground check instead of the platform system used in levels
        if player.rect.bottom >= ground_y:
            player.rect.bottom = ground_y
            player.vel_y = 0
            player.on_ground = True
        else:
            player.on_ground = False   # needed so jump timers below correctly know we're airborne

        # the boss fight was missing these two calls before, which is why jumping never actually worked here -
        # arming a jump (in player.jump()) only sets a timer, this is what actually triggers the jump itself
        player.update_jump_timers()
        player.try_consume_jump()
        player.update_timers()

        boss.update(player)

        punch_rect = player.get_punch_hitbox()
        if punch_rect and boss.alive and punch_rect.colliderect(boss.rect):
            boss.take_hit()

        # check the win/lose conditions for the fight
        if not player.alive:
            game_state = "gameover"
        if not boss.alive:
            game_state = "win"

        screen.fill((40, 30, 50))
        pygame.draw.rect(screen, (70, 60, 80), (0, ground_y, WIDTH, HEIGHT - ground_y))   # the arena floor
        boss.draw(screen)
        player.draw(screen)

    # ================= END SCREENS =================
    elif game_state == "gameover":
        screen.fill((20, 10, 10))
        msg = hud_font.render("GAME OVER - Press ESC to quit", True, (255, 60, 60))
        screen.blit(msg, (WIDTH // 2 - 160, HEIGHT // 2))

    elif game_state == "win":
        screen.fill((10, 20, 10))
        msg = hud_font.render("VICTORY! You beat the game!", True, (100, 255, 100))
        screen.blit(msg, (WIDTH // 2 - 160, HEIGHT // 2))

    # ---- HUD (coins and health counters), only shown during actual gameplay, not on end screens ----
    if game_state in ("jungle", "ice", "desert", "boss"):
        # the desert level uses black text since its background is light, every other screen uses white
        screen.blit(hud_font.render(f"Coins: {player.coins}", True, (0, 0, 0) if game_state == "desert" else WHITE_COLOR), (10, 10))
        screen.blit(hud_font.render(f"Health: {player.health}", True, (0, 0, 0) if game_state == "desert" else WHITE_COLOR), (10, 35))

    # ---- STEP 2: show everything we just drew, then pause briefly to keep a steady frame rate ----
    pygame.display.flip()
    clock.tick(FPS)

# once the loop ends (player quit), shut pygame down cleanly
pygame.quit()
sys.exit()