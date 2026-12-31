"""Project CLI for the current delivery or a named console project."""
import json, tempfile
from pathlib import Path
import context, engine as e, factory, learning, project
from spec import require
from retrieval import TOOLS, search, Store


def parser(commands):
    cmd = commands.add_parser("context")
    cmd.add_argument("tool", choices=[*TOOLS, "graph", "backfill", "metrics", "eval"])
    cmd.add_argument("query", nargs="?", default="")
    cmd.add_argument("--name")
    cmd.add_argument("--vector", action="store_true")
    cmd.add_argument("--real-codex", action="store_true")
    cmd.add_argument("--probe-stdin", action="append")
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
    if args.tool == "eval":
        import evaluation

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
