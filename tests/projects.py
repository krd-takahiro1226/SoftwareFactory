"""Run the packaged CLI outside its checkout, without contacting Codex."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "workflow"))
import factory
import engine
import project

binary = Path(sys.argv[1]).resolve()


def cli(root, *args, fail=False):
    result = subprocess.run(
        [binary, "--project", root, *args], text=True, capture_output=True
    )
    assert (result.returncode != 0) == fail, (args, result.stdout, result.stderr)
    return result.stdout


def git(root, *args):
    return subprocess.check_output(
        [
            "git",
            "-C",
            root,
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.org",
            *args,
        ],
        text=True,
    ).strip()


def exercise(base):
    os.chdir(base)
    os.environ.update(
        HOME=str(base),
        PATH=os.pathsep.join(
            [str(base), str(Path(sys.executable).parent), os.environ["PATH"]]
        ),
    )
    stub = base / "codex"
    stub.write_text(
        """#!/usr/bin/env python3
from pathlib import Path
import json,sys
p=json.load(sys.stdin)
Path(p["allowed_files"][0]).write_text(Path("marker").read_text())
print(json.dumps({"type":"thread.started","thread_id":"stub"}))
print(json.dumps({"type":"turn.completed"}))
"""
    )
    stub.chmod(0o700)
    a, b = base / "new app", base / "existing"
    (base / ".software-factory").mkdir()
    (base / ".software-factory/defaults.json").write_text('{"timeout_secs": 60}')
    cli(a, "new")
    b.mkdir()
    git(b, "init", "-q")
    (b / "keep").write_text("keep")
    cli(b, "init")
    assert (b / "keep").read_text() == "keep"
    states = []
    for root, name, lang, filename in [
        (a, "alpha", "Python", "main.py"),
        (b, "beta", "JavaScript", "main.js"),
    ]:
        config = root / "factory.json"
        cfg = json.loads(config.read_text())
        assert cfg["task"]["timeout_secs"] == 60
        cfg.update(stack=[lang], knowledge=["knowledge/decision.md"])
        cfg["task"].update(
            goal=name,
            allowed=[filename],
            gates=[
                dict(
                    name=lang,
                    command=(
                        ["python3", "-m", "py_compile", filename]
                        if lang == "Python"
                        else ["grep", name, filename]
                    ),
                ),
                dict(name="bdd", command=["test", "-f", "acceptance"]),
            ],
        )
        config.write_text(json.dumps(cfg))
        (root / "app/marker").write_text(name)
        (root / "approved/acceptance").touch()
        decision = root / "knowledge/decision.md"
        decision.write_text(name)
        git(root, "add", ".")
        git(root, "commit", "-qm", "initial")
        decision.write_text("unpublished")
        cli(root, "run", "same", "codex", fail=True)
        cli(root, "run", "same", "codex", "--developer-only")
        gates = json.loads(cli(root, "inspect", "baseline"))
        assert gates[2]["result"]["code"] != 0
        verify = root / ".factory/baseline/verify"
        os.link(verify / "marker", verify / "build-artifact")
        report = json.loads(cli(root, "status", "same"))
        assert report["state"] == "COMPLETED"
        assert report["attempts"][0]["gates"][2]["name"] == lang
        assert (root / ".factory/same/work" / filename).read_text() == name
        assert not (root / "app" / filename).exists()
        cli(root, "draft", "same", name, "--mode", "fake")
        state = root / ".factory/projects/same/project.json"
        states.append(json.loads(state.read_text()))
        assert states[-1]["spec"]["request"] == name
        info = json.loads(
            cli(
                root,
                "context",
                "get_related_tests",
                "app/" + filename,
                "--name",
                "same",
            )
        )
        assert any(r["id"] == "S1" for r in info["results"])
        assert info["commit"] == git(root, "rev-parse", "HEAD")
        (root / "app/marker").write_text("different")
        cli(root, "context", "graph", "--name", "same", fail=True)
        (root / "app/marker").write_text(name)
        assert git(root, "check-ignore", ".factory/same/report.json")
        assert not (root / "workflow").exists() and not (root / "Cargo.toml").exists()
        (hit,) = json.loads(cli(root, "search", "project", ""))
        assert hit == dict(
            project=cfg["project"],
            commit=git(root, "rev-parse", "HEAD"),
            path="knowledge/decision.md",
            text=name,
        )
    assert states[0]["reviews"][0]["id"] != states[1]["reviews"][0]["id"]
    decision = dict(
        project="same",
        id=states[0]["reviews"][0]["id"],
        user="Alice",
        status="APPROVED",
        comment="",
    )
    engine.project_task = lambda: project.task(engine.read(Path("factory.json")))
    os.chdir(a)
    factory.dispatch(decision, True)
    assert factory.dispatch({}, False)["projects"]["same"]["phase"] == 1
    os.chdir(b)
    try:
        factory.dispatch(decision, True)
    except ValueError:
        pass
    else:
        raise AssertionError("foreign approval accepted")
    assert factory.dispatch({}, False)["projects"]["same"] == states[1]
    os.chdir(base)
    assert json.loads(cli(b, "search", "project", "alpha")) == []
    git(b, "commit", "-qam", "revise decision")
    assert json.loads(cli(b, "search", "project", "beta")) == []
    assert len(list((b / ".factory/index").glob("*/*.json"))) == 2
    proposal = [
        "promote",
        "knowledge/decision.md",
        "quality",
        "Review tests",
        "Repeated failures",
    ]
    token = cli(a, *proposal).split()[-1]
    cli(a, *proposal, "--approve", token, "--reviewer", "", fail=True)
    assert json.loads(cli(b, "search", "global", "")) == []
    cli(a, *proposal, "--approve", token, "--reviewer", "QA")
    (shared,) = json.loads(cli(b, "search", "global", "Review"))
    assert shared["reviewer"] == "QA" and "alpha" not in str(shared)
    print("isolated")
    cli(b / "app", "status", "same", fail=True)
    cli(b, "init", fail=True)
    cli(b, "draft", "other", "test", "--mode", "fake", "--task", "../x", fail=True)
    (b / "escape").symlink_to(a / "app")
    (b / ".factory/link").symlink_to(a / ".factory/same")
    cli(b, "cancel", "link", fail=True)
    assert not (a / ".factory/same/cancel").exists()
    (b / ".factory/link").unlink()
    for change in [
        dict(source=str(a / "app")),
        dict(source="../new app/app"),
        dict(source="escape"),
        dict(allowed=["../keep"]),
    ]:
        config.write_text(json.dumps(dict(cfg, task=dict(cfg["task"], **change))))
        cli(b, "run", "unsafe", "codex", fail=True)
    assert not (b / ".factory/unsafe").exists()
    config.write_text(json.dumps(dict(cfg, factory_version="0.0.0")))
    cli(b, "status", "same", fail=True)
    print("confined")


with tempfile.TemporaryDirectory() as temp:
    exercise(Path(temp).resolve())
