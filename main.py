import pygame
import sys
import requests
import threading
import json
import random

pygame.init()

WIDTH, HEIGHT = 900, 600
screen = pygame.display.set_mode((WIDTH, HEIGHT))
pygame.display.set_caption("My Platformer - Full Game")

clock = pygame.time.Clock()
FPS = 60

GRAVITY = 0.8
JUMP_STRENGTH = -15
PLAYER_SPEED = 5
PUNCH_RANGE = 60
PUNCH_DURATION = 15
PUNCH_COOLDOWN = 25
DEATH_Y_OFFSET = 300

WHITE_COLOR = (255, 255, 255)
LOADING_COLOR = (200, 180, 60)
CORRECT_COLOR = (100, 255, 100)
WRONG_COLOR = (255, 100, 100)

OLLAMA_URL = "http://localhost:11434/api/generate"


def ask_ollama(prompt, model="llama3.2"):
    response = requests.post(OLLAMA_URL, json={
        "model": model,
        "prompt": prompt,
        "stream": False
    })
    data = response.json()
    return data["response"]


def wrap_text(text, font, max_width):
    words = text.split(" ")
    lines = []
    current_line = ""
    for word in words:
        test_line = current_line + word + " "
        if font.size(test_line)[0] < max_width:
            current_line = test_line
        else:
            lines.append(current_line)
            current_line = word + " "
    lines.append(current_line)
    return lines


font = pygame.font.SysFont(None, 24)
hud_font = pygame.font.SysFont(None, 28)


class Player:
    def __init__(self, x, y):
        self.rect = pygame.Rect(x, y, 50, 50)
        self.vel_x = 0
        self.vel_y = 0
        self.on_ground = False
        self.on_ice = False
        self.in_quicksand = False
        self.alive = True
        self.health = 3
        self.facing_right = True
        self.punch_timer = 0
        self.punch_cooldown_timer = 0
        self.invincible_timer = 0
        self.coins = 0
        self.coyote_timer = 0
        self.jump_buffer_timer = 0
        self.has_grapple_vine = False
        self.has_spike_boots = False
        self.has_sand_veil_cloak = False

    def handle_input(self, keys, ice_friction=False, quicksand_slow=False):
        speed = PLAYER_SPEED
        if quicksand_slow and self.in_quicksand and not self.has_sand_veil_cloak:
            speed = PLAYER_SPEED * 0.4

        if ice_friction:
            if keys[pygame.K_LEFT]:
                self.vel_x -= 1.2
                self.facing_right = False
            if keys[pygame.K_RIGHT]:
                self.vel_x += 1.2
                self.facing_right = True
            if self.vel_x > PLAYER_SPEED:
                self.vel_x = PLAYER_SPEED
            if self.vel_x < -PLAYER_SPEED:
                self.vel_x = -PLAYER_SPEED
        else:
            if keys[pygame.K_LEFT]:
                self.rect.x -= speed
                self.facing_right = False
            if keys[pygame.K_RIGHT]:
                self.rect.x += speed
                self.facing_right = True

    def apply_friction(self):
        if not self.on_ground:
            friction = 0.98   # almost no air resistance, keeps your momentum while jumping
        elif self.has_spike_boots:
            friction = 0.6
        else:
            friction = 0.92 if self.on_ice else 0.6
        self.vel_x *= friction
        if abs(self.vel_x) < 0.1:
            self.vel_x = 0
        self.rect.x += int(self.vel_x)

    def jump(self, weak=False):
        # instead of jumping immediately, we just "remember" that the player
        # wants to jump for a few frames - this is called jump buffering
        self.jump_buffer_timer = 8
        self.jump_weak = weak

    def update_jump_timers(self):
        # coyote time: keep allowing a jump for a few frames after leaving the ground
        if self.on_ground:
            self.coyote_timer = 8
        elif self.coyote_timer > 0:
            self.coyote_timer -= 1
        if self.jump_buffer_timer > 0:
            self.jump_buffer_timer -= 1

    def try_consume_jump(self):
        # only actually jump if both a recent jump press AND recent ground contact exist
        if self.coyote_timer > 0 and self.jump_buffer_timer > 0:
            weak = getattr(self, "jump_weak", False)
            self.vel_y = JUMP_STRENGTH * (0.6 if weak else 1)
            self.coyote_timer = 0
            self.jump_buffer_timer = 0
            self.on_ground = False
            
    def punch(self):
        if self.punch_cooldown_timer <= 0:
            self.punch_timer = PUNCH_DURATION
            self.punch_cooldown_timer = PUNCH_COOLDOWN

    def get_punch_hitbox(self):
        if self.punch_timer <= 0:
            return None
        if self.facing_right:
            return pygame.Rect(self.rect.right, self.rect.y, PUNCH_RANGE, self.rect.height)
        return pygame.Rect(self.rect.left - PUNCH_RANGE, self.rect.y, PUNCH_RANGE, self.rect.height)

    def take_damage(self, amount=1):
        if self.invincible_timer <= 0:
            self.health -= amount
            self.invincible_timer = 60
            if self.health <= 0:
                self.alive = False

    def update_timers(self):
        if self.punch_timer > 0:
            self.punch_timer -= 1
        if self.punch_cooldown_timer > 0:
            self.punch_cooldown_timer -= 1
        if self.invincible_timer > 0:
            self.invincible_timer -= 1

    def apply_gravity(self):
        self.vel_y += GRAVITY
        self.rect.y += int(self.vel_y)

    def check_fall_death(self, level_height):
        if self.rect.top > level_height + DEATH_Y_OFFSET:
            self.alive = False

    def clamp_to_level(self, level_width):
        if self.rect.left < 0:
            self.rect.left = 0
            self.vel_x = 0
        if self.rect.right > level_width:
            self.rect.right = level_width
            self.vel_x = 0

    def respawn(self, x, y, reset_health=True):
        self.rect.x = x
        self.rect.y = y
        self.vel_x = 0
        self.vel_y = 0
        self.alive = True
        if reset_health:
            self.health = 3

    def draw(self, surface, camera_x=0):
        draw_rect = pygame.Rect(self.rect.x - camera_x, self.rect.y, self.rect.width, self.rect.height)
        if self.invincible_timer <= 0 or self.invincible_timer % 10 < 5:
            pygame.draw.rect(surface, (200, 50, 50), draw_rect)
        punch_rect = self.get_punch_hitbox()
        if punch_rect:
            draw_punch = pygame.Rect(punch_rect.x - camera_x, punch_rect.y, punch_rect.width, punch_rect.height)
            pygame.draw.rect(surface, (255, 220, 100), draw_punch)


