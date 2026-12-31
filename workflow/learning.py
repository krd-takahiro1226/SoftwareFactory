"""Evidence -> review candidates only. No writer for tasks, tests or permissions."""
import json, re, subprocess, tempfile
from pathlib import Path
from spec import digest, require
import engine as e


def proposals(builder):
    rows = builder.store.nodes()
    known = {
        r["text"].strip().casefold()
        for r in rows
        if r["kind"] in ("Policy", "Skill", "Business Rule")
        and r["evidence"] != "AI_INFERRED"
    }
    output = {}
    for row in rows:
        kind = row["kind"]
        if (
            kind not in ("Commit", "ADR", "Review", "Incident", "Verification Failure")
            or row["evidence"] == "AI_INFERRED"
        ):
            continue
        text = row["text"]
        if kind == "Review":
            try:
                text = json.loads(text).get("comment")
            except (ValueError, AttributeError):
                pass
            if not text:
                continue
        topic = row.get("gate", text.strip()[:240])
        if not topic:
            continue
        key = digest(topic.casefold())[:16]
        if key in output:
            output[key]["sources"].append(row["id"])
            continue
        # Choose the strongest applicable mechanism. Never produce a prompt-only remedy.
        if re.search("scope|protected|権限|permission", topic, re.I):
            priority, kind, action = 1, "Policy", "許可済みパス型を導入し書込みAPIを限定"
        elif re.search("compile|type mismatch|型不一致", topic, re.I):
            priority, kind, action = 1, "Policy", "境界のデータを専用型で表現し、変換時に検査する"
        elif topic in ("format", "setup", "timeout"):
            priority, kind, action = 3, "Tool", f"{topic} の事前検査をスクリプト化し、実装前に環境を検証する"
        elif kind in ("Commit", "ADR"):
            priority, kind, action = (
                4,
                "Skill",
                f"作業手順に判断根拠と適用条件を記載し、変更時に再確認する対象を列挙する（{topic}）",
            )
        else:
            priority, kind = 2, "Policy"
            action = f"{topic} の失敗を最小入力で再現し、修正前に失敗する回帰テストを追加"
            if topic in ("unit", "bdd") and builder.store.get("sample/src/lib.rs"):
                action = "負数・ゼロ・異符号の境界値と演算子変異を回帰テストに追加"
        output[key] = dict(
            id=key,
            status="DUPLICATE"
            if topic.casefold() in known or action.casefold() in known
            else "REVIEW_REQUIRED",
            topic=topic,
            sources=[row["id"]],
            kind=kind,
            priority=priority,
            action=action,
            separateChange=True,
        )
    return dict(
        candidates=sorted(output.values(), key=lambda x: x["priority"]),
        conflicts=builder.conflicts,
    )


def behavior(state):
    # Reuse externally observed Cucumber interactions; never interpret expected values as measurements.
    result = []
    for item in state.get("results", []):
        for g in item["gates"]:
            if g["name"].startswith("delivery-bdd") and e.passed(g):
                for feature in json.loads(g["result"]["stdout"]):
                    for scenario in feature["elements"]:
                        steps = scenario.get("steps", [])
                        if steps and all(
                            s["result"]["status"] == "passed" for s in steps
                        ):
                            result.append(
                                dict(
                                    run=item["run"],
                                    candidate=g["hash"],
                                    scenario=scenario["name"],
                                    proposal="Scenario: Characterize "
                                    + scenario["name"]
                                    + "\n"
                                    + "\n".join(
                                        step["keyword"] + " " + step["name"]
                                        for step in steps
                                    ),
                                    observedChecks=[s["name"] for s in steps],
                                )
                            )
    return result


def probe(cfg, inputs):
    # Explicit local opt-in. Run in a disposable copy of the declared source.
    import shutil

    observations = []
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copytree(cfg["source"], tmp, dirs_exist_ok=True)
        require(Path(tmp, "main.py").is_file(), "app/main.py が必要")
        for value in inputs:
            p = subprocess.run(
                ["python3", "main.py"],
                cwd=tmp,
                input=value,
                text=True,
                capture_output=True,
                timeout=10,
            )
            observations.append(
                dict(
                    input=value,
                    stdout=p.stdout,
                    exit=p.returncode,
                    scenario="When stdin is "
                    + json.dumps(value)
                    + "\nThen observed stdout is "
                    + json.dumps(p.stdout)
                    + " and exit is "
                    + str(p.returncode),
                )
            )
    return observations


