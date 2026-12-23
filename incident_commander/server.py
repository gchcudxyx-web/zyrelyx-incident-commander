"""Zero-dependency HTTP server: JSON API + Web UI (stdlib http.server)."""
from __future__ import annotations

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .orchestrator import Orchestrator
from .scenarios import list_scenarios

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
RUNS: dict[str, dict[str, Any]] = {}
RUNS_LOCK = threading.Lock()
ORCHESTRATOR = Orchestrator()


class Handler(BaseHTTPRequestHandler):
    server_version = "IncidentCommander/1.0"

    # -- helpers ----------------------------------------------------------
    def _send_json(self, payload: Any, status: int = 200) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: Path, content_type: str) -> None:
        try:
            body = path.read_bytes()
        except OSError:
            self._send_json({"error": "not found"}, 404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args: Any) -> None:  # keep logs clean
        pass

    # -- routes ------------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802 (stdlib naming)
        if self.path in ("/", "/index.html"):
            self._send_file(STATIC_DIR / "index.html", "text/html; charset=utf-8")
        elif self.path == "/api/health":
            self._send_json({"status": "ok", "service": "incident-commander",
                             "reasoning_provider": ORCHESTRATOR.provider.name})
        elif self.path == "/api/scenarios":
            self._send_json({"scenarios": list_scenarios()})
        elif self.path == "/api/tools":
            self._send_json({"tools": ORCHESTRATOR.registry.describe()})
        elif self.path == "/api/memory":
            self._send_json({"incidents": ORCHESTRATOR.memory.all()})
        elif self.path.startswith("/api/runs/"):
            run_id = self.path.rsplit("/", 1)[-1]
            with RUNS_LOCK:
                run = RUNS.get(run_id)
            if run:
                self._send_json(run)
            else:
                self._send_json({"error": f"unknown run: {run_id}"}, 404)
        else:
            self._send_json({"error": "not found"}, 404)

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/api/run":
            self._send_json({"error": "not found"}, 404)
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            payload = json.loads(self.rfile.read(length) or b"{}")
            scenario_id = str(payload.get("scenario_id", ""))
        except (ValueError, json.JSONDecodeError):
            self._send_json({"error": "invalid JSON body"}, 400)
            return
        try:
            result = ORCHESTRATOR.run(scenario_id).to_dict()
        except KeyError as exc:
            self._send_json({"error": str(exc)}, 400)
            return
        with RUNS_LOCK:
            RUNS[result["run_id"]] = result
        self._send_json(result)


def serve(host: str = "0.0.0.0", port: int | None = None) -> None:
    port = port or int(os.environ.get("PORT", "8000"))
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"Incident Commander listening on http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()
