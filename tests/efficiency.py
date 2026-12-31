"""No live Codex. Exercise retry choices in both session protocols and accounting."""
import json, os, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "workflow"))
import engine as e
import learning

STUB = """#!/usr/bin/env python3
import json,sys
from pathlib import Path
prompt=json.load(sys.stdin)
model=sys.argv[sys.argv.index("--model")+1]
assert sys.argv[sys.argv.index("--effort")+1]=="medium"
if "workspace-write" in sys.argv:
    Path("main.py").write_text(model)
else:
    if model=="first":sys.exit(1)
    print(json.dumps({"type":"item.completed","item":{"type":"agent_message","text":"{}"}}))
print(json.dumps({"type":"thread.started","thread_id":"stub"}))
print(json.dumps({"type":"turn.completed","usage":{"input_tokens":100,"cached_input_tokens":10,"output_tokens":20}}))
"""


def exercise():
    stub = Path("codex").resolve()
    stub.write_text(STUB)
    stub.chmod(0o700)
    os.environ["PATH"] = str(stub.parent) + os.pathsep + os.environ["PATH"]
    policy = dict(model="first", retry_model="second", max_attempts=2, effort="medium")
    e.settings = dict(
        roles=dict(Planner=policy, Developer=policy), mandatory_rules=["keep all gates"]
    )
    Path("app").mkdir()
    Path("approved").mkdir()
    Path("app/main.py").write_text("old")
    task = dict(
        source="app",
        approved="approved",
        allowed=["main.py"],
        goal="write second",
        max_attempts=3,
        total_secs=60,
        timeout_secs=10,
        gates=[dict(name="unit", command=["grep", "second", "main.py"])],
    )
    s = dict(
        version=1,
        config=task,
        history=[],
        results=[],
        mode="codex",
        spec={"request": "write second"},
        status="READY",
    )
    assert e.session(s, "Planner", "draft", [], {}) == {}
    e.run_task(s, Path("task.json"), task, dict(id="T1", scenarios=[]))
    assert s["history"][-1]["packet"]["mandatory"]["projectRules"] == ["keep all gates"]
    metrics = learning.metrics(
        s, prices={"second": dict(input=1, cached=0.5, output=2)}
    )
    assert [x["model"] for x in metrics["events"]] == [
        "first",
        "second",
        "first",
        "second",
    ]
    assert metrics["repairs"] == 1 and metrics["agents"] == 4
    assert (
        metrics["events"][0]["usd"] is None
        and metrics["events"][-1]["usd"] == 135 / 1e6
    )
    assert all(x["elapsed_ms"] is not None for x in metrics["events"])
    assert all(e.passed(g) for g in s["results"][0]["gates"])
    assert e.read(Path("task.json"))["gates"] == task["gates"]


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        original = Path.cwd()
        try:
            os.chdir(tmp)
            exercise()
        finally:
            os.chdir(original)
    print("retry, usage, gate preservation OK")
