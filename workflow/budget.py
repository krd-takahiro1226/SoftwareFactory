"""Persistent admission control for managed requests.

Reserve worst-case attempts and process time before launching. Interrupted
reservations stay charged. Token/cost limits are retrospective, not hard caps.
"""
import json
import fcntl
from contextlib import contextmanager
import math
import os
from pathlib import Path
import secrets
import time
from governance import require

DEFAULT = dict(
    agents=30, attempts=20, evaluations=8, seconds=7200, jit_calls=100, jit_chars=500000
)
PROJECT_DEFAULT = dict(
    agents=300,
    attempts=200,
    evaluations=80,
    seconds=72000,
    jit_calls=1000,
    jit_chars=5000000,
)
PATH = Path(".factory/budget.json")
FIELDS = set(DEFAULT) | {"tokens", "usd", "jit_calls", "jit_chars"}


def limits(settings, key):
    defaults = DEFAULT if key == "request" else PROJECT_DEFAULT
    result = dict(defaults, **settings.get("budgets", {}).get(key, {}))
    require(
        set(result) <= FIELDS
        and all(
            type(v) in (int, float) and math.isfinite(v) and v > 0
            for v in result.values()
        ),
        "利用量上限不正",
    )
    return result


def read():
    if not PATH.exists():
        require(not PATH.with_suffix(".required").exists(), "BLOCKED: 利用量台帳が欠落しています")
        return {"schema": 1, "events": []}
    value = json.loads(PATH.read_text())
    require(value["schema"] == 1 and isinstance(value["events"], list), "利用量台帳不正")
    return value


def write(value):
    PATH.parent.mkdir(exist_ok=True)
    tmp = PATH.with_suffix(".tmp")
    with tmp.open("w") as out:
        json.dump(value, out, ensure_ascii=False, indent=2)
        out.flush()
        os.fsync(out.fileno())
    tmp.replace(PATH)
    PATH.with_suffix(".required").touch(exist_ok=True)


def totals(events):
    result = {k: 0 for k in FIELDS}
    for row in events:
        for k, v in row["charge"].items():
            if v is None or result[k] is None:
                result[k] = None
            else:
                result[k] += v
    return result


def available(state, settings, key):
    if "budgetKey" not in state:
        return math.inf
    log = read()
    remaining = []
    for scope in ("request", "project"):
        cap = limits(settings, scope).get(key)
        if cap is None:
            continue
        events = [
            x
            for x in log["events"]
            if scope == "project" or x["request"] == state["budgetKey"]
        ]
        used = totals(events)[key]
        require(used is not None, f"BLOCKED: {key} 使用量不明。上限の明示的な見直しが必要")
        remaining.append(cap - used)
    return min(remaining, default=math.inf)


@contextmanager
def lock():
    PATH.parent.mkdir(exist_ok=True)
    with PATH.with_suffix(".lock").open("a") as file:
        fcntl.flock(file, fcntl.LOCK_EX)
        yield


def reserve(state, settings, charge):
    with lock():
        return reserve_locked(state, settings, charge)


def reserve_locked(state, settings, charge):
    if "budgetKey" not in state:
        return None
    keys = FIELDS if charge.get("agents") else set(charge)
    for key in keys:
        rest = available(state, settings, key)
        require(rest > 0 and charge.get(key, 0) <= rest, "BLOCKED: 累積利用量上限 " + key)
    row = dict(
        id=secrets.token_hex(12),
        request=state["budgetKey"],
        started=time.time(),
        charge=dict(
            charge, **({"tokens": None, "usd": None} if charge.get("agents") else {})
        ),
        settled=False,
    )
    log = read()
    log["events"].append(row)
    write(log)
    return row["id"]


def measured(usage, model, prices):
    if not usage or not all(
        "input_tokens" in u and "output_tokens" in u for u in usage
    ):
        return dict(tokens=None, usd=None)
    tokens = sum(u["input_tokens"] + u["output_tokens"] for u in usage)
    price = prices.get(model)
    usd = (
        None
        if not price
        else sum(
            (u["input_tokens"] - u.get("cached_input_tokens", 0)) * price["input"]
            + u.get("cached_input_tokens", 0) * price["cached"]
            + u["output_tokens"] * price["output"]
            for u in usage
        )
        / 1e6
    )
    return dict(tokens=tokens, usd=usd)


def settle(key, charge, evidence=None):
    if key is None:
        return
    with lock():
        settle_locked(key, charge, evidence)


def settle_locked(key, charge, evidence=None):
    if key is None:
        return
    log = read()
    row = next(x for x in log["events"] if x["id"] == key)
    require(not row["settled"], "利用量記録の二重精算")
    row["charge"].update(charge)
    row["settled"] = True
    row["finished"] = time.time()
    if evidence is not None:
        row["evidence"] = evidence
    write(log)


def check(state, settings):
    for key in FIELDS:
        require(available(state, settings, key) >= 0, "BLOCKED: 累積利用量上限 " + key)
