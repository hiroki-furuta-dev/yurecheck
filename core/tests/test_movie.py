import sys
from pathlib import Path

import pytest
from yurecheck.render import movie
from yurecheck.render.drawing import Image
from yurecheck.trace.manifest import Rejected

KEEP = "import sys; open(sys.argv[-1], 'wb').write(sys.stdin.buffer.read())"
REFUSE = "import sys; sys.exit(4)"
STOP = "pass"
LATE = "import sys; sys.stdin.buffer.read(); sys.exit(1)"
TELL = "import sys; sys.stdin.buffer.read(); open(sys.argv[-1], 'w').write(' '.join(sys.argv[1:-1]))"


def frames(count: int) -> list[Image]:
    return [Image(2, 4, bytes([number] * 24)) for number in range(count)]


def test_画像を刻みの順に全部渡す(tmp_path: Path) -> None:
    path = tmp_path / "out"
    movie.write(iter(frames(3)), "60/1", path, (sys.executable, "-c", KEEP))
    assert path.read_bytes() == b"".join(image.pixels for image in frames(3))


def test_固める道具に大きさと刻みの速さを渡す_どの環境でも再生できる形で(tmp_path: Path) -> None:
    path = tmp_path / "out"
    movie.write(frames(1), "30000/1001", path, (sys.executable, "-c", TELL))
    told = path.read_text(encoding="utf-8")
    assert "-f rawvideo -pix_fmt rgb24 -s 2x4 -r 30000/1001 -i -" in told
    assert "-c:v libx264 -crf 18 -pix_fmt yuv420p" in told
    assert "-map_metadata -1" in told


@pytest.mark.parametrize(
    ("script", "told"), [(REFUSE, "全部受け取らずに"), (STOP, "全部受け取らずに"), (LATE, "が 1 で")]
)
def test_固める道具が途中で終わったら拒む_終了コードが0でも成功にしない(tmp_path: Path, script: str, told: str) -> None:
    large = [Image(512, 512, bytes(512 * 512 * 3)) for _ in range(4)]
    with pytest.raises(Rejected, match=f"{told}終わった。直し方: "):
        movie.write(large, "60/1", tmp_path / "out", (sys.executable, "-c", script))


def test_固める道具が無いか画像が無いときは拒む(tmp_path: Path) -> None:
    with pytest.raises(Rejected, match="yurecheck-no-such-tool が見つからない。直し方: "):
        movie.write(frames(1), "60/1", tmp_path / "out", ("yurecheck-no-such-tool",))
    with pytest.raises(Rejected, match="1枚も無い。直し方: "):
        movie.write([], "60/1", tmp_path / "out", (sys.executable, "-c", KEEP))
