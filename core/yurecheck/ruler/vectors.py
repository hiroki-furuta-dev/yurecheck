import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from yurecheck.ruler import ribbon
from yurecheck.ruler.ribbon import Distance, Ribbon, Sphere
from yurecheck.trace import manifest
from yurecheck.trace.canonical import Vector

FORMAT = "yurecheck.vectors/1.0.0"
DIRECTORY = manifest.SCHEMAS.parent / "vectors"
DT = 1.0 / 60.0
DOWN: Vector = (0.0, -9.80665, 0.0)
ORIGIN: Vector = (0.0, 0.0, 0.0)


@dataclass(frozen=True)
class RibbonScenario:
    cloth: Ribbon
    start: tuple[Vector, ...]
    spheres: tuple[Sphere, ...]
    dt: float
    pins: tuple[Mapping[int, Vector], ...]


def numbers(*values: float) -> str:
    return " ".join(value.hex() for value in values)


def setup_lines(scenario: RibbonScenario) -> list[str]:
    cloth = scenario.cloth
    return [
        FORMAT,
        "kind ribbon",
        f"dt {numbers(scenario.dt)}",
        f"gravity {numbers(*cloth.gravity)}",
        f"iterations {cloth.iterations}",
        f"inverse_mass {numbers(*cloth.inverse_mass)}",
        *(
            f"constraint {found.first} {found.second} {numbers(found.rest, found.compliance)}"
            for found in cloth.constraints
        ),
        *(f"sphere {numbers(*found.center, found.radius)}" for found in scenario.spheres),
        *(f"position {numbers(*found)}" for found in scenario.start),
    ]


def ribbon_text(scenario: RibbonScenario) -> str:
    lines = setup_lines(scenario)
    state = ribbon.at_rest(scenario.start)
    for pins in scenario.pins:
        state = ribbon.step(scenario.cloth, state, pins, scenario.spheres, scenario.dt)
        lines.append("step")
        lines.extend(f"pin {index} {numbers(*pins[index])}" for index in sorted(pins))
        lines.extend(f"expect {numbers(*found)}" for found in state.positions)
    return "\n".join(lines) + "\n"


def swaying(frame: int) -> Mapping[int, Vector]:
    shift = 0.15 * math.sin(2.0 * math.pi * 1.5 * frame * DT)
    return {0: (shift, 1.5, 0.0), 1: (0.2 + shift, 1.5, 0.02 * frame * DT)}


def falling() -> RibbonScenario:
    cloth = Ribbon((1.0,), (), DOWN, 1)
    free: Mapping[int, Vector] = {}
    return RibbonScenario(cloth, ((0.25, 2.0, -0.5),), (), DT, (free,) * 30)


def swinging() -> RibbonScenario:
    edges = [(0, 2), (1, 3), (2, 4), (3, 5), (2, 3), (4, 5)]
    crossing = [(0, 3), (2, 5)]
    start: tuple[Vector, ...] = (
        (0.0, 1.5, 0.0),
        (0.2, 1.5, 0.0),
        (0.0, 1.3, 0.0),
        (0.2, 1.3, 0.0),
        (0.0, 1.1, 0.0),
        (0.2, 1.1, 0.0),
    )
    constraints = (
        *(Distance(first, second, 0.2, 0.0) for first, second in edges),
        *(Distance(first, second, math.sqrt(0.08), 1e-6) for first, second in crossing),
    )
    cloth = Ribbon((0.0, 0.0, 1.0, 1.0, 2.0, 0.5), constraints, DOWN, 4)
    spheres = (Sphere((0.25, 1.2, 0.05), 0.12), Sphere((-0.1, 1.0, 0.0), 0.1))
    return RibbonScenario(cloth, start, spheres, DT, tuple(swaying(frame) for frame in range(1, 91)))


def cornered() -> RibbonScenario:
    constraints = (Distance(0, 1, 0.5, 0.0), Distance(2, 3, 0.5, 0.0), Distance(3, 4, 0.25, 1e-4))
    start: tuple[Vector, ...] = (
        ORIGIN,
        (0.0, 2.0, 0.0),
        (0.3, 0.3, 0.3),
        (0.3, 0.3, 0.3),
        (1.0, 1.0, 1.0),
        (2.0, 2.0, 2.0),
    )
    cloth = Ribbon((0.0, 0.0, 1.0, 1.0, 1.0, 1.0), constraints, ORIGIN, 2)
    spheres = (Sphere((1.0, 1.0, 1.0), 0.25), Sphere((2.0, 2.0, 2.0), 0.25))
    pins = {0: ORIGIN, 1: (0.0, 2.0, 0.0)}
    return RibbonScenario(cloth, start, spheres, DT, (pins,) * 3)


def scenarios() -> Mapping[str, RibbonScenario]:
    return {"ribbon_falling": falling(), "ribbon_swinging": swinging(), "ribbon_cornered": cornered()}


def file_name(name: str) -> str:
    return f"{name}.vectors"


def write_all(directory: Path, found: Mapping[str, RibbonScenario]) -> Sequence[Path]:
    directory.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name, scenario in found.items():
        path = directory / file_name(name)
        path.write_text(ribbon_text(scenario), encoding="utf-8", newline="\n")
        written.append(path)
    return written
