"""Tiny web server for the chatbot — uses only Python's standard library (nothing to install).

Run:   python server.py
Open:  http://localhost:8000
"""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from bot import Chatbot

HOST, PORT = "127.0.0.1", 8000
PAGE = Path(__file__).with_name("index.html")
bot = Chatbot()


class Handler(BaseHTTPRequestHandler):
    def send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self.send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        elif self.path == "/name":
            self.send(200, json.dumps({"name": bot.name}).encode(), "application/json")
        else:
            self.send(404, b"Not found", "text/plain")

    def do_POST(self):
        if self.path != "/chat":
            return self.send(404, b"Not found", "text/plain")
        try:
            length = min(int(self.headers.get("Content-Length", 0)), 10_000)
            message = json.loads(self.rfile.read(length) or b"{}").get("message", "")
        except (ValueError, AttributeError):
            return self.send(400, b'{"error": "bad request"}', "application/json")
        bot.reload()  # pick up any edits to faq.json immediately
        result = bot.reply(str(message)[:500])
        self.send(200, json.dumps(result).encode(), "application/json")

    def log_message(self, fmt, *args):
        pass  # keep the terminal quiet


if __name__ == "__main__":
    print(f"{bot.name} is running at http://localhost:{PORT}  (Ctrl+C to stop)")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
