"""A tiny fake Ollama server for tests. It speaks just enough of POST /api/chat.

    with FakeOllama(answer='{"type": "bar"}') as fake:
        ... call your code with host=fake.url ...
        fake.last_request   # the JSON body your code sent
"""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer


class FakeOllama:
    def __init__(self, answer='{"type": "bar"}', status=200, error=None, delay=0.0, needs_room=None):
        self.answer, self.status, self.error, self.delay = answer, status, error, delay
        self.needs_room = needs_room          # refuse, as Ollama does, any request with less room (num_ctx) than this
        self.last_request = None
        self.rooms = []                       # the num_ctx of every request (None when not sent)
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):          # keep test output quiet
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                outer.last_request = json.loads(self.rfile.read(length) or b"{}")
                time.sleep(outer.delay)
                room = outer.last_request.get("options", {}).get("num_ctx")
                outer.rooms.append(room)
                status = outer.status
                if outer.needs_room and (room or 4096) < outer.needs_room:
                    status, outer.error = 400, f"request exceeds the available context size ({room or 4096} tokens)"
                if status != 200:
                    body = json.dumps({"error": outer.error or "something went wrong"})
                else:
                    body = json.dumps({"model": outer.last_request.get("model"), "done": True,
                                       "message": {"role": "assistant", "content": outer.answer}})
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                try:
                    self.wfile.write(body.encode())
                except (BrokenPipeError, ConnectionResetError):
                    pass

        self._server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_port}"

    def __enter__(self):
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._server.shutdown()
        self._server.server_close()
