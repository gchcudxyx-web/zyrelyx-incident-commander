# 🚨 Incident Commander — Autonomous Multi-Agent Incident Response

**Zyrelyx Global AI Hackathon entry.** A team of specialist agents that detects a
production incident, finds the root cause with tools, plans the least-invasive fix,
passes it through a safety guardrail, executes it, **verifies recovery against real
state**, replans when verification fails, escalates to a human when it should, and
writes the postmortem — with a complete audit trail.

- **Zero dependencies** — Python 3.10+ standard library only. Runs anywhere, free.
- **No API key required** — deterministic reasoning engine runs the full demo offline.
  Optionally plug in any OpenAI-compatible LLM (bring your own key) for narration.
- **Real execution, not a slideshow** — tools mutate a sandboxed production twin
  (services, versions, replicas, metrics, logs); the verifier observes the result.

![status](https://img.shields.io/badge/tests-14%20passing-brightgreen)

---

## Quick start

```bash
python3 run.py serve --port 8000     # Web UI + API at http://localhost:8000
python3 run.py list                  # list incident scenarios
python3 run.py run memory-leak       # headless run, prints full JSON audit trail
python3 -m unittest discover -s tests -v
```

## The three reproducible incidents

| Scenario | Failure | What the agent team does | Twist |
|---|---|---|---|
| `db-pool-exhaustion` | DB connection pool saturated, wait queue exploding | Diagnose from logs+metrics → enlarge pool → verify | `notify_team` fails transiently once → executor retries |
| `bad-deploy` | Error spike 2 min after deploy v2.4.1 | Correlate deploy + new exception → rollback → verify | SEV1; medium-risk rollback justified by severity |
| `memory-leak` | Heap leak in current version under traffic surge | Rolling restart → **verification fails** → replan: scale + rollback + rate-limit → verify | Closed-loop replanning; memory recall of a similar past incident |

## Architecture

```mermaid
flowchart LR
    Alert([Alert / golden signals]) --> Orchestrator
    subgraph Orchestrator["Orchestrator — explicit state machine"]
        direction LR
        T[Triage] --> RC[Root-cause] --> P[Planner] --> G[Guardrail]
        G --> E[Executor] --> V[Verifier]
        V -- unhealthy --> P
        V -- healthy --> PM[Postmortem]
        V -- attempts exhausted / unknown --> H[Escalate human]
    end
    RC -- query_logs / query_metrics --> Tools
    E -- approved actions only --> Tools
    Tools[Tool registry<br/>risk metadata + hard denylist] --> Twin[(Sandboxed<br/>production twin)]
    Twin -- metrics / logs / state --> V
    PM --> Mem[(Incident memory)]
    Mem -- recall similar incidents --> P
    Orchestrator --> UI[Web UI: timeline +<br/>golden-signal chart]
    Orchestrator -. optional narration .-> LLM[LLM provider<br/>bring-your-own-key]
```

**State machine:** `DETECTED → TRIAGED → DIAGNOSED → PLANNED → GUARDED → EXECUTING →
VERIFYING → RESOLVED | REPLANNING | ESCALATED → POSTMORTEM`. Every transition, tool
call, guardrail decision and retry is recorded as a sequenced audit event.

### Agents

| Agent | Job | Key design point |
|---|---|---|
| Triage | Declare SEV1/2/3 from error rate | Severity gates what risk the guardrail allows |
| Root-cause | Query logs & metrics via read tools, match failure patterns | Returns diagnosis + confidence + evidence list |
| Planner | Least-invasive remediation first; escalate on unknown cause | Never guesses with production mutations |
| Guardrail | Approve / modify / block every action | Hard denylist (`drop_database`, …); forces rolling restarts; blocks medium-risk at SEV3 |
| Executor | Run approved tools | Bounded retry with audit events on transient failure |
| Verifier | Check golden signals vs thresholds | Failure loops back to Planner with the failing signals |
| Postmortem | Write report, store to incident memory | Memory is recalled on future similar incidents |

### Why deterministic core + optional LLM?

Safety-critical decisions (diagnosis rules, guardrails, verification thresholds) must be
auditable and reproducible — so they are deterministic. An LLM, when configured, only
*narrates* the postmortem for humans; it can never approve or execute an action, and any
LLM failure falls back silently. This is the same separation production AIOps systems use.

```bash
# Optional: any OpenAI-compatible endpoint (your key, your cost — demo works without it)
LLM_API_KEY=... LLM_BASE_URL=https://api.openai.com/v1 LLM_MODEL=gpt-4o-mini \
  python3 run.py serve
```

## API

| Endpoint | Description |
|---|---|
| `GET /` | Web UI (scenario picker, live timeline replay, metrics chart) |
| `GET /api/health` | Liveness + active reasoning provider |
| `GET /api/scenarios` | List scenarios |
| `GET /api/tools` | Tool registry with risk metadata |
| `GET /api/memory` | Incident memory (seeded + stored runs) |
| `POST /api/run` `{"scenario_id": "memory-leak"}` | Run the agent team, returns full result |
| `GET /api/runs/<run_id>` | Fetch a previous run |

## Deploy (free tiers, deploy-ready)

```bash
docker build -t incident-commander .
docker run -p 8000:8000 incident-commander
```

- **Render** — `render.yaml` blueprint included (free web service, Docker runtime).
- **Hugging Face Spaces** — Docker SDK space; set `PORT=7860`.
- **Any VM / Fly.io / Railway** — the Dockerfile is all you need; the app binds
  `0.0.0.0:$PORT` and has a `/api/health` healthcheck.
- Optional persistence: set `INCIDENT_MEMORY_FILE=/data/memory.json` on a mounted volume.

## Demo video storyboard (~2.5 minutes)

1. **0:00 Problem** — "On-call engineers lose the first 15 minutes to triage. We built
   an agent team that does it autonomously — safely." Show the UI.
2. **0:20 Architecture** — 10-second tour of the diagram above; stress guardrail +
   verifier + audit trail.
3. **0:40 Run `memory-leak`** — narrate the timeline as it replays: diagnosis with
   evidence, memory recall, restart plan, guardrail approval.
4. **1:20 The twist** — verification *fails* (error rate still 6.8%). "The system
   doesn't declare victory — it replans." Scale + rollback + rate-limit execute;
   chart shows error rate and p95 collapsing; RESOLVED.
5. **1:50 Safety & depth** — quick cuts: `db-pool-exhaustion` retry on transient tool
   failure; guardrail blocking `drop_database` in tests; postmortem + memory.
6. **2:20 Close** — zero dependencies, no API key, deploy-ready Dockerfile; roadmap:
   real Prometheus/Kubernetes tool adapters behind the same registry interface.

## Error & boundary handling

- **Unknown root cause** → planner proposes only `escalate_human`; no speculative mutations.
- **Transient tool failure** → bounded retry (2), each attempt audited.
- **Verification failure** → replan with failing signals, up to 3 attempts, then page a human
  with the full audit trail.
- **Forbidden tools** → hard denylist enforced in both guardrail and registry (defense in depth).
- **LLM outage / no key** → deterministic fallback; the incident loop never depends on it.
- **Corrupt memory file** → ignored; memory can never block incident handling.

## Project layout

```
incident_commander/
  orchestrator.py   # state machine driving the agents
  agents.py         # triage, root-cause, planner, guardrail, executor, verifier, postmortem
  tools.py          # tool registry: risk metadata, denylist, execution
  environment.py    # sandboxed production twin (services, metrics, logs, fault physics)
  scenarios.py      # 3 reproducible incidents
  memory.py         # incident memory: recall + store, optional JSON persistence
  llm.py            # optional OpenAI-compatible narration provider (BYO key)
  server.py         # stdlib HTTP server: JSON API + UI
  models.py         # events, actions, diagnosis, run result
static/index.html   # Web UI (vanilla JS, canvas chart)
tests/              # 14 tests: end-to-end, replanning, retry, guardrails, HTTP API
examples/           # scenario JSON + a full sample run audit trail
Dockerfile, render.yaml
```

## Roadmap

Real tool adapters (Prometheus, Kubernetes, PagerDuty) behind the existing registry
interface; learned diagnosis ranking from incident memory; multi-service blast-radius
simulation; approval workflow UI for medium-risk actions at lower severities.

## License

MIT — see `LICENSE` if present; otherwise treat as MIT for hackathon judging.