class Platform:
    def __init__(self, x, y, w, h, is_ice=False, color=(100, 140, 60)):
        self.rect = pygame.Rect(x, y, w, h)
        self.is_vine = False
        self.is_thin_ice = False
        self.is_ice = is_ice
        self.color = color

    def update(self):
        pass

    def draw(self, surface, camera_x):
        draw_rect = pygame.Rect(self.rect.x - camera_x, self.rect.y, self.rect.width, self.rect.height)
        pygame.draw.rect(surface, self.color, draw_rect)


class BreakablePlatform:
    def __init__(self, x, y, w, h, normal_color, breaking_color, is_ice=False):
        self.rect = pygame.Rect(x, y, w, h)
        self.is_vine = True
        self.is_thin_ice = True
        self.is_ice = is_ice
        self.normal_color = normal_color
        self.breaking_color = breaking_color
        self.being_stood_on = False
        self.timer = 0
        self.break_delay = 40
        self.broken = False

    def update(self):
        if self.being_stood_on and not self.broken:
            self.timer += 1
            if self.timer >= self.break_delay:
                self.broken = True
        self.being_stood_on = False

    def draw(self, surface, camera_x):
        if self.broken:
            return
        color = self.breaking_color if self.timer > 0 else self.normal_color
        draw_rect = pygame.Rect(self.rect.x - camera_x, self.rect.y, self.rect.width, self.rect.height)
        pygame.draw.rect(surface, color, draw_rect)


