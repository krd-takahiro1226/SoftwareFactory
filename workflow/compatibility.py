"""Explicit project configuration compatibility and reversible migration."""
import json
import os
from pathlib import Path
import hashlib
import fcntl
import uuid
import governance as g

LEGACY = "0.1.0"
RELEASE = "0.2.0"
BACKUP = Path(".factory/migration-v1")


def classify(cfg, version):
    if cfg.get("factory_version") == version and cfg.get("schemas") == g.SCHEMAS:
        return "compatible"
    # Historical releases used a single version. Only the known configuration
    # shape is migrated; states and evidence are retained with their old format.
    if cfg.get("factory_version") == LEGACY and "schemas" not in cfg:
        task = cfg.get("task", {})
        if (
            isinstance(task, dict)
            and {
                "goal",
                "source",
                "approved",
                "allowed",
                "gates",
                "max_attempts",
                "timeout_secs",
                "total_secs",
            }
            <= task.keys()
        ):
            try:
                if (
                    str(uuid.UUID(cfg["project"])) == cfg["project"]
                    and isinstance(cfg["stack"], list)
                    and isinstance(cfg["knowledge"], list)
                ):
                    return "migratable"
            except (ValueError, TypeError, KeyError):
                pass
    return "incompatible"


def atomic(path, data):
    tmp = path.with_suffix(".migration-tmp")
    with tmp.open("wb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    tmp.replace(path)


def lock(root, exclusive=False):
    file = (root / "compatibility.lock").open("a")
    try:
        fcntl.flock(
            file, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB
        )
    except BaseException:
        file.close()
        raise
    return file


def state_manifest():
    root = BACKUP.parent
    snapshot = {}
    if not root.exists():
        return snapshot
    for folder, dirs, files in os.walk(root):
        base = Path(folder)
        parts = base.relative_to(root).parts
        if not parts:
            dirs[:] = [d for d in dirs if d not in (BACKUP.name, "index")]
        if parts and parts[0] not in (
            "projects",
            "development",
            "context",
            "promotions",
        ):
            if len(parts) == 1 or (len(parts) == 2 and parts[1].isdigit()):
                if "verify" in dirs:
                    dirs.remove("verify")
        for name in files:
            p = base / name
            if not parts and name in (".lock", "budget.lock", "compatibility.lock"):
                continue
            if parts == ("projects",) and name == ".lock":
                continue
            if parts == ("context",) and name in (
                "graph.sqlite",
                "graph.sqlite-shm",
                "graph.sqlite-wal",
            ):
                continue
            if p.is_file():
                snapshot[str(p.relative_to(root))] = hashlib.sha256(
                    p.read_bytes()
                ).hexdigest()
    return snapshot


def rollback(path, version):
    current = json.loads(path.read_bytes())
    g.require(classify(current, version) == "compatible", "現行形式のみロールバック可能")
    backup = BACKUP / "factory.json"
    baseline = BACKUP / "state.json"
    g.require(backup.is_file() and baseline.is_file(), "移行バックアップ不足")
    g.require(
        json.loads(baseline.read_text()) == state_manifest(),
        "移行後に開発履歴が変化。全体バックアップから復旧が必要",
    )
    old = backup.read_bytes()
    g.require(classify(json.loads(old), version) == "migratable", "バックアップ形式不正")
    atomic(path, old)
    return "rolled back"


def migrate(path, version):
    original = path.read_bytes()
    cfg = json.loads(original)
    status = classify(cfg, version)
    if status == "compatible":
        return status
    g.require(status == "migratable", "未対応の旧形式")
    BACKUP.mkdir(parents=True, exist_ok=True)
    saved = BACKUP / "factory.json"
    if saved.exists():
        g.require(saved.read_bytes() == original, "既存の移行バックアップと不一致")
    else:
        atomic(saved, original)
    manifest = BACKUP / "state.json"
    current = state_manifest()
    if manifest.exists():
        g.require(json.loads(manifest.read_text()) == current, "既存の移行バックアップと状態不一致")
    for name, sha in current.items():
        source = BACKUP.parent / name
        backup_file = BACKUP / "state" / name
        backup_file.parent.mkdir(parents=True, exist_ok=True)
        data = source.read_bytes()
        g.require(hashlib.sha256(data).hexdigest() == sha, "移行中の状態変更")
        if backup_file.exists():
            g.require(
                hashlib.sha256(backup_file.read_bytes()).hexdigest() == sha,
                "状態バックアップ不一致",
            )
        else:
            atomic(backup_file, data)
            backup_file.chmod(source.stat().st_mode & 0o777)
    if not manifest.exists():
        atomic(manifest, json.dumps(current, sort_keys=True).encode())
    # State trees, logs and approved files remain at their original paths.
    # The new policy stamp prevents legacy approvals from being reused.
    updated = dict(cfg, factory_version=version, schemas=g.SCHEMAS)
    try:
        atomic(
            path, (json.dumps(updated, ensure_ascii=False, indent=2) + "\n").encode()
        )
        g.require(
            classify(json.loads(path.read_bytes()), version) == "compatible", "移行後診断失敗"
        )
    except BaseException:
        atomic(path, original)
        raise
    return "migrated"
