from collections.abc import Mapping, Sequence

from yurecheck.ext import arrays, jsonvalue, schema
from yurecheck.ext.arrays import Values
from yurecheck.ext.jsonvalue import Json
from yurecheck.trace import layout, manifest
from yurecheck.trace.verdict import Finding

SUMMARY_FILE = "engine_summary.json"
NEEDED = ("dt", "bones/pos")


def is_float(name: str) -> bool:
    found = layout.of(name)
    return found is not None and found.descr.startswith("<f")


def count(loaded: Mapping[str, Values], ticks: Sequence[Mapping[str, Json]]) -> dict[str, Json]:
    limits = arrays.bounds(loaded["bones/pos"])
    return {
        "frames": arrays.shape(loaded["dt"])[0],
        "bones": arrays.shape(loaded["bones/pos"])[1],
        "first_tick": jsonvalue.integer(ticks[0], "tick"),
        "last_tick": jsonvalue.integer(ticks[-1], "tick"),
        "nonfinite": sum(arrays.nonfinite(values) for name, values in loaded.items() if is_float(name)),
        "position_min": None if limits is None else limits[0],
        "position_max": None if limits is None else limits[1],
    }


def findings(text: str, loaded: Mapping[str, Values], ticks: Sequence[Mapping[str, Json]]) -> list[Finding]:
    try:
        claimed = jsonvalue.table(jsonvalue.parse(text))
    except jsonvalue.MalformedJson as error:
        return [Finding("summary-malformed", SUMMARY_FILE, str(error))]
    problems = schema.violations(manifest.load_schema(manifest.SUMMARY_SCHEMA), claimed)
    if claimed is None or problems:
        return [Finding("summary-malformed", SUMMARY_FILE, "; ".join(problems[:3]))]
    if not ticks or any(name not in loaded for name in NEEDED):
        return []
    recount = count(loaded, ticks)
    differing = [
        f"{key}(要約 {jsonvalue.canonical(claimed[key]).strip()}、数え直し {jsonvalue.canonical(recount[key]).strip()})"
        for key in sorted(recount)
        if claimed[key] != recount[key]
    ]
    if not differing:
        return []
    return [Finding("summary-mismatch", SUMMARY_FILE, f"受け口の要約が数え直しと違う: {'、'.join(differing)}")]
