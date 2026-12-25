"""Fake HVAC web server: serves a captured index.cgx and applies evo.xml writes."""
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

FIXTURE = Path(__file__).parent / "fixtures" / "index.cgx"


class FakeMachine:
    def __init__(self):
        self.xml = FIXTURE.read_text(encoding="utf-8-sig")
        self.requests = []
        self.undo_writes = 0  # the controller sometimes reverts a write right away
        machine = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                machine.requests.append(self.path)
                write = re.fullmatch(r"/evo\.xml\?(\w+)=([^?]+)\?\d+", self.path)
                if write:
                    if machine.undo_writes:
                        machine.undo_writes -= 1
                    else:
                        machine.apply(*write.groups())
                    body = "<form/>"
                elif self.path == "/index.cgx":
                    body = machine.xml
                else:
                    self.send_error(404)
                    return
                data = body.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/xml")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def apply(self, var, value):
        self.xml = re.sub(
            rf"(<id>{var}</id><(on|value)>)[^<]*", lambda m: m.group(1) + value, self.xml
        )

    def close(self):
        self.server.shutdown()
        self.server.server_close()
