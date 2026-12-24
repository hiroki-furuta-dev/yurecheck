from dataclasses import replace

from yurecheck.assets import mesh, skeleton, vrm
from yurecheck.assets.mesh import Mesh
from yurecheck.synthetic import humanoid

REST = skeleton.rest_positions(humanoid.SKELETON)
PLAIN_BODY = mesh.tube(
    "mesh_body",
    [(0.03125, height, 0.0) for height in (0.875, 1.0, 1.125, 1.25, 1.375, 1.5, 1.625)],
    (0.125, 0.0, 0.0625),
    [
        ((0, 1, 2, 9), (1.0, 0.0, 0.0, 0.0)),
        ((0, 1, 2, 9), (0.75, 0.25, 0.0, 0.0)),
        ((0, 1, 2, 9), (0.25, 0.75, 0.0, 0.0)),
        ((0, 1, 2, 9), (0.125, 0.5, 0.25, 0.125)),
        ((0, 1, 2, 9), (0.0, 0.5, 0.25, 0.25)),
        ((0, 1, 2, 9), (0.0, 0.25, 0.75, 0.0)),
        ((0, 1, 2, 9), (0.0, 0.0, 1.0, 0.0)),
    ],
)
BODY = replace(PLAIN_BODY, offset=(0.5, 0.25, -0.125), scale=2.0)
SPRING = mesh.tube(
    "mesh_spring",
    [REST[bone] for bone in humanoid.CHAIN],
    (0.03125, 0.015625, 0.0),
    [
        (humanoid.CHAIN, (1.0, 0.0, 0.0, 0.0)),
        (humanoid.CHAIN, (0.5, 0.5, 0.0, 0.0)),
        (humanoid.CHAIN, (0.25, 0.25, 0.375, 0.125)),
        (humanoid.CHAIN, (0.0, 0.0, 0.5, 0.5)),
    ],
)


def meshes() -> tuple[Mesh, Mesh]:
    return (BODY, SPRING)


def glb(stiffness: float, gravity_power: float, drag_force: float) -> bytes:
    return vrm.glb(humanoid.SKELETON, humanoid.spring(stiffness, gravity_power, drag_force), meshes())
