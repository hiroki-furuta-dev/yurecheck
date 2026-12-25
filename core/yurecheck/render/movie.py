import itertools
import shutil
import subprocess
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import IO

from yurecheck.render.drawing import Image
from yurecheck.trace.manifest import Rejected

ENCODER = ("ffmpeg",)
QUALITY = "18"


def options(width: int, height: int, rate: str, path: Path) -> tuple[str, ...]:
    source = ("-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{width}x{height}", "-r", rate, "-i", "-")
    kept = ("-c:v", "libx264", "-crf", QUALITY, "-pix_fmt", "yuv420p", "-movflags", "+faststart")
    return ("-y", "-loglevel", "error", *source, *kept, "-map_metadata", "-1", "-fflags", "+bitexact", str(path))


def fed(pipe: IO[bytes], images: Iterable[Image]) -> None:
    try:
        with pipe:
            for image in images:
                pipe.write(image.pixels)
    except BrokenPipeError as error:
        raise Rejected("動画に固める道具が、画像を全部受け取らずに終わった。直し方: 上に出た道具の文を読む") from error


def write(images: Iterable[Image], rate: str, path: Path, encoder: Sequence[str] = ENCODER) -> None:
    tool = shutil.which(encoder[0])
    if tool is None:
        raise Rejected(f"{encoder[0]} が見つからない。直し方: {encoder[0]} を入れ、PATH の通った所に置く")
    rest = iter(images)
    first = next(rest, None)
    if first is None:
        raise Rejected("画像が1枚も無い。直し方: 1刻み以上の軌跡を渡す")
    command = (tool, *encoder[1:], *options(first.width, first.height, rate, path))
    with subprocess.Popen(command, stdin=subprocess.PIPE) as process:
        if process.stdin is not None:
            fed(process.stdin, itertools.chain((first,), rest))
    if process.returncode != 0:
        raise Rejected(f"動画に固める道具が {process.returncode} で終わった。直し方: 上に出た道具の文を読む")