def check_platform_collisions(player, platforms):
    player.on_ground = False
    for plat in platforms:
        if getattr(plat, "broken", False):
            continue
        if player.rect.colliderect(plat.rect):
            # land only if falling (or standing still) and your center is above
            # the platform's top - simpler and more reliable than the old math
            if player.vel_y >= 0 and player.rect.centery < plat.rect.top:
                player.rect.bottom = plat.rect.top
                player.vel_y = 0
                player.on_ground = True
                player.on_ice = plat.is_ice
                if getattr(plat, "is_thin_ice", False):
                    plat.being_stood_on = True


class QuicksandZone:
    def __init__(self, x, y, w, h):
        self.rect = pygame.Rect(x, y, w, h)

    def draw(self, surface, camera_x):
        draw_rect = pygame.Rect(self.rect.x - camera_x, self.rect.y, self.rect.width, self.rect.height)
        pygame.draw.rect(surface, (190, 150, 80), draw_rect)


def check_quicksand(player, zones):
    player.in_quicksand = False
    for z in zones:
        if player.rect.colliderect(z.rect):
            player.in_quicksand = True


class Coin:
    def __init__(self, x, y):
        self.rect = pygame.Rect(x, y, 20, 20)
        self.collected = False

    def draw(self, surface, camera_x):
        if self.collected:
            return
        draw_rect = pygame.Rect(self.rect.x - camera_x, self.rect.y, self.rect.width, self.rect.height)
        pygame.draw.ellipse(surface, (255, 215, 0), draw_rect)


class Checkpoint:
    def __init__(self, x, y):
        self.rect = pygame.Rect(x, y, 20, 60)
        self.activated = False

    def draw(self, surface, camera_x):
        color = (0, 255, 150) if self.activated else (100, 200, 255)
        draw_rect = pygame.Rect(self.rect.x - camera_x, self.rect.y, self.rect.width, self.rect.height)
        pygame.draw.rect(surface, color, draw_rect)


class RewardItem:
    def __init__(self, x, y, color):
        self.rect = pygame.Rect(x, y, 30, 30)
        self.collected = False
        self.color = color

    def draw(self, surface, camera_x):
        if self.collected:
            return
        draw_rect = pygame.Rect(self.rect.x - camera_x, self.rect.y, self.rect.width, self.rect.height)
        pygame.draw.rect(surface, self.color, draw_rect)


class ParallaxLayer:
    def __init__(self, color, speed, height_on_screen):
        self.color = color
        self.speed = speed
        self.height_on_screen = height_on_screen

    def draw(self, surface, camera_x):
        shifted_x = -(camera_x * self.speed) % WIDTH
        r1 = pygame.Rect(shifted_x - WIDTH, HEIGHT - self.height_on_screen, WIDTH, self.height_on_screen)
        r2 = pygame.Rect(shifted_x, HEIGHT - self.height_on_screen, WIDTH, self.height_on_screen)
        pygame.draw.rect(surface, self.color, r1)
        pygame.draw.rect(surface, self.color, r2)


def get_camera_x(player_rect, level_width):
    camera_x = player_rect.centerx - WIDTH // 2
    if camera_x < 0:
        camera_x = 0
    if camera_x > level_width - WIDTH:
        camera_x = level_width - WIDTH
    return camera_x


class PatrolEnemy:
    def __init__(self, x, y, w, h, patrol_left, patrol_right, speed, health, color, reveal_distance=None):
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
        pygame.draw.rect(surface, self.color, draw_rect)


