import pygame
import requests
import sys
import threading

pygame.init()

WIDTH, HEIGHT = 800, 400
screen = pygame.display.set_mode((WIDTH, HEIGHT))
pygame.display.set_caption("AI Puzzle Generator Test")

clock = pygame.time.Clock()
FPS = 60

OLLAMA_URL = "http://localhost:11434/api/generate"

WHITE = (255, 255, 255)
BLACK = (30, 30, 30)
LOADING_COLOR = (200, 180, 60)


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
        self.result = None
        self.loading = False
        self.thread = None

    def start_request(self, prompt):
        self.loading = True
        self.result = None
        self.thread = threading.Thread(target=self._run, args=(prompt,))
        self.thread.start()

    def _run(self, prompt):
        try:
            answer = ask_ollama(prompt)
            self.result = answer
        except Exception as e:
            self.result = f"Error contacting AI: {e}"
        self.loading = False


ai_request = AIPuzzleRequest()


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


font = pygame.font.SysFont(None, 28)
prompt_text = "Give me a short riddle for a jungle-themed puzzle door, one sentence, and its answer, keep it simple for a video game."

running = True
while running:
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                running = False
            if event.key == pygame.K_SPACE and not ai_request.loading:
                ai_request.start_request(prompt_text)

    screen.fill(BLACK)

    if ai_request.loading:
        loading_text = font.render("Generating puzzle... please wait", True, LOADING_COLOR)
        screen.blit(loading_text, (20, 20))
    elif ai_request.result:
        lines = wrap_text(ai_request.result, font, WIDTH - 40)
        for i, line in enumerate(lines):
            line_render = font.render(line, True, WHITE)
            screen.blit(line_render, (20, 20 + i * 30))
    else:
        hint_text = font.render("Press SPACE to generate an AI puzzle riddle", True, WHITE)
        screen.blit(hint_text, (20, 20))

    pygame.display.flip()
    clock.tick(FPS)

pygame.quit()
sys.exit()