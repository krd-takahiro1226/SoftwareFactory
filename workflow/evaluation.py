"""One controlled, isolated arithmetic trial per configuration."""
import os, subprocess, tempfile, time
from pathlib import Path
import context, engine as e, learning
from retrieval import search

GATE = """import subprocess
subprocess.run(["rustc","check.rs","-o","check"],check=True)
subprocess.run(["./check"],check=True)
"""


def check(cases):
    return (
        'include!("src/lib.rs"); fn main(){'
        + "".join(f"assert_eq!(add({a},{b}),{a+b});" for a, b in cases)
        + "}"
    )


def grade(folder, code, cases):
    (folder / "check.rs").write_text(code + "\n" + check(cases).split(";", 1)[1])
    subprocess.run(
        ["rustc", "check.rs", "-o", "oracle"],
        cwd=folder,
        check=True,
        capture_output=True,
        timeout=30,
    )
    return (
        subprocess.run(
            ["./oracle"], cwd=folder, capture_output=True, timeout=5
        ).returncode
        == 0
    )


def trial(folder, mode, runner, binary, prices):
    start = time.monotonic()
    src = folder / "app/src"
    src.mkdir(parents=True)
    (src / "lib.rs").write_text("pub fn add(a:i32,b:i32)->i32{todo!()}")
    tests = folder / "approved"
    tests.mkdir()
    cases = [(3, 2)]
    if mode == "improved":
        cases += [(-3, 2), (4, 0)]
    (tests / "check.py").write_text(GATE)
    (tests / "check.rs").write_text(check(cases))
    cfg = dict(
        goal="Implement signed i32 addition for sums fitting i32. Only change src/lib.rs.",
        source="app",
        approved="approved",
        allowed=["src/lib.rs"],
        max_attempts=2,
        timeout_secs=180,
        total_secs=420,
        gates=[dict(name="unit", command=["python3", "check.py"])],
    )
    if runner == "codex":
        policy = e.role_policy("Developer")
        cfg.update(
            {k: policy[k] for k in ("model", "effort", "retry_model") if k in policy}
        )
        cfg["max_attempts"] = min(2, policy.get("max_attempts", 2))
    t = dict(id="T1", scenarios=["A1"])
    state = dict(
        config=cfg,
        request=cfg["goal"],
        spec=dict(
            requirements={"R1": "Signed addition"},
            rules={"B1": "Negative inputs keep sign"},
            acceptance={"A1": dict(text="Mixed signs", refs=["R1", "B1"])},
        ),
    )
    old = Path.cwd()
    try:
        os.chdir(folder)
        b = context.build(
            "db",
            state,
            cfg,
            "fixture",
            {"skill.md": "Check signs and zero before submission."}
            if mode == "improved"
            else {},
        )
        packet = context.packet(b, state, cfg, t, mode=mode)
        ids = {
            r["id"]
            for group in ("task", "working", "procedural")
            for r in packet[group]
        }
        impact = {
            r["id"] for r in search(b.store, "get_impact_scope", "app/src/lib.rs", mode)
        }
        b.store.db.close()
        e.write(Path("task.json"), dict(cfg, goal=context.encode(packet)))
        subprocess.run(
            [binary, "run", "trial", "task.json", runner],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        root = Path(".factory/trial")
        report = e.read(root / "report.json")
        oracle = [(-8, 3), (0, 7), (5, -5)]
        success = report["state"] == "COMPLETED" and grade(
            folder, (root / "work/src/lib.rs").read_text(), oracle
        )
        defects = []
        for expr in ("a-b", "if a<0 {0} else {a+b}"):
            code = "pub fn add(a:i32,b:i32)->i32{" + expr + "}"
            if grade(folder, code, oracle):
                raise ValueError("oracle did not detect seeded fault")
            defects.append(int(not grade(folder, code, cases)))
        stats = learning.metrics(
            dict(
                history=[dict(id="trial", role="Developer", mode=runner)],
                status=report["state"],
            ),
            category="factory",
            prices=prices,
        )
        return dict(
            mode=mode,
            runner=runner,
            recall=len(ids & {"R1", "B1", "A1", "app/src/lib.rs"}) / 4,
            impact=len(impact & {"R1", "A1"}) / 2,
            success=int(success),
            regression=defects[0],
            mutation=defects[1],
            seconds=time.monotonic() - start,
            contextChars=len(context.encode(packet)),
            **stats,
        )
    finally:
        os.chdir(old)


def run(runner="fake", prices=None):
    with tempfile.TemporaryDirectory() as tmp:
        return [
            trial(Path(tmp) / mode, mode, runner, e.BIN.resolve(), prices)
            for mode in ("minimal", "files", "hybrid", "vector", "improved")
        ]