class ChaseEnemy:
    def __init__(self, x, y, w, h, speed, health, color, chase_distance):
        self.rect = pygame.Rect(x, y, w, h)
        self.speed = speed
        self.health = health
        self.alive = True
        self.color = color
        self.chase_distance = chase_distance
        self.chasing = False

    def update(self, player_rect):
        if not self.alive:
            return
        distance = player_rect.centerx - self.rect.centerx
        if abs(distance) < self.chase_distance:
            self.chasing = True
        if self.chasing:
            self.rect.x += self.speed if distance > 0 else -self.speed

    def take_hit(self):
        self.health -= 1
        if self.health <= 0:
            self.alive = False

    def draw(self, surface, camera_x):
        if not self.alive:
            return
        draw_rect = pygame.Rect(self.rect.x - camera_x, self.rect.y, self.rect.width, self.rect.height)
        pygame.draw.rect(surface, self.color, draw_rect)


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

    def start(self):
        if self.solved or self.state != "idle":
            return
        self.state = "loading"
        self.thread = threading.Thread(target=self._generate)
        self.thread.start()

    def _generate(self):
        prompt = (
            f"{self.theme_prompt} Reply with ONLY valid JSON, no other text, no markdown, "
            'in this exact format: {"riddle": "the riddle text here", "answer": "a single simple word"} '
            "Keep the answer a single common lowercase word."
        )
        try:
            raw_response = ask_ollama(prompt)
            cleaned = raw_response.strip().replace("```json", "").replace("```", "").strip()
            data = json.loads(cleaned)
            self.riddle = data["riddle"]
            self.answer = data["answer"].strip().lower()
        except Exception:
            self.error = "(AI unavailable, using fallback puzzle)"
            self.riddle = self.fallback_riddle
            self.answer = self.fallback_answer
        self.state = "waiting_input"

    def request_hint(self):
        if self.state != "waiting_input" or self.hint_loading:
            return
        self.hint_loading = True
        self.hint_thread = threading.Thread(target=self._generate_hint)
        self.hint_thread.start()

    def _generate_hint(self):
        prompt = (
            f'This is a riddle in a video game: "{self.riddle}" '
            f'The answer is "{self.answer}", but do NOT say the answer directly. '
            "Give a short, gentle hint, one sentence, nudging the player toward the answer."
        )
        try:
            self.hint_text = ask_ollama(prompt).strip()
        except Exception:
            self.hint_text = "Think carefully about the riddle's wording."
        self.hint_loading = False

    def handle_key(self, event):
        if self.state != "waiting_input":
            return
        if event.key == pygame.K_RETURN:
            if self.player_input.strip().lower() == self.answer:
                self.result_message = "Correct! Door unlocked."
                self.result_color = CORRECT_COLOR
                self.solved = True
                self.state = "success"
            else:
                self.result_message = "Wrong, try again."
                self.result_color = WRONG_COLOR
            self.player_input = ""
        elif event.key == pygame.K_BACKSPACE:
            self.player_input = self.player_input[:-1]
        else:
            if event.unicode.isalpha():
                self.player_input += event.unicode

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

        box_rect = pygame.Rect(draw_x - 10, draw_y - 10, 480, 190)
        pygame.draw.rect(surface, (30, 30, 30), box_rect)

        riddle_y = draw_y
        if self.error:
            err_text = font.render(self.error, True, (255, 180, 120))
            surface.blit(err_text, (draw_x, draw_y))
            riddle_y = draw_y + 25

        lines = wrap_text(self.riddle, font, 440)
        for i, line in enumerate(lines):
            surface.blit(font.render(line, True, WHITE_COLOR), (draw_x, riddle_y + i * 25))

        input_y = riddle_y + len(lines) * 25 + 15
        pygame.draw.rect(surface, (80, 70, 50), (draw_x, input_y, 300, 30))
        surface.blit(font.render(self.player_input, True, WHITE_COLOR), (draw_x + 5, input_y + 5))

        hint_y = input_y + 35
        if self.hint_loading:
            surface.blit(font.render("Getting hint...", True, LOADING_COLOR), (draw_x, hint_y))
        elif self.hint_text:
            hint_lines = wrap_text(f"Hint: {self.hint_text}", font, 440)
            for i, line in enumerate(hint_lines):
                surface.blit(font.render(line, True, (180, 220, 255)), (draw_x, hint_y + i * 22))

        if self.result_message:
            surface.blit(font.render(self.result_message, True, self.result_color), (draw_x, input_y + 90))


class AIBoss:
    def __init__(self, x, y):
        self.rect = pygame.Rect(x, y, 80, 100)
        self.health = 10
        self.max_health = 10
        self.alive = True
        self.available_attacks = ["ground_slam", "charge", "sand_throw", "ice_spikes"]
        self.state = "idle"
        self.chosen_attack = None
        self.thinking_thread = None
        self.state_timer = 0
        self.telegraph_duration = 45
        self.attack_duration = 20
        self.cooldown_duration = 60

    def start_thinking(self, player):
        self.state = "thinking"
        self.state_timer = 0
        self.thinking_thread = threading.Thread(target=self._decide_attack, args=(player,))
        self.thinking_thread.start()

    def _decide_attack(self, player):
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
            if chosen not in self.available_attacks:
                chosen = random.choice(self.available_attacks)
        except Exception:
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
        pygame.draw.rect(surface, (150, 40, 150), self.rect)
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


