"""Run the review API without sockets or a browser, using disposable data."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path


def exercise(tmp):
    def send(key, body=None, origin="http://localhost", expected=200):
        raw = subprocess.check_output(
            [sys.executable, "tests/http_bridge.py", tmp, key, origin],
            input=json.dumps(body or {}),
            text=True,
        )
        if key != "draft":
            status, data = json.loads(raw.splitlines()[-1])
            assert status == expected, (status, data.get("error"))
            return data

    def current():
        return send("viewer")["projects"]["demo"]

    send("draft")
    send("tester", origin="http://other", expected=403)
    send("wrong", expected=403)
    for phase in [0, 1, 2, 13]:
        state = current()
        assert state["phase"] == phase
        if phase < 3:
            assert not state["results"]
        else:
            assert state["results"]
        decision = dict(
            project="demo",
            id=state["reviews"][-1]["id"],
            status="APPROVED",
            user="test",
            comment="",
        )
        send("viewer", decision, expected=409)
        send("tester", decision)
        send("tester", decision, expected=409)
    state = current()
    assert state["status"] == "COMPLETED" and state["verified"] == ["S1"]
    (result,) = state["results"]
    run = Path(tmp) / ".factory" / result["run"]
    report = json.loads((run / "report.json").read_text())
    first, last = report["attempts"]
    assert [g["name"] for g in first["gates"] if g["result"]["code"]] == ["unit", "bdd"]
    assert last["gates"] == result["gates"]
    assert state["candidate"] == str(run.relative_to(tmp) / "work")
    assert len(state["integration"]) == 7
    print(
        "HTTP handler: access, replay, reviews, failure history, repair, integration OK"
    )
    path = Path(tmp) / ".factory/projects/demo/project.json"
    for field in ("integration", "results", "reviews", "verified", "history", "red"):
        path.write_text(json.dumps(dict(state, **{field: []})))
        assert current()["status"] == "REVISION", field
    print("Incomplete saved evidence invalidates completion OK")


with tempfile.TemporaryDirectory() as tmp:
    exercise(tmp)
