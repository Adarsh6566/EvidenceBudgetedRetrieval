"""A stand-in for the model server, for smoke tests only (standard library only; no model, no network beyond the address it is given).

    python deploy/stub_ollama.py --host 0.0.0.0 --port 11435

It speaks the two requests the API's model transport may send (GET /api/tags, POST /api/chat) and answers the two prompts of the research engine the way the test fakes do:
"analyse" finds the entity and attribute in the question, "read" finds the statements "The deployment region of X is V." and "The service tier of X is tier-N." in the text.
Every request is recorded in ``requests`` (method, path), so a test can prove what did, and what did not, reach the model server. Anything else answers 404 and is recorded too.
"""

from __future__ import annotations

import argparse
import http.server
import json
import re
import threading
import time

REGION = re.compile(r"The deployment region of (?P<s>[A-Z][A-Za-z ]+?) is (?P<v>[\w-]+)\.")
TIER = re.compile(r"The service tier of (?P<s>[A-Z][A-Za-z ]+?) is (?P<v>tier-\d)\.")
ENTITIES = ("Orion Gateway", "Quartz Ledger")
WORDS = {"region": "region", "tier": "tier"}
MODEL = "stub-model:latest"


def answer(user: str) -> str:
    if user.startswith("Question:"):
        question = user.split("\n", 1)[0]
        subject = next((e for e in ENTITIES if e in question), None)
        attribute = next((a for w, a in WORDS.items() if w in question.lower()), None)
        return json.dumps({"subject": subject, "attribute": attribute})
    statements = []
    for attribute, pattern in (("region", REGION), ("tier", TIER)):
        for m in pattern.finditer(user.split("\n\nAttributes", 1)[0]):
            statements.append({"subject": m["s"], "attribute": attribute, "value": m["v"], "quote": m.group(0)})
    return json.dumps({"statements": statements})


class StubServer:
    def __init__(self, host: str = "127.0.0.1", port: int = 0, delay: float = 0.0, tags_bytes: int = 0) -> None:
        self.requests = []
        self.delay = delay            # seconds each chat answer takes (to test queueing and concurrency)
        self.tags_bytes = tags_bytes  # pad the /api/tags answer to this size (to test response limits)
        stub = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, status, payload):
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _handle(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""
                stub.requests.append((self.command, self.path))
                if (self.command, self.path) == ("GET", "/api/tags"):
                    return self._send(200, {"models": [{"name": MODEL}], "padding": "x" * stub.tags_bytes})
                if (self.command, self.path) == ("POST", "/api/chat"):
                    time.sleep(stub.delay)
                    messages = json.loads(body.decode() or "{}").get("messages", [])
                    user = next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "")
                    return self._send(200, {"model": MODEL, "message": {"role": "assistant", "content": answer(user)}, "done": True, "done_reason": "stop",
                                            "prompt_eval_count": 10, "eval_count": 5})
                return self._send(404, {"error": "not found"})

            do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = _handle

        class Server(http.server.ThreadingHTTPServer):
            allow_reuse_address = False  # on Windows address reuse would let two stubs share one port and answer for each other

        self.server = Server((host, port), Handler)
        self.port = self.server.server_address[1]
        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def start(self) -> "StubServer":
        self._thread.start()
        return self

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def count(self, method: str, path: str) -> int:
        return sum(1 for r in self.requests if r == (method, path))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=11435)
    parser.add_argument("--delay", type=float, default=0.0)
    parser.add_argument("--tags-bytes", type=int, default=0)
    args = parser.parse_args(argv)
    stub = StubServer(args.host, args.port, args.delay, args.tags_bytes)
    print(f"stub model server on {args.host}:{stub.port}", flush=True)
    try:
        stub.server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