JUNGLE_WIDTH = 3200
ICE_WIDTH = 3400
DESERT_WIDTH = 3400
LEVEL_HEIGHT = 600
ground_y = LEVEL_HEIGHT - 50

jungle_ground = [Platform(s, ground_y, e - s, 50, color=(80, 60, 40)) for s, e in
                  [(0, 380), (460, 900), (1000, 1450), (1550, 2050), (2150, 3200)]]
jungle_platforms = jungle_ground + [
    BreakablePlatform(500, 400, 140, 20, (140, 200, 90), (200, 160, 80)),
    Platform(750, 460, 140, 20),
    BreakablePlatform(1050, 380, 140, 20, (140, 200, 90), (200, 160, 80)),
    Platform(1300, 450, 140, 20),
    BreakablePlatform(1600, 400, 140, 20, (140, 200, 90), (200, 160, 80)),
    Platform(1900, 350, 140, 20),
    BreakablePlatform(2200, 450, 140, 20, (140, 200, 90), (200, 160, 80)),
    Platform(2500, 400, 140, 20),
    Platform(2600, 560, 500, 20),
]
jungle_enemies = [PatrolEnemy(1150, ground_y - 40, 50, 40, 1000, 1450, 2, 2, (40, 40, 40), reveal_distance=220)]
jungle_coins = [Coin(x, y) for x, y in [(300, 430), (340, 430), (380, 430), (800, 420), (840, 420),
                                          (1350, 410), (1390, 410), (1950, 310), (1990, 310), (2550, 360),
                                          (2650, 520), (2700, 520), (2750, 520), (2800, 520), (2850, 520)]]
jungle_checkpoints = [Checkpoint(1500, ground_y - 60)]
jungle_door = pygame.Rect(2950, ground_y - 200, 5, 200)
jungle_puzzle = AIPuzzle(2700, ground_y - 250,
    "Create one short riddle for a jungle-themed video game puzzle door.",
    "I have leaves but I am not a tree, I let you climb but might break free. What am I?", "vine")
jungle_exit = pygame.Rect(3120, ground_y - 80, 40, 80)
jungle_bg = [ParallaxLayer((40, 80, 50), 0.2, 320), ParallaxLayer((30, 100, 40), 0.5, 200)]

ice_ground = [Platform(s, ground_y, e - s, 50, is_ice=True, color=(90, 140, 180)) for s, e in
              [(0, 500), (500, 900), (1000, 1800), (1800, 2400), (2500, 3400)]]
ice_platforms = ice_ground + [
    Platform(600, 430, 120, 20, is_ice=True, color=(70, 120, 165)),
    BreakablePlatform(950, 380, 100, 20, (120, 200, 255), (255, 190, 90), is_ice=True),
    Platform(1200, 420, 120, 20, is_ice=True, color=(70, 120, 165)),
    BreakablePlatform(1500, 350, 100, 20, (120, 200, 255), (255, 190, 90), is_ice=True),
    Platform(1900, 400, 120, 20, is_ice=True, color=(70, 120, 165)),
    BreakablePlatform(2200, 450, 100, 20, (120, 200, 255), (255, 190, 90), is_ice=True),
]
ice_enemies = [ChaseEnemy(700, ground_y - 60, 55, 60, 2.3, 3, (240, 240, 245), 400)]
ice_coins = [Coin(x, y) for x, y in [(300, 430), (340, 430), (650, 400), (690, 400),
                                       (1250, 390), (1290, 390), (1950, 370), (1990, 370)]]
ice_checkpoints = [Checkpoint(1600, ground_y - 60)]


class SlidingBlock:
    def __init__(self, x, y):
        self.rect = pygame.Rect(x, y, 40, 40)
    def on_target(self, targets):
        return any(self.rect.colliderect(t) for t in targets)


