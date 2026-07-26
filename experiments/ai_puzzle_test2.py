import pygame
import requests
import sys
import threading
import json

pygame.init()

WIDTH, HEIGHT = 800, 400
screen = pygame.display.set_mode((WIDTH, HEIGHT))
pygame.display.set_caption("AI Puzzle Generator - Structured")

clock = pygame.time.Clock()
FPS = 60

OLLAMA_URL = "http://localhost:11434/api/generate"

WHITE = (255, 255, 255)
BLACK = (30, 30, 30)
LOADING_COLOR = (200, 180, 60)
CORRECT_COLOR = (100, 255, 100)
WRONG_COLOR = (255, 100, 100)
INPUT_BOX_COLOR = (60, 60, 60)


def ask_ollama(prompt, model="llama3.2"):
    response = requests.post(OLLAMA_URL, json={
        "model": model,
        "prompt": prompt,
        "stream": False
    })
    data = response.json()
    return data["response"]


class AIPuzzleRequest:
    def __init__(self):
        self.riddle = None
        self.answer = None
        self.loading = False
        self.error = None
        self.thread = None

    def start_request(self):
        self.loading = True
        self.riddle = None
        self.answer = None
        self.error = None
        self.thread = threading.Thread(target=self._run)
        self.thread.start()

    def _run(self):
        prompt = (
            "Create one short riddle for a jungle-themed video game puzzle door. "
            "Reply with ONLY valid JSON, no other text, no markdown, in this exact format: "
            '{"riddle": "the riddle text here", "answer": "a single simple word"} '
            "Keep the answer a single common lowercase word like fire, snake, water, vine, or similar."
        )
        try:
            raw_response = ask_ollama(prompt)
            cleaned = raw_response.strip()
            cleaned = cleaned.replace("```json", "").replace("```", "").strip()
            data = json.loads(cleaned)
            self.riddle = data["riddle"]
            self.answer = data["answer"].strip().lower()
        except Exception as e:
            self.error = f"AI response issue, using fallback puzzle. ({e})"
            self.riddle = "I have leaves but I am not a tree, I let you climb but might break free. What am I?"
            self.answer = "vine"

        self.loading = False


ai_request = AIPuzzleRequest()
player_input = ""
result_message = ""
result_color = WHITE

font = pygame.font.SysFont(None, 26)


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


running = True
while running:
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                running = False
            elif event.key == pygame.K_SPACE and not ai_request.loading and ai_request.riddle is None:
                ai_request.start_request()
            elif ai_request.riddle is not None:
                if event.key == pygame.K_RETURN:
                    if player_input.strip().lower() == ai_request.answer:
                        result_message = "Correct! Door unlocked."
                        result_color = CORRECT_COLOR
                    else:
                        result_message = f"Wrong, try again. (Answer was: {ai_request.answer})"
                        result_color = WRONG_COLOR
                    player_input = ""
                elif event.key == pygame.K_BACKSPACE:
                    player_input = player_input[:-1]
                else:
                    if event.unicode.isalpha():
                        player_input += event.unicode

    screen.fill(BLACK)

    if ai_request.loading:
        loading_text = font.render("Generating puzzle... please wait", True, LOADING_COLOR)
        screen.blit(loading_text, (20, 20))
    elif ai_request.riddle:
        if ai_request.error:
            err_text = font.render(ai_request.error, True, (255, 150, 150))
            screen.blit(err_text, (20, 20))
            y_offset = 50
        else:
            y_offset = 20

        lines = wrap_text(ai_request.riddle, font, WIDTH - 40)
        for i, line in enumerate(lines):
            line_render = font.render(line, True, WHITE)
            screen.blit(line_render, (20, y_offset + i * 30))

        input_box_y = y_offset + len(lines) * 30 + 20
        pygame.draw.rect(screen, INPUT_BOX_COLOR, (20, input_box_y, 400, 35))
        input_render = font.render(player_input, True, WHITE)
        screen.blit(input_render, (25, input_box_y + 5))

        hint = font.render("Type your answer, press ENTER", True, (150, 150, 150))
        screen.blit(hint, (20, input_box_y + 45))

        if result_message:
            result_render = font.render(result_message, True, result_color)
            screen.blit(result_render, (20, input_box_y + 80))
    else:
        hint_text = font.render("Press SPACE to generate an AI puzzle", True, WHITE)
        screen.blit(hint_text, (20, 20))

    pygame.display.flip()
    clock.tick(FPS)

pygame.quit()
sys.exit()