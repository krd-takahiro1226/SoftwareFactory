"""Installed CLI. Resolve all project paths against one explicit Git root."""
import argparse
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import uuid

import engine as e
import factory
import governance
import compatibility
from spec import digest, require

CONFIG = Path("factory.json")
STATE = Path(".factory")
COMMON = Path.home() / ".software-factory"
GLOBAL = COMMON / "knowledge"
RESERVED = {
    "context",
    "projects",
    "index",
    "promotions",
    "development",
    "migration-v1",
    "budget",
}


def git(*args):
    return subprocess.check_output(["git", *args]).decode("utf-8")


def safe(path):
    require(not path.is_symlink(), f"リンク禁止 {path}")
    if path.is_file():
        require(path.stat().st_nlink == 1, f"ハードリンク禁止 {path}")
    return path


def relative(name):
    path = Path(name)
    require(
        path.parts
        and not path.is_absolute()
        and ".." not in path.parts
        and str(path) == name,
        f"相対パス不正 {name}",
    )
    for part in path.parts:
        require(
            part.lower() not in (".git", ".factory", ".env")
            and not part.lower().startswith(".env."),
            "管理領域は指定不可",
        )
    for parent in path.parents:
        safe(parent)
    return safe(path)


def check_tree(root, inputs=False):
    safe(root)
    for folder, dirs, files in os.walk(root, onerror=raise_error):
        for name in dirs + files:
            path = safe(Path(folder) / name)
            if inputs:
                require(
                    name.lower() not in (".git", ".factory", ".env")
                    and not name.lower().startswith(".env."),
                    f"入力禁止 {path}",
                )

        # Completed verification builds can contain many hard-linked artifacts.
        # These directories are created once and are never reused as inputs.
        if not inputs and "verify" in dirs:
            parts = Path(folder).relative_to(STATE).parts
            if (
                parts
                and parts[0].lower() not in RESERVED
                and (len(parts) == 1 or (len(parts) == 2 and parts[1].isdigit()))
            ):
                dirs.remove("verify")


def raise_error(error):
    raise error


def init(version):
    require(not safe(CONFIG).exists() and not safe(STATE).exists(), "導入済みまたは状態が存在します")
    defaults = safe(safe(COMMON) / "defaults.json")
    limits = e.read(defaults) if defaults.exists() else {}
    require(
        set(limits)
        <= {"max_attempts", "timeout_secs", "total_secs", "model", "effort"},
        "共通設定の項目不正",
    )
    folders = [safe(Path(name)) for name in ("app", "approved", "knowledge")]
    require(all(not path.exists() or path.is_dir() for path in folders), "初期化先が重複")
    ignore = safe(Path(".gitignore"))
    with ignore.open("a") as file:
        file.write("\n/.factory/\n/.env\n/.env.*\n")
    for path in folders:
        path.mkdir(exist_ok=True)
    task = dict(
        goal="",
        source="app",
        approved="approved",
        allowed=[],
        gates=[],
        max_attempts=3,
        timeout_secs=900,
        total_secs=1800,
    )
    task.update(limits)
    with CONFIG.open("x") as file:
        json.dump(
            dict(
                factory_version=version,
                schemas=governance.SCHEMAS,
                project=str(uuid.uuid4()),
                stack=[],
                knowledge=[],
                task=task,
            ),
            file,
            indent=2,
        )
        file.write("\n")


def configuration(version):
    cfg = e.read(safe(CONFIG))
    require(
        compatibility.classify(cfg, version) == "compatible",
        f"Factory {version} と互換性がありません。diagnose / migrate を使用してください",
    )
    require(str(uuid.UUID(cfg["project"])) == cfg["project"], "案件ID不正")
    return cfg


def task(cfg):
    data = cfg["task"].copy()
    roots = [relative(data[key]) for key in ("source", "approved")]
    a, b = roots
    require(not a.is_relative_to(b) and not b.is_relative_to(a), "入力ディレクトリ重複")
    for root in roots:
        require(root.is_dir(), f"入力なし {root}")
        check_tree(root, inputs=True)
    for name in data["allowed"]:
        relative(name)
    require(data["goal"].strip() and data["gates"], "goal と gates を設定してください")
    data["goal"] += (
        "\nProject: "
        + cfg["project"]
        + "\nStack: "
        + json.dumps(cfg["stack"], ensure_ascii=False)
    )
    import context

    data["goal"] += "\nSnapshot commit: " + (context.head() or "uncommitted")
    controls = {
        k: cfg[k]
        for k in (
            "roles",
            "mandatory_rules",
            "context_chars",
            "max_input_chars",
            "budgets",
            "knowledge",
        )
        if k in cfg
    }
    if controls:
        data["goal"] += "\nFactory policy digest " + digest(controls)
    return data


