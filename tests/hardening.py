"""Deterministic failure cases for Step 3.1, no paid sessions."""
import sys
from pathlib import Path
import unittest
import os
import tempfile
import json
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "workflow"))
import budget
import compatibility
import develop
import engine as e
import factory
import project
import subprocess
import learning
import retrieval
import evaluation
import governance as g


class Hardening(unittest.TestCase):
    def test_risk_cannot_be_waived_by_model(self):
        flags = g.risk_flags("決済と個人情報を変更", {"highRisk": False})
        self.assertIn("high_risk", flags)
        self.assertIn("architecture", g.risk_flags("DBスキーマ変更", {}))
        self.assertIn("breaking_api", g.risk_flags("公開APIの破壊的変更", {}))

    def test_unknown_diff_requires_review(self):
        self.assertIn(
            "unclassified_change", g.diff_flags({}, {"main.js": [0, "changed"]})
        )

    def test_gate_missing_disabled_and_nonmandatory(self):
        for gates in (
            [],
            [{"name": "bdd", "enabled": False}],
            [{"name": "bdd", "required": False}],
        ):
            with self.assertRaises(ValueError):
                g.require_gates(gates, {"bdd"})
        g.require_gates([{"name": "bdd", "command": ["test"]}], {"bdd"})
        self.assertEqual(
            g.risk_gates({"high_risk", "breaking_api", "db_schema"}),
            {"security", "contract", "migration"},
        )

    def test_cumulative_reservation_survives_reopen_and_unknown_usage(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            budget, "PATH", Path(tmp) / "ledger.json"
        ):
            state = {"budgetKey": "request"}
            settings = {"budgets": {"request": {"agents": 2, "tokens": 500}}}
            reservation = budget.reserve(state, settings, {"agents": 1, "seconds": 1})
            with self.assertRaises(ValueError):
                budget.reserve(state, settings, {"agents": 1, "seconds": 1})
            budget.settle(reservation, {"tokens": 20, "usd": None})
            budget.reserve(state, settings, {"agents": 1, "seconds": 1})
            with self.assertRaises(ValueError):
                budget.reserve(dict(state), settings, {"agents": 1, "seconds": 1})

    def test_explicit_migration_backup_idempotent_and_failure(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            compatibility, "BACKUP", Path(tmp) / ".factory/migration-v1"
        ):
            from uuid import uuid4

            cfg = {
                "project": str(uuid4()),
                "factory_version": "0.1.0",
                "stack": [],
                "knowledge": [],
                "task": dict(
                    goal="",
                    source="app",
                    approved="approved",
                    allowed=[],
                    gates=[],
                    max_attempts=3,
                    timeout_secs=60,
                    total_secs=120,
                ),
            }
            path = Path(tmp) / "factory.json"
            path.write_text(json.dumps(cfg))
            original = path.read_bytes()
            historical = compatibility.BACKUP.parent / "old-report.json"
            historical.parent.mkdir(parents=True)
            historical.write_text("historical evidence")
            self.assertEqual(compatibility.classify(cfg, "0.2.0"), "migratable")
            with patch.object(
                compatibility, "classify", side_effect=["migratable", "incompatible"]
            ):
                with self.assertRaises(ValueError):
                    compatibility.migrate(path, "0.2.0")
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(compatibility.migrate(path, "0.2.0"), "migrated")
            self.assertEqual(
                (compatibility.BACKUP / "factory.json").read_bytes(), original
            )
            self.assertEqual(
                (compatibility.BACKUP / "state/old-report.json").read_text(),
                "historical evidence",
            )
            with compatibility.lock(compatibility.BACKUP.parent):
                with self.assertRaises(BlockingIOError):
                    compatibility.lock(compatibility.BACKUP.parent, exclusive=True)
            self.assertEqual(compatibility.migrate(path, "0.2.0"), "compatible")
            self.assertEqual(
                compatibility.classify(json.loads(path.read_bytes()), "0.3.0"),
                "incompatible",
            )
            self.assertEqual(compatibility.rollback(path, "0.2.0"), "rolled back")
            self.assertEqual(path.read_bytes(), original)

    def test_approval_binding_and_policy_version(self):
        state = dict(
            policy=g.VERSION,
            seal="spec",
            inputs="source",
            request="決済",
            spec={"highRisk": False},
            split=False,
            approvals=[],
            pending=["要求", "業務・非機能", "受入"],
        )
        self.assertEqual(g.normal_initial(state), state["pending"])
        self.assertFalse(develop.approved(state, "要求"))
        develop.record_approval(state, "要求", "test")
        self.assertTrue(develop.approved(state, "要求"))
        state["policy"] = "previous"
        self.assertFalse(develop.approved(state, "要求"))

    def test_unsupported_adapter_and_gate_replacement(self):
        with self.assertRaises(ValueError):
            g.adapter(["Next.js"], {}, True)
        with self.assertRaises(ValueError):
            g.adapter([], {"package.json": []}, True)
        base = {
            "source": "app",
            "allowed": ["index.html"],
            "gates": [{"name": "unit", "command": ["test", "-f", "check.py"]}],
        }
        generated = dict(
            base,
            gates=[
                {"name": "unit", "command": ["true"]},
                {"name": "factory-syntax", "command": g.SYNTAX_COMMAND},
                {"name": "delivery-bdd-e2e", "command": ["cucumber"]},
            ],
        )
        with self.assertRaises(ValueError):
            g.verify_normal_config(base, generated, "static-web")

    def test_normal_review_api_rejects_viewer_replay_and_old_policy(self):
        cwd = Path.cwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                subprocess.run(["git", "init", "-q"], check=True)
                project.init("0.2.0")
                cfg = e.read(project.CONFIG)
                develop.ROOT.mkdir(parents=True)
                with patch.object(e, "session", return_value=develop.SAMPLE):
                    state = develop.draft(cfg, "決済", False, {})
                self.assertEqual(state["pending"], ["要求", "業務・非機能", "受入"])
                item = factory.dispatch({}, False)["projects"]["通常開発"]["normalReview"]
                decision = dict(
                    project="通常開発",
                    id=item["id"],
                    status="APPROVED",
                    user="tester",
                    comment="",
                )
                with self.assertRaises(ValueError):
                    factory.dispatch(decision, False)
                factory.dispatch(decision, True)
                with self.assertRaises(ValueError):
                    factory.dispatch(decision, True)
                state = e.read(develop.STATE)
                self.assertEqual(state["pending"], ["業務・非機能", "受入"])
                state["policy"] = "old"
                e.write(develop.STATE, state)
                self.assertIsNone(
                    factory.dispatch({}, False)["projects"]["通常開発"]["normalReview"]
                )
                with self.assertRaises(ValueError):
                    factory.dispatch(decision, True)
            finally:
                os.chdir(cwd)

    def test_pending_approval_is_bound_to_start_commit(self):
        cwd = Path.cwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                subprocess.run(["git", "init", "-q"], check=True)
                project.init("0.2.0")
                cfg = e.read(project.CONFIG)
                develop.ROOT.mkdir(parents=True)
                with patch.object(e, "session", return_value=develop.SAMPLE):
                    state = develop.draft(cfg, "登録", False, {})
                subprocess.run(
                    [
                        "git",
                        "-c",
                        "user.name=Test",
                        "-c",
                        "user.email=test@example.invalid",
                        "commit",
                        "--allow-empty",
                        "-qm",
                        "change HEAD",
                    ],
                    check=True,
                )
                with self.assertRaises(ValueError):
                    develop.guard(state, cfg)
            finally:
                os.chdir(cwd)

    def test_learning_lifecycle_advisory_only(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            learning, "LEDGER", Path(tmp) / "learning.json"
        ):
            candidate = dict(
                topic="workflow",
                kind="Skill",
                action="Check boundary cases",
                sources=["observed"],
                separateChange=True,
            )
            control = dict(
                candidate, topic="quality", kind="Policy", action="Change gate"
            )
            data = learning.ingest([candidate, control], {"run": "test"})
            self.assertEqual(len(data["items"]), 2)
            self.assertFalse(learning.active_skills())
            skill = next(
                row
                for row in data["items"].values()
                if row["proposal"]["kind"] == "Skill"
            )
            policy = next(
                row
                for row in data["items"].values()
                if row["proposal"]["kind"] == "Policy"
            )
            with self.assertRaises(ValueError):
                learning.decision(
                    skill["id"], learning.target(skill), "APPROVED", "ai", "agent"
                )
            approved = learning.decision(
                skill["id"], learning.target(skill), "APPROVED", "human", "tester"
            )
            with self.assertRaises(ValueError):
                learning.decision(
                    skill["id"], learning.target(skill), "APPROVED", "human", "tester"
                )
            learning.decision(
                policy["id"], learning.target(policy), "APPROVED", "human", "tester"
            )
            self.assertEqual([r["id"] for r in learning.active_skills()], [skill["id"]])
            learning.record_supply(
                [skill["id"]], "run", {"context": "fixture"}, "session"
            )
            applied = learning.ledger()["items"][skill["id"]]
            self.assertEqual(applied["status"], "APPLIED")
            learning.decision(
                skill["id"], learning.target(applied), "REVOKED", "human", "tester"
            )
            self.assertFalse(learning.active_skills())
            self.assertEqual(
                learning.ledger()["items"][policy["id"]]["status"], "APPROVED"
            )

    def test_jit_ledger_counts_queries_and_prevents_overrun(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = retrieval.Store(root / "db")
            store.put(
                dict(
                    id="R1",
                    kind="Requirement",
                    text="example",
                    evidence="HUMAN_APPROVED",
                )
            )
            store.db.commit()
            store.db.close()
            meter = root / "meter.json"
            ledger_path = root / "budget.json"
            meter.write_text(
                json.dumps(
                    dict(
                        path=str(ledger_path),
                        state={"budgetKey": "test"},
                        settings={"budgets": {"request": {"jit_calls": 1}}},
                        commit="fixture",
                    )
                )
            )
            cmd = [
                sys.executable,
                "-I",
                str(Path(retrieval.__file__).resolve()),
                str(root / "db"),
                "--meter",
                str(meter),
                "search_knowledge",
                "R1",
            ]
            result = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)[0]["id"], "R1")
            result = subprocess.run(cmd, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            events = json.loads(ledger_path.read_text())["events"]
            self.assertEqual(events[0]["charge"]["jit_calls"], 1)
            self.assertEqual(events[0]["evidence"]["commit"], "fixture")
            self.assertEqual(events[0]["evidence"]["results"][0]["id"], "R1")

    def test_existing_app_eval_plan_uses_committed_trees(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for folder, name, body in [
                ("app", "main.py", "print('old')"),
                ("approved", "regression.py", "assert True"),
                ("oracle", "grade.py", "assert True"),
            ]:
                (root / folder).mkdir()
                (root / folder / name).write_text(body)
            subprocess.run(["git", "init", "-q", tmp], check=True)
            subprocess.run(["git", "-C", tmp, "add", "."], check=True)
            subprocess.run(
                [
                    "git",
                    "-C",
                    tmp,
                    "-c",
                    "user.name=Test",
                    "-c",
                    "user.email=test@example.invalid",
                    "commit",
                    "-qm",
                    "start",
                ],
                check=True,
            )
            commit = subprocess.check_output(
                ["git", "-C", tmp, "rev-parse", "HEAD"], text=True
            ).strip()
            config = dict(
                commit=commit,
                source="app",
                approved="approved",
                oracle="oracle",
                request="Add a feature",
                model="fixture-model",
                effort="medium",
                allowed=["main.py"],
                max_attempts=2,
                timeout_secs=10,
                total_secs=30,
                gates=[dict(name="unit", command=["python3", "regression.py"])],
                oracleCommand=["python3", "grade.py"],
                spec=dict(
                    requirements={"R1": "feature"},
                    rules={"B1": "keep old output"},
                    acceptance={"A1": {"text": "regression", "refs": ["R1", "B1"]}},
                ),
            )
            path = root / "eval.json"
            path.write_text(json.dumps(config))
            plan, trees = evaluation.fixture_plan(path)
            self.assertEqual(plan["conditions"]["startCommit"], commit)
            self.assertFalse(plan["paidRun"])
            self.assertEqual(set(trees), {"source", "approved", "oracle"})
            (root / "app/main.py").write_text("tampered")
            self.assertEqual(evaluation.fixture_plan(path)[0], plan)
            path.write_text(json.dumps(dict(config, oracle="app")))
            with self.assertRaises(ValueError):
                evaluation.fixture_plan(path)


if __name__ == "__main__":
    unittest.main()
