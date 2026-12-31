"""Measure old/new task payloads without invoking an agent or modifying the project."""
import json, os, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "workflow"))
import context, engine as e
from spec import digest, require


def replay(root):
    os.chdir(root)
    snapshot = e.read(Path(".factory/development/current.json"))
    require(snapshot["status"] == "COMPLETED", "完了案件が必要")
    original = snapshot["backup"]
    require(digest(e.tree(original)) == snapshot["baseline"]["source"], "開始時ソース不一致")
    cfg = e.read(Path("factory.json"))
    require(not cfg["knowledge"], "履歴のない追加Knowledgeは比較対象外")
    results = []
    for event in snapshot["history"]:
        if event["role"] != "Developer":
            continue
        base = Path(".factory") / event["id"]
        old = e.read(base / "1/agent/stdin")["task"]
        goal, spec, task = json.loads(old)
        objective, design, qa, instruction = json.loads(goal)
        report = e.read(base / "report.json")
        config = json.loads(report["fingerprint"].split(":", 2)[2])
        require(config["goal"] == old and spec == snapshot["spec"], "実行条件不一致")
        state = dict(
            version=1,
            spec=spec,
            config=config,
            request=snapshot["request"],
            design=design,
            approvals=snapshot["approvals"],
            seal=snapshot["seal"],
            history=[],
        )
        with tempfile.TemporaryDirectory() as tmp:
            inputs = dict(
                config,
                source=original,
                goal=json.dumps([objective, design, instruction], ensure_ascii=False),
            )
            b = context.build(
                Path(tmp) / "replay.sqlite", state, inputs, "development/current.json"
            )
            packet = context.packet(b, state, inputs, task)
            b.store.db.close()
            supplied = {
                r["id"]
                for group in ("task", "working", "procedural")
                for r in packet[group]
            }
            supplied.update(packet["mandatory"]["businessRules"])
            expected = (
                set(spec["acceptance"])
                | set(spec["requirements"])
                | set(spec["rules"])
                | set(spec["nonfunctional"])
            )
            results.append(
                dict(
                    run=event["id"],
                    oldTaskBytes=len(old.encode()),
                    packetBytesBeforeJIT=len(context.encode(packet).encode()),
                    initialIds=len(supplied & expected),
                    totalIds=len(expected),
                    originalState=report["state"],
                    replayedSuccess=None,
                    replayedCost=None,
                )
            )
    return results


if __name__ == "__main__":
    print(json.dumps(replay(sys.argv[1]), indent=2))
