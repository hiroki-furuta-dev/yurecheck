import hashlib
from typing import Literal

from yurecheck.assets import skeleton
from yurecheck.ext import jsonvalue
from yurecheck.ext.jsonvalue import Json
from yurecheck.synthetic import chain

Engine = Literal["unity", "unreal"]
ENGINE_TO_CANONICAL: dict[Engine, list[list[float]]] = {
    "unity": [[-1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]],
    "unreal": [[0.0, -0.01, 0.0, 0.0], [0.0, 0.0, 0.01, 0.0], [0.01, 0.0, 0.0, 0.0], [0.0, 0.0, 0.0, 1.0]],
}
BUILD: dict[Engine, str] = {"unity": "player", "unreal": "game"}


def digest(label: str) -> str:
    return hashlib.sha256(label.encode("utf-8")).hexdigest()


TOOL: dict[str, Json] = {
    "name": "reference",
    "version": "0.0.0",
    "source_sha256": digest("synthetic-reference-source"),
    "enabled": True,
    "update_mode": "manual",
    "internal_hz": None,
    "interpolation": False,
    "output_delay_ticks": 0,
    "solver_mode": {"requested": "cpu", "actual": "cpu"},
    "determinism": "deterministic",
    "cross_engine_comparable": True,
    "reference_library_sha256": digest("synthetic-reference-library"),
}
REPEAT: dict[str, Json] = {"index": 0, "seed": 0, "batch_position": 0, "process": "cold"}
STATIC: dict[str, Json] = {
    "schema": "yurecheck.trace/1.0.0",
    "tool": TOOL,
    "receiver": {"name": "synthetic", "version": "0.0.0", "commit": "0" * 40},
    "asset": {
        "id": chain.SKELETON.asset_id,
        "sha256": skeleton.sha256(chain.SKELETON),
        "format": "synthetic",
        "tier": "synthetic",
        "height_m": 1.6,
        "scale": 1.0,
        "body_shape": "base",
        "closed_body": True,
        "role_inventory_sha256": digest("synthetic-chain-roles"),
    },
    "config": {
        "origin": "default",
        "source_sha256": digest("synthetic-config"),
        "engine_asset_sha256": None,
        "parent": None,
        "knobs": {},
        "requested": {},
        "applied": {},
        "generation": None,
    },
    "motion": {
        "id": "synthetic-sway",
        "sha256": digest("synthetic-sway"),
        "mode": "P",
        "primary_source_run": None,
        "speed": 1.0,
        "split": "train",
    },
    "forces": {"gravity": [0.0, -9.81, 0.0], "wind": [0.0, 0.0, 0.0]},
    "culling": {"camera": False, "distance": False, "animation_tick": "always"},
    "repeat": REPEAT,
    "counts": {"parts": 1, "influencing_bones": 0, "colliders": 0, "collision_checks": 0, "cloth_vertices": 0},
    "machine": {"cpu": "synthetic", "gpu": "none", "driver": "none", "os": "none"},
}
ENGINE: dict[str, Json] = {"version": "synthetic", "render": "none", "rhi": "none", "job_workers": 0}
MEASUREMENT: dict[str, Json] = {"version": "1", "readback": "direct", "lod": 0}
TICK: dict[str, Json] = {
    "dt_num": 1,
    "substep_policy": "tool_default",
    "substeps": 1,
    "dropped_time_s": 0.0,
    "warmup_ticks": 0,
}
COORDINATES: dict[str, Json] = {
    "handedness": "right",
    "up": "+Y",
    "front": "+Z",
    "unit": "m",
    "quaternion": "xyzw",
    "winding_reversed": True,
}
RUN: dict[str, Json] = {"attempt_id": "0001", "created_at": "2026-01-01T00:00:00Z", "kind": "trace"}


def header(engine: Engine, frames: int, fps: int) -> dict[str, Json]:
    matrix = ENGINE_TO_CANONICAL[engine]
    return {
        **STATIC,
        "run": {**RUN, "run_id": digest(f"synthetic-run/{engine}/{frames}/{fps}")},
        "engine": {**ENGINE, "name": engine, "build": BUILD[engine]},
        "measurement": {**MEASUREMENT, "coordinate_map_sha256": digest(jsonvalue.canonical(matrix))},
        "tick": {**TICK, "dt_den": fps, "frames": frames},
        "coordinates": {**COORDINATES, "engine_to_canonical": matrix},
    }
