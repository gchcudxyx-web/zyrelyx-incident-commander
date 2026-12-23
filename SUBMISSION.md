# Devpost Submission Copy — Incident Commander

## Project name
Incident Commander — Autonomous Multi-Agent Incident Response

## Tagline
A guardrailed team of specialist agents that triages, diagnoses, fixes, verifies, and learns from production incidents — autonomously, with a full audit trail.

## Inspiration
On-call engineers lose the first 15 minutes of every incident to manual triage: reading dashboards, grepping logs, guessing at root cause, and debating whether a fix is safe. We asked what an agent *team* — not a single chatbot — could do with that time, and what safety architecture would make autonomous remediation trustworthy.

## What it does
When golden signals breach thresholds, seven specialist agents collaborate through an explicit state machine:

1. **Triage** declares SEV1/2/3 from error rate.
2. **Root-cause** queries logs and metrics through read-only tools and returns a diagnosis with confidence and evidence.
3. **Planner** proposes the least-invasive remediation first, recalling similar past incidents from memory. On an unknown cause it proposes only human escalation — never speculative mutations.
4. **Guardrail** approves, modifies, or blocks every action: a hard denylist (e.g. `drop_database`), forced rolling restarts, and severity-gated risk limits.
5. **Executor** runs approved tools against a sandboxed production twin with bounded, audited retries.
6. **Verifier** checks golden signals against thresholds. If recovery fails, the system replans with the failing signals instead of declaring victory.
7. **Postmortem** writes the report and stores the incident in memory for future recall.

The web UI replays the agent timeline, tool calls, guardrail decisions, and the error-rate / p95 recovery curve. Three reproducible incidents ship in the box: database connection-pool exhaustion (transient tool failure → retry), a bad deploy (SEV1 → rollback), and a memory leak under traffic surge (rolling restart → verification fails → replan with scale + rollback + rate-limit → resolved).

## How we built it
Pure Python 3 standard library — zero third-party dependencies, no API key required, deployable anywhere for free (Dockerfile and Render blueprint included). The orchestrator is an explicit state machine (`DETECTED → TRIAGED → DIAGNOSED → PLANNED → GUARDED → EXECUTING → VERIFYING → RESOLVED | REPLANNING | ESCALATED → POSTMORTEM`); every transition, tool call, and retry is a sequenced audit event. Tools live in a registry with risk metadata and mutate a sandboxed production twin (services, versions, replicas, metrics, logs), so the verifier observes real before/after state.

Safety-critical decisions — diagnosis rules, guardrails, verification thresholds — are deterministic, auditable, and reproducible. An optional OpenAI-compatible LLM (bring your own key) only narrates the postmortem for humans; it can never approve or execute an action, and any LLM failure falls back silently. Fourteen automated tests cover end-to-end resolution, replanning, retries, guardrail blocking, escalation, memory recall, and the HTTP API.

## Challenges we ran into
Making autonomy *safe* was the hard part: an agent that can restart services must also know when not to act. We solved this with severity-gated risk, a denylist enforced in both the guardrail and the tool registry (defense in depth), and a verifier that trusts observed metrics rather than the executor's claims. Designing fault physics so that a plausible-but-insufficient fix genuinely fails verification — forcing a real replan — took several iterations.

## Accomplishments that we're proud of
- A complete closed loop: detect → diagnose with evidence → guarded execution → verification against real state → replan or escalate → postmortem → memory.
- The memory-leak scenario, where the first fix fails verification and the team recovers autonomously.
- Zero dependencies and zero required API keys: judges can run the full demo offline in one command.

## What we learned
Multi-agent value comes from *separation of concerns with enforcement*, not from more agents: the guardrail and verifier — agents whose job is to say no — are what make the executor's autonomy credible. Deterministic cores with optional LLM narration give both reproducibility and human-friendly output.

## What's next
Real tool adapters (Prometheus, Kubernetes, PagerDuty) behind the existing registry interface; learned diagnosis ranking from incident memory; multi-service blast-radius simulation; an approval workflow UI for medium-risk actions at lower severities.

## Built with
Python 3 standard library, vanilla JavaScript + canvas, Docker, Render/Hugging Face Spaces free tiers, optional OpenAI-compatible LLM API.

## Try it
- Live demo: _<deployment URL>_
- Source: _<GitHub repository URL>_
- Demo video: _<YouTube URL>_

```bash
python3 run.py serve --port 8000   # Web UI + API
python3 run.py run memory-leak     # headless run, full JSON audit trail
python3 -m unittest discover -s tests -v
```
