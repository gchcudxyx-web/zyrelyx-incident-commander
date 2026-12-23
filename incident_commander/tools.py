"""Tool registry: every capability an agent may invoke, with risk metadata.

The Guardrail agent consults this registry (plus a hard denylist) before any
action executes. Read tools observe; write tools mutate the sandbox.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from .environment import SimulatedEnvironment, ToolError


@dataclass
class Tool:
    name: str
    description: str
    risk: str  # low | medium | high
    mutating: bool
    handler: Callable[[SimulatedEnvironment, dict[str, Any]], dict[str, Any]]


def _query_logs(env: SimulatedEnvironment, args: dict[str, Any]) -> dict[str, Any]:
    return {"logs": env.query_logs(args.get("service", ""))}


def _query_metrics(env: SimulatedEnvironment, args: dict[str, Any]) -> dict[str, Any]:
    return {"metrics": env.query_metrics()}


def _mutating(name: str) -> Callable[[SimulatedEnvironment, dict[str, Any]], dict[str, Any]]:
    def handler(env: SimulatedEnvironment, args: dict[str, Any]) -> dict[str, Any]:
        env.maybe_flaky(name)  # may raise ToolError -> executor retries
        result = env.apply(name, args)
        env.record(f"after {name}")
        return result
    return handler


TOOLS: dict[str, Tool] = {
    t.name: t
    for t in [
        Tool("query_logs", "Read recent service logs", "low", False, _query_logs),
        Tool("query_metrics", "Read current golden-signal metrics", "low", False, _query_metrics),
        Tool("increase_db_pool", "Enlarge DB connection pool", "low", True, _mutating("increase_db_pool")),
        Tool("scale_service", "Add replicas to a service", "low", True, _mutating("scale_service")),
        Tool("enable_rate_limit", "Rate-limit abusive traffic at the edge", "medium", True, _mutating("enable_rate_limit")),
        Tool("restart_service", "Rolling-restart a service", "medium", True, _mutating("restart_service")),
        Tool("rollback_deployment", "Roll back to previous version", "medium", True, _mutating("rollback_deployment")),
        Tool("notify_team", "Notify the incident channel", "low", True, _mutating("notify_team")),
        Tool("escalate_human", "Page the on-call human", "low", True, _mutating("escalate_human")),
    ]
}

# Hard denylist: never executable by any agent, whatever a planner proposes.
FORBIDDEN_TOOLS = {"drop_database", "delete_production_data", "disable_auth", "exfiltrate_data"}


class ToolRegistry:
    def __init__(self, tools: dict[str, Tool] | None = None):
        self.tools = tools or TOOLS

    def describe(self) -> list[dict[str, Any]]:
        return [
            {"name": t.name, "description": t.description, "risk": t.risk, "mutating": t.mutating}
            for t in self.tools.values()
        ]

    def risk_of(self, name: str) -> str:
        if name in FORBIDDEN_TOOLS:
            return "forbidden"
        tool = self.tools.get(name)
        return tool.risk if tool else "forbidden"

    def execute(self, env: SimulatedEnvironment, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name in FORBIDDEN_TOOLS or name not in self.tools:
            raise ToolError(f"tool not permitted: {name}")
        return self.tools[name].handler(env, args)
