import http.client
import os
import re
import socket
import subprocess
import sys
import threading
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from yurecheck.ext import jsonvalue
from yurecheck.ext.jsonvalue import Json
from yurecheck.rating import record, serve
from yurecheck.rating.record import Kind, Pair
from yurecheck.rating.serve import Sitting
from yurecheck.trace.manifest import Rejected

VIDEOS = {"0a0a0a0a": "unity-before.mp4", "0b0b0b0b": "unity-after.mp4"}
FILM = bytes(range(256)) * 4
LISTED: Json = {
    "schema": "yurecheck.rating-catalog/1.0.0",
    "videos": [
        {"video_id": name, "file": file, "run_id": f"run-of-{file}", "engine": "unity", "tool": "vrm-spring"}
        for name, file in VIDEOS.items()
    ],
    "pairs": [{"pair_id": "cccccccc", "videos": list(VIDEOS)}],
}
SCORED: dict[str, Json] = {
    "score": 2,
    "defects": ["flutter"],
    "severity": 1,
    "moment_s": 0.5,
    "plays": 1,
    "watch_s": 3.2,
}
CHOSEN: dict[str, Json] = {"choice": 2, "plays": 3, "watch_s": 9}


@dataclass(frozen=True)
class Reply:
    status: int
    headers: Mapping[str, str]
    body: bytes

    @property
    def json(self) -> Mapping[str, Json]:
        found = jsonvalue.table(jsonvalue.parse(self.body.decode("utf-8")))
        assert found is not None
        return found


@dataclass(frozen=True)
class Client:
    port: int

    def ask(self, method: str, path: str, body: bytes | None = None, headers: Mapping[str, str] | None = None) -> Reply:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            connection.request(method, path, body, dict(headers or {}))
            answer = connection.getresponse()
            return Reply(answer.status, dict(answer.getheaders()), answer.read())
        finally:
            connection.close()

    def next(self) -> Mapping[str, Json]:
        return self.ask("GET", "/api/next").json

    def send(self, body: Json) -> Reply:
        text = jsonvalue.canonical(body).encode("utf-8")
        return self.ask("POST", "/api/answer", text, {"Content-Type": "application/json"})


@contextmanager
def opened(sitting: Sitting) -> Generator[Client]:
    server = serve.server(sitting, 0)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    try:
        yield Client(server.server_port)
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


@pytest.fixture
def directory(tmp_path: Path) -> Path:
    home = tmp_path / "tasks"
    (home / "videos").mkdir(parents=True)
    (home / "catalog.json").write_text(jsonvalue.canonical(LISTED), encoding="utf-8")
    for file in VIDEOS.values():
        (home / "videos" / file).write_bytes(file.encode("utf-8") + FILM)
    return home


@pytest.fixture
def sitting(directory: Path, tmp_path: Path) -> Sitting:
    found = serve.sit(directory, "r01", "viewer", tmp_path / "ratings" / "s01.jsonl")
    return replace(found, clock=lambda: datetime(2026, 1, 2, 3, 4, 5, 678, tzinfo=UTC))


@pytest.fixture
def client(sitting: Sitting) -> Generator[Client]:
    with opened(sitting) as found:
        yield found


def filled(found: Mapping[str, Json]) -> dict[str, Json]:
    return {**(SCORED if found["kind"] == "single" else CHOSEN), "number": found["number"]}


def test_最初から最後まで答えると出した順に全部の回答が残る(client: Client, sitting: Sitting) -> None:
    found = client.next()
    for answered in range(4):
        assert (found["done"], found["answered"], found["total"]) == (False, answered, 4)
        reply = client.send(filled(found))
        assert reply.status == 200
        found = reply.json
    assert found == client.next() == {"done": True, "answered": 4, "total": 4}
    answers = record.read(sitting.out)
    assert [answer.key for answer in answers] == [task.key for task in sitting.tasks]
    assert [answer.key.repeat for answer in answers] == [False, False, True, False]
    assert {answer.who for answer in answers} == {sitting.who}
    assert {answer.viewing.answered_at for answer in answers} == {"2026-01-02T03:04:05Z"}
    last = answers[-1]
    assert isinstance(last, Pair)
    assert (last.key.kind, last.shown, last.choice) == (Kind.PAIR, sitting.tasks[-1].videos, 2)
    assert client.send({**CHOSEN, "number": 3}).status == 409


