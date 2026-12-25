import sys
from collections.abc import Sequence
from pathlib import Path

from yurecheck.assets import mesh
from yurecheck.assets.mesh import Mesh
from yurecheck.engine import suite
from yurecheck.engine.job import Tool
from yurecheck.ext import arrays
from yurecheck.ext.arrays import Values
from yurecheck.judge import deform, promises, thresholds
from yurecheck.judge.thresholds import Thresholds
from yurecheck.metrics import penetration
from yurecheck.metrics.penetration import Dent, Surface
from yurecheck.synthetic import dress, humanoid
from yurecheck.trace.manifest import Rejected
from yurecheck.trace.store import Trace

SPACING = "L3.sample_spacing_m"
SLACK = "L3.dent_slack_m"
BODY = mesh.flipped(mesh.capped(dress.PLAIN_BODY))
NEEDED = ("bones/pos", "bones/rot")


def surface(found: Mesh) -> Surface:
    return Surface(tuple(vertex.point for vertex in found.vertices), found.triangles)


def worn(trace: Trace, found: Mesh) -> Values:
    return arrays.stacked(
        [
            arrays.floats(deform.skinned(found, humanoid.SKELETON, deform.world_poses(trace, frame)))
            for frame in range(trace.manifest.frames)
        ]
    )


def dent(trace: Trace, body: Mesh, cloth: Mesh, lines: Thresholds) -> Dent:
    blocked = promises.unobserved("貫通", [trace], NEEDED)
    if blocked is not None:
        raise Rejected(blocked.detail)
    return penetration.dent(
        surface(body),
        surface(cloth),
        worn(trace, body),
        worn(trace, cloth),
        lines.value(SPACING),
        lines.value(SLACK),
    )


def measure(directory: Path, lines: Thresholds) -> dict[str, Dent]:
    cases = suite.cases()
    read = suite.reader(directory / "run", cases, lines)
    return {
        entry.name: dent(read(entry.name), BODY, dress.SPRING, lines)
        for entry in cases
        if entry.job.tool is not Tool.OFF
    }


def report(found: dict[str, Dent]) -> str:
    rows = [
        f"| {name} | {entry.deepest_m * 1000.0:.3g} | {entry.frame} | {entry.share * 100.0:.3g} |"
        for name, entry in found.items()
    ]
    head = ("| 実行 | 最も深い食い込み(mm) | 刻み | 食い込んだ面積 × 時間(%) |", "|---|---|---|---|")
    return "\n".join((*head, *rows, "", "合否は付けていない。線は、人の良否を集めてから決める")) + "\n"


def main(arguments: Sequence[str]) -> int:
    if len(arguments) != 1:
        sys.stderr.write("使い方: python -m yurecheck.engine.denting <結果のフォルダ>\n")
        return 2
    try:
        text = report(measure(Path(arguments[0]), thresholds.load()))
    except Rejected as error:
        sys.stderr.write(f"{error}\n")
        return 1
    sys.stdout.buffer.write(text.encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
