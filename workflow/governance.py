"""Factory-owned policy. Model outputs may add restrictions; never remove them."""
import json
import hashlib
import re
from pathlib import Path

VERSION = "3.1.0"
SCHEMAS = dict(project=2, workflow=2, policy=VERSION, harness=1, data=1)
# Detect even unversioned edits of the trusted enforcement modules.
_POLICY_FILES = (
    "governance.py",
    "spec.py",
    "engine.py",
    "develop.py",
    "budget.py",
    "compatibility.py",
    "factory.py",
    "project.py",
    "context.py",
    "retrieval.py",
    "learning.py",
    "commands.py",
)
FINGERPRINT = hashlib.sha256(
    b"".join(Path(__file__).with_name(name).read_bytes() for name in _POLICY_FILES)
).hexdigest()

RISK_PATTERNS = {
    "high_risk": r"認証|認可|決済|個人情報|送金|ログイン|\bauth(?:entication|orization)?\b|\bpayment\b|\bbilling\b|personal.data|\bpassword\b|\bcredential\b|\btoken\b",
    "breaking_api": r"公開.?API|破壊的変更|breaking.api|public.api|openapi",
    "architecture": r"アーキテクチャ|architecture|DB.?スキーマ|database.schema|migration|schema\.sql",
    "db_schema": r"DB.?スキーマ|database.schema|schema\.sql|(?:^|/)migrations?/",
    "permissions": r"権限|permission|privilege|access.control",
    "tests": r"テスト.{0,8}(変更|弱体化|削除|無効)|(?:^|[/_.-])(?:tests?|spec|features?|cucumber|playwright)(?:[/_.-]|$)",
    "gates": r"品質ゲート|quality.gate|factory\.json",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def risk_flags(request, proposal):
    text = request + "\n" + json.dumps(proposal, ensure_ascii=False)
    flags = {
        name
        for name, pattern in RISK_PATTERNS.items()
        if re.search(pattern, text, re.I)
    }
    if proposal.get("highRisk") is True:
        flags.add("high_risk")
    return flags


def diff_flags(before, after):
    changed = {
        name
        for name in before.keys() | after.keys()
        if before.get(name) != after.get(name)
    }
    flags = set()
    for name in changed:
        flags.update(risk_flags(name, {}))
        for tree in (before, after):
            if name in tree:
                flags.update(risk_flags(tree[name][1], {}))
    if changed:
        # Lexical rules cannot prove the semantic safety of an arbitrary change.
        flags.add("unclassified_change")
    return flags


def require_gates(gates, required):
    require(isinstance(gates, list), "品質ゲート設定不正")
    indexed = {g["name"]: g for g in gates}
    require(len(indexed) == len(gates), "品質ゲート名重複")
    for name in sorted(required):
        gate = indexed.get(name)
        require(
            gate
            and gate.get("enabled", True) is True
            and gate.get("required", True) is True,
            "必須品質ゲート欠落・無効: " + name,
        )
    for gate in gates:
        require(
            isinstance(gate.get("command"), list)
            and gate["command"]
            and all(isinstance(part, str) and part for part in gate["command"]),
            "品質ゲートコマンド不正",
        )


def normal_initial(s):
    split = s["split"] or bool(risk_flags(s["request"], s["spec"]))
    return ["要求", "業務・非機能", "受入"] if split else ["仕様一括"]


def normal_post(s, before, after):
    flags = diff_flags(before, after) | risk_flags(s["request"], s["spec"])
    assessment = s.get("assessment", {})
    if assessment.get("review") or assessment.get("gaps") or flags:
        return ["統合"]
    return []


# Adapters are deliberately limited to the existing static browser and CLI harness.
# A declared or detected unsupported stack must stop before implementation.
ADAPTERS = {
    "static-web": {
        "extensions": {
            ".html",
            ".css",
            ".js",
            ".mjs",
            ".json",
            ".svg",
            ".png",
            ".jpg",
            ".jpeg",
            ".txt",
            ".md",
        },
        "gates": {"delivery-bdd-e2e", "factory-syntax"},
    },
    "script-cli": {
        "extensions": {".py", ".js", ".mjs", ".cjs", ".json", ".txt", ".md"},
        "gates": {"delivery-bdd", "factory-syntax"},
    },
}


def adapter(stack, source, ui, allowed=()):
    declared = " ".join(stack).lower()
    require(
        not re.search(
            r"next\.?js|react|vue|angular|spring|java\b|typescript|rust|django|flask|sql|database|docker|node_modules",
            declared,
        ),
        "未対応の技術スタック: " + declared,
    )
    require(
        not declared
        or all(
            re.search(
                r"html|css|javascript|node|python|static|web|verification|es modules|cli",
                item,
                re.I,
            )
            for item in stack
        ),
        "未対応の技術スタック: " + declared,
    )
    require(
        ui or not re.search(r"html|css|static.web|browser", declared),
        "宣言済みWebスタックにはE2Eが必要",
    )
    kind = "static-web" if ui else "script-cli"
    for name in set(source) | set(allowed):
        require(
            Path(name).suffix.lower() in ADAPTERS[kind]["extensions"]
            and Path(name).name
            not in (
                "package.json",
                "package-lock.json",
                "pyproject.toml",
                "requirements.txt",
            ),
            "未対応の入力・ビルド構成: " + name,
        )
    return kind


# This command is selected by Factory, not by a model or a project gate name.
SYNTAX_COMMAND = [
    "python3",
    "-c",
    """from pathlib import Path
import subprocess
for p in sorted(Path('.').rglob('*')):
    if not p.is_file(): continue
    if p.suffix == '.py': compile(p.read_bytes(), str(p), 'exec')
    if p.suffix in ('.js', '.mjs', '.cjs'): subprocess.run(['node', '--check', str(p)], check=True)
""",
]


def risk_gates(flags):
    mapping = {
        "high_risk": "security",
        "breaking_api": "contract",
        "architecture": "integration",
        "db_schema": "migration",
    }
    return {name for flag, name in mapping.items() if flag in flags}


def verify_normal_config(base, generated, kind, flags=()):
    require(generated["source"] == base["source"], "検証対象変更")
    require(
        not base["allowed"] or set(generated["allowed"]) <= set(base["allowed"]),
        "変更権限拡大",
    )
    require(generated["gates"][: len(base["gates"])] == base["gates"], "既存品質ゲート変更")
    require_gates(
        generated["gates"],
        set(ADAPTERS[kind]["gates"])
        | {g["name"] for g in base["gates"]}
        | risk_gates(flags),
    )
    syntax = next(g for g in generated["gates"] if g["name"] == "factory-syntax")
    require(syntax["command"] == SYNTAX_COMMAND, "構文検査変更")


def legacy_gates(config, source, mode):
    required = {"bdd"}
    if any(name.endswith(".rs") for name in source):
        required |= {"format", "compile", "lint", "unit"}
    elif mode != "fake":
        require(False, "旧Step 2の検証アダプタ未対応。通常開発を利用してください")
    require_gates(config["gates"], required)
