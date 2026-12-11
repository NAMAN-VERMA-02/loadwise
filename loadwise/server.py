"""Local planner for the viewer: edit the inputs in the browser, re-plan here.

    python -m loadwise.server            # http://127.0.0.1:8765
    python -m loadwise.server --config my_company.json

GET  /api/config  the starting config
POST /api/plan    {"config": {...}, "seed": 1, "fill": 0.85} -> plan JSON
Anything else is served from viewer/dist (run `npm run build` in viewer/).
Binds to 127.0.0.1 unless --host/HOST says otherwise (the hosted demo uses 0.0.0.0). One plan at a time: a second request waits.
"""
from __future__ import annotations

import argparse
import json
import os
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .export import plan_payload
from .fleet import DEMO_CONFIG, ConfigError, load_config

ROOT = Path(__file__).resolve().parents[1]
MAX_BODY = 1_000_000
MAX_TRUCKS = 12  # keeps one request from tying the machine up for an hour
PLAN_LOCK = threading.Lock()


class Handler(SimpleHTTPRequestHandler):
    start_config: dict = {}

    def do_GET(self):
        if self.path == "/api/config":
            return self._json(200, self.start_config)
        return super().do_GET()

    def do_POST(self):
        if self.path != "/api/plan":
            return self._json(404, {"error": "unknown endpoint"})
        size = int(self.headers.get("Content-Length") or 0)
        if size <= 0 or size > MAX_BODY:
            return self._json(413, {"error": f"request body must be 1 byte to {MAX_BODY} bytes"})
        try:
            body = json.loads(self.rfile.read(size))
            cfg = load_config(body["config"])
            seed = int(body.get("seed", 1))
            fill = float(body.get("fill", 0.85))
            if not 0.1 <= fill <= 1.5:
                raise ConfigError("fill must be between 0.1 and 1.5")
            if len(cfg.vehicles) > MAX_TRUCKS:
                raise ConfigError(f"at most {MAX_TRUCKS} trucks per plan")
        except (ValueError, KeyError, TypeError) as e:  # ConfigError is a ValueError
            return self._json(400, {"error": str(e)})
        with PLAN_LOCK:
            data = plan_payload(cfg, seed, fill)
        data["config"] = body["config"]
        self._json(200, data)

    def _json(self, status: int, data: dict) -> None:
        raw = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(DEMO_CONFIG))
    ap.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8765)))
    args = ap.parse_args()
    Handler.start_config = json.loads(Path(args.config).read_text())
    load_config(Handler.start_config)  # fail at start, not on the first request
    handler = partial(Handler, directory=str(ROOT / "viewer" / "dist"))
    server = ThreadingHTTPServer((args.host, args.port), handler)
    print(f"loadwise planner on http://{args.host}:{args.port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
