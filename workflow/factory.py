import argparse, json, os, re, secrets, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import engine as e
from spec import PHASES, require


def project(name):
    require(
        type(name) == str and re.fullmatch("[a-zA-Z0-9_-]{1,48}", name), "プロジェクト名不正"
    )
    return e.ROOT / name / "project.json"


def resume(path):
    with e.lock():
        e.process(path)


def dispatch(payload, can_review):
    if e.project_configuration is not None:
        e.project_configuration()
    if not payload:
        data = {}
        for path in sorted(e.ROOT.glob("*/project.json")):
            state = e.read(path)
            if "spec" not in state:
                data[path.parent.name] = dict(
                    state, spec={"prd": state["request"]}, readonly=True
                )
                continue
            if state["status"] != "REVISION" and not e.check(state):
                with e.lock():
                    state = e.read(path)
                    if not e.check(state):
                        e.write(path, state)
            data[path.parent.name] = state
        current = Path(".factory/development/current.json")
        if current.exists():
            import develop

            d = e.read(current)
            cfg = e.read(develop.project.CONFIG)
            d = develop.checked_view(d, cfg)
            pending = None
            try:
                pending = develop.pending_review(d, cfg)
            except (ValueError, KeyError, OSError):
                pass
            data["通常開発"] = dict(
                d,
                phase=0,
                spec=dict(d.get("spec", {}), prd=d["request"]),
                readonly=True,
                normalReview=pending,
            )
        result = Path(".factory/context/eval.json")
        return dict(
            projects=data,
            phases=PHASES,
            review=can_review,
            trials=e.read(result) if result.exists() else [],
        )
    require(can_review, "閲覧専用です")
    require(set(payload) == {"project", "id", "status", "user", "comment"}, "入力不正")
    if payload["project"] == "通常開発":
        import develop

        with e.lock():
            state = e.read(develop.STATE)
            cfg = e.read(develop.project.CONFIG)
            develop.decide(
                state,
                cfg,
                payload["id"],
                payload["status"],
                payload["user"],
                payload["comment"],
            )
            e.write(develop.STATE, state)
        return dict(ready=False, resumeRequired=True)
    path = project(payload["project"])
    with e.lock():
        state = e.read(path)
        try:
            e.decide(
                state,
                "human",
                payload["id"],
                payload["status"],
                payload["user"],
                payload["comment"],
            )
        finally:
            e.write(path, state)
    return dict(ready=state["status"] == "READY")


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def reply(self, status, body, mime="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'",
        )
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get("Host") != self.server.host or self.path not in (
            "/",
            "/app.js",
        ):
            return self.reply(403, b"{}")
        page = self.path == "/"
        self.reply(
            200,
            Path(__file__).with_name("index.html" if page else "app.js").read_bytes(),
            "text/html" if page else "text/javascript",
        )

    def do_POST(self):
        try:
            host = self.server.host
            token = self.headers.get("Authorization", "")
            if (
                self.path != "/api"
                or self.headers.get("Host") != host
                or self.headers.get("Origin") != "http://" + host
                or token not in self.server.tokens
                or self.headers.get("Content-Type") != "application/json"
            ):
                return self.reply(403, b'{"error":"Forbidden"}')
            size = int(self.headers["Content-Length"])
            require(0 < size <= 16384, "サイズ不正")
            body = json.loads(self.rfile.read(size))
            require(type(body) == dict, "入力不正")
            result = dispatch(body, self.server.tokens[token])
            if result.get("ready"):
                self.server.start_job(project(body["project"]))
            self.reply(200, json.dumps(result).encode())
        except (ValueError, OSError, TypeError, KeyError) as error:
            self.reply(409, json.dumps(dict(error=str(error))).encode())


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(required=True, dest="op")
    init = commands.add_parser("draft")
    init.add_argument("name")
    init.add_argument("request")
    if e.project_task is None:
        init.add_argument("--task", default="tasks/add.json")
    init.add_argument("--mode", choices=["fake", "codex"], required=True)
    commands.add_parser("resume").add_argument("name")
    commands.add_parser("serve").add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.op == "serve":
        server = HTTPServer(("127.0.0.1", args.port), Handler)
        server.host = "127.0.0.1:" + str(server.server_port)
        server.tokens = {
            secrets.token_urlsafe(32): True,
            secrets.token_urlsafe(32): False,
        }
        server.start_job = lambda path: threading.Thread(
            target=resume, args=(path,)
        ).start()
        print("http://" + server.host, flush=True)
        for key, review in server.tokens.items():
            print("承認用" if review else "閲覧用", key, flush=True)
        server.serve_forever()
    elif args.op == "resume":
        resume(project(args.name))
    else:
        path = project(args.name)
        with e.lock():
            path.parent.mkdir(exist_ok=True)
            config = e.project_task() if e.project_task else e.read(Path(args.task))
            e.create(path, args.request, config, args.mode)


if __name__ == "__main__":
    main()
