"""Drive the actual HTTP handler over in-memory streams in a disposable project."""
import io, json, os, sys, shutil
from pathlib import Path
from types import SimpleNamespace

root = Path.cwd()
sys.path.insert(0, str(root / "workflow"))
import factory as web
import engine as e

os.chdir(sys.argv[1])


class Connection:
    def settimeout(self, seconds):
        self.timeout = seconds

    def __init__(self, data):
        self.data = io.BytesIO(data)
        self.response = b""

    def makefile(self, *args):
        return self.data

    def sendall(self, data):
        self.response += data


class Quiet(web.Handler):
    def log_message(self, *args):
        pass


def draft():
    for folder in ("approved", "sample"):
        if not Path(folder).exists():
            shutil.copytree(root / folder, folder)
    with e.lock():
        path = web.project("demo")
        path.parent.mkdir(exist_ok=True)
        e.create(
            path,
            "負数とゼロを加算 <script>throw 1</script>",
            e.read(root / "tasks/add.json"),
            "fake",
        )


if sys.argv[2] == "draft":
    draft()
else:
    body = sys.stdin.buffer.read()
    origin = sys.argv[3]
    conn = Connection(
        (
            f"POST /api HTTP/1.0\r\nHost: localhost\r\nOrigin: {origin}\r\nContent-Type: application/json\r\nAuthorization: {sys.argv[2]}\r\nContent-Length: {len(body)}\r\n\r\n"
        ).encode()
        + body
    )
    server = SimpleNamespace(
        host="localhost", tokens={"viewer": False, "tester": True}, start_job=web.resume
    )
    Quiet(conn, ("127.0.0.1", 1234), server)
    head, data = conn.response.split(b"\r\n\r\n")
    print(json.dumps([int(head.split()[1]), json.loads(data)]))