def index(cfg):
    commit = git("rev-parse", "--verify", "HEAD").strip()
    path = STATE / "index" / cfg["project"] / (commit + ".json")
    entries = {}
    for name in cfg["knowledge"]:
        relative(name)
        require(
            git("ls-tree", commit, "--", ":(literal)" + name).startswith("100"),
            f"コミット済み通常ファイルが必要 {name}",
        )
        key = commit + ":" + name
        require(int(git("cat-file", "-s", key)) <= 1024 * 1024, "Knowledge は各1 MiBまで")
        entries[name] = git("cat-file", "blob", key)
    record = dict(project=cfg["project"], commit=commit, entries=entries)
    path.parent.mkdir(parents=True, exist_ok=True)
    e.write(path, record)
    return record


def knowledge(args, cfg):
    if args.op == "search":
        if args.scope == "project":
            record = index(cfg)
            hits = [
                dict(path=k, text=v, project=record["project"], commit=record["commit"])
                for k, v in record["entries"].items()
                if args.query in v
            ]
        else:
            safe(GLOBAL.parent)
            hits = [e.read(safe(p)) for p in safe(GLOBAL).glob("*.json")]
            hits = [row for row in hits if args.query in row["text"]]
        print(json.dumps(hits, ensure_ascii=False))
        return
    record = index(cfg)
    require(args.path in record["entries"], "未登録の Knowledge")
    item = dict(kind=args.kind, text=args.text.strip(), reason=args.reason.strip())
    require(item["text"] and item["reason"], "汎用化した本文と根拠が必要")
    shared_text = item["text"] + "\n" + item["reason"]
    require(
        not re.search(
            r"(?i)-----BEGIN .*PRIVATE KEY|(?:api[_ -]?key|password|secret|token)\s*[:=]\s*\S+|[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}|(?:sk-|ghp_)[A-Za-z0-9_-]{12,}",
            shared_text,
        ),
        "機密情報の疑い。昇格を停止",
    )
    require(
        cfg["project"] not in shared_text
        and args.path not in shared_text
        and str(Path.cwd()) not in shared_text,
        "案件固有情報の昇格禁止",
    )
    proposal = dict(
        item=item, project=record["project"], commit=record["commit"], path=args.path
    )
    token = digest(proposal)
    print(json.dumps(proposal, ensure_ascii=False), token, flush=True)
    audit = STATE / "promotions" / (token + ".json")
    audit.parent.mkdir(parents=True, exist_ok=True)
    if args.approve is None:
        if not audit.exists():
            e.write(audit, proposal)
        return
    require(
        args.approve == token and e.read(audit) == proposal and args.reviewer.strip(),
        "提案とレビューの照合失敗",
    )
    safe(GLOBAL.parent)
    safe(GLOBAL).mkdir(parents=True, exist_ok=True)
    reviewed = dict(item, reviewer=args.reviewer.strip(), approval=token)
    e.write(audit, dict(proposal, review=reviewed))
    with (GLOBAL / (token + ".json")).open("x") as file:
        json.dump(reviewed, file, ensure_ascii=False, indent=2)


def main():
    try:
        execute()
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        subprocess.CalledProcessError,
    ) as error:
        sys.exit(f"factory: {error}")


