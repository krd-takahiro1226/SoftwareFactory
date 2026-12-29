#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
id="demo-$(date +%s)-$$"
cargo run -- run "$id" tasks/add.json fake
python3 - ".factory/$id/report.json" <<'PY'
import json, sys
report = json.load(open(sys.argv[1]))
assert report["state"] == "COMPLETED"
first, second = report["attempts"]
expected = {"protected", "scope", "format", "compile", "lint", "unit", "bdd"}
for attempt in (first, second):
    gates = attempt["gates"]
    assert len(gates) == len(expected) and {g["name"] for g in gates} == expected
    assert len({g["hash"] for g in gates}) == 1
    print([(g["name"], g["result"]["code"]) for g in gates])
assert first["agent"]["output"]["code"] == 0
assert {g["name"] for g in first["gates"] if g["result"]["code"] != 0} == {"unit", "bdd"}
assert all(g["result"]["code"] == 0 and g["result"]["reason"] is None for g in second["gates"])
assert first["gates"][0]["hash"] != second["gates"][0]["hash"]
assert second["agent"]["events"][0]["repair"]
print(sys.argv[1])
PY