def metrics(state, category="application", base=Path(".factory"), prices=None):
    events = []
    for h in state["history"]:
        if h["role"] != "Developer" and "attempts" not in h:
            events.append(
                {
                    k: h.get(k)
                    for k in (
                        "role",
                        "mode",
                        "model",
                        "effort",
                        "elapsed_ms",
                        "usage",
                        "retry",
                    )
                }
            )
            continue
        report = base / h["id"] / "report.json"
        attempts = (
            e.read(report)["attempts"] if report.exists() else h.get("attempts", [])
        )
        for n, a in enumerate(attempts):
            agent = a.get("agent") or {}
            cmd = agent.get("output", {}).get("command", [])

            def flag(k):
                return cmd[cmd.index(k) + 1] if k in cmd else None

            events.append(
                dict(
                    role=h.get("stage", h["role"]),
                    mode=h["mode"],
                    model=flag("--model"),
                    effort=flag("--effort"),
                    retry=n,
                    usage=agent.get("usage") or None,
                    elapsed_ms=agent.get("elapsed_ms"),
                    failed=[g["name"] for g in a["gates"] if not e.passed(g)],
                )
            )
    for event in events:
        price = (prices or {}).get(event["model"])
        event["usd"] = None
        if (
            price
            and event["usage"]
            and all(
                "input_tokens" in u and "output_tokens" in u for u in event["usage"]
            )
        ):
            event["usd"] = (
                sum(
                    (u["input_tokens"] - u.get("cached_input_tokens", 0))
                    * price["input"]
                    + u.get("cached_input_tokens", 0) * price["cached"]
                    + u["output_tokens"] * price["output"]
                    for u in event["usage"]
                )
                / 1e6
            )
    return dict(
        category=category,
        status=state["status"],
        agents=len(events),
        repairs=sum(bool(x["retry"]) for x in events if "failed" in x),
        human=sum(
            r.get("status") in ("APPROVED", "REJECTED", "CHANGES_REQUESTED")
            for r in state.get("reviews", [])
        )
        + len(state.get("approvals", [])),
        events=events,
        verified=len(state.get("verified", []))
        or sum(v == "合格" for v in state.get("coverage", {}).values()),
        integration=[
            dict(name=g["name"], passed=e.passed(g))
            for g in state.get("integration", [])
        ],
    )


# Durable lifecycle; the graph SQLite database can be rebuilt independently.
LEDGER = Path(".factory/learning.json")
TRANSITIONS = {
    "PROPOSED": {"REVIEW_REQUIRED"},
    "REVIEW_REQUIRED": {"APPROVED", "REJECTED", "SUPERSEDED"},
    "APPROVED": {"APPLIED", "REVOKED", "SUPERSEDED"},
    "APPLIED": {"APPLIED", "EVALUATED", "REVOKED", "SUPERSEDED"},
    "EVALUATED": {"APPLIED", "REVOKED", "SUPERSEDED"},
    "REJECTED": set(),
    "REVOKED": set(),
    "SUPERSEDED": set(),
}


def ledger():
    if not LEDGER.exists():
        return dict(schema=1, items={})
    data = e.read(LEDGER)
    require(data["schema"] == 1, "学習台帳の形式不正")
    return data


def append_transition(row, status, actor, evidence):
    require(status in TRANSITIONS[row["status"]], "学習状態遷移不正")
    row["status"] = status
    row["events"].append(
        dict(status=status, actor=actor, evidence=evidence, time=e.time.time())
    )


def ingest(candidates, origin):
    data = ledger()
    for item in candidates:
        proposal = {
            k: item[k] for k in ("topic", "kind", "action", "sources", "separateChange")
        }
        key = digest(
            [
                proposal["topic"],
                proposal["kind"],
                proposal["action"],
                e.governance.VERSION,
                e.governance.FINGERPRINT,
            ]
        )[:24]
        if key in data["items"]:
            row = data["items"][key]
            row["sources"] = sorted(set(row["sources"]) | set(proposal["sources"]))
            continue
        row = dict(
            id=key,
            proposal=proposal,
            policy=e.governance.VERSION,
            policyFingerprint=e.governance.FINGERPRINT,
            status="PROPOSED",
            sources=proposal["sources"],
            events=[
                dict(
                    status="PROPOSED",
                    actor="factory",
                    evidence=origin,
                    time=e.time.time(),
                )
            ],
        )
        append_transition(row, "REVIEW_REQUIRED", "factory", origin)
        data["items"][key] = row
    LEDGER.parent.mkdir(exist_ok=True)
    e.write(LEDGER, data)
    return data


