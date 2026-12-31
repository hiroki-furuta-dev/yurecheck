import argparse
import io
import os
import re
import socket
import sys
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from yurecheck.ext import jsonvalue
from yurecheck.ext.jsonvalue import Json
from yurecheck.rating import record, session
from yurecheck.rating.record import Answer, Group, Pair, Who
from yurecheck.rating.session import Task
from yurecheck.trace.manifest import Rejected

HOST = "127.0.0.1"
PORT = 8765
PAGE = Path(__file__).with_name("page.html")
LARGEST_BODY = 65536
SO_EXCLUSIVEADDRUSE = ~socket.SO_REUSEADDR
RANGE = re.compile(r"bytes=([0-9]{0,18})-([0-9]{0,18})")
VIDEO = re.compile(r"/videos/([0-9a-f]+)\.mp4")

type Clock = Callable[[], datetime]


class Refused(Exception):
    def __init__(self, status: HTTPStatus, message: str) -> None:
        super().__init__(message)
        self.status: HTTPStatus = status


def now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class Sitting:
    who: Who
    tasks: tuple[Task, ...]
    videos: Mapping[str, Path]
    out: Path
    clock: Clock = now
    lock: threading.Lock = field(default_factory=threading.Lock)

    def answers(self) -> tuple[Answer, ...]:
        found = record.read(self.out) if self.out.exists() else ()
        planned = {task.key: task.videos for task in self.tasks}
        for answer in found:
            if answer.who != self.who:
                raise Rejected(
                    f"{self.out.name} に、別のセッションか評価者か群の回答がある。"
                    "直し方: 始めたときと同じ --rater と --group を渡すか、別の --out にする"
                )
            videos = answer.shown if isinstance(answer, Pair) else (answer.key.item_id,)
            if planned.get(answer.key) != videos:
                raise Rejected(
                    f"{self.out.name} に、今の出題列に無い回答がある: {answer.key.item_id}。"
                    "直し方: 始めたときと同じ課題・--seed・--repeats を渡すか、別の --out にする"
                )
        return found

    def waiting(self) -> tuple[int | None, int]:
        done = {answer.key for answer in self.answers()}
        return next((index for index, task in enumerate(self.tasks) if task.key not in done), None), len(done)

    def upcoming(self) -> dict[str, Json]:
        with self.lock:
            number, answered = self.waiting()
        progress: dict[str, Json] = {"done": number is None, "answered": answered, "total": len(self.tasks)}
        if number is None:
            return progress
        task = self.tasks[number]
        return {
            **progress,
            "number": number,
            "kind": task.key.kind.value,
            "videos": [f"/videos/{name}.mp4" for name in task.videos],
        }

    def accept(self, body: Json) -> None:
        given = jsonvalue.table(body)
        if given is None or "number" not in given:
            raise Refused(HTTPStatus.BAD_REQUEST, "回答に number が無い。直し方: 出題の number を付けて送る")
        with self.lock:
            number, _ = self.waiting()
            if number is None or given["number"] is False or given["number"] != number:
                raise Refused(HTTPStatus.CONFLICT, "今の課題への回答でない。直し方: 次の課題を読み直してから答える")
            task = self.tasks[number]
            try:
                answer = record.answer(self.completed(task, given))
            except Rejected as error:
                raise Refused(HTTPStatus.BAD_REQUEST, str(error)) from error
            record.append(self.out, answer)

    def completed(self, task: Task, given: Mapping[str, Json]) -> dict[str, Json]:
        fixed: dict[str, Json] = {
            "schema": record.SCHEMA_ID,
            "session_id": self.who.session_id,
            "rater_id": self.who.rater_id,
            "group": self.who.group.value,
            "kind": task.key.kind.value,
            "item_id": task.key.item_id,
            "repeat": task.key.repeat,
            "answered_at": self.clock().strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        if task.key.kind is record.Kind.PAIR:
            fixed["shown"] = list(task.videos)
        clashing = sorted(set(fixed) & set(given))
        if clashing:
            raise Rejected(f"サーバが書く項目を送っている: {', '.join(clashing)}。直し方: この項目を消して送る")
        return {**{key: value for key, value in given.items() if key != "number"}, **fixed}


def span(header: str | None, size: int) -> tuple[int, int] | None:
    found = None if header is None else RANGE.fullmatch(header.strip())
    if found is None or found.groups() == ("", ""):
        return None
    first, last = found.groups()
    if not first:
        start, end = max(0, size - int(last)), size
    else:
        start, end = int(first), min(size, int(last) + 1) if last else size
    if start >= end:
        raise Refused(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE, "動画の範囲の外を求めている。直し方: 読み直す")
    return start, end


def handler(sitting: Sitting) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def head(self, status: HTTPStatus, kind: str, length: int, extra: Mapping[str, str]) -> None:
            self.send_response(status)
            headers = {"Content-Type": kind, "Content-Length": str(length), "X-Content-Type-Options": "nosniff"}
            for name, value in {**headers, "Cache-Control": "no-store", **extra}.items():
                self.send_header(name, value)
            self.end_headers()

        def whole(self, status: HTTPStatus, kind: str, body: bytes) -> None:
            self.head(status, f"{kind}; charset=utf-8", len(body), {})
            self.wfile.write(body)

        def json(self, status: HTTPStatus, value: Json) -> None:
            self.whole(status, "application/json", jsonvalue.canonical(value).encode("utf-8"))

        def guarded(self, act: Callable[[], None]) -> None:
            try:
                self.same_origin()
                act()
            except Refused as error:
                self.json(error.status, {"error": str(error)})
            except Rejected as error:
                self.json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(error)})
            except ConnectionError:
                return
            except OSError as error:
                message = f"回答か動画のファイルを扱えない: {error}。直し方: 空き容量と書き込みの権限を確かめる"
                self.json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": message})

        def same_origin(self) -> None:
            if self.headers.get("Host", "").rpartition(":")[0] not in (HOST, "localhost"):
                raise Refused(HTTPStatus.FORBIDDEN, "別の名前で開いている。直し方: 起動したときに出た URL を開く")

        def do_GET(self) -> None:
            self.guarded(self.get)

        def do_POST(self) -> None:
            self.guarded(self.post)

        def get(self) -> None:
            path = urlsplit(self.path).path
            video = VIDEO.fullmatch(path)
            if path == "/":
                self.whole(HTTPStatus.OK, "text/html", PAGE.read_bytes())
            elif path == "/api/next":
                self.json(HTTPStatus.OK, sitting.upcoming())
            elif video is not None and video.group(1) in sitting.videos:
                self.film(sitting.videos[video.group(1)])
            else:
                raise Refused(HTTPStatus.NOT_FOUND, "無い場所を開いている。直し方: 起動したときに出た URL を開く")

        def film(self, path: Path) -> None:
            with path.open("rb") as file:
                size = file.seek(0, io.SEEK_END)
                found = span(self.headers.get("Range"), size)
                start, end = found or (0, size)
                partial = {} if found is None else {"Content-Range": f"bytes {start}-{end - 1}/{size}"}
                status = HTTPStatus.OK if found is None else HTTPStatus.PARTIAL_CONTENT
                self.head(status, "video/mp4", end - start, {"Accept-Ranges": "bytes", **partial})
                file.seek(start)
                self.wfile.write(file.read(end - start))

        def post(self) -> None:
            if urlsplit(self.path).path != "/api/answer":
                raise Refused(HTTPStatus.NOT_FOUND, "無い場所に送っている。直し方: /api/answer に送る")
            if self.headers.get_content_type() != "application/json":
                raise Refused(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "JSON でない。直し方: application/json で送る")
            length = self.headers.get("Content-Length", "")
            if re.fullmatch(r"[0-9]{1,9}", length) is None or int(length) > LARGEST_BODY:
                raise Refused(
                    HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                    f"本文の長さが無いか大きすぎる。直し方: {LARGEST_BODY} バイトまでにする",
                )
            try:
                body = record.parse(self.rfile.read(int(length)).decode("utf-8"))
            except (Rejected, UnicodeDecodeError) as error:
                raise Refused(HTTPStatus.BAD_REQUEST, f"回答を読めない: {error}") from error
            sitting.accept(body)
            self.json(HTTPStatus.OK, sitting.upcoming())

    return Handler


