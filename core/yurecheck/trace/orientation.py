import hashlib
from collections.abc import Sequence

from yurecheck.assets import skeleton
from yurecheck.assets.skeleton import Skeleton
from yurecheck.ext import arrays, jsonvalue
from yurecheck.ext.arrays import Values
from yurecheck.trace.manifest import Manifest
from yurecheck.trace.verdict import Finding

Matrix = Sequence[Sequence[float]]


def determinant(matrix: Matrix) -> float:
    return (
        matrix[0][0] * (matrix[1][1] * matrix[2][2] - matrix[1][2] * matrix[2][1])
        - matrix[0][1] * (matrix[1][0] * matrix[2][2] - matrix[1][2] * matrix[2][0])
        + matrix[0][2] * (matrix[1][0] * matrix[2][1] - matrix[1][1] * matrix[2][0])
    )


def manifest_findings(found: Manifest) -> list[Finding]:
    problems: list[Finding] = []
    matrix = jsonvalue.member(found.raw, "coordinates").get("engine_to_canonical")
    if hashlib.sha256(jsonvalue.canonical(matrix).encode("utf-8")).hexdigest() != found.coordinate_map_sha256:
        problems.append(
            Finding("coordinates-hash", "manifest.json", "座標の写像の hash が、目録の行列から作った値と違う")
        )
    mirrored = determinant(found.engine_to_canonical) < 0.0
    if mirrored != found.winding_reversed:
        detail = (
            "行列が鏡映なのに、巻き順を反転したと書いていない"
            if mirrored
            else "行列が鏡映でないのに、巻き順を反転したと書いている"
        )
        problems.append(Finding("coordinates-winding", "manifest.json", detail))
    return problems


def ratios(positions: Values, probe: tuple[int, ...], rest: float) -> list[float]:
    flat = arrays.numbers(arrays.columns(positions, probe))
    frames = len(flat) // 12
    found: list[float] = []
    for frame in range(frames):
        cells = flat[frame * 12 : frame * 12 + 12]
        points = [(cells[index], cells[index + 1], cells[index + 2]) for index in (0, 3, 6, 9)]
        found.append(skeleton.volume(points) / rest)
    return found


def probe_findings(positions: Values, bones: Skeleton, line: float) -> list[Finding]:
    count = arrays.shape(positions)[1]
    if count != len(bones.bones):
        return [Finding("asset-mismatch", "bones/pos", f"骨の数が {count} で、骨格の定義の {len(bones.bones)} と違う")]
    found = ratios(positions, bones.probe, skeleton.rest_volume(bones))
    bad = [frame for frame, ratio in enumerate(found) if not abs(ratio - 1.0) <= line]
    if not bad:
        return []
    detail = (
        f"{len(bad)} フレームで、検算の四面体の体積が rest の 1 倍から {line} より離れている"
        f"(最初はフレーム {bad[0]} で {found[bad[0]]!r} 倍)。"
        "負の値は鏡映の掛け忘れか二重の適用、1 から遠い正の値は単位の取り違えか行列の二重の適用を示す"
    )
    return [Finding("coordinates-probe", "bones/pos", detail)]


def rotation_findings(rotations: Values, line: float) -> list[Finding]:
    bad = arrays.off_unit(rotations, line)
    if not bad:
        return []
    detail = (
        f"{len(bad)} フレームで、骨の向きの四元数の長さが 1 から {line} より離れている(最初はフレーム {bad[0]})。"
        "長さ 0 は、受け口が向きを書いていないことを示す"
    )
    return [Finding("rotation-length", "bones/rot", detail)]


def findings(
    found: Manifest, positions: Values | None, bones: Skeleton, line: float, asset_sha256: str | None = None
) -> list[Finding]:
    problems = manifest_findings(found)
    if found.asset_sha256 != (asset_sha256 or skeleton.sha256(bones)):
        return [*problems, Finding("asset-mismatch", "manifest.json", "素材の hash が、渡された骨格の定義と違う")]
    if positions is None:
        return problems
    return [*problems, *probe_findings(positions, bones, line)]
