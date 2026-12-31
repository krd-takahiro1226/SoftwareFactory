"""Project CLI for the current delivery or a named console project."""
import json, tempfile, getpass, sys, os
from pathlib import Path
import context, engine as e, factory, learning, project
from spec import require
from retrieval import TOOLS, search, Store


def parser(commands):
    cmd = commands.add_parser("context")
    cmd.add_argument(
        "tool", choices=[*TOOLS, "graph", "backfill", "metrics", "eval", "learning"]
    )
    cmd.add_argument("query", nargs="?", default="")
    cmd.add_argument("--name")
    cmd.add_argument("--vector", action="store_true")
    cmd.add_argument("--real-codex", action="store_true")
    cmd.add_argument("--fixture", type=Path)
    cmd.add_argument("--plan-only", action="store_true")
    cmd.add_argument("--probe-stdin", action="append")
    cmd.add_argument(
        "--decision",
        choices=[
            "APPROVED",
            "REJECTED",
            "REVOKED",
            "SUPERSEDED",
            "APPLIED",
            "EVALUATED",
        ],
    )
    cmd.add_argument("--run-id")
    cmd.add_argument("--comment", default="")
    cmd.add_argument(
        "--category", choices=["application", "factory"], default="application"
    )


def execute(args, cfg):
    result = run(args, cfg)
    print(json.dumps(result, ensure_ascii=False, indent=2))


def run(args, cfg):
    settings = cfg
    root = project.STATE / "context"
    root.mkdir(exist_ok=True)
    if args.tool == "learning":
        data = learning.ledger()
        if not args.decision:
            return data
        row = data["items"][args.query]
        expected = learning.target(row)
        require(
            sys.stdin.isatty()
            and not os.getenv("CODEX_THREAD_ID")
            and not os.getenv("CI"),
            "利用者の対話端末で学習を決裁してください",
        )
        print(json.dumps(row, ensure_ascii=False, indent=2), flush=True)
        require(
            input("決裁対象 " + expected + " を確認して承認の場合は全文入力 > ").strip() == expected,
            "決裁中断",
        )
        return learning.decision(
            args.query,
            expected,
            args.decision,
            "human",
            getpass.getuser(),
            args.comment,
            args.run_id,
        )
    if args.tool == "eval":
        import evaluation

        if args.fixture:
            if args.plan_only:
                require(not args.real_codex, "plan-only does not launch Codex")
                return evaluation.fixture_plan(args.fixture)[0]
            require(args.real_codex, "既存アプリのEvalは --plan-only または明示的な --real-codex が必要")
            results = evaluation.run_fixture(args.fixture, cfg.get("prices"))
        else:
            require(not args.plan_only, "--fixture が必要")
            results = evaluation.run(
                "codex" if args.real_codex else "fake", cfg.get("prices")
            )
        e.write(root / "eval.json", results)
        return results
    require(not args.real_codex, "--real-codex is eval only")
    ref = (
        factory.project(args.name)
        if args.name
        else project.STATE / "development/current.json"
    )
    state = e.read(ref) if ref.exists() else {}
    if args.tool == "metrics":
        require(state, "開発履歴なし")
        return learning.metrics(state, args.category, prices=cfg.get("prices"))
    task = cfg["task"].copy()
    for name in ("source", "approved"):
        project.check_tree(project.relative(task[name]), inputs=True)
    if state:
        if args.name:
            require(
                e.check(state) and state["config"] == project.task(cfg),
                "古い仕様・設定を再レビューしてください",
            )
        else:
            import develop
            from spec import digest

            require(
                state["seal"] == digest(state["spec"])
                and state["baseline"]["config"] == digest(cfg),
                "仕様または設定が変更されました",
            )
            if state["status"] == "COMPLETED":
                require(
                    develop.checked_view(state, cfg)["status"] == "COMPLETED", "完了証跡失効"
                )
                require(
                    e.candidate_hash(task["source"]) == state["candidateHash"],
                    "反映後に変更があります",
                )
            else:
                require(develop.snapshot(cfg) == state["baseline"], "入力変更を検出")
        task["allowed"] = state.get("config", task)["allowed"]
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        db = Path(tmp) / "graph.sqlite"
        b = context.build(db, state, task, ref, context.entries(settings))
        b.store.db.close()
        path = root / "graph.sqlite"
        db.replace(path)
        store = b.store = Store(path, True)
        try:
            if args.tool == "graph":
                return dict(
                    nodes=store.nodes(), edges=store.edges(), conflicts=b.conflicts
                )
            if args.tool == "backfill":
                observations = learning.behavior(state)
                if args.probe_stdin:
                    observations += learning.probe(task, args.probe_stdin)
                return dict(
                    observedOnly=observations,
                    requiresHumanReview=True,
                    knowledge=learning.proposals(b),
                )
            return dict(
                commit=b.commit,
                conflicts=b.conflicts,
                results=search(
                    store, args.tool, args.query, "vector" if args.vector else "hybrid"
                ),
            )
        finally:
            store.db.close()
