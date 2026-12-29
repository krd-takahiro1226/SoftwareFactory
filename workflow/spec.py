"""Versioned specification schema and pure workflow rules."""
import hashlib, json, re

PHASES = "要求整理 要件定義 受入仕様定義 アーキテクチャ設計 システム設計 詳細設計 タスク分解 Red Green Verification Refactor White 統合検証 リリース判定".split()
SCHEMA = {
    "requirements": {"text": str},
    "rules": {"text": str, "requirements": list},
    "nonfunctional": {"text": str, "requirements": list},
    "scenarios": {"title": str, "steps": list, "rules": list, "test": str},
    "decisions": {"text": str, "requirements": list},
    "tasks": {"text": str, "scenarios": list, "depends": list},
    "results": {"task": str, "scenarios": list, "gates": list, "run": str},
}
POLICY = {
    "business": "Behavior",
    "breaking_api": "Architecture",
    "architecture": "Architecture",
    "high_risk": "Architecture",
    "tests": "Harness",
    "gates": "Harness",
    "permissions": "Harness",
}


def digest(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def ready(tasks, done):
    return [t for t in tasks if t["id"] not in done and set(t["depends"]) <= set(done)]


def validate(s, final=False):
    ids = set()
    for group, fields in SCHEMA.items():
        rows = s[group]
        require(
            type(rows) == list and (rows or group == "results" and not final), group
        )
        for row in rows:
            key = row["id"]
            require(
                re.fullmatch("[A-Za-z][A-Za-z0-9_-]{0,63}", key)
                and key not in ids
                and not (group != "results" and key.startswith("VR-")),
                "ID: " + key,
            )
            ids.add(key)
            require(
                type(row["version"]) == int and row["version"] == s["version"] > 0,
                "version",
            )
            for k, kind in fields.items():
                value = row[k]
                require(type(value) == kind and (value or k == "depends"), k)
                if kind == str:
                    require(value.strip(), k)
                elif k != "gates":
                    require(
                        all(type(x) == str and x.strip() for x in value)
                        and len(set(value)) == len(value),
                        k,
                    )
                target = {"depends": "tasks", "task": "tasks"}.get(k, k)
                if target in SCHEMA and k != "gates":
                    require(
                        set(value if kind == list else [value])
                        <= {x["id"] for x in s[target]},
                        k + " 参照不正",
                    )
    for parent, child in [
        ("requirements", "rules"),
        ("rules", "scenarios"),
        ("scenarios", "tasks"),
    ]:
        require(
            {x["id"] for x in s[parent]} == {i for x in s[child] for i in x[parent]},
            parent + " 未対応",
        )
    for row in s["scenarios"]:
        steps = row["steps"]
        require(
            row["test"] == "bdd"
            and any(x.startswith("Then ") for x in steps)
            and all(
                re.fullmatch(r"(Given|When|Then|And|But) [^\r\n]+", x) for x in steps
            )
            and len(row["title"].splitlines()) == 1,
            "Gherkin",
        )
    done = set()
    while len(done) < len(s["tasks"]):
        batch = ready(s["tasks"], done)
        require(batch, "循環依存")
        done.update(t["id"] for t in batch)
    results = s["results"]
    require(
        len({r["task"] for r in results}) == len(results)
        and (not final or {r["task"] for r in results} == done),
        "検証結果",
    )
    for r in results:
        require(
            r["scenarios"]
            == next(t["scenarios"] for t in s["tasks"] if t["id"] == r["task"]),
            "trace",
        )
    for field in "prd purpose scope table invariant diagram api model modules".split():
        require(type(s[field]) == str and s[field].strip(), field)
    require(type(s["risks"]) == list and set(s["risks"]) <= POLICY.keys(), "risks")


def feature(rows):
    return "Feature: Approved behavior\n" + "".join(
        "  Scenario: "
        + x["id"]
        + " "
        + x["title"]
        + "\n"
        + "".join("    " + step + "\n" for step in x["steps"])
        for x in rows
    )


def diff(old, new, verified=(), implicit=()):
    def index(rows):
        return {x["id"]: [x["title"], x["steps"]] for x in rows}

    a, b = index(old), index(new)
    return {
        "追加": sorted(b.keys() - a.keys()),
        "変更": {i: [a[i], b[i]] for i in a if i in b and a[i] != b[i]},
        "削除": {i: a[i] for i in a if i not in b},
        "確認済み既存": sorted(i for i in verified if i in a and a[i] == b[i]),
        "暗黙（推測）": list(implicit),
        "未検証": sorted(b.keys() - set(verified)),
    }


def policy(s, old, config, files):
    flags = set(s["risks"])
    if re.search(
        r"認証|認可|決済|auth|payment|billing|送金|ログイン",
        json.dumps(s, ensure_ascii=False),
        re.I,
    ):
        flags.add("high_risk")
    for key, pattern in {
        "breaking_api": r"破壊的変更|breaking.api",
        "architecture": r"重要なアーキテクチャ|重大な設計変更",
        "permissions": r"権限.{0,6}(拡大|追加|昇格)",
        "tests": r"テスト.{0,8}(弱体化|削除|無効)",
        "gates": r"ゲート.{0,8}(緩和|削除|無効)",
    }.items():
        if re.search(pattern, s["request"], re.I):
            flags.add(key)
    if old:
        prev = old["spec"]
        changes = diff(prev["scenarios"], s["scenarios"])
        if (
            changes["削除"]
            or changes["変更"]
            or old["files"]["approved"] != files["approved"]
        ):
            flags.add("tests")
        if old["config"]["gates"] != config["gates"]:
            flags.add("gates")
        if old["config"]["allowed"] != config["allowed"]:
            flags.add("permissions")
        if prev["api"] != s["api"] or prev["model"] != s["model"]:
            flags.add("breaking_api")
        if prev["diagram"] != s["diagram"] or [
            x["text"] for x in prev["decisions"]
        ] != [x["text"] for x in s["decisions"]]:
            flags.add("architecture")
    return sorted(flags)


def reviews(flags, implicit=(), residual=()):
    queue = [(0, "Intent"), (1, "Intent"), (2, "Behavior")]
    if {"architecture", "high_risk"}.intersection(flags):
        queue.append((3, "Architecture"))
    if "breaking_api" in flags:
        queue.append((4, "Architecture"))
    if any(POLICY[f] == "Harness" for f in flags):
        queue.append((7, "Harness"))
    if implicit:
        queue.append((11, "Behavior"))
    if residual or "high_risk" in flags:
        queue.append((13, "Behavior"))
    return queue
