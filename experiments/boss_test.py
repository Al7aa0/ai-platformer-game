import pygame
import sys
import requests
import threading
import json
import random

pygame.init()

WIDTH, HEIGHT = 900, 600
screen = pygame.display.set_mode((WIDTH, HEIGHT))
pygame.display.set_caption("Boss Fight Test - AI Powered")

clock = pygame.time.Clock()
FPS = 60

BG_COLOR = (40, 30, 50)
SQUARE_COLOR = (200, 50, 50)
BOSS_COLOR = (150, 40, 150)
GROUND_COLOR = (70, 60, 80)
PUNCH_COLOR = (255, 220, 100)
ATTACK_TELEGRAPH_COLOR = (255, 80, 80)
WHITE_COLOR = (255, 255, 255)
LOADING_COLOR = (200, 180, 60)

PLAYER_SPEED = 5
GRAVITY = 0.8
JUMP_STRENGTH = -15
GROUND_Y = HEIGHT - 80

PUNCH_RANGE = 60
PUNCH_DURATION = 15
PUNCH_COOLDOWN = 25

OLLAMA_URL = "http://localhost:11434/api/generate"


def ask_ollama(prompt, model="llama3.2"):
    response = requests.post(OLLAMA_URL, json={
        "model": model,
        "prompt": prompt,
        "stream": False
    })
    data = response.json()
    return data["response"]


class Player:
    def __init__(self, x, y):
        self.rect = pygame.Rect(x, y, 50, 50)
        self.vel_y = 0
        self.on_ground = False
        self.health = 5
        self.alive = True
        self.facing_right = True
        self.punch_timer = 0
        self.punch_cooldown_timer = 0
        self.invincible_timer = 0

        self.has_grapple_vine = True
        self.has_spike_boots = True
        self.has_sand_veil_cloak = True

    def handle_input(self, keys):
        if keys[pygame.K_LEFT]:
            self.rect.x -= PLAYER_SPEED
            self.facing_right = False
        if keys[pygame.K_RIGHT]:
            self.rect.x += PLAYER_SPEED
            self.facing_right = True
        if self.rect.left < 0:
            self.rect.left = 0
        if self.rect.right > WIDTH:
            self.rect.right = WIDTH

    def jump(self):
        if self.on_ground:
            self.vel_y = JUMP_STRENGTH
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
        else:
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
        if self.rect.bottom >= GROUND_Y:
            self.rect.bottom = GROUND_Y
            self.vel_y = 0
            self.on_ground = True
        else:
            self.on_ground = False

    def draw(self, surface):
        if self.invincible_timer <= 0 or self.invincible_timer % 10 < 5:
            pygame.draw.rect(surface, SQUARE_COLOR, self.rect)
        punch_rect = self.get_punch_hitbox()
        if punch_rect:
            pygame.draw.rect(surface, PUNCH_COLOR, punch_rect)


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
            f"Player health: {player.health}/5. "
            f"Distance from boss: {distance} pixels (close if under 150, far if over 400). "
            f"Player has grapple vine: {player.has_grapple_vine}. "
            f"Player has spike boots: {player.has_spike_boots}. "
            f"Player has sand veil cloak: {player.has_sand_veil_cloak}. "
            f"Boss health: {self.health}/{self.max_health}."
        )
        prompt = (
            f"You control a boss in a 2D platformer game. Situation: {situation} "
            f"Choose ONE attack from this exact list: {self.available_attacks}. "
            "Pick the attack that makes the most sense strategically. "
            "For example, choose charge when the player is far away, "
            "ground_slam or ice_spikes when the player is close, "
            "sand_throw is a ranged option too. "
            "Reply with ONLY valid JSON in this exact format: "
            '{"attack": "one_of_the_options"}'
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

    def draw(self, surface, font):
        if not self.alive:
            return

        pygame.draw.rect(surface, BOSS_COLOR, self.rect)

        bar_width = 200
        bar_x = self.rect.centerx - bar_width // 2
        bar_y = self.rect.top - 30
        pygame.draw.rect(surface, (80, 20, 80), (bar_x, bar_y, bar_width, 15))
        health_ratio = self.health / self.max_health
        pygame.draw.rect(surface, (255, 60, 60), (bar_x, bar_y, int(bar_width * health_ratio), 15))

        if self.state == "thinking":
            status = font.render("Boss is thinking...", True, LOADING_COLOR)
            surface.blit(status, (self.rect.x - 20, self.rect.top - 55))

        elif self.state == "telegraphing":
            warning = font.render(f"Incoming: {self.chosen_attack}!", True, ATTACK_TELEGRAPH_COLOR)
            surface.blit(warning, (self.rect.x - 20, self.rect.top - 55))

        elif self.state == "attacking":
            attack_text = font.render(f"{self.chosen_attack}!", True, (255, 255, 0))
            surface.blit(attack_text, (self.rect.x - 20, self.rect.top - 55))


player = Player(150, GROUND_Y - 50)
boss = AIBoss(650, GROUND_Y - 100)
font = pygame.font.SysFont(None, 26)

game_over = False
victory = False

running = True
while running:
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                running = False
            if event.key == pygame.K_SPACE:
                player.jump()
            if event.key == pygame.K_f:
                player.punch()

    if not game_over and not victory:
        keys = pygame.key.get_pressed()
        player.handle_input(keys)
        player.apply_gravity()
        player.update_timers()

        boss.update(player)

        punch_rect = player.get_punch_hitbox()
        if punch_rect and boss.alive and punch_rect.colliderect(boss.rect):
            boss.take_hit()

        if not player.alive:
            game_over = True
        if not boss.alive:
            victory = True

    screen.fill(BG_COLOR)
    pygame.draw.rect(screen, GROUND_COLOR, (0, GROUND_Y, WIDTH, HEIGHT - GROUND_Y))

    boss.draw(screen, font)
    player.draw(screen)

    health_text = font.render(f"Player Health: {player.health}/5", True, WHITE_COLOR)
    screen.blit(health_text, (10, 10))

    items_text = font.render(
        f"Vine:{player.has_grapple_vine}  Boots:{player.has_spike_boots}  Cloak:{player.has_sand_veil_cloak}",
        True, WHITE_COLOR
    )
    screen.blit(items_text, (10, 35))

    if game_over:
        msg = font.render("GAME OVER - Boss defeated you", True, (255, 60, 60))
        screen.blit(msg, (WIDTH // 2 - 120, HEIGHT // 2))
    elif victory:
        msg = font.render("VICTORY! You defeated the boss!", True, (100, 255, 100))
        screen.blit(msg, (WIDTH // 2 - 140, HEIGHT // 2))

    pygame.display.flip()
    clock.tick(FPS)

pygame.quit()
sys.exit()