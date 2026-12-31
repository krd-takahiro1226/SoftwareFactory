"""SQLite adapter and bounded retrieval. Also runs as a standalone snapshot reader."""
import json, math, re, sqlite3, sys
from collections import Counter
from pathlib import Path

TOOLS = {
    "search_knowledge": None,
    "get_related_requirements": {"Requirement", "Business Rule"},
    "get_related_tests": {"Acceptance Scenario", "Test"},
    "get_dependencies": {
        "Module",
        "Function",
        "File",
        "Type",
        "API",
        "Database",
        "Event",
        "Unresolved",
    },
    "get_impact_scope": None,
    "get_design_decisions": {"ADR", "Architecture Constraint"},
    "get_incident_history": {"Incident", "Verification Failure", "Review"},
    "load_skill": {"Skill"},
}


class Store:
    def __init__(self, path, readonly=False):
        self.db = sqlite3.connect(
            Path(path).resolve().as_uri() + "?mode=" + ("ro" if readonly else "rwc"),
            uri=True,
        )
        if readonly:
            return
        self.db.executescript(
            """
    CREATE TABLE nodes(id TEXT PRIMARY KEY, kind TEXT, data TEXT);
    CREATE TABLE edges(src TEXT,dst TEXT,data TEXT);
    CREATE INDEX by_source ON edges(src);
    CREATE INDEX by_target ON edges(dst);
    CREATE VIRTUAL TABLE docs USING fts5(id UNINDEXED,body,tokenize='trigram');
    """
        )

    def put(self, row):
        self.db.execute(
            "INSERT INTO nodes VALUES(?,?,?)",
            (row["id"], row["kind"], json.dumps(row, ensure_ascii=False)),
        )
        self.db.execute(
            "INSERT INTO docs VALUES(?,?)", (row["id"], row["id"] + " " + row["text"])
        )

    def link(self, row):
        self.db.execute(
            "INSERT INTO edges VALUES(?,?,?)", (row["src"], row["dst"], json.dumps(row))
        )

    def rows(self, sql, args=()):
        return [json.loads(r[0]) for r in self.db.execute(sql, args)]

    def nodes(self):
        return self.rows("SELECT data FROM nodes ORDER BY id")

    def edges(self):
        return self.rows("SELECT data FROM edges")

    def get(self, key):
        rows = self.rows("SELECT data FROM nodes WHERE id=?", (key,))
        return rows[0] if rows else None

    def adjacent(self, key):
        return self.rows(
            "SELECT data FROM edges WHERE src=? OR dst=? ORDER BY rowid LIMIT 256",
            (key, key),
        )

    def seeds(self, q, files=False):
        exact = self.get(q)
        if exact and (not files or exact["kind"] == "File"):
            return [q]
        if files:
            return [
                r[0]
                for r in self.db.execute(
                    "SELECT id FROM nodes WHERE kind='File' AND instr(id,?) ORDER BY id LIMIT 30",
                    (q,),
                )
            ]
        tokens = re.findall(r"\w+", q)[:12]
        terms = ['"' + t + '"' for t in tokens if len(t) >= 3]
        if terms:
            return [
                r[0]
                for r in self.db.execute(
                    "SELECT id FROM docs WHERE docs MATCH ? ORDER BY rank,rowid LIMIT 30",
                    (" OR ".join(terms),),
                )
            ]
        return [
            r[0]
            for r in self.db.execute(
                "SELECT id FROM docs WHERE instr(body,?) LIMIT 30", (q,)
            )
        ]


def vector(text):
    text = text.casefold()
    grams = Counter(zip(text, text[1:]))
    length = math.sqrt(sum(x * x for x in grams.values())) or 1
    return {k: v / length for k, v in grams.items()}


def search(store, tool, q, mode="hybrid", limit=30):
    kinds = TOOLS[tool]
    if mode == "minimal":
        return []
    seeds = store.seeds(q, mode == "files")
    queue = [
        (k, 0, "file" if mode == "files" else "exact" if k == q else "fts")
        for k in seeds
    ]
    if mode == "vector":
        v = vector(q)
        scores = []
        for row in store.nodes():
            score = sum(v.get(k, 0) * x for k, x in vector(row["text"][:4000]).items())
            if score:
                scores.append((-score, row["id"]))
        queue.extend((k, 0, "cosine") for _, k in sorted(scores)[:8])
    seen = set()
    results = []
    for key, depth, reason in queue:
        if key in seen:
            continue
        seen.add(key)
        row = store.get(key)
        if not row or row.get("conflict") or row["evidence"] == "AI_INFERRED":
            continue
        if not kinds or row["kind"] in kinds:
            results.append(dict(row, reason=reason, depth=depth))
            if len(results) >= limit:
                break
        if mode == "files" or depth >= 5 or len(queue) > 2048:
            continue
        for edge in store.adjacent(key):
            if edge["evidence"] == "AI_INFERRED":
                continue
            if tool == "get_dependencies" and (
                edge["src"] != key
                or edge["kind"]
                not in ("CALLS", "IMPORTS", "READS", "WRITES", "DEPENDS_ON")
            ):
                continue
            other = edge["dst"] if edge["src"] == key else edge["src"]
            if other not in seen:
                queue.append((other, depth + 1, edge))
    return results


def cli(args):
    db, *rest = args
    if rest[:1] != ["--meter"]:
        tool, q = rest
        store = Store(db, True)
        try:
            print(json.dumps(search(store, tool, q), ensure_ascii=False))
        finally:
            store.db.close()
        return
    _, meter, tool, q = rest
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import budget

    config = json.loads(Path(meter).read_text())
    budget.PATH = Path(config["path"])
    state, settings = config["state"], config["settings"]
    ticket = budget.reserve(state, settings, {"jit_calls": 1})
    evidence = dict(tool=tool, query=q, commit=config["commit"])
    charge = {"jit_chars": 0}
    store = Store(db, True)
    try:
        rows = search(store, tool, q)
        output = json.dumps(rows, ensure_ascii=False)
        evidence["results"] = [{"id": r["id"], "reason": r["reason"]} for r in rows]
        charge["jit_chars"] = len(output)
        if ticket is not None:
            with budget.lock():
                permitted = len(output) <= budget.available(
                    state, settings, "jit_chars"
                )
                if not permitted:
                    evidence["error"] = "BLOCKED: JIT取得量上限"
                budget.settle_locked(ticket, charge, evidence)
                ticket = None
            budget.require(permitted, "BLOCKED: JIT取得量上限")
        print(output)
    except Exception as error:
        evidence["error"] = str(error)
        raise
    finally:
        store.db.close()
        budget.settle(ticket, charge, evidence)


if __name__ == "__main__":
    cli(sys.argv[1:])
