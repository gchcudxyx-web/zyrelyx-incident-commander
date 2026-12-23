"""Sandboxed simulated production environment.

Tools really execute against this environment and mutate its state, so the
agent loop's verification step observes genuine before/after metrics rather
than scripted text. No real infrastructure, accounts or credentials involved.
"""
from __future__ import annotations

import copy
from typing import Any


class ToolError(RuntimeError):
    """Raised by a tool when execution fails (possibly transiently)."""


class SimulatedEnvironment:
    def __init__(self, scenario: dict[str, Any]):
        self.scenario = scenario
        self.fault = scenario["fault"]
        self.services: dict[str, dict[str, Any]] = copy.deepcopy(scenario["services"])
        self.metrics: dict[str, float] = dict(scenario["initial_metrics"])
        self.logs: list[str] = list(scenario["logs"])
        self.flags: dict[str, Any] = {}
        self.tick_count = 0
        self._flaky: dict[str, int] = dict(scenario.get("flaky_tools", {}))
        self.metrics_history: list[dict[str, Any]] = [self._snapshot("incident detected")]

    # -- observation -----------------------------------------------------
    def _snapshot(self, label: str) -> dict[str, Any]:
        snap = {"tick": self.tick_count, "label": label}
        snap.update({k: round(v, 4) for k, v in self.metrics.items()})
        return snap

    def record(self, label: str) -> dict[str, Any]:
        snap = self._snapshot(label)
        self.metrics_history.append(snap)
        return snap

    def query_logs(self, service: str) -> list[str]:
        return [line for line in self.logs if service in line] or list(self.logs)

    def query_metrics(self) -> dict[str, float]:
        return dict(self.metrics)

    # -- mutation helpers -------------------------------------------------
    def _set(self, **kw: float) -> None:
        for key, value in kw.items():
            self.metrics[key] = max(0.0, value)

    def maybe_flaky(self, tool: str) -> None:
        remaining = self._flaky.get(tool, 0)
        if remaining > 0:
            self._flaky[tool] = remaining - 1
            raise ToolError(f"{tool}: transient upstream timeout (simulated)")

    # -- tool effects -----------------------------------------------------
    def apply(self, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        """Apply a remediation tool's effect; returns an observation dict."""
        self.tick_count += 1
        service = args.get("service", "")
        svc = self.services.get(service, {})

        if tool == "increase_db_pool":
            if self.fault == "db_pool_exhaustion":
                self.flags["db_pool_raised"] = True
                self._set(db_pool_utilization=0.42, error_rate=0.008, p95_latency_ms=320)
                self.logs.append("api INFO db pool resized 50->200, wait queue drained")
                return {"effect": "connection pool enlarged; wait queue drained"}
            self._set(db_pool_utilization=max(0.2, self.metrics["db_pool_utilization"] - 0.2))
            return {"effect": "connection pool enlarged (no material change)"}

        if tool == "rollback_deployment":
            previous = svc.get("previous_version", "stable")
            svc["version"] = previous
            self.flags[f"rolled_back:{service}"] = True
            if self.fault == "bad_deploy" and service == "checkout":
                self._set(error_rate=0.006, p95_latency_ms=280, cpu_utilization=0.41)
                self.logs.append(f"checkout INFO rolled back to {previous}, errors subsiding")
                return {"effect": f"{service} rolled back to {previous}"}
            if self.fault == "memory_leak" and service == "worker":
                self.flags["leak_fixed"] = True
                self._set(memory_utilization=0.55, error_rate=0.012, p95_latency_ms=540)
                self.logs.append(f"worker INFO rolled back to {previous}, heap stable")
                return {"effect": f"{service} rolled back to {previous}; leak source removed"}
            return {"effect": f"{service} rolled back to {previous}"}

        if tool == "restart_service":
            svc["restarts"] = svc.get("restarts", 0) + 1
            if self.fault == "memory_leak" and service == "worker" and not self.flags.get("leak_fixed"):
                # Restart clears the heap, but the leak is in the running
                # version, so pressure climbs straight back. Verification
                # is expected to FAIL here and trigger replanning.
                self._set(memory_utilization=0.89, error_rate=0.068, p95_latency_ms=1180)
                self.logs.append("worker WARN heap climbing again after restart (leak persists)")
                return {"effect": "worker restarted; heap already climbing again"}
            self._set(error_rate=max(0.01, self.metrics["error_rate"] * 0.6))
            return {"effect": f"{service} rolling-restarted"}

        if tool == "scale_service":
            by = int(args.get("by", 2))
            svc["replicas"] = svc.get("replicas", 1) + by
            if self.fault == "memory_leak":
                self._set(cpu_utilization=0.62, error_rate=max(0.02, self.metrics["error_rate"] - 0.03),
                          p95_latency_ms=max(600, self.metrics["p95_latency_ms"] - 350))
                return {"effect": f"{service} scaled to {svc['replicas']} replicas; load spread"}
            self._set(cpu_utilization=max(0.35, self.metrics["cpu_utilization"] - 0.15),
                      p95_latency_ms=max(300, self.metrics["p95_latency_ms"] - 300))
            return {"effect": f"{service} scaled to {svc['replicas']} replicas"}

        if tool == "enable_rate_limit":
            self.flags["rate_limit"] = True
            self._set(cpu_utilization=max(0.4, self.metrics["cpu_utilization"] - 0.18),
                      error_rate=max(0.008, self.metrics["error_rate"] - 0.02))
            return {"effect": "edge rate limit enabled for abusive traffic slice"}

        if tool == "notify_team":
            self.flags["notified"] = args.get("channel", "#incidents")
            return {"effect": f"team notified in {self.flags['notified']}"}

        if tool == "escalate_human":
            self.flags["escalated"] = args.get("reason", "")
            return {"effect": "paged on-call human with full audit trail"}

        raise ToolError(f"unknown tool: {tool}")

    def healthy(self) -> tuple[bool, list[str]]:
        """Verification criteria shared by the Verifier agent and tests."""
        m = self.metrics
        failures = []
        if m["error_rate"] >= 0.03:
            failures.append(f"error_rate {m['error_rate']:.3f} >= 0.030")
        if m["p95_latency_ms"] >= 1000:
            failures.append(f"p95 {m['p95_latency_ms']:.0f}ms >= 1000ms")
        if m["memory_utilization"] >= 0.92:
            failures.append(f"memory {m['memory_utilization']:.2f} >= 0.92")
        if m["db_pool_utilization"] >= 0.95:
            failures.append(f"db_pool {m['db_pool_utilization']:.2f} >= 0.95")
        return (not failures), failures
