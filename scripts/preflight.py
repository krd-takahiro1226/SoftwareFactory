"""Offline consistency checks. These do not verify Rust behavior."""
import json
import pathlib
import shutil
import subprocess
import tomllib

root = pathlib.Path(__file__).resolve().parents[1]
for file in ["Cargo.toml", "sample/Cargo.toml", ".cargo/config.toml"]:
    tomllib.loads((root / file).read_text())
task = json.loads((root / "tasks/add.json").read_text())
assert {g["name"] for g in task["gates"]} == {
    "format",
    "compile",
    "lint",
    "unit",
    "bdd",
}
assert all(g.get("required", True) and g.get("enabled", True) for g in task["gates"])
for name in task["allowed"]:
    assert (root / task["source"] / name).is_file()
    assert not (root / task["approved"] / name).exists()
print("PASS manifests, task and gate list")
feature = (root / "tests/features/factory.feature").read_text()
cases = []
for table in feature.split("Examples:")[1:]:
    header, *rows = [
        line.split("|")[1].strip()
        for line in table.splitlines()
        if line.strip().startswith("|")
    ]
    assert header in ("condition", "case") and rows
    cases.extend(rows)
assert cases and len(cases) == len(set(cases))
print(f"PASS {len(cases)} distinct examples (not executed)")
subprocess.run(["codex", "--version"], check=True)
help_text = subprocess.check_output(["codex", "exec", "--help"], text=True)
for flag in [
    "--json",
    "--sandbox",
    "workspace-write",
    "--model",
    "--effort",
    "--no-subagents",
    "--ephemeral",
    "--skip-git-repo-check",
]:
    assert flag in help_text
print("PASS CLI flags in installed help")
for tool in ["cargo", "rustc", "rustfmt"]:
    print(tool, shutil.which(tool) or "MISSING")