def sit(directory: Path, rater: str, group: str, out: Path, seed: int = 0, repeats: int | None = None) -> Sitting:
    if out.suffix != ".jsonl":
        raise Rejected(f"回答の置き場が .jsonl でない: {out.name}。直し方: ratings/<セッション>.jsonl の形で渡す")
    who = record.person(out.stem, rater, group)
    catalog = session.load(directory)
    count = session.usual_repeats(catalog) if repeats is None else repeats
    tasks = session.assemble(catalog, f"{seed}/{who.session_id}/{who.rater_id}", count)
    sitting = Sitting(who, tasks, session.files(directory, catalog), out)
    sitting.answers()
    return sitting


class ExclusiveServer(ThreadingHTTPServer):
    allow_reuse_address: bool = False

    def server_bind(self) -> None:
        self.socket.setsockopt(socket.SOL_SOCKET, SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def server_class(system: str) -> type[ThreadingHTTPServer]:
    return ExclusiveServer if system == "nt" else ThreadingHTTPServer


def server(sitting: Sitting, port: int) -> ThreadingHTTPServer:
    try:
        return server_class(os.name)((HOST, port), handler(sitting))
    except (OSError, OverflowError) as error:
        raise Rejected(f"ポート {port} を開けない: {error}。直し方: --port に、空いている番号か 0 を渡す") from error


@dataclass
class Options(argparse.Namespace):
    directory: Path = Path()
    rater: str = ""
    group: str = ""
    out: Path = Path()
    seed: int = 0
    repeats: int | None = None
    port: int = PORT


def options(arguments: Sequence[str] | None) -> Options:
    parser = argparse.ArgumentParser(
        prog="python -m yurecheck.rating.serve", description="動画の良否を答えるページを、この機械の中だけに出す"
    )
    parser.add_argument(
        "directory", type=Path, help=f"課題のディレクトリ({session.CATALOG} と {session.VIDEOS}/ を置く)"
    )
    parser.add_argument("--rater", required=True, help="評価者の番号(例: r01)。名前や連絡先は書かない")
    parser.add_argument(
        "--group", required=True, choices=[group.value for group in Group], help="creator は制作者、viewer は見る人"
    )
    parser.add_argument(
        "--out",
        required=True,
        type=Path,
        help="回答を足す JSONL。ファイル名がセッションの名前になり、あれば続きから出す",
    )
    parser.add_argument("--seed", type=int, help="出題の順と左右を決める種(既定 0)。続きは同じ種で開く")
    parser.add_argument("--repeats", type=int, help="もう一度出す動画の数(既定は動画の数の 2 割、切り上げ)")
    parser.add_argument("--port", type=int, help=f"ポート(既定 {PORT}、0 なら空いている番号)")
    return parser.parse_args(arguments, Options())


def main(arguments: Sequence[str] | None = None) -> int:
    given = options(arguments)
    try:
        sitting = sit(given.directory, given.rater, given.group, given.out, given.seed, given.repeats)
        found = server(sitting, given.port)
    except Rejected as error:
        sys.stderr.write(f"{error}\n")
        return 1
    with found:
        sys.stdout.write(f"http://{HOST}:{found.server_port}/ をブラウザで開く。終えるときは Ctrl+C\n")
        sys.stdout.flush()
        try:
            found.serve_forever()
        except KeyboardInterrupt:
            sys.stdout.write(f"止めた。続きは同じ引数で開く: {given.out}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
