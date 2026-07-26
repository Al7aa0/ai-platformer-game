import pygame
import requests
import sys
import threading
import json

# start pygame so we can use it
pygame.init()

# size of the game window
WIDTH, HEIGHT = 800, 400
screen = pygame.display.set_mode((WIDTH, HEIGHT))
pygame.display.set_caption("AI Puzzle Generator - Structured")

# this helps control game speed
clock = pygame.time.Clock()
FPS = 60

# the local address where Ollama (our AI) is running on this same computer
OLLAMA_URL = "http://localhost:11434/api/generate"

# colors used for text and UI, in Red Green Blue format
WHITE = (255, 255, 255)
BLACK = (30, 30, 30)
LOADING_COLOR = (200, 180, 60)   # yellowish, shown while waiting on the AI
CORRECT_COLOR = (100, 255, 100)  # green, shown when the typed answer is right
WRONG_COLOR = (255, 100, 100)    # red, shown when the typed answer is wrong
INPUT_BOX_COLOR = (60, 60, 60)   # background color of the little text box the player types into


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


# this class handles asking the AI for a riddle and checking the player's answer against it
# unlike the earlier basic test, this version expects the AI to reply with a clear answer word,
# not just a plain sentence, so we can actually check if the player got it right
class AIPuzzleRequest:
    def __init__(self):
        self.riddle = None      # the riddle text itself, filled in once the AI responds
        self.answer = None      # the correct answer word, filled in once the AI responds
        self.loading = False    # true while we're waiting on the AI right now
        self.error = None       # holds a message if something went wrong and we used a backup instead
        self.thread = None      # the background thread doing the actual waiting

    def start_request(self):
        # kicks off a new request to the AI on a separate thread
        # this way the game keeps running smoothly instead of freezing while we wait a few seconds
        self.loading = True
        self.riddle = None
        self.answer = None
        self.error = None
        self.thread = threading.Thread(target=self._run)
        self.thread.start()

    def _run(self):
        # this is the actual work that happens on the background thread
        # we tell the AI exactly what format to reply in, so our code can read it properly afterward
        prompt = (
            "Create one short riddle for a jungle-themed video game puzzle door. "
            "Reply with ONLY valid JSON, no other text, no markdown, in this exact format: "
            '{"riddle": "the riddle text here", "answer": "a single simple word"} '
            "Keep the answer a single common lowercase word like fire, snake, water, vine, or similar."
        )
        try:
            raw_response = ask_ollama(prompt)

            # sometimes the AI wraps its reply in ```json code fences even when told not to
            # this cleans that out before we try to read it as real JSON data
            cleaned = raw_response.strip()
            cleaned = cleaned.replace("```json", "").replace("```", "").strip()

            # turn the AI's text reply into an actual Python dictionary we can pull values from
            data = json.loads(cleaned)
            self.riddle = data["riddle"]
            self.answer = data["answer"].strip().lower()
        except Exception as e:
            # if anything goes wrong (AI is off, bad formatting, etc), don't crash -
            # just use a safe backup riddle instead, so the puzzle still works
            self.error = f"AI response issue, using fallback puzzle. ({e})"
            self.riddle = "I have leaves but I am not a tree, I let you climb but might break free. What am I?"
            self.answer = "vine"

        self.loading = False


# one shared object that manages the current puzzle request and its answer
ai_request = AIPuzzleRequest()

# tracks what the player has currently typed as their answer
player_input = ""

# shows whether the last answer attempt was right or wrong
result_message = ""
result_color = WHITE

# font used to draw all the text on screen
font = pygame.font.SysFont(None, 26)


def wrap_text(text, font, max_width):
    # takes one long line of text and splits it into shorter lines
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

            # pressing space starts a new puzzle, but only if we don't already have one loading or ready
            elif event.key == pygame.K_SPACE and not ai_request.loading and ai_request.riddle is None:
                ai_request.start_request()

            # once a riddle exists, typing keys should go toward answering it instead
            elif ai_request.riddle is not None:
                if event.key == pygame.K_RETURN:
                    # pressing Enter checks the typed answer against the correct one
                    # .strip().lower() means capitalization and extra spaces don't matter
                    if player_input.strip().lower() == ai_request.answer:
                        result_message = "Correct! Door unlocked."
                        result_color = CORRECT_COLOR
                    else:
                        result_message = f"Wrong, try again. (Answer was: {ai_request.answer})"
                        result_color = WRONG_COLOR
                    player_input = ""   # clear the typed text either way, ready for another try
                elif event.key == pygame.K_BACKSPACE:
                    player_input = player_input[:-1]   # remove the last typed letter
                else:
                    # only accept letters being typed in, since the answer is always a simple word
                    if event.unicode.isalpha():
                        player_input += event.unicode

    screen.fill(BLACK)

    if ai_request.loading:
        # still waiting on the AI, show a loading message instead of a frozen screen
        loading_text = font.render("Generating puzzle... please wait", True, LOADING_COLOR)
        screen.blit(loading_text, (20, 20))

    elif ai_request.riddle:
        # if we had to fall back to the backup riddle, show a small note explaining why
        if ai_request.error:
            err_text = font.render(ai_request.error, True, (255, 150, 150))
            screen.blit(err_text, (20, 20))
            y_offset = 50   # push the riddle text down a bit to make room for this note
        else:
            y_offset = 20

        # draw the riddle text, split across multiple lines if it's too long
        lines = wrap_text(ai_request.riddle, font, WIDTH - 40)
        for i, line in enumerate(lines):
            line_render = font.render(line, True, WHITE)
            screen.blit(line_render, (20, y_offset + i * 30))

        # draw the box where the player's typed answer appears
        input_box_y = y_offset + len(lines) * 30 + 20
        pygame.draw.rect(screen, INPUT_BOX_COLOR, (20, input_box_y, 400, 35))
        input_render = font.render(player_input, True, WHITE)
        screen.blit(input_render, (25, input_box_y + 5))

        # a small instruction below the input box
        hint = font.render("Type your answer, press ENTER", True, (150, 150, 150))
        screen.blit(hint, (20, input_box_y + 45))

        # show whether the last guess was correct or wrong
        if result_message:
            result_render = font.render(result_message, True, result_color)
            screen.blit(result_render, (20, input_box_y + 80))
    else:
        # nothing has happened yet, just show the instructions
        hint_text = font.render("Press SPACE to generate an AI puzzle", True, WHITE)
        screen.blit(hint_text, (20, 20))

    # show everything we just drew, then wait a bit to keep a steady frame rate
    pygame.display.flip()
    clock.tick(FPS)

pygame.quit()
sys.exit()