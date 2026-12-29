import multiprocessing
import os
from collections import deque
from collections.abc import Generator, Iterator, Sequence
from concurrent.futures import Future, ProcessPoolExecutor

from yurecheck.ext import arrays
from yurecheck.ext.arrays import Values
from yurecheck.render import drawing
from yurecheck.render.drawing import Camera, Image, Model

SHARE = 20_000_000
MOST = 8
AHEAD = 2


def workers(frames: int, cameras: Sequence[Camera], cores: int) -> int:
    dots = frames * sum(camera.width * camera.height for camera in cameras)
    return max(1, min(dots // SHARE, cores, MOST))


def spread(frames: Iterator[Values], model: Model, cameras: Sequence[Camera], count: int) -> Generator[Image]:
    pool = ProcessPoolExecutor(count, mp_context=multiprocessing.get_context("spawn"))
    waiting: deque[Future[Image]] = deque()
    try:
        for points in frames:
            waiting.append(pool.submit(drawing.sheet, points, model, cameras))
            if len(waiting) >= AHEAD * count:
                yield waiting.popleft().result()
        while waiting:
            yield waiting.popleft().result()
    finally:
        pool.shutdown(cancel_futures=True)


def film(bodies: Values, cloths: Values, model: Model, cameras: Sequence[Camera]) -> Iterator[Image]:
    total = arrays.shape(bodies)[0]
    frames = (arrays.join([arrays.frame(bodies, index), arrays.frame(cloths, index)]) for index in range(total))
    count = workers(total, cameras, os.cpu_count() or 1)
    if count == 1:
        return (drawing.sheet(points, model, cameras) for points in frames)
    return spread(frames, model, cameras, count)