def test_立て直すと未回答の続きから出す(directory: Path, sitting: Sitting) -> None:
    with opened(sitting) as client:
        client.send(filled(client.next()))
    with opened(serve.sit(directory, "r01", "viewer", sitting.out)) as client:
        found = client.next()
        assert (found["number"], found["answered"]) == (1, 1)
        before = datetime.now(UTC).replace(microsecond=0)
        assert client.send(filled(found)).status == 200
        assert before <= datetime.fromisoformat(record.read(sitting.out)[1].viewing.answered_at) <= datetime.now(UTC)
        assert found["videos"] == [f"/videos/{sitting.tasks[1].videos[0]}.mp4"]


def test_画面に出す答えに再提示の印も道具もファイル名も入れない(client: Client) -> None:
    for _ in range(4):
        found = client.next()
        assert set(found) == {"done", "answered", "total", "number", "kind", "videos"}
        text = jsonvalue.canonical(found)
        assert not re.search("unity|vrm|run|before|after|repeat|cccccccc", text)
        client.send(filled(found))
    film = client.ask("GET", "/videos/0a0a0a0a.mp4")
    assert "unity" not in str(film.headers)


def test_動画を全体と範囲で返す(client: Client) -> None:
    whole = client.ask("GET", "/videos/0a0a0a0a.mp4")
    content = b"unity-before.mp4" + FILM
    assert (whole.status, whole.body) == (200, content)
    assert (whole.headers["Content-Type"], whole.headers["Accept-Ranges"]) == ("video/mp4", "bytes")
    size = len(content)
    for asked, start, end in (
        ("bytes=0-", 0, size),
        ("bytes=5-9", 5, 10),
        ("bytes=1000-9999", 1000, size),
        ("bytes=-7", size - 7, size),
        ("bytes=-9999", 0, size),
    ):
        part = client.ask("GET", "/videos/0a0a0a0a.mp4", headers={"Range": asked})
        assert (part.status, part.body) == (206, content[start:end])
        assert part.headers["Content-Range"] == f"bytes {start}-{end - 1}/{size}"
    for asked in ("bytes=-", "bytes=1-2,4-5", "items=0-1"):
        assert client.ask("GET", "/videos/0a0a0a0a.mp4", headers={"Range": asked}).status == 200
    for asked in (f"bytes={size}-", "bytes=9-5", "bytes=-0"):
        assert client.ask("GET", "/videos/0a0a0a0a.mp4", headers={"Range": asked}).status == 416


def test_範囲の終わりより後を送らない(client: Client) -> None:
    request = f"GET /videos/0a0a0a0a.mp4 HTTP/1.0\r\nHost: 127.0.0.1:{client.port}\r\nRange: bytes=5-9\r\n\r\n"
    with socket.create_connection(("127.0.0.1", client.port), timeout=10) as connection:
        connection.sendall(request.encode("utf-8"))
        with connection.makefile("rb") as answer:
            assert answer.read().partition(b"\r\n\r\n")[2] == b"-befo"


def test_大きい動画も欠けずに返す(directory: Path, sitting: Sitting) -> None:
    content = FILM * 700
    (directory / "videos" / VIDEOS["0b0b0b0b"]).write_bytes(content)
    with opened(sitting) as client:
        assert client.ask("GET", "/videos/0b0b0b0b.mp4").body == content


@pytest.mark.parametrize(
    "path",
    [
        "/videos/../catalog.json",
        "/videos/..%2fcatalog.json",
        "/videos/%2e%2e/catalog.json",
        "/videos/unity-before.mp4",
        "/videos//etc/passwd",
        "/videos/0d0d0d0d.mp4",
        "/videos/0a0a0a0a.mp4/",
        "/videos/",
        "/../catalog.json",
        "/catalog.json",
        "/api/answer",
    ],
)
def test_目録に無い場所は返さない(client: Client, path: str) -> None:
    reply = client.ask("GET", path)
    assert reply.status == 404
    assert "直し方: " in str(reply.json["error"])


@pytest.mark.parametrize(
    ("changes", "status", "told"),
    [
        ({"score": 6}, 400, "score が範囲の外"),
        ({"defects": ["ugly"]}, 400, "defects に使えない値"),
        ({"plays": -1}, 400, "plays が負"),
        ({"repeat": True}, 400, "サーバが書く項目"),
        ({"rater_id": "r09"}, 400, "サーバが書く項目"),
        ({"shown": ["a", "b"]}, 400, "決まりに無い項目"),
        ({"number": 1}, 409, "今の課題への回答でない"),
        ({"number": False}, 409, "今の課題への回答でない"),
        ({"number": None}, 409, "今の課題への回答でない"),
    ],
)
def test_合わない回答は残さない(
    client: Client, sitting: Sitting, changes: dict[str, Json], status: int, told: str
) -> None:
    reply = client.send({**SCORED, "number": 0, **changes})
    assert reply.status == status
    assert str(reply.json["error"]).startswith(told)
    assert not sitting.out.exists()
    assert client.next()["number"] == 0


