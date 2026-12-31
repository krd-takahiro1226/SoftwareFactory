"""Controlled context-only trials and separate seeded-fault verification study."""
import os, subprocess, tempfile, time, json, hashlib, shutil, re
from spec import digest, require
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


MODES = ("legacy-2.6", "minimal", "files", "hybrid", "vector")


def commit_fixture(folder):
    subprocess.run(["git", "init", "-q", str(folder)], check=True)
    subprocess.run(["git", "-C", str(folder), "add", "app", "approved"], check=True)
    env = dict(
        os.environ,
        GIT_AUTHOR_DATE="2000-01-01T00:00:00+00:00",
        GIT_COMMITTER_DATE="2000-01-01T00:00:00+00:00",
    )
    subprocess.run(
        [
            "git",
            "-C",
            str(folder),
            "-c",
            "user.name=Factory Eval",
            "-c",
            "user.email=eval@example.invalid",
            "commit",
            "-qm",
            "Evaluation fixture",
        ],
        check=True,
        env=env,
    )
    return subprocess.check_output(
        ["git", "-C", str(folder), "rev-parse", "HEAD"], text=True
    ).strip()


def trial(folder, mode, runner, binary, prices):
    start = time.monotonic()
    src = folder / "app/src"
    src.mkdir(parents=True)
    (src / "lib.rs").write_text("pub fn add(a:i32,b:i32)->i32{todo!()}")
    tests = folder / "approved"
    tests.mkdir()
    cases = [(3, 2), (-3, 2), (4, 0)]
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
        require(
            policy.get("model") and policy.get("effort"),
            "実モデルEvalにはmodelとeffortの明示指定が必要",
        )
        cfg.update(
            {k: policy[k] for k in ("model", "effort", "retry_model") if k in policy}
        )
        cfg["max_attempts"] = min(2, policy.get("max_attempts", 2))
    commit = commit_fixture(folder)
    t = dict(id="T1", scenarios=["A1"])
    state = dict(
        version=1,
        mode=runner,
        status="READY",
        history=[],
        results=[],
        budgetKey="evaluation-fixture",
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
        plan = dict(
            startCommit=commit,
            source=e.candidate_hash(cfg["source"]),
            approved=e.candidate_hash(cfg["approved"]),
            request=cfg["goal"],
            task=t,
            gates=cfg["gates"],
            model=cfg.get("model"),
            effort=cfg.get("effort"),
            limits={k: cfg[k] for k in ("max_attempts", "total_secs", "timeout_secs")},
            runner=runner,
            retryModel=cfg.get("retry_model"),
            budgets=e.settings.get("budgets", {}),
            policy=e.governance.FINGERPRINT,
        )
        original_bin = e.BIN
        e.BIN = Path(binary)
        try:
            e.run_task(state, Path("task.json"), cfg, t, context_mode=mode)
        except ValueError:
            if not state["history"]:
                raise
        finally:
            e.BIN = original_bin
        event = state["history"][-1]
        packet = event["packet"]
        ids = {
            r["id"]
            for group in ("task", "working", "procedural")
            for r in packet[group]
        }
        # Mandatory context is deliberately invariant across assisted modes.
        ids.update(
            k for rows in packet["mandatory"]["specification"].values() for k in rows
        )
        b = context.build("db", state, cfg, "fixture")
        impact = {
            r["id"]
            for r in search(
                b.store,
                "get_impact_scope",
                "app/src/lib.rs",
                mode if mode != "legacy-2.6" else "minimal",
            )
        }
        b.store.db.close()
        if mode == "legacy-2.6":
            ids.update(k for rows in state["spec"].values() for k in rows)
        root = Path(".factory") / event["id"]
        report = e.read(root / "report.json")
        oracle = [(-8, 3), (0, 7), (5, -5)]
        success = report["state"] == "COMPLETED" and grade(
            folder, (root / "work/src/lib.rs").read_text(), oracle
        )
        stats = learning.metrics(
            dict(state, status=report["state"]), category="factory", prices=prices,
        )
        return dict(
            mode=mode,
            runner=runner,
            recall=len(ids & {"R1", "B1", "A1", "app/src/lib.rs"}) / 4,
            impact=len(impact & {"R1", "A1"}) / 2,
            success=int(success),
            seconds=time.monotonic() - start,
            contextChars=event["payloadChars"],
            conditions=plan,
            conditionsHash=digest(plan),
            jitAvailable=mode != "legacy-2.6",
            **stats,
        )
    finally:
        os.chdir(old)


def run(runner="fake", prices=None):
    with tempfile.TemporaryDirectory() as tmp:
        results = [
            trial(Path(tmp) / mode, mode, runner, e.BIN.resolve(), prices)
            for mode in MODES
        ]
        require(len({r["conditionsHash"] for r in results}) == 1, "Eval比較条件不一致")
        study = Path(tmp) / "verification-study"
        study.mkdir()
        baseline, stronger = [(3, 2)], [(3, 2), (-3, 2), (4, 0)]
        faults = [
            "pub fn add(a:i32,b:i32)->i32{" + expr + "}"
            for expr in ("a-b", "if a<0 {0} else {a+b}")
        ]
        oracle = [(-8, 3), (0, 7), (5, -5)]
        require(
            all(not grade(study, code, oracle) for code in faults),
            "oracle did not detect seeded fault",
        )
        regression = int(not grade(study, faults[0], stronger))
        baseline_detected = int(not grade(study, faults[1], baseline))
        stronger_detected = int(not grade(study, faults[1], stronger))
        for row in results:
            row.update(
                regression=regression,
                mutation=stronger_detected,
                verificationStudy=dict(
                    baselineMutationDetected=baseline_detected,
                    strengthenedMutationDetected=stronger_detected,
                ),
            )
        return results


def fixture_path(text):
    path = Path(text)
    require(
        path.parts
        and not path.is_absolute()
        and ".." not in path.parts
        and not any(
            p in (".git", ".factory", ".env") or p.startswith(".env.")
            for p in path.parts
        ),
        "Eval fixture path",
    )
    return path


def snapshot_tree(repo, commit, root):
    root = fixture_path(root)
    args = ["git", "-C", str(repo)]
    records = subprocess.check_output(
        [*args, "ls-tree", "-rz", commit, "--", ":(literal)" + str(root)]
    ).split(b"\0")
    files = {}
    size = 0
    for record in records:
        if not record:
            continue
        meta, name = record.split(b"\t", 1)
        mode, kind, oid = meta.decode().split()
        path = fixture_path(name.decode()).relative_to(root)
        require(
            kind == "blob" and mode in ("100644", "100755") and path.parts,
            "Eval fixture links or non-file",
        )
        body = subprocess.check_output([*args, "cat-file", "blob", oid])
        size += len(body)
        require(size <= 32 * 1024 * 1024, "Eval fixture too large")
        body.decode("utf-8")
        files[str(path)] = (int(mode, 8) & 0o777, body)
    require(files, "Eval fixture tree empty")
    return files


def materialize(folder, files):
    folder.mkdir(parents=True, exist_ok=True)
    for name, (mode, body) in files.items():
        dest = folder / name
        require(not dest.exists(), "Eval oracle/source overlap")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(body)
        dest.chmod(mode)


def fixture_plan(manifest):
    manifest = Path(manifest).resolve()
    config = json.loads(manifest.read_text())
    repo = manifest.parent
    commit = subprocess.check_output(
        [
            "git",
            "-C",
            str(repo),
            "rev-parse",
            "--verify",
            config["commit"] + "^{commit}",
        ],
        text=True,
    ).strip()
    require(config["commit"] == commit, "Eval requires a full immutable commit SHA")
    roots = [fixture_path(config[k]) for k in ("source", "approved", "oracle")]
    require(
        all(
            not a.is_relative_to(b) and not b.is_relative_to(a)
            for i, a in enumerate(roots)
            for b in roots[i + 1 :]
        ),
        "Eval trees overlap",
    )
    trees = {
        key: snapshot_tree(repo, commit, config[key])
        for key in ("source", "approved", "oracle")
    }
    require(
        isinstance(config["request"], str)
        and config["request"].strip()
        and isinstance(config["model"], str)
        and config["model"]
        and isinstance(config["effort"], str)
        and config["effort"],
        "Eval request/model/effort required",
    )
    require(
        all(
            type(config[k]) is int and config[k] > 0
            for k in ("max_attempts", "timeout_secs", "total_secs")
        ),
        "Eval limits required",
    )
    e.governance.require_gates(config["gates"], {g["name"] for g in config["gates"]})
    require(config["gates"] and config["allowed"], "Eval gate/scope required")
    for name in config["allowed"]:
        fixture_path(name)
    require(
        isinstance(config["oracleCommand"], list)
        and config["oracleCommand"]
        and all(isinstance(x, str) and x for x in config["oracleCommand"]),
        "Eval independent oracle required",
    )
    require(
        all(
            k in config["spec"] and config["spec"][k]
            for k in ("requirements", "rules", "acceptance")
        ),
        "Eval specification required",
    )
    conditions = dict(
        startCommit=commit,
        request=config["request"],
        model=config["model"],
        effort=config["effort"],
        allowed=config["allowed"],
        gates=config["gates"],
        oracleCommand=config["oracleCommand"],
        limits={k: config[k] for k in ("max_attempts", "timeout_secs", "total_secs")},
        spec=config["spec"],
        sourceTrees={
            k: digest(
                [
                    (name, mode, hashlib.sha256(body).hexdigest())
                    for name, (mode, body) in sorted(files.items())
                ]
            )
            for k, files in trees.items()
        },
    )
    plan = dict(
        conditions=conditions,
        conditionsHash=digest(conditions),
        modes=list(MODES),
        independentOracle=True,
        paidRun=False,
    )
    return plan, trees


def run_fixture(manifest, prices=None):
    plan, trees = fixture_plan(manifest)
    conditions = plan["conditions"]
    binary = e.BIN.resolve()
    previous = e.settings
    previous_bin = e.BIN
    cwd = Path.cwd()
    rows = []
    try:
        e.settings = dict(
            previous,
            roles=dict(
                Developer=dict(
                    model=conditions["model"],
                    effort=conditions["effort"],
                    max_attempts=conditions["limits"]["max_attempts"],
                )
            ),
        )
        with tempfile.TemporaryDirectory() as root:
            for mode in MODES:
                folder = Path(root) / mode
                materialize(folder / "app", trees["source"])
                materialize(folder / "approved", trees["approved"])
                commit_fixture(folder)
                os.chdir(folder)
                e.BIN = binary
                cfg = dict(
                    goal=conditions["request"],
                    source="app",
                    approved="approved",
                    allowed=conditions["allowed"],
                    gates=conditions["gates"],
                    model=conditions["model"],
                    effort=conditions["effort"],
                    **conditions["limits"],
                )
                state = dict(
                    version=1,
                    mode="codex",
                    status="READY",
                    history=[],
                    results=[],
                    config=cfg,
                    spec=conditions["spec"],
                    request=conditions["request"],
                    budgetKey="evaluation",
                )
                try:
                    e.run_task(
                        state,
                        Path("task.json"),
                        cfg,
                        dict(id="T1", scenarios=list(conditions["spec"]["acceptance"])),
                        context_mode=mode,
                    )
                except ValueError:
                    if not state["history"]:
                        raise
                event = state["history"][-1]
                oracle = folder / "oracle-check"
                success = False
                oracle_result = None
                if state.get("candidate"):
                    shutil.copytree(state["candidate"], oracle)
                    materialize(oracle, trees["oracle"])
                    try:
                        measured = subprocess.run(
                            conditions["oracleCommand"],
                            cwd=oracle,
                            capture_output=True,
                            text=True,
                            timeout=conditions["limits"]["timeout_secs"],
                        )
                        oracle_result = dict(
                            code=measured.returncode,
                            stdout=measured.stdout,
                            stderr=measured.stderr,
                        )
                        success = measured.returncode == 0
                    except subprocess.TimeoutExpired:
                        oracle_result = dict(code=None, reason="timeout")
                rows.append(
                    dict(
                        mode=mode,
                        runner="codex",
                        conditionsHash=plan["conditionsHash"],
                        success=int(success),
                        oracle=oracle_result,
                        contextChars=event["payloadChars"],
                        **learning.metrics(
                            dict(state, status=event.get("state", "BLOCKED")),
                            category="factory",
                            prices=prices,
                        ),
                    )
                )
        return rows
    finally:
        os.chdir(cwd)
        e.settings = previous
        e.BIN = previous_bin