class BlockPuzzle:
    def __init__(self, blocks, targets, walls):
        self.blocks, self.targets, self.walls = blocks, targets, walls
        self.solved = False
    def try_push(self, player, dx):
        if dx == 0:
            return
        push_rect = player.rect.copy()
        push_rect.x += dx * 5
        for block in self.blocks:
            if push_rect.colliderect(block.rect):
                new_rect = block.rect.copy()
                new_rect.x += dx * 5
                blocked = any(new_rect.colliderect(w) for w in self.walls) or \
                          any(new_rect.colliderect(o.rect) for o in self.blocks if o is not block)
                if not blocked:
                    block.rect.x += dx * 5
                else:
                    if dx > 0:
                        player.rect.right = block.rect.left
                    else:
                        player.rect.left = block.rect.right
                    player.vel_x = 0
    def check_solved(self):
        self.solved = all(b.on_target(self.targets) for b in self.blocks)
    def draw(self, surface, camera_x):
        for t in self.targets:
            draw_t = pygame.Rect(t.x - camera_x, t.y, t.width, t.height)
            pygame.draw.rect(surface, WHITE_COLOR, draw_t, width=3)
        for block in self.blocks:
            color = (100, 220, 130) if block.on_target(self.targets) else (150, 180, 210)
            draw_b = pygame.Rect(block.rect.x - camera_x, block.rect.y, block.rect.width, block.rect.height)
            pygame.draw.rect(surface, color, draw_b)


ice_puzzle_walls = [pygame.Rect(2500, ground_y - 200, 20, 200), pygame.Rect(2980, ground_y - 200, 20, 200),
                     pygame.Rect(2500, ground_y, 500, 50)]
ice_puzzle = BlockPuzzle(
    blocks=[SlidingBlock(2650, ground_y - 40), SlidingBlock(2800, ground_y - 40)],
    targets=[pygame.Rect(2600, ground_y - 40, 40, 40), pygame.Rect(2900, ground_y - 40, 40, 40)],
    walls=ice_puzzle_walls,
)
ice_door = pygame.Rect(3050, ground_y - 200, 5, 200)
ice_reward = RewardItem(3080, ground_y - 60, (255, 180, 60))
ice_exit = pygame.Rect(3300, ground_y - 80, 40, 80)
ice_bg = [ParallaxLayer((220, 240, 250), 0.2, 320), ParallaxLayer((190, 220, 240), 0.5, 200)]

desert_ground = [Platform(0, ground_y, DESERT_WIDTH, 50, color=(220, 180, 110))]
desert_platforms = desert_ground + [
    Platform(600, 430, 120, 20, color=(200, 160, 100)),
    Platform(1000, 400, 120, 20, color=(200, 160, 100)),
    Platform(1500, 420, 120, 20, color=(200, 160, 100)),
    Platform(2000, 380, 120, 20, color=(200, 160, 100)),
]
desert_quicksand = [QuicksandZone(750, ground_y, 200, 50), QuicksandZone(1650, ground_y, 250, 50),
                     QuicksandZone(2400, ground_y, 200, 50)]
desert_enemies = [PatrolEnemy(1050, ground_y - 25, 30, 25, 950, 1300, 1.5, 1, (120, 60, 40)),
                  PatrolEnemy(1150, ground_y - 25, 30, 25, 950, 1300, 1.5, 1, (120, 60, 40)),
                  PatrolEnemy(2600, ground_y - 25, 30, 25, 2500, 2900, 1.5, 1, (120, 60, 40))]
desert_coins = [Coin(x, y) for x, y in [(300, 530), (340, 530), (650, 400), (1050, 370), (1550, 390), (2050, 350)]]
desert_checkpoints = [Checkpoint(1700, ground_y - 60)]
desert_puzzle = AIPuzzle(2750, ground_y - 250,
    "Create one short riddle for a desert temple hieroglyph-themed video game puzzle door.",
    "I bring danger from beneath the sand, always following your step. What am I?", "scorpion")
