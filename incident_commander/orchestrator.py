"""Orchestrator: explicit state machine driving the specialist agents.

States: DETECTED -> TRIAGED -> DIAGNOSED -> PLANNED -> GUARDED ->
EXECUTING -> VERIFYING -> RESOLVED | REPLANNING (loop) | ESCALATED ->
POSTMORTEM. Every transition and tool call lands in the audit trail.
"""
from __future__ import annotations

from typing import Any

from .agents import (ExecutorAgent, GuardrailAgent, PlannerAgent,
                     PostmortemAgent, RootCauseAgent, TriageAgent,
                     VerifierAgent)
from .environment import SimulatedEnvironment, ToolError
from .llm import provider_from_env
from .memory import IncidentMemory
from .models import Action, Event, RunResult, new_run_id, now_ms
from .scenarios import get_scenario
from .tools import ToolRegistry


class Orchestrator:
    def __init__(self, registry: ToolRegistry | None = None,
                 memory: IncidentMemory | None = None,
                 provider=None, max_attempts: int = 3):
        self.registry = registry or ToolRegistry()
        self.memory = memory or IncidentMemory()
        self.provider = provider or provider_from_env()
        self.max_attempts = max_attempts
        self.triage = TriageAgent()
        self.root_cause = RootCauseAgent()
        self.planner = PlannerAgent()
        self.guardrail = GuardrailAgent()
        self.executor = ExecutorAgent()
        self.verifier = VerifierAgent()
        self.postmortem_agent = PostmortemAgent()

    def run(self, scenario_id: str) -> RunResult:
        scenario = get_scenario(scenario_id)
        env = SimulatedEnvironment(scenario)
        events: list[Event] = []

        def emit(agent: str, kind: str, message: str, data: dict[str, Any] | None = None):
            events.append(Event(seq=len(events) + 1, ts_ms=now_ms(), agent=agent,
                                kind=kind, message=message, data=data or {}))

        emit("orchestrator", "state", f"DETECTED: {scenario['alert']}",
             {"scenario": scenario_id, "title": scenario["title"]})

        severity, triage_msg = self.triage.assess(scenario["alert"], env.query_metrics())
        emit("triage", "state", f"TRIAGED: {triage_msg}", {"severity": severity})

        diagnosis, observations = self.root_cause.diagnose(
            env, self.registry, scenario["affected_service"])
        for obs in observations:
            emit("root-cause", "observation", f"{obs['tool']} returned evidence",
                 {"tool": obs["tool"]})
        emit("root-cause", "diagnosis",
             f"DIAGNOSED: {diagnosis.title} (confidence {diagnosis.confidence:.0%})",
             diagnosis.to_dict())

        recalled = self.memory.recall(diagnosis.code)
        if recalled:
            emit("memory", "recall",
                 f"Recalled {len(recalled)} similar past incident(s)",
                 {"recalled": recalled})

        status = "escalated"
        attempts = 0
        for attempt in range(1, self.max_attempts + 1):
            attempts = attempt
            plan = self.planner.plan(diagnosis, attempt, recalled)
            emit("planner", "plan",
                 f"PLANNED (attempt {attempt}): " +
                 ", ".join(a.tool for a in plan),
                 {"actions": [a.to_dict() for a in plan]})

            approved, notes = self.guardrail.review(plan, self.registry, severity)
            for note in notes:
                emit("guardrail", "review", note)
            emit("guardrail", "state",
                 f"GUARDED: {len(approved)}/{len(plan)} actions approved")

            if not approved:
                emit("orchestrator", "state", "ESCALATED: no approved actions")
                break

            emit("executor", "state", "EXECUTING approved plan")
            execution_failed = False
            for action in approved:
                try:
                    self.executor.execute(env, self.registry, action, emit)
                except ToolError as exc:
                    execution_failed = True
                    emit("executor", "error", f"Giving up on {action.tool}: {exc}")
                    break
            if execution_failed:
                continue  # replan

            healthy, failures = self.verifier.verify(env)
            env.record("verification")
            if healthy:
                emit("verifier", "state",
                     "VERIFYING: all golden signals within thresholds -> RESOLVED",
                     {"metrics": env.query_metrics()})
                status = "resolved"
                break
            emit("verifier", "state",
                 "VERIFYING: still unhealthy (" + "; ".join(failures) + ") -> REPLANNING",
                 {"failures": failures, "metrics": env.query_metrics()})
            if diagnosis.code == "unknown":
                break
        else:
            emit("orchestrator", "state",
                 f"ESCALATED: not resolved after {self.max_attempts} attempts")

        if status != "resolved" and not env.flags.get("escalated"):
            try:
                self.executor.execute(
                    env, self.registry,
                    Action(
                        "escalate_human",
                        {"reason": f"{scenario['title']} not auto-resolved"},
                        "Hand off to a human with the full audit trail"),
                    emit)
            except ToolError:
                pass

        final_metrics = env.query_metrics()
        fallback = self.postmortem_agent.write(
            scenario["title"], diagnosis, status, attempts, final_metrics)
        postmortem = self.provider.narrate(
            f"Write a 3-sentence postmortem. Facts: {fallback}", fallback)
        emit("postmortem", "state", "POSTMORTEM written", {"postmortem": postmortem})

        self.memory.store({
            "diagnosis_code": diagnosis.code,
            "summary": postmortem,
            "resolution": status,
            "outcome": status,
        })

        return RunResult(
            run_id=new_run_id(),
            scenario_id=scenario_id,
            status=status,
            severity=severity,
            diagnosis=diagnosis.to_dict(),
            events=[e.to_dict() for e in events],
            metrics_history=env.metrics_history,
            final_metrics={k: round(v, 4) for k, v in final_metrics.items()},
            attempts=attempts,
            postmortem=postmortem,
            reasoning_provider=self.provider.name,
            recalled_incidents=recalled,
        )
