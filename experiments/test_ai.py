import requests

# this is the local web address where Ollama (our AI) runs automatically once installed
# "localhost" means this computer only, so nothing here ever goes out to the internet
OLLAMA_URL = "http://localhost:11434/api/generate"


def ask_ollama(prompt, model="llama3.2"):
    # sends a question (called a "prompt") to the AI and waits for its full answer back
    # model="llama3.2" tells Ollama which AI model to use to answer the question
    # stream=False means we want the complete answer in one go, not typed out word by word
    response = requests.post(OLLAMA_URL, json={
        "model": model,
        "prompt": prompt,
        "stream": False
    })

    # the AI's reply comes back packed inside a bunch of extra information (a dictionary)
    # we only care about the actual text answer, which is stored under the key "response"
    data = response.json()
    return data["response"]


# this part only runs if we start this file directly (by typing "python test_ai.py")
# it will NOT run if this file is ever imported into another file instead
if __name__ == "__main__":
    # ask the AI a simple test question, just to prove the connection works
    answer = ask_ollama("Give me one short riddle about ice, just one sentence, no explanation.")

    # print the AI's answer to the terminal so we can see it worked
    print("AI says:", answer)