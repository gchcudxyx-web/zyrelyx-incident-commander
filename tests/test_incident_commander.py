"""End-to-end and unit tests. Run: python3 -m unittest discover -s tests -v"""
import json
import sys
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from incident_commander.agents import GuardrailAgent, PlannerAgent
from incident_commander.environment import SimulatedEnvironment
from incident_commander.llm import DeterministicProvider
from incident_commander.memory import IncidentMemory
from incident_commander.models import Action, Diagnosis
from incident_commander.orchestrator import Orchestrator
from incident_commander.scenarios import get_scenario, list_scenarios
from incident_commander.server import Handler
from incident_commander.tools import ToolRegistry


def fresh_orchestrator(**kw):
    return Orchestrator(memory=IncidentMemory(), provider=DeterministicProvider(), **kw)


class TestScenariosEndToEnd(unittest.TestCase):
    def test_all_scenarios_resolve(self):
        for scenario in list_scenarios():
            with self.subTest(scenario=scenario["id"]):
                result = fresh_orchestrator().run(scenario["id"])
                self.assertEqual(result.status, "resolved")
                self.assertLess(result.final_metrics["error_rate"], 0.03)
                self.assertLess(result.final_metrics["p95_latency_ms"], 1000)
                self.assertTrue(result.postmortem)
                agents = {e["agent"] for e in result.events}
                self.assertTrue(
                    {"triage", "root-cause", "planner", "guardrail",
                     "executor", "verifier", "postmortem"} <= agents)

    def test_memory_leak_replans_after_failed_verification(self):
        result = fresh_orchestrator().run("memory-leak")
        self.assertEqual(result.status, "resolved")
        self.assertEqual(result.attempts, 2)
        messages = " ".join(e["message"] for e in result.events)
        self.assertIn("REPLANNING", messages)
        self.assertIn("rollback_deployment", messages)

    def test_transient_tool_failure_is_retried(self):
        result = fresh_orchestrator().run("db-pool-exhaustion")
        self.assertEqual(result.status, "resolved")
        errors = [e for e in result.events if e["kind"] == "tool_error"]
        self.assertEqual(len(errors), 1)  # notify_team flaky once, then succeeds
        self.assertIn("transient", errors[0]["message"])

    def test_audit_trail_is_sequenced(self):
        result = fresh_orchestrator().run("bad-deploy")
        seqs = [e["seq"] for e in result.events]
        self.assertEqual(seqs, list(range(1, len(seqs) + 1)))

    def test_memory_recall_and_store(self):
        memory = IncidentMemory()
        orch = Orchestrator(memory=memory, provider=DeterministicProvider())
        result = orch.run("db-pool-exhaustion")
        self.assertTrue(result.recalled_incidents)  # seeded similar incident
        self.assertTrue(any(r["diagnosis_code"] == "db_pool_exhaustion"
                            for r in memory.all()))

    def test_unknown_scenario_raises(self):
        with self.assertRaises(KeyError):
            fresh_orchestrator().run("nope")


class TestGuardrails(unittest.TestCase):
    def setUp(self):
        self.registry = ToolRegistry()
        self.guardrail = GuardrailAgent()

    def test_forbidden_tool_blocked(self):
        approved, notes = self.guardrail.review(
            [Action("drop_database", {}, "nuke it")], self.registry, "SEV1")
        self.assertEqual(approved, [])
        self.assertIn("BLOCKED", notes[0])

    def test_restart_forced_to_rolling(self):
        approved, notes = self.guardrail.review(
            [Action("restart_service", {"service": "worker", "mode": "all"})],
            self.registry, "SEV2")
        self.assertEqual(approved[0].args["mode"], "rolling")
        self.assertTrue(any("MODIFIED" in n for n in notes))

    def test_medium_risk_blocked_at_sev3(self):
        approved, _ = self.guardrail.review(
            [Action("rollback_deployment", {"service": "checkout"})],
            self.registry, "SEV3")
        self.assertEqual(approved, [])

    def test_registry_refuses_forbidden_execution(self):
        env = SimulatedEnvironment(get_scenario("bad-deploy"))
        with self.assertRaises(Exception):
            self.registry.execute(env, "drop_database", {})


class TestPlanner(unittest.TestCase):
    def test_unknown_diagnosis_escalates_instead_of_guessing(self):
        plan = PlannerAgent().plan(
            Diagnosis("unknown", "?", 0.3, [], "api"), attempt=1, recalled=[])
        self.assertEqual([a.tool for a in plan], ["escalate_human"])


class TestHttpApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def _get(self, path):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=5) as r:
            return r.status, json.loads(r.read())

    def test_health_and_scenarios(self):
        status, body = self._get("/api/health")
        self.assertEqual((status, body["status"]), (200, "ok"))
        _, body = self._get("/api/scenarios")
        self.assertEqual(len(body["scenarios"]), 3)

    def test_run_roundtrip(self):
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/run",
            data=json.dumps({"scenario_id": "memory-leak"}).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=5) as r:
            body = json.loads(r.read())
        self.assertEqual(body["status"], "resolved")
        _, fetched = self._get(f"/api/runs/{body['run_id']}")
        self.assertEqual(fetched["run_id"], body["run_id"])

    def test_index_served(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/", timeout=5) as r:
            html = r.read().decode()
        self.assertIn("Incident Commander", html)


if __name__ == "__main__":
    unittest.main()