def conflict(data, row):
    return [
        other["id"]
        for other in data["items"].values()
        if other["id"] != row["id"]
        and other["status"] in ("APPROVED", "APPLIED", "EVALUATED")
        and other["proposal"]["topic"].strip().casefold()
        == row["proposal"]["topic"].strip().casefold()
        and other["proposal"]["action"] != row["proposal"]["action"]
    ]


def target(row):
    return digest(
        [
            row["id"],
            row["proposal"],
            row["policy"],
            row.get("policyFingerprint"),
            row["status"],
            row["events"],
        ]
    )


def report_evidence(run, completed=True):
    require(re.fullmatch(r"[A-Za-z0-9_-]+", run), "実行ID不正")
    report = e.read(Path(".factory") / run / "report.json")
    require(
        report["attempts"] and (not completed or report["state"] == "COMPLETED"),
        "実測完了証拠不足",
    )
    last = report["attempts"][-1]["gates"]
    require(last and (not completed or all(e.passed(g) for g in last)), "独立検証不合格")
    return dict(
        run=run,
        candidate=last[0]["hash"],
        attempts=len(report["attempts"]),
        failures=sum(not e.passed(g) for a in report["attempts"] for g in a["gates"]),
        gates=[g["result"]["command"] for g in last],
        evidenceHash=digest(report),
    )


def decision(key, expected, action, actor, reviewer, comment="", run=None):
    require(actor == "human" and reviewer.strip(), "人間の学習レビューが必要")
    data = ledger()
    row = data["items"][key]
    require(
        row["policy"] == e.governance.VERSION
        and row.get("policyFingerprint") == e.governance.FINGERPRINT
        and target(row) == expected,
        "学習レビュー対象失効",
    )
    require(
        action
        in ("APPROVED", "REJECTED", "REVOKED", "SUPERSEDED", "APPLIED", "EVALUATED"),
        "決裁不正",
    )
    evidence = dict(reviewer=reviewer, comment=comment, proposal=expected)
    if action == "APPROVED":
        require(not conflict(data, row), "競合する承認済み改善案の取り消しが必要")
    if action in ("APPLIED", "EVALUATED"):
        require(run and comment.strip(), "別変更の実行証拠と判断理由が必要")
        evidence["measurement"] = report_evidence(run)
        if action == "APPLIED":
            # For control changes the user must point to a completed and
            # revalidated normal delivery. No learning writer modifies policy.
            import develop

            state = e.read(develop.STATE)
            cfg = e.read(develop.project.CONFIG)
            require(
                develop.checked_view(state, cfg)["status"] == "COMPLETED"
                and state["candidateHash"] == evidence["measurement"]["candidate"],
                "別変更の正式な完了証拠不足",
            )
        if action == "EVALUATED":
            previous = [
                event["evidence"]
                for event in row["events"]
                if event["status"] == "APPLIED"
            ]
            require(
                previous
                and all(
                    item.get("measurement", {}).get("run") != run
                    and item.get("run") != run
                    for item in previous
                ),
                "独立した追加評価が必要",
            )
            before = previous[-1].get("measurement") or report_evidence(
                previous[-1]["run"], completed=False
            )
            evidence["comparison"] = dict(
                before=before,
                after=evidence["measurement"],
                sameGates=before["gates"] == evidence["measurement"]["gates"],
            )
            evidence["effect"] = "unconfirmed"
    append_transition(row, action, reviewer, evidence)
    e.write(LEDGER, data)
    return row


def active_skills():
    return [
        dict(
            id=row["id"],
            text=row["proposal"]["action"],
            source="reviewed-learning-advice",
        )
        for row in ledger()["items"].values()
        if row["policy"] == e.governance.VERSION
        and row.get("policyFingerprint") == e.governance.FINGERPRINT
        and row["status"] in ("APPROVED", "APPLIED", "EVALUATED")
        and row["proposal"]["kind"] == "Skill"
    ]


def record_supply(ids, run, packet, session):
    if not ids or not session:
        return
    data = ledger()
    for key in ids:
        row = data["items"][key]
        require(
            row["proposal"]["kind"] == "Skill"
            and row["status"] in ("APPROVED", "APPLIED", "EVALUATED"),
            "失効した学習提案",
        )
        append_transition(
            row,
            "APPLIED",
            "factory",
            dict(run=run, packet=digest(packet), session=session, effect="unconfirmed"),
        )
    e.write(LEDGER, data)
