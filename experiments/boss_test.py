import pygame
import sys
import requests
import threading
import json
import random

# start pygame so we can use it
pygame.init()

# size of the game window
WIDTH, HEIGHT = 900, 600
screen = pygame.display.set_mode((WIDTH, HEIGHT))
pygame.display.set_caption("Boss Fight Test - AI Powered")

# this helps control game speed
clock = pygame.time.Clock()
FPS = 60

# colors used in this test, in Red Green Blue format
BG_COLOR = (40, 30, 50)
SQUARE_COLOR = (200, 50, 50)
BOSS_COLOR = (150, 40, 150)
GROUND_COLOR = (70, 60, 80)
PUNCH_COLOR = (255, 220, 100)
ATTACK_TELEGRAPH_COLOR = (255, 80, 80)   # the warning color shown before the boss attacks
WHITE_COLOR = (255, 255, 255)
LOADING_COLOR = (200, 180, 60)   # yellowish, shown while the boss is "thinking"

# basic movement numbers
PLAYER_SPEED = 5
GRAVITY = 0.8
JUMP_STRENGTH = -15
GROUND_Y = HEIGHT - 80   # a simple flat floor for this test arena, no real platforms needed

# punch settings
PUNCH_RANGE = 60
PUNCH_DURATION = 15
PUNCH_COOLDOWN = 25

# the local address where Ollama (our AI) is running on this same computer
OLLAMA_URL = "http://localhost:11434/api/generate"


def ask_ollama(prompt, model="llama3.2"):
    # sends a question to the AI and waits for its full answer back
    # stream=False means we want the complete answer in one go, not typed out word by word
    response = requests.post(OLLAMA_URL, json={
        "model": model,
        "prompt": prompt,
        "stream": False
    })
    # the AI's reply comes back wrapped in extra info, we just want the actual text part
    data = response.json()
    return data["response"]


# ---- PLAYER ----
# a simplified player just for testing the boss fight on its own, separate from the full game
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

        # for this test we give the player all 3 reward items already, since we're only testing the boss,
        # not the actual levels where these items would normally be collected
        self.has_grapple_vine = True
        self.has_spike_boots = True
        self.has_sand_veil_cloak = True

    def handle_input(self, keys):
        # move left/right based on which arrow key is being held
        if keys[pygame.K_LEFT]:
            self.rect.x -= PLAYER_SPEED
            self.facing_right = False
        if keys[pygame.K_RIGHT]:
            self.rect.x += PLAYER_SPEED
            self.facing_right = True
        # keep the player from walking outside the window
        if self.rect.left < 0:
            self.rect.left = 0
        if self.rect.right > WIDTH:
            self.rect.right = WIDTH

    def jump(self):
        # only allow jumping if currently standing on the ground
        if self.on_ground:
            self.vel_y = JUMP_STRENGTH
            self.on_ground = False

    def punch(self):
        # only start a new punch if the cooldown from the last one has finished
        if self.punch_cooldown_timer <= 0:
            self.punch_timer = PUNCH_DURATION
            self.punch_cooldown_timer = PUNCH_COOLDOWN

    def get_punch_hitbox(self):
        # returns the box representing where the punch can currently hit something
        # returns None if not currently punching
        if self.punch_timer <= 0:
            return None
        if self.facing_right:
            return pygame.Rect(self.rect.right, self.rect.y, PUNCH_RANGE, self.rect.height)
        else:
            return pygame.Rect(self.rect.left - PUNCH_RANGE, self.rect.y, PUNCH_RANGE, self.rect.height)

    def take_damage(self, amount=1):
        # only take damage if not currently in the short invincible window after the last hit
        if self.invincible_timer <= 0:
            self.health -= amount
            self.invincible_timer = 60   # about 1 second of safety before getting hurt again
            if self.health <= 0:
                self.alive = False

    def update_timers(self):
        # count down all these small timers by 1 each frame, as long as they're still above 0
        if self.punch_timer > 0:
            self.punch_timer -= 1
        if self.punch_cooldown_timer > 0:
            self.punch_cooldown_timer -= 1
        if self.invincible_timer > 0:
            self.invincible_timer -= 1

    def apply_gravity(self):
        # gravity pulls the player down more each frame, making falling feel natural
        self.vel_y += GRAVITY
        self.rect.y += int(self.vel_y)
        # simple flat-ground check for this test arena - if we hit the floor, stop falling
        if self.rect.bottom >= GROUND_Y:
            self.rect.bottom = GROUND_Y
            self.vel_y = 0
            self.on_ground = True
        else:
            self.on_ground = False

    def draw(self, surface):
        # flicker while invincible, so we get visual feedback of just being hit
        if self.invincible_timer <= 0 or self.invincible_timer % 10 < 5:
            pygame.draw.rect(surface, SQUARE_COLOR, self.rect)
        # also draw the punch hitbox, if currently punching, so we can see its reach
        punch_rect = self.get_punch_hitbox()
        if punch_rect:
            pygame.draw.rect(surface, PUNCH_COLOR, punch_rect)


