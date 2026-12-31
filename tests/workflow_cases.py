import sys, tempfile
from copy import deepcopy
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, "workflow")
import engine as e
import budget
from spec import validate, ready, policy, reviews, diff


def fails(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("expected rejection")


def run(path, case):
    if case in ("context", "inference", "impact", "learning", "backfill", "evaluation"):
        import knowledge

        return knowledge.run(path.parent, case)
    if case == "unified":
        import unified

        unified.run(path.parent)
        return "reviewed-delivery"
    config = e.read(Path("tasks/add.json"))
    e.create(path, "符号付き加算", config, "fake")
    state = e.read(path)
    s = state["spec"]

    def choose(status="APPROVED", actor="human"):
        e.decide(state, actor, e.pending(state)["id"], status, "tester", "test")

    if case in ("permissions", "gates", "api"):
        old = deepcopy(state)
        if case == "permissions":
            config["allowed"].append("Cargo.toml")
        if case == "gates":
            config["gates"][0]["required"] = False
        if case == "api":
            s["api"] = "v2"
        flags = policy(s, old, config, state["files"])
        if case == "api":
            assert (4, "Architecture") in reviews(flags)
            return "architecture"
        assert (7, "Harness") in reviews(flags)
        return "harness"
    if case == "replay":
        key = e.pending(state)["id"]
        choose()
        fails(lambda: e.decide(state, "human", key, "APPROVED", "test", ""))
        return "forbidden"
    if case == "candidate":
        choose()
        folder = path.parent / "candidate"
        folder.mkdir()
        state.update(candidate=str(folder), candidateHash=e.candidate_hash(folder))
        assert e.check(state)
        (folder / "new").write_text("changed")
        assert not e.check(state) and state["status"] == "REVISION"
        return "superseded"
    if case == "pending":
        choose()
        e.advance(path, state)
        assert not state["results"] and state["phase"] == 1 and not e.gate(state, 8)
        return "no-development"
    if case == "edited":
        choose()
        s["rules"][0]["text"] = "変更"
        assert not e.check(state) and state["reviews"][-1]["status"] == "SUPERSEDED"
        return "superseded"
    if case == "rejected":
        choose("REJECTED")
        assert state["phase"] == 0 and state["status"] == "REVISION"
        return "revision"
    if case == "agent":
        fails(lambda: choose(actor="Developer"))
        assert e.pending(state)
        return "forbidden"
    if case == "dependencies":
        tasks = [dict(id="B", depends=["A"]), dict(id="A", depends=[])]
        assert ready(tasks, []) == tasks[1:] and ready(tasks, ["A"]) == tasks[:1]
        return "ordered"
    if case == "weakened":
        old = deepcopy(state)
        s["scenarios"][0]["steps"][-1] = "Then the sum is 0"
        flags = policy(s, old, config, state["files"])
        assert (7, "Harness") in reviews(flags)
        return "harness"
    if case == "graph":
        for group, key, value in [
            ("tasks", "depends", ["T1"]),
            ("rules", "requirements", ["unknown"]),
            ("tasks", "scenarios", []),
            ("rules", "id", "R1"),
            ("scenarios", "test", ""),
            ("scenarios", "rules", []),
        ]:
            changed = deepcopy(s)
            changed[group][0][key] = value
            fails(lambda: validate(changed))
        fails(lambda: validate(dict(s, decisions=[])))
        return "invalid"
    if case == "diff":
        rows = s["scenarios"]
        result = diff(rows, rows, [], ["疑い"])
        assert result["未検証"] == ["S1"] and not result["確認済み既存"]
        assert diff(rows, rows, ["S1"])["確認済み既存"] == ["S1"]
        return "evidence"
    if case == "payment":
        e.create(path, "決済を変更", config, "fake")
        state = e.read(path)
    for _ in range(3):
        choose()
    if case == "payment":
        assert e.pending(state)["type"] == "Architecture"
        return "review"
    if case == "revision":
        e.write(path, state)
        from unittest.mock import patch

        original = e.generate

        def changed(*args):
            new = original(*args)
            new["scenarios"][0]["title"] = "変更した条件"
            return new

        with patch.object(e, "generate", changed):
            e.create(path, "仕様変更", config, "fake")
        state = e.read(path)
        assert "S1" in state["diff"]["変更"] and "tests" in state["flags"]
        assert e.pending(state)["phase"] == 0 and state["version"] == 2
        assert sum(x["status"] == "SUPERSEDED" for x in state["reviews"]) == 3
        return "rereview"
    if case == "false-red":
        from unittest.mock import patch

        out = (
            "Scenario: S1 負数とゼロ\nStep failed\n"
            "Defined: tests/features/factory_generated.feature:3:5\n1 scenario (1 failed)"
        )
        timeout = dict(name="bdd", result=dict(code=None, reason="timeout", stdout=out))
        with patch.object(e, "inspect", return_value=[timeout]), patch.object(
            e, "run_task", side_effect=AssertionError("invalid Red accepted")
        ):
            fails(lambda: e.advance(path, state))
        assert state["phase"] == 7
        return "blocked"
    if case == "phase":
        state["phase"] = len(e.PHASES)
        fails(lambda: e.advance(path, state))
        assert state["status"] != "COMPLETED"
        return "blocked"
    if case in ("partial", "missing"):
        from unittest.mock import patch

        gates = [
            dict(name=n, hash="test", result=dict(code=0, reason=None, stdout=""))
            for n in ["protected", "scope", *[g["name"] for g in config["gates"]]]
        ]
        if case == "missing":
            gates.pop(2)
            gates[-1]["result"]["stdout"] = "  Scenario: S1 負数とゼロ"
        state.update(
            phase=12,
            candidate="sample",
            candidateHash=e.candidate_hash("sample"),
            evaluation=[],
            implicit=[],
            residual=[],
        )
        for g in gates:
            g["hash"] = state["candidateHash"]
        with patch.object(e, "inspect", return_value=gates):
            fails(lambda: e.advance(path, state))
        assert state["phase"] == 12
        return "blocked"
    if case == "implicit":
        state["implicit"] = ["暗黙の丸め"]
        assert not e.gate(state, 11) and e.pending(state)["type"] == "Behavior"
        return "behavior"
    if case == "routine":
        assert state["status"] == "READY" and e.gate(state, 13)
        return "automatic"
    raise ValueError(case)


with tempfile.TemporaryDirectory() as tmp:
    case = sys.argv[1]
    if case in (
        "context",
        "inference",
        "impact",
        "learning",
        "backfill",
        "evaluation",
        "unified",
    ):
        print(run(Path(tmp) / "project.json", case))
    else:
        # Fixtures use an external project.json while keeping the Factory
        # checkout as cwd for sample input. Never debit that checkout's budget.
        with patch.object(budget, "PATH", Path(tmp) / "budget.json"):
            print(run(Path(tmp) / "project.json", case))
