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
    def __init__(self, answer='{"type": "bar"}', status=200, error=None, delay=0.0):
        self.answer, self.status, self.error, self.delay = answer, status, error, delay
        self.last_request = None
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):          # keep test output quiet
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                outer.last_request = json.loads(self.rfile.read(length) or b"{}")
                time.sleep(outer.delay)
                if outer.status != 200:
                    body = json.dumps({"error": outer.error or "something went wrong"})
                else:
                    body = json.dumps({"model": outer.last_request.get("model"), "done": True,
                                       "message": {"role": "assistant", "content": outer.answer}})
                self.send_response(outer.status)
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