def test_項目の欠けた回答と読めない本文を拒む(client: Client, sitting: Sitting) -> None:
    kind = {"Content-Type": "application/json"}
    lacking: dict[str, Json] = {key: value for key, value in SCORED.items() if key != "watch_s"}
    assert "必須の項目が無い: watch_s" in str(client.send({**lacking, "number": 0}).json["error"])
    assert client.send(SCORED).status == 400
    assert client.send([]).status == 400
    for body in (b"{", b"\xff", b"[" * 60000):
        assert client.ask("POST", "/api/answer", body, kind).status == 400
    assert client.ask("POST", "/api/answer", b" " * 65537, kind).status == 413
    assert client.ask("POST", "/api/answer", None, {**kind, "Content-Length": "-1"}).status == 413
    assert client.ask("POST", "/api/answer", b"{}", {"Content-Type": "text/plain"}).status == 415
    assert client.ask("POST", "/api/next", b"{}", kind).status == 404
    assert not sitting.out.exists()


def test_同じ回答が同時に届いても1回だけ残す(client: Client, sitting: Sitting) -> None:
    statuses: list[int] = []
    threads = [
        threading.Thread(target=lambda: statuses.append(client.send({**SCORED, "number": 0}).status)) for _ in range(8)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(statuses) == [200, *[409] * 7]
    assert len(record.read(sitting.out)) == 1


def test_別の名前のHostからは読ませない(client: Client) -> None:
    for host in ("evil.example", f"evil.example:{client.port}", "127.0.0.1.evil.example:80"):
        assert client.ask("GET", "/api/next", headers={"Host": host}).status == 403
    assert client.ask("GET", "/api/next", headers={"Host": f"localhost:{client.port}"}).status == 200


def test_途中で記録が壊れたら理由を返し書き足さない(client: Client, sitting: Sitting) -> None:
    sitting.out.parent.mkdir()
    sitting.out.write_text("{", encoding="utf-8")
    assert client.ask("GET", "/api/next").status == 500
    reply = client.send({**SCORED, "number": 0})
    assert reply.status == 500
    assert "改行で終わっていない" in str(reply.json["error"])
    assert sitting.out.read_text(encoding="utf-8") == "{"


def test_回答を書けないときと動画が消えたときは理由を返す(client: Client, sitting: Sitting, directory: Path) -> None:
    sitting.out.parent.write_text("", encoding="utf-8")
    (directory / "videos" / VIDEOS["0a0a0a0a"]).unlink()
    for reply in (client.send({**SCORED, "number": 0}), client.ask("GET", "/videos/0a0a0a0a.mp4")):
        assert reply.status == 500
        assert "ファイルを扱えない" in str(reply.json["error"])


def test_ページは外の資源を読まず記録の選択肢を全部持つ(client: Client) -> None:
    page = client.ask("GET", "/")
    assert (page.status, page.headers["Content-Type"]) == (200, "text/html; charset=utf-8")
    text = page.body.decode("utf-8")
    assert "http://" not in text
    assert "https://" not in text
    found = re.search(r"const DEFECTS = (.*);", text)
    assert found is not None
    assert re.findall(r'\["(\w+)"', found.group(1)) == [defect.value for defect in record.Defect]


def test_この機械の中だけに開く(sitting: Sitting) -> None:
    with serve.server(sitting, 0) as server:
        assert server.server_address[0] == "127.0.0.1"
        with pytest.raises(Rejected, match=r"を開けない.*直し方: "):
            serve.server(sitting, server.server_port)
    with pytest.raises(Rejected, match="ポート 70000 を開けない"):
        serve.server(sitting, 70000)


class Recorder(socket.socket):
    def __init__(self) -> None:
        super().__init__(socket.AF_INET, socket.SOCK_STREAM)
        self.calls: list[tuple[int, int, object] | str] = []

    def setsockopt(self, level: int, optname: int, value: object, optlen: int | None = None) -> None:
        assert optlen is None
        self.calls.append((level, optname, value))

    def bind(self, address: object) -> None:
        self.calls.append("bind")
        super().bind(("127.0.0.1", 0))


def test_Windowsではポートを独り占めしてから開く_二重の起動を止める(sitting: Sitting) -> None:
    assert serve.server_class("posix") is ThreadingHTTPServer
    with serve.server(sitting, 0) as server:
        assert type(server) is serve.server_class(os.name)
    windows = serve.server_class("nt")
    assert windows.allow_reuse_address is False
    with windows(("127.0.0.1", 0), BaseHTTPRequestHandler, bind_and_activate=False) as found:
        found.socket.close()
        recorder = Recorder()
        found.socket = recorder
        found.server_bind()
        assert recorder.calls == [(socket.SOL_SOCKET, ~socket.SO_REUSEADDR, 1), "bind"]


def test_違う評価者か群か種の記録には続けない(directory: Path, sitting: Sitting) -> None:
    with opened(sitting) as client:
        for _ in range(4):
            client.send(filled(client.next()))
    out = sitting.out
    assert len(serve.sit(directory, "r01", "viewer", out).answers()) == 4
    for rater, group in (("r02", "viewer"), ("r01", "creator")):
        with pytest.raises(Rejected, match="別のセッションか評価者か群"):
            serve.sit(directory, rater, group, out)
    with pytest.raises(Rejected, match="今の出題列に無い"):
        serve.sit(directory, "r01", "viewer", out, repeats=0)
    sides = {
        serve.sit(directory, "r01", "viewer", out.with_name("s02.jsonl"), seed).tasks[-1].videos for seed in range(20)
    }
    assert len(sides) == 2
    turned = "".join(
        jsonvalue.canonical({**record.table(answer), "shown": list(answer.shown[::-1])})
        if isinstance(answer, Pair)
        else jsonvalue.canonical(record.table(answer))
        for answer in record.read(out)
    )
    out.write_text(turned, encoding="utf-8")
    with pytest.raises(Rejected, match="今の出題列に無い回答がある: cccccccc"):
        serve.sit(directory, "r01", "viewer", out)


def test_入口は始められない理由を出して失敗で終わる(
    directory: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    usual = ["--rater", "r01", "--group", "viewer", "--out"]
    for arguments, told in (
        ([str(directory), *usual, str(tmp_path / "s01.txt")], ".jsonl でない"),
        ([str(directory), *usual, str(tmp_path / "山田.jsonl")], "セッションの名前"),
        ([str(tmp_path), *usual, str(tmp_path / "s01.jsonl")], "目録を読めない"),
    ):
        assert serve.main(arguments) == 1
        error = capsys.readouterr().err
        assert told in error
        assert "直し方: " in error


def test_入口は評価者と群と置き場のどれが欠けても始めない(directory: Path, tmp_path: Path) -> None:
    given = {"--rater": "r01", "--group": "viewer", "--out": str(tmp_path / "s01.jsonl"), "--port": "70000"}
    assert serve.main([str(directory), *(word for pair in given.items() for word in pair)]) == 1
    for lacking in ("--rater", "--group", "--out"):
        with pytest.raises(SystemExit):
            serve.main([str(directory), *(word for pair in given.items() if pair[0] != lacking for word in pair)])


def test_入口から起動して出たURLで課題を読める(directory: Path, tmp_path: Path) -> None:
    command = (sys.executable, "-m", "yurecheck.rating.serve", str(directory), "--rater", "r01", "--group", "creator")
    given = ("--out", str(tmp_path / "s01.jsonl"), "--port", "0", "--repeats", "2", "--seed", "5")
    here = {**os.environ, "PYTHONPATH": str(Path(serve.__file__).parents[2])}
    with subprocess.Popen((*command, *given), stdout=subprocess.PIPE, encoding="utf-8", env=here) as process:
        try:
            assert process.stdout is not None
            line: object = process.stdout.readline()
            assert isinstance(line, str)
            found = re.match(r"http://127\.0\.0\.1:(\d+)/", line)
            assert found is not None
            assert Client(int(found.group(1))).next()["total"] == 5
        finally:
            process.terminate()


def test_CtrlCで止めると続きの開き方を出して正常に終わる(
    directory: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def stop(*_: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(ThreadingHTTPServer, "serve_forever", stop)
    out = tmp_path / "s01.jsonl"
    assert serve.main([str(directory), "--rater", "r01", "--group", "viewer", "--out", str(out), "--port", "0"]) == 0
    assert f"続きは同じ引数で開く: {out}" in capsys.readouterr().out