def execute():
    os.umask(0o077)
    for key in list(os.environ):
        if key.startswith("GIT_"):
            del os.environ[key]
    binary, version = sys.argv[1:3]
    parser = argparse.ArgumentParser(prog="factory --project")
    parser.add_argument("root", type=Path)
    commands = parser.add_subparsers(dest="op", required=True)
    import commands as extra

    extra.parser(commands)
    dev = commands.add_parser("develop", help="通常開発。要求を省略すると状況表示")
    action = dev.add_mutually_exclusive_group()
    action.add_argument("request", nargs="?")
    action.add_argument("--resume", action="store_true")
    action.add_argument("--pause", action="store_true")
    action.add_argument("--revise", metavar="COMMENT")
    dev.add_argument("--split", action="store_true")
    for name in ("new", "init", "diagnose", "migrate", "rollback"):
        commands.add_parser(name)
    for name in ("run", "inspect", "status", "cancel"):
        command = commands.add_parser(name)
        command.add_argument("id")
        if name == "run":
            command.add_argument("mode", choices=["fake", "codex"])
            command.add_argument("--developer-only", action="store_true")
    search = commands.add_parser("search")
    search.add_argument("scope", choices=["project", "global"])
    search.add_argument("query")
    promote = commands.add_parser("promote")
    promote.add_argument("path")
    promote.add_argument("kind", choices=["skill", "quality", "prevention"])
    promote.add_argument("text")
    promote.add_argument("reason")
    promote.add_argument("--approve")
    promote.add_argument("--reviewer", default="")
    workflow_ops = ("serve", "draft", "resume")
    for name in workflow_ops:
        commands.add_parser(name)
    argv = sys.argv[3:]
    args = parser.parse_args(
        argv[:2] if argv[1:2] and argv[1] in workflow_ops else argv
    )
    if args.op == "new":
        args.root.mkdir(parents=True)
        subprocess.run(["git", "init", "--quiet", args.root.resolve()], check=True)
    os.chdir(safe(args.root))
    require(
        Path(git("rev-parse", "--show-toplevel").rstrip("\n")).samefile("."),
        "対象は Git ルートを指定してください",
    )
    if args.op in ("new", "init"):
        return init(version)
    if args.op == "diagnose":
        cfg = e.read(safe(CONFIG))
        print(
            json.dumps(
                dict(
                    release=version,
                    compatibility=compatibility.classify(cfg, version),
                    configuration=cfg.get("factory_version"),
                    schemas=cfg.get("schemas"),
                ),
                ensure_ascii=False,
            )
        )
        return
    if args.op in ("migrate", "rollback"):
        import fcntl

        cfg = e.read(safe(CONFIG))
        require(
            not (STATE / "project-id").exists()
            or safe(STATE / "project-id").read_text() == cfg["project"],
            "状態の案件ID不一致",
        )
        require(
            subprocess.run(["git", "check-ignore", "-q", ".factory/probe"]).returncode
            == 0,
            ".factory/ を Git 管理対象外にしてください",
        )
        safe(STATE).mkdir(exist_ok=True)
        check_tree(STATE)
        with compatibility.lock(STATE, exclusive=True), e.lock(), (
            STATE / ".lock"
        ).open("a") as run_lock:
            fcntl.flock(run_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            operation = (
                compatibility.migrate
                if args.op == "migrate"
                else compatibility.rollback
            )
            print(operation(safe(CONFIG), version))
        return
    cfg = configuration(version)
    require(
        not git("ls-files", "--", ".factory")
        and subprocess.run(["git", "check-ignore", "-q", ".factory/probe"]).returncode
        == 0,
        ".factory/ を Git 管理対象外にしてください",
    )
    safe(STATE).mkdir(exist_ok=True)
    check_tree(STATE)
    # Kept for the entire command, including a running Review Console.
    compatibility_lock = compatibility.lock(STATE)
    cfg = configuration(version)
    identity = STATE / "project-id"
    if not identity.exists():
        with identity.open("x") as file:
            file.write(cfg["project"])
    require(identity.read_text() == cfg["project"], "状態の案件ID不一致")
    e.settings = cfg
    e.project_configuration = lambda: configuration(version)
    e.BIN = Path(binary)
    if args.op == "context":
        with e.lock():
            return extra.execute(args, cfg)
    if args.op == "develop":
        import develop

        e.BIN = Path(binary)
        if not (args.request or args.revise or args.pause or args.resume):
            require(develop.STATE.exists(), "開発要求を指定してください")
            return develop.show(develop.checked_view(e.read(develop.STATE), cfg))
        with e.lock():
            return develop.main(args, cfg)
    if args.op in ("search", "promote"):
        return knowledge(args, cfg)
    if args.op in workflow_ops:
        e.BIN = Path(binary)
        e.project_task = lambda: task(configuration(version))
        sys.argv = ["factory", *argv[1:]]
        return factory.main()
    require(args.id.lower() not in RESERVED, "予約済みID")
    cmd = [binary, args.op, args.id]
    if args.op == "run":
        require(args.developer_only, "単体候補実行には --developer-only が必要。通常開発は develop")
    if args.op in ("run", "inspect"):
        with tempfile.TemporaryDirectory(dir=STATE) as tmp:
            path = Path(tmp) / "task.json"
            e.write(path, task(cfg))
            cmd.append(path)
            if args.op == "run":
                cmd.append(args.mode)
            subprocess.run(cmd, check=True)
    else:
        subprocess.run(cmd, check=True)