desert_door = pygame.Rect(3050, ground_y - 200, 5, 200)
desert_reward = RewardItem(3080, ground_y - 60, (200, 100, 255))
desert_exit = pygame.Rect(3300, ground_y - 80, 40, 80)
desert_bg = [ParallaxLayer((245, 210, 150), 0.2, 320), ParallaxLayer((235, 195, 130), 0.5, 200)]
SANDSTORM_START, SANDSTORM_END, VISIBILITY_RADIUS = 1300, 2300, 220

boss = AIBoss(650, ground_y - 100)

player = Player(100, 100)
game_state = "jungle"
SPAWN_POINT = [100, 100]

running = True
while running:
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                running = False

            if game_state == "jungle":
                if event.key == pygame.K_SPACE:
                    player.jump()
                if event.key == pygame.K_f:
                    player.punch()
                if event.key == pygame.K_e:
                    if abs(player.rect.centerx - jungle_puzzle.pos[0]) < 300:
                        jungle_puzzle.start()
                if event.key == pygame.K_h:
                    jungle_puzzle.request_hint()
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
                desert_puzzle.handle_key(event)

            elif game_state == "boss":
                if event.key == pygame.K_SPACE:
                    player.jump()
                if event.key == pygame.K_f:
                    player.punch()

    keys = pygame.key.get_pressed()

    if game_state == "jungle":
        player.handle_input(keys)
        player.apply_gravity()
        check_platform_collisions(player, jungle_platforms)
        player.update_jump_timers()
        player.try_consume_jump()
        player.clamp_to_level(JUNGLE_WIDTH)
        player.check_fall_death(LEVEL_HEIGHT)
        player.update_timers()

        punch_rect = player.get_punch_hitbox()
        if punch_rect:
            for e in jungle_enemies:
                if e.alive and punch_rect.colliderect(e.rect):
                    e.take_hit()
        for e in jungle_enemies:
            e.update(player.rect)
            if e.alive and e.revealed and player.rect.colliderect(e.rect):
                player.take_damage()

        for c in jungle_coins:
            if not c.collected and player.rect.colliderect(c.rect):
                c.collected = True
                player.coins += 1
        for cp in jungle_checkpoints:
            if not cp.activated and player.rect.colliderect(cp.rect):
                cp.activated = True
                SPAWN_POINT[0], SPAWN_POINT[1] = cp.rect.x, cp.rect.y

        door_open = jungle_puzzle.solved
        if not door_open and player.rect.colliderect(jungle_door):
            if player.rect.centerx < jungle_door.centerx:
                player.rect.right = jungle_door.left
            else:
                player.rect.left = jungle_door.right

        if player.rect.colliderect(jungle_exit):
            game_state = "ice"
            player.respawn(100, 100)
            SPAWN_POINT[0], SPAWN_POINT[1] = 100, 100

        if not player.alive:
            player.respawn(SPAWN_POINT[0], SPAWN_POINT[1])

        for p in jungle_platforms:
            p.update()

        camera_x = get_camera_x(player.rect, JUNGLE_WIDTH)
        screen.fill((60, 110, 60))
        for layer in jungle_bg:
            layer.draw(screen, camera_x)
        for p in jungle_platforms:
            p.draw(screen, camera_x)
        for c in jungle_coins:
            c.draw(screen, camera_x)
        for cp in jungle_checkpoints:
            cp.draw(screen, camera_x)
        jungle_puzzle.draw(screen, camera_x)
        door_color = (90, 200, 90) if jungle_puzzle.solved else (120, 90, 60)
        pygame.draw.rect(screen, door_color, pygame.Rect(jungle_door.x - camera_x, jungle_door.y, jungle_door.width, jungle_door.height))
        pygame.draw.rect(screen, WHITE_COLOR, pygame.Rect(jungle_exit.x - camera_x, jungle_exit.y, jungle_exit.width, jungle_exit.height))
        for e in jungle_enemies:
            e.draw(screen, camera_x)
        player.draw(screen, camera_x)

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
        for p in ice_platforms:
            p.update()
            p.draw(screen, camera_x)
        for c in ice_coins:
            c.draw(screen, camera_x)
        for cp in ice_checkpoints:
            cp.draw(screen, camera_x)
        ice_puzzle.draw(screen, camera_x)
        door_color = (90, 200, 90) if ice_puzzle.solved else (120, 140, 160)
        pygame.draw.rect(screen, door_color, pygame.Rect(ice_door.x - camera_x, ice_door.y, ice_door.width, ice_door.height))
        ice_reward.draw(screen, camera_x)
        pygame.draw.rect(screen, WHITE_COLOR, pygame.Rect(ice_exit.x - camera_x, ice_exit.y, ice_exit.width, ice_exit.height))
        for e in ice_enemies:
            e.draw(screen, camera_x)
        player.draw(screen, camera_x)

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

        if not desert_reward.collected and player.rect.colliderect(desert_reward.rect):
            desert_reward.collected = True
            player.has_sand_veil_cloak = True

        if not desert_puzzle.solved and player.rect.colliderect(desert_door):
            if player.rect.centerx < desert_door.centerx:
                player.rect.right = desert_door.left
            else:
                player.rect.left = desert_door.right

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
        for p in desert_platforms:
            p.draw(screen, camera_x)
        for z in desert_quicksand:
            z.draw(screen, camera_x)
        for c in desert_coins:
            c.draw(screen, camera_x)
        for cp in desert_checkpoints:
            cp.draw(screen, camera_x)
        desert_puzzle.draw(screen, camera_x)
        door_color = (90, 200, 90) if desert_puzzle.solved else (160, 120, 70)
        pygame.draw.rect(screen, door_color, pygame.Rect(desert_door.x - camera_x, desert_door.y, desert_door.width, desert_door.height))
        desert_reward.draw(screen, camera_x)
        pygame.draw.rect(screen, WHITE_COLOR, pygame.Rect(desert_exit.x - camera_x, desert_exit.y, desert_exit.width, desert_exit.height))
        for e in desert_enemies:
            e.draw(screen, camera_x)
        player.draw(screen, camera_x)

        player_world_x = player.rect.centerx
        if SANDSTORM_START < player_world_x < SANDSTORM_END and not player.has_sand_veil_cloak:
            fog = pygame.Surface((WIDTH, HEIGHT))
            fog.fill((230, 200, 140))
            pygame.draw.circle(fog, (0, 0, 0), (player.rect.centerx - camera_x, player.rect.centery), VISIBILITY_RADIUS)
            fog.set_colorkey((0, 0, 0))
            screen.blit(fog, (0, 0))

    elif game_state == "boss":
        player.handle_input(keys)
        player.rect.left = max(0, player.rect.left)
        player.rect.right = min(WIDTH, player.rect.right)
        player.apply_gravity()
        if player.rect.bottom >= ground_y:
            player.rect.bottom = ground_y
            player.vel_y = 0
            player.on_ground = True
        player.update_timers()

        boss.update(player)
        punch_rect = player.get_punch_hitbox()
        if punch_rect and boss.alive and punch_rect.colliderect(boss.rect):
            boss.take_hit()

        if not player.alive:
            game_state = "gameover"
        if not boss.alive:
            game_state = "win"

        screen.fill((40, 30, 50))
        pygame.draw.rect(screen, (70, 60, 80), (0, ground_y, WIDTH, HEIGHT - ground_y))
        boss.draw(screen)
        player.draw(screen)

    elif game_state == "gameover":
        screen.fill((20, 10, 10))
        msg = hud_font.render("GAME OVER - Press ESC to quit", True, (255, 60, 60))
        screen.blit(msg, (WIDTH // 2 - 160, HEIGHT // 2))

    elif game_state == "win":
        screen.fill((10, 20, 10))
        msg = hud_font.render("VICTORY! You beat the game!", True, (100, 255, 100))
        screen.blit(msg, (WIDTH // 2 - 160, HEIGHT // 2))

    if game_state in ("jungle", "ice", "desert", "boss"):
        screen.blit(hud_font.render(f"Coins: {player.coins}", True, (0, 0, 0) if game_state == "desert" else WHITE_COLOR), (10, 10))
        screen.blit(hud_font.render(f"Health: {player.health}", True, (0, 0, 0) if game_state == "desert" else WHITE_COLOR), (10, 35))

    pygame.display.flip()
    clock.tick(FPS)

pygame.quit()
sys.exit()