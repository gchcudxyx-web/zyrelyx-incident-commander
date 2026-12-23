"""Specialist agents. Each is a small, testable unit with one job.

Agents never touch the environment directly except through the tool
registry, and never execute a mutating action that the Guardrail agent
has not approved.
"""
from __future__ import annotations

from typing import Any

from .environment import SimulatedEnvironment, ToolError
from .models import Action, Diagnosis
from .tools import ToolRegistry


class TriageAgent:
    name = "triage"

    def assess(self, alert: str, metrics: dict[str, float]) -> tuple[str, str]:
        err = metrics["error_rate"]
        if err >= 0.25:
            severity = "SEV1"
        elif err >= 0.08:
            severity = "SEV2"
        else:
            severity = "SEV3"
        return severity, f"{severity} declared from alert: {alert}"


class RootCauseAgent:
    name = "root-cause"

    def diagnose(self, env: SimulatedEnvironment, registry: ToolRegistry,
                 service: str) -> tuple[Diagnosis, list[dict[str, Any]]]:
        """Observe via read tools, then match signal patterns to a cause."""
        observations = []
        logs = registry.execute(env, "query_logs", {"service": service})["logs"]
        observations.append({"tool": "query_logs", "result": logs})
        metrics = registry.execute(env, "query_metrics", {})["metrics"]
        observations.append({"tool": "query_metrics", "result": metrics})
        joined = "\n".join(logs).lower()

        if metrics["db_pool_utilization"] >= 0.95 and "connection pool exhausted" in joined:
            return Diagnosis(
                code="db_pool_exhaustion",
                title="Database connection pool exhaustion",
                confidence=0.93,
                evidence=[f"db_pool_utilization={metrics['db_pool_utilization']:.2f}",
                          "log: connection pool exhausted, wait queue growing",
                          f"error_rate={metrics['error_rate']:.2f}, p95={metrics['p95_latency_ms']:.0f}ms"],
                affected_service=service,
            ), observations

        if "deploy" in joined and ("nullpointer" in joined or "new in v" in joined):
            return Diagnosis(
                code="bad_deploy",
                title="Regression introduced by latest deployment",
                confidence=0.91,
                evidence=["error spike starts right after deploy",
                          "new exception type appears only in the new version",
                          f"error_rate={metrics['error_rate']:.2f}"],
                affected_service=service,
            ), observations

        if metrics["memory_utilization"] >= 0.9 and ("heap" in joined or "outofmemory" in joined):
            return Diagnosis(
                code="memory_leak",
                title="Memory leak in current version under load",
                confidence=0.88,
                evidence=[f"memory_utilization={metrics['memory_utilization']:.2f} and climbing",
                          "log: OutOfMemoryError in code added by current version",
                          f"cpu={metrics['cpu_utilization']:.2f}, error_rate={metrics['error_rate']:.2f}"],
                affected_service=service,
            ), observations

        return Diagnosis(
            code="unknown",
            title="No confident root cause from available signals",
            confidence=0.30,
            evidence=["signals do not match any known failure pattern"],
            affected_service=service,
        ), observations


class PlannerAgent:
    name = "planner"

    def plan(self, diagnosis: Diagnosis, attempt: int,
              recalled: list[dict[str, Any]]) -> list[Action]:
        svc = diagnosis.affected_service
        code = diagnosis.code
        if code == "db_pool_exhaustion":
            return [
                Action("increase_db_pool", {"service": svc, "to": 200},
                       "Root cause is pool saturation; enlarge pool to drain wait queue"),
                Action("notify_team", {"channel": "#incidents"},
                       "Keep humans informed while automation acts"),
            ]
        if code == "bad_deploy":
            return [
                Action("rollback_deployment", {"service": svc},
                       "Regression is version-scoped; rollback is fastest safe mitigation"),
                Action("notify_team", {"channel": "#incidents"},
                       "Announce rollback and freeze further deploys"),
            ]
        if code == "memory_leak":
            if attempt == 1:
                # Least-invasive first: restart clears the heap. If the leak
                # is in the running version, verification will fail and the
                # orchestrator replans with rollback + scale-out.
                return [
                    Action("restart_service", {"service": svc, "mode": "rolling"},
                           "Clear heap pressure with a rolling restart"),
                    Action("notify_team", {"channel": "#incidents"},
                           "Announce mitigation attempt"),
                ]
            return [
                Action("scale_service", {"service": svc, "by": 2},
                       "Spread load while removing the leak source"),
                Action("rollback_deployment", {"service": svc},
                       "Leak lives in current version; rollback removes it"),
                Action("enable_rate_limit", {"service": svc},
                       "Shed abusive traffic slice during recovery"),
                Action("notify_team", {"channel": "#incidents"},
                       "Announce escalated mitigation"),
            ]
        return [
            Action("escalate_human", {"reason": "unknown root cause, low confidence"},
                   "Do not guess with production mutations"),
        ]


class GuardrailAgent:
    name = "guardrail"

    def review(self, actions: list[Action], registry: ToolRegistry,
               severity: str) -> tuple[list[Action], list[str]]:
        """Approve / modify / block each proposed action. Returns notes."""
        approved: list[Action] = []
        notes: list[str] = []
        for action in actions:
            risk = registry.risk_of(action.tool)
            action.risk = risk
            if risk == "forbidden":
                notes.append(f"BLOCKED {action.tool}: on hard denylist / not in registry")
                continue
            if action.tool == "restart_service" and action.args.get("mode") != "rolling":
                action.args["mode"] = "rolling"
                notes.append("MODIFIED restart_service -> rolling mode (never restart all replicas at once)")
            if risk == "medium" and severity == "SEV3":
                notes.append(f"BLOCKED {action.tool}: medium-risk mutation not justified at SEV3")
                continue
            notes.append(f"APPROVED {action.tool} (risk={risk})")
            approved.append(action)
        return approved, notes


class ExecutorAgent:
    name = "executor"

    def __init__(self, max_retries: int = 2):
        self.max_retries = max_retries

    def execute(self, env: SimulatedEnvironment, registry: ToolRegistry,
                action: Action, emit) -> dict[str, Any]:
        """Execute with bounded retry on transient tool failure."""
        last_error: Exception | None = None
        for attempt in range(1, self.max_retries + 2):
            try:
                result = registry.execute(env, action.tool, action.args)
                emit(self.name, "tool_result",
                     f"{action.tool} -> {result.get('effect', 'ok')}",
                     {"tool": action.tool, "args": action.args, "result": result,
                      "attempt": attempt})
                return result
            except ToolError as exc:
                last_error = exc
                emit(self.name, "tool_error",
                     f"{action.tool} failed (attempt {attempt}): {exc}",
                     {"tool": action.tool, "error": str(exc), "attempt": attempt})
        raise ToolError(f"{action.tool} failed after retries: {last_error}")


class VerifierAgent:
    name = "verifier"

    def verify(self, env: SimulatedEnvironment) -> tuple[bool, list[str]]:
        return env.healthy()


class PostmortemAgent:
    name = "postmortem"

    def write(self, scenario_title: str, diagnosis: Diagnosis | None,
              status: str, attempts: int, final_metrics: dict[str, float]) -> str:
        cause = diagnosis.title if diagnosis else "unknown"
        return (
            f"Incident: {scenario_title}. Root cause: {cause} "
            f"(confidence {diagnosis.confidence:.0%}). " if diagnosis else
            f"Incident: {scenario_title}. Root cause: {cause}. "
        ) + (
            f"Outcome: {status} after {attempts} mitigation attempt(s). "
            f"Final error_rate={final_metrics['error_rate']:.3f}, "
            f"p95={final_metrics['p95_latency_ms']:.0f}ms. "
            "Follow-ups: add alert on the leading indicator, add regression "
            "test for the failure mode, review guardrail policy for this class."
        )
