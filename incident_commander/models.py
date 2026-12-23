"""Core data models shared by agents, tools and the orchestrator."""
from __future__ import annotations

import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any


def now_ms() -> int:
    return int(time.time() * 1000)


@dataclass
class Event:
    seq: int
    ts_ms: int
    agent: str
    kind: str
    message: str
    data: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Action:
    tool: str
    args: dict[str, Any] = field(default_factory=dict)
    rationale: str = ""
    risk: str = "low"  # low | medium | high | forbidden

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Diagnosis:
    code: str
    title: str
    confidence: float
    evidence: list[str]
    affected_service: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RunResult:
    run_id: str
    scenario_id: str
    status: str  # resolved | escalated
    severity: str
    diagnosis: dict[str, Any] | None
    events: list[dict[str, Any]]
    metrics_history: list[dict[str, Any]]
    final_metrics: dict[str, Any]
    attempts: int
    postmortem: str
    reasoning_provider: str
    recalled_incidents: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def new_run_id() -> str:
    return "run-" + uuid.uuid4().hex[:10]
