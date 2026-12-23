"""Reproducible incident scenarios (also exported under examples/)."""
from __future__ import annotations

import copy
from typing import Any

SCENARIOS: dict[str, dict[str, Any]] = {
    "db-pool-exhaustion": {
        "id": "db-pool-exhaustion",
        "title": "Checkout API: database connection pool exhaustion",
        "fault": "db_pool_exhaustion",
        "affected_service": "api",
        "alert": "api error_rate 18% and p95 2.4s for 5 minutes",
        "initial_metrics": {
            "error_rate": 0.18, "p95_latency_ms": 2400, "cpu_utilization": 0.55,
            "memory_utilization": 0.60, "db_pool_utilization": 0.98,
        },
        "services": {
            "api": {"version": "v3.2.0", "previous_version": "v3.1.4", "replicas": 4, "restarts": 0},
            "checkout": {"version": "v2.3.9", "previous_version": "v2.3.8", "replicas": 3, "restarts": 0},
            "worker": {"version": "v1.9.2", "previous_version": "v1.9.1", "replicas": 2, "restarts": 0},
        },
        "logs": [
            "api ERROR TimeoutError: connection pool exhausted (50/50 in use), wait queue 312",
            "api WARN slow query checkout_summary took 2100ms",
            "api ERROR request deadline exceeded while waiting for db connection",
            "checkout INFO payment flow nominal",
        ],
        # notify_team fails once with a transient timeout to exercise retry.
        "flaky_tools": {"notify_team": 1},
    },
    "bad-deploy": {
        "id": "bad-deploy",
        "title": "Checkout: error spike immediately after deploy v2.4.1",
        "fault": "bad_deploy",
        "affected_service": "checkout",
        "alert": "checkout error_rate 34% starting 2 minutes after deploy v2.4.1",
        "initial_metrics": {
            "error_rate": 0.34, "p95_latency_ms": 1500, "cpu_utilization": 0.63,
            "memory_utilization": 0.58, "db_pool_utilization": 0.47,
        },
        "services": {
            "api": {"version": "v3.2.0", "previous_version": "v3.1.4", "replicas": 4, "restarts": 0},
            "checkout": {"version": "v2.4.1", "previous_version": "v2.3.9", "replicas": 3, "restarts": 0},
            "worker": {"version": "v1.9.2", "previous_version": "v1.9.1", "replicas": 2, "restarts": 0},
        },
        "logs": [
            "checkout INFO deploy v2.4.1 rollout complete",
            "checkout ERROR NullPointerException at PricingEngine.applyDiscount (new in v2.4.1)",
            "checkout ERROR 500 POST /checkout/confirm",
            "api INFO upstream checkout returning 5xx",
        ],
        "flaky_tools": {},
    },
    "memory-leak": {
        "id": "memory-leak",
        "title": "Worker: memory leak under traffic surge (restart is not enough)",
        "fault": "memory_leak",
        "affected_service": "worker",
        "alert": "worker memory 94%, error_rate 11%, p95 1.6s during traffic surge",
        "initial_metrics": {
            "error_rate": 0.11, "p95_latency_ms": 1600, "cpu_utilization": 0.88,
            "memory_utilization": 0.94, "db_pool_utilization": 0.52,
        },
        "services": {
            "api": {"version": "v3.2.0", "previous_version": "v3.1.4", "replicas": 4, "restarts": 0},
            "checkout": {"version": "v2.3.9", "previous_version": "v2.3.8", "replicas": 3, "restarts": 0},
            "worker": {"version": "v1.10.0", "previous_version": "v1.9.2", "replicas": 2, "restarts": 0},
        },
        "logs": [
            "worker WARN heap 94% and climbing ~2%/min since v1.10.0 rollout",
            "worker ERROR OutOfMemoryError: Java heap space in ImageCache (added in v1.10.0)",
            "worker WARN GC pause 1800ms",
            "api WARN job queue depth rising, worker throughput down 40%",
        ],
        "flaky_tools": {},
    },
}


def get_scenario(scenario_id: str) -> dict[str, Any]:
    if scenario_id not in SCENARIOS:
        raise KeyError(f"unknown scenario: {scenario_id}")
    return copy.deepcopy(SCENARIOS[scenario_id])


def list_scenarios() -> list[dict[str, Any]]:
    return [
        {"id": s["id"], "title": s["title"], "alert": s["alert"],
         "affected_service": s["affected_service"]}
        for s in SCENARIOS.values()
    ]
