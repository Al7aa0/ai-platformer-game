import requests

OLLAMA_URL = "http://localhost:11434/api/generate"

def ask_ollama(prompt, model="llama3.2"):
    response = requests.post(OLLAMA_URL, json={
        "model": model,
        "prompt": prompt,
        "stream": False
    })
    data = response.json()
    return data["response"]

if __name__ == "__main__":
    answer = ask_ollama("Give me one short riddle about ice, just one sentence, no explanation.")
    print("AI says:", answer)