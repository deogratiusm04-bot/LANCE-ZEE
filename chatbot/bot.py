"""Rule-based chatbot brain.

How it works:
  1. Clean the user's message (lowercase, strip punctuation).
  2. Compare it to every pattern in faq.json and give each a score.
  3. Pick the intent with the best score; if no score is good enough, use a fallback reply.
"""

import json
import random
import re
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path

FAQ_FILE = Path(__file__).with_name("faq.json")
MATCH_THRESHOLD = 0.6  # 0..1 — raise it to make the bot stricter


def clean(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^\w\s']", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def score(message: str, pattern: str) -> float:
    """How well does the message match one pattern? Returns 0..1."""
    if message == pattern:
        return 1.0
    # Whole pattern appears inside the message as words, e.g. "hello there" contains "hello".
    if re.search(rf"\b{re.escape(pattern)}\b", message):
        return 0.9
    # Fuzzy match catches typos, e.g. "helo" or "wat time is it".
    fuzzy = SequenceMatcher(None, message, pattern).ratio()
    # Word overlap catches reordered questions.
    msg_words, pat_words = set(message.split()), set(pattern.split())
    overlap = len(msg_words & pat_words) / len(pat_words) if pat_words else 0
    return max(fuzzy, overlap * 0.85)


class Chatbot:
    def __init__(self, faq_path: Path = FAQ_FILE):
        self.faq_path = faq_path
        self.reload()

    def reload(self) -> None:
        """Re-read faq.json, so edits take effect without restarting."""
        data = json.loads(self.faq_path.read_text(encoding="utf-8"))
        self.name = data.get("bot_name", "Bot")
        self.fallback = data["fallback"]
        self.intents = data["intents"]
        for intent in self.intents:
            intent["clean_patterns"] = [clean(p) for p in intent["patterns"]]

    def fill(self, reply: str) -> str:
        now = datetime.now()
        return reply.format(
            bot_name=self.name,
            time=now.strftime("%H:%M"),
            date=now.strftime("%A, %d %B %Y"),
        )

    def best_intent(self, message: str):
        best, best_key = None, (0.0, 0)
        for intent in self.intents:
            for pattern in intent["clean_patterns"]:
                # On a tie, the longer (more specific) pattern wins:
                # "habari, unaitwa nani?" -> name question, not just a greeting.
                key = (score(message, pattern), len(pattern))
                if key > best_key:
                    best, best_key = intent, key
        return best, best_key[0]

    def reply(self, text: str) -> dict:
        message = clean(text)
        if not message:
            return {"reply": "Please type something 🙂", "intent": None, "confidence": 0}
        intent, confidence = self.best_intent(message)
        if intent is None or confidence < MATCH_THRESHOLD:
            return {"reply": random.choice(self.fallback), "intent": None, "confidence": round(confidence, 2)}
        return {
            "reply": self.fill(random.choice(intent["responses"])),
            "intent": intent["tag"],
            "confidence": round(confidence, 2),
        }


if __name__ == "__main__":
    # Quick terminal test: python bot.py
    bot = Chatbot()
    print(f"{bot.name}: Hi! Type 'quit' to exit.")
    while (text := input("You: ")).lower() not in {"quit", "exit"}:
        print(f"{bot.name}: {bot.reply(text)['reply']}")
