"""Human decisions are simulated only inside these tests."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "workflow"))
import develop as d
import engine as e
import project


def rejected(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("should block")


def accept(s):
    d.record_approval(s, s["pending"][0], "test")
    return True


def run(root, browser=False):
    old = Path.cwd()
    os.chdir(root)
    try:
        subprocess.run(["git", "init", "-q"], check=True)
        project.init("test")
        cfg = e.read(project.CONFIG)
        d.ROOT.mkdir(parents=True)
        with patch.object(e, "session", side_effect=lambda *args: dict(d.SAMPLE)):
            s = d.draft(cfg, "登録", False, {})
            with patch.object(d, "prepare", side_effect=AssertionError), patch.object(
                d, "review", return_value=False
            ):
                d.advance(s, cfg)
                assert not s["approvals"]
            accept(s)
            s["spec"]["ui"] = False
            with patch.object(d, "show"):
                rejected(lambda: d.proceed(s, cfg, SimpleNamespace(pause=False)))
            assert not s["approvals"] and s["status"] == "REVISION"
            s = d.draft(cfg, "修正", True, s)
            assert len(s["pending"]) == 3 and not s["approvals"]
        for _ in range(3):
            accept(s)
        with patch.object(
            e,
            "session",
            return_value=dict(
                supported=True,
                entry="index.html",
                allowed=["tests/approved.js"],
                tasks=["modify tests"],
            ),
        ):
            rejected(lambda: d.prepare(s, cfg))
        Path("app/conflict").write_text("user")
        rejected(lambda: d.clean(cfg["task"]))
        Path("app/conflict").unlink()
        s["cases"] = {"A1": []}
        for code, reason, out in [
            (None, "not executed", ""),
            (0, None, "[]"),
            (1, "exit status: 1", "[]"),
        ]:
            rejected(
                lambda: d.evidence(
                    s, [dict(result=dict(code=code, reason=reason, stdout=out))]
                )
            )
            assert s["coverage"]["R1"] != "合格"
        if browser:
            integration(s, cfg)
            return
        s.update(
            candidate="work", config=cfg["task"], tests=e.candidate_hash("approved")
        )
        Path("work").mkdir()
        Path("work/output").write_text("verified")
        s["candidateHash"] = e.candidate_hash("work")
        Path("work/output").write_text("tampered")
        rejected(lambda: d.deliver(s, cfg))
        Path("work/output").write_text("verified")
        # Direct delivery without approved test and candidate evidence must fail.
        with patch.object(e, "inspect", return_value=[]), patch.object(d, "evidence"):
            rejected(lambda: d.deliver(s, cfg))
            assert not Path("app/output").exists()
    finally:
        os.chdir(old)


def integration(s, cfg):
    stub = Path("codex").absolute()
    stub.write_text(
        """#!/usr/bin/env python3
from pathlib import Path
import sys
sys.stdin.read()
Path("index.html").write_text('''<button onclick="this.innerText='done'">add</button>''')
print('{"type":"thread.started","thread_id":"stub"}')
print('{"type":"turn.completed"}')
"""
    )
    stub.chmod(0o700)
    replies = [
        dict(supported=True, entry="index.html", allowed=["index.html"], tasks=["add"]),
        dict(cases={"A1": [["click", "button"], ["text", "button", "done"]]}),
        dict(gaps=["exact"], review=False, findings="simulated"),
        dict(additions={"A1": [[1, "button", "done"]]}),
        dict(gaps=[], review=False, findings="simulated"),
    ]
    with patch.dict(
        os.environ, PATH=str(stub.parent) + os.pathsep + os.environ["PATH"]
    ), patch.object(e, "session", side_effect=replies), patch.object(
        d, "review", side_effect=accept
    ):
        rejected(lambda: d.advance(s, cfg))
        assert not Path("app/index.html").exists()
        d.advance(s, cfg)
        assert s["cases"]["A1"][-1] == ["exact", "button", "done"]
    assert s["status"] == "COMPLETED" and s["coverage"]["R1"] == "合格"
    assert "application/json" in s["integration"][-1]["result"]["stdout"]
    subprocess.run(["git", "add", "app", "factory.json"], check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-qm",
            "delivery",
        ],
        check=True,
    )
    assert d.checked_view(s, cfg)["status"] == "COMPLETED"
    with patch.object(e, "session", return_value=d.SAMPLE):
        next_state = d.draft(cfg, "追加", False, s)
    assert not next_state["approvals"]
    folder = d.ROOT / "regression"
    folder.mkdir()
    assert len(d.regressions(next_state, folder, "cli", "modules")) == 1
    (Path(s["config"]["approved"]) / "delivery.cjs").write_text("")
    rejected(lambda: d.regressions(next_state, folder, "cli", "modules"))
    print("browser", s["candidateHash"])


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp), True)