# ---- AI BOSS ----
# instead of following a fixed attack pattern, this boss asks the AI to choose its next move
# based on the player's health, distance, and which reward items they have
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
        # attacking = the attack is actually happening, cooldown = resting before deciding again
        self.state = "idle"
        self.chosen_attack = None
        self.thinking_thread = None
        self.state_timer = 0

        self.telegraph_duration = 45   # how long the boss "warns" before attacking, giving reaction time
        self.attack_duration = 20      # how long the attack itself lasts
        self.cooldown_duration = 60    # how long the boss rests before its next decision

    def start_thinking(self, player):
        # ask the AI what to do next, running this on a background thread
        # so the game doesn't freeze while waiting for the AI's answer
        self.state = "thinking"
        self.state_timer = 0
        self.thinking_thread = threading.Thread(target=self._decide_attack, args=(player,))
        self.thinking_thread.start()

    def _decide_attack(self, player):
        # describe the current fight to the AI in plain text, so it has real info to work with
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
            # clean up the AI's reply in case it wrapped the JSON in code fences
            cleaned = raw_response.strip().replace("```json", "").replace("```", "").strip()
            data = json.loads(cleaned)
            chosen = data["attack"]
            # safety check - if the AI picks something not in our list, choose randomly instead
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
            self.start_thinking(player)   # start deciding the next attack

        elif self.state == "telegraphing":
            # count up until the warning period ends, then actually perform the attack
            self.state_timer += 1
            if self.state_timer >= self.telegraph_duration:
                self.state = "attacking"
                self.state_timer = 0
                self._apply_attack_damage(player)

        elif self.state == "attacking":
            # count up until the attack itself is done, then move to resting
            self.state_timer += 1
            if self.state_timer >= self.attack_duration:
                self.state = "cooldown"
                self.state_timer = 0

        elif self.state == "cooldown":
            # count up until the rest period ends, then go back to idle to decide again
            self.state_timer += 1
            if self.state_timer >= self.cooldown_duration:
                self.state = "idle"

    def _apply_attack_damage(self, player):
        # each attack type can be avoided in a different way, tied to the 3 reward items
        distance = abs(player.rect.centerx - self.rect.centerx)

        if self.chosen_attack == "ground_slam":
            # only hits if close AND the player is on the ground - jumping avoids it
            if distance < 150 and player.on_ground:
                player.take_damage(1)

        elif self.chosen_attack == "charge":
            # a rushing attack that covers a lot of distance, harder to just run away from
            if distance < 400:
                player.take_damage(1)

        elif self.chosen_attack == "sand_throw":
            # ranged attack, blocked entirely if the player has the Sand Veil Cloak
            if not player.has_sand_veil_cloak:
                player.take_damage(1)

        elif self.chosen_attack == "ice_spikes":
            # spikes from the ground, blocked entirely if the player has the Spike Boots
            if not player.has_spike_boots:
                player.take_damage(1)

    def draw(self, surface, font):
        if not self.alive:
            return

        pygame.draw.rect(surface, BOSS_COLOR, self.rect)

        # health bar above the boss
        bar_width = 200
        bar_x = self.rect.centerx - bar_width // 2
        bar_y = self.rect.top - 30
        pygame.draw.rect(surface, (80, 20, 80), (bar_x, bar_y, bar_width, 15))   # background of the bar
        health_ratio = self.health / self.max_health
        pygame.draw.rect(surface, (255, 60, 60), (bar_x, bar_y, int(bar_width * health_ratio), 15))  # filled part

        # show text above the boss describing what it's currently doing
        # this is what gives the player a fair chance to react before getting hit
        if self.state == "thinking":
            status = font.render("Boss is thinking...", True, LOADING_COLOR)
            surface.blit(status, (self.rect.x - 20, self.rect.top - 55))

        elif self.state == "telegraphing":
            warning = font.render(f"Incoming: {self.chosen_attack}!", True, ATTACK_TELEGRAPH_COLOR)
            surface.blit(warning, (self.rect.x - 20, self.rect.top - 55))

        elif self.state == "attacking":
            attack_text = font.render(f"{self.chosen_attack}!", True, (255, 255, 0))
            surface.blit(attack_text, (self.rect.x - 20, self.rect.top - 55))


# create the player and the boss for this test fight
player = Player(150, GROUND_Y - 50)
boss = AIBoss(650, GROUND_Y - 100)
font = pygame.font.SysFont(None, 26)

# tracks whether the fight has ended, and how
game_over = False
victory = False

# main loop, keeps running until the window is closed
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

    # only keep updating the fight if it hasn't ended yet
    if not game_over and not victory:
        keys = pygame.key.get_pressed()
        player.handle_input(keys)
        player.apply_gravity()
        player.update_timers()

        boss.update(player)

        # check if the player's punch is currently hitting the boss
        punch_rect = player.get_punch_hitbox()
        if punch_rect and boss.alive and punch_rect.colliderect(boss.rect):
            boss.take_hit()

        # check win/lose conditions
        if not player.alive:
            game_over = True
        if not boss.alive:
            victory = True

    # ---- draw everything ----
    screen.fill(BG_COLOR)
    pygame.draw.rect(screen, GROUND_COLOR, (0, GROUND_Y, WIDTH, HEIGHT - GROUND_Y))

    boss.draw(screen, font)
    player.draw(screen)

    # simple text so we can see health while testing
    health_text = font.render(f"Player Health: {player.health}/5", True, WHITE_COLOR)
    screen.blit(health_text, (10, 10))

    # shows which reward items the player currently has, useful for checking the attack-dodging logic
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

    # show everything we just drew, then wait a bit to keep a steady frame rate
    pygame.display.flip()
    clock.tick(FPS)

pygame.quit()
sys.exit()