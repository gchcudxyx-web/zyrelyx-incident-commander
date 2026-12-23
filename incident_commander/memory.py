"""Incident memory: recall similar past incidents, store every run."""
from __future__ import annotations

import json
import os
import threading
from typing import Any


class IncidentMemory:
    """Thread-safe in-memory store with optional JSON-file persistence.

    Set INCIDENT_MEMORY_FILE to a path to persist across restarts (e.g. a
    mounted volume in deployment). Default: process memory only.
    """

    def __init__(self, path: str | None = None):
        self.path = path or os.environ.get("INCIDENT_MEMORY_FILE") or None
        self._lock = threading.Lock()
        self._records: list[dict[str, Any]] = [
            {
                "diagnosis_code": "db_pool_exhaustion",
                "summary": "2026-11-18 api pool exhaustion during sale event; "
                           "raising pool 50->200 resolved in 4 minutes.",
                "resolution": "increase_db_pool",
                "outcome": "resolved",
            },
            {
                "diagnosis_code": "memory_leak",
                "summary": "2026-10-02 worker OOM after cache change; restart only "
                           "bought ~10 minutes, rollback was the real fix.",
                "resolution": "rollback_deployment",
                "outcome": "resolved",
            },
        ]
        if self.path and os.path.exists(self.path):
            try:
                with open(self.path, encoding="utf-8") as fh:
                    self._records.extend(json.load(fh))
            except (OSError, json.JSONDecodeError):
                pass  # corrupt memory must never block incident handling

    def recall(self, diagnosis_code: str) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._records if r.get("diagnosis_code") == diagnosis_code]

    def store(self, record: dict[str, Any]) -> None:
        with self._lock:
            self._records.append(record)
            if self.path:
                try:
                    with open(self.path, "w", encoding="utf-8") as fh:
                        json.dump(self._records[2:], fh, indent=2)  # skip seeds
                except OSError:
                    pass

    def all(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._records]
