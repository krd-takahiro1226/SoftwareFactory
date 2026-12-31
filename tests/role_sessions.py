"""Exercise the external CLI protocol with a local stub, never a paid Codex call."""
import json, os, sys, tempfile, shutil
from pathlib import Path

root = Path.cwd()
sys.path.insert(0, str(root / "workflow"))
import engine as e

STUB = """#!/usr/bin/env python3
import json,sys,uuid
from pathlib import Path
prompt=json.load(sys.stdin)
assert "--ephemeral" in sys.argv and "--no-subagents" in sys.argv
if "workspace-write" in sys.argv:
    import subprocess,shlex
    packet=json.loads(prompt["task"])
    rows=json.loads(subprocess.check_output([*shlex.split(packet["jit"]["command"]),"get_related_requirements","sample/src/lib.rs"]))
    assert any(r["id"]=="R1" for r in rows)
    Path("src/lib.rs").write_text("pub fn add(a: i32, b: i32) -> i32 {\\n    a + b\\n}\\n")
    print(json.dumps({"type":"thread.started","thread_id":str(uuid.uuid4())}))
    print(json.dumps({"type":"turn.completed"}))
else:
    assert "read-only" in sys.argv
    example=prompt["example"]
    if prompt["role"]=="Adversarial Tester":
        assert "a + b" in prompt["data"][1]["src/lib.rs"][1]
        example["implicit"]=["範囲外の扱い"]
        example["residual"]=["オーバーフロー"]
    print(json.dumps({"type":"item.completed","item":{"type":"agent_message","text":json.dumps(example)}}))
    print(json.dumps({"type":"turn.completed","usage":{"input_tokens":5,"output_tokens":2}}))
"""


def run():
    path = e.ROOT / "sandbox/project.json"
    path.parent.mkdir(parents=True)
    for folder in ("sample", "approved"):
        shutil.copytree(root / folder, folder)
    stub = Path("codex")
    stub.write_text(STUB)
    stub.chmod(0o700)
    os.environ["PATH"] = str(Path.cwd()) + os.pathsep + os.environ["PATH"]
    config = e.read(root / "tasks/add.json")
    e.create(path, "決済の加算。品質ゲートを緩和", config, "codex")
    for phase in [0, 1, 2, 3, 7, 11, 13]:
        state = e.read(path)
        item = e.pending(state)
        assert item and item["phase"] == phase, (phase, state["status"], state["phase"])
        if phase <= 7:
            assert not state["results"]
        if phase == 11:
            assert state["implicit"] and len(state["spec"]["scenarios"]) == 1
        e.decide(state, "human", item["id"], "APPROVED", "テスト", "")
        e.write(path, state)
        e.process(path)
    state = e.read(path)
    assert state["status"] == "COMPLETED"
    assert [x["role"] for x in state["history"]] == [
        "Planner",
        "QA",
        "Architect",
        "Developer",
        "Developer",
        "Reviewer",
        "Adversarial Tester",
    ]
    sessions = [
        x["attempts"][0]["session"]
        for x in state["history"]
        if x["role"] == "Developer"
    ]
    assert len(set(sessions)) == 2
    print("Codex protocol stub: separate sessions and conditional reviews OK")


with tempfile.TemporaryDirectory() as tmp:
    try:
        os.chdir(tmp)
        run()
    finally:
        os.chdir(root)
