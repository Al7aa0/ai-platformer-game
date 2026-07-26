import pygame
import requests
import sys
import threading

# start pygame so we can use it
pygame.init()

# size of the game window
WIDTH, HEIGHT = 800, 400
screen = pygame.display.set_mode((WIDTH, HEIGHT))
pygame.display.set_caption("AI Puzzle Generator Test")

# this helps control game speed
clock = pygame.time.Clock()
FPS = 60

# the local address where Ollama (our AI) is running on this same computer
OLLAMA_URL = "http://localhost:11434/api/generate"

# basic colors used for text and background, in Red Green Blue format
WHITE = (255, 255, 255)
BLACK = (30, 30, 30)
LOADING_COLOR = (200, 180, 60)   # yellowish, shown while we're waiting for the AI to answer


def ask_ollama(prompt, model="llama3.2"):
    # sends a question to the AI and waits for its full answer back
    # stream=False means we want the complete answer at once, not typed out word by word
    response = requests.post(OLLAMA_URL, json={
        "model": model,
        "prompt": prompt,
        "stream": False
    })
    # the AI's reply comes back wrapped in extra info, we just want the actual text part
    data = response.json()
    return data["response"]


# this class handles asking the AI for a puzzle without freezing the whole game while we wait
class AIPuzzleRequest:
    def __init__(self):
        self.result = None      # will hold the AI's answer once it's ready
        self.loading = False    # true while we're currently waiting on the AI
        self.thread = None      # the background thread doing the actual waiting

    def start_request(self, prompt):
        # kicks off a new request to the AI on a separate thread
        # doing it this way means the game keeps running smoothly instead of freezing
        # for the few seconds it can take the AI to respond
        self.loading = True
        self.result = None
        self.thread = threading.Thread(target=self._run, args=(prompt,))
        self.thread.start()

    def _run(self, prompt):
        # this is the actual work that happens in the background thread
        try:
            answer = ask_ollama(prompt)
            self.result = answer
        except Exception as e:
            # if something goes wrong (Ollama not running, no internet, etc), don't crash -
            # just show the error message instead so we know what happened
            self.result = f"Error contacting AI: {e}"
        self.loading = False


# one shared object we use to manage all our AI puzzle requests
ai_request = AIPuzzleRequest()


def wrap_text(text, font, max_width):
    # takes one long line of text and breaks it into shorter lines
    # so it fits inside the game window instead of running off the edge
    words = text.split(" ")
    lines = []
    current_line = ""
    for word in words:
        test_line = current_line + word + " "
        if font.size(test_line)[0] < max_width:
            current_line = test_line   # still fits, keep building this line
        else:
            lines.append(current_line)  # line is full, save it and start a new one
            current_line = word + " "
    lines.append(current_line)   # don't forget the last line
    return lines


# font used to draw all the text in this test
font = pygame.font.SysFont(None, 28)

# the question we send to the AI - always the same one here since this is just a test
prompt_text = "Give me a short riddle for a jungle-themed puzzle door, one sentence, and its answer, keep it simple for a video game."

# main loop, keeps running until the window is closed
running = True
while running:

    # check for closing the window or pressing keys
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                running = False
            if event.key == pygame.K_SPACE and not ai_request.loading:
                # pressing space asks the AI for a fresh riddle, but only if we're not already waiting on one
                ai_request.start_request(prompt_text)

    screen.fill(BLACK)

    if ai_request.loading:
        # still waiting on the AI, show a simple loading message instead of a frozen screen
        loading_text = font.render("Generating puzzle... please wait", True, LOADING_COLOR)
        screen.blit(loading_text, (20, 20))
    elif ai_request.result:
        # we have an answer, split it into lines and draw each one
        lines = wrap_text(ai_request.result, font, WIDTH - 40)
        for i, line in enumerate(lines):
            line_render = font.render(line, True, WHITE)
            screen.blit(line_render, (20, 20 + i * 30))
    else:
        # nothing has happened yet, just show the instructions
        hint_text = font.render("Press SPACE to generate an AI puzzle riddle", True, WHITE)
        screen.blit(hint_text, (20, 20))

    # show everything we just drew, then wait a bit to keep a steady frame rate
    pygame.display.flip()
    clock.tick(FPS)

pygame.quit()
sys.exit()