from collections.abc import Sequence

from yurecheck.assets.skeleton import Affine
from yurecheck.engine import suite
from yurecheck.engine.job import Job, Tool
from yurecheck.engine.suite import Case
from yurecheck.ext import arrays, jsonvalue
from yurecheck.ext.jsonvalue import Json
from yurecheck.judge import deform
from yurecheck.ruler import bone, rot
from yurecheck.ruler.bone import Chain, Rigid
from yurecheck.synthetic import dress, header, humanoid, scene
from yurecheck.trace import summary
from yurecheck.trace.canonical import Vector
from yurecheck.trace.store import Recording

PARENTS = [found.parent for found in humanoid.BONES]
HEAD = humanoid.BONES[humanoid.CHAIN[0]].parent


def affine(pose: Rigid) -> Affine:
    axes: tuple[Vector, ...] = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    columns = [rot.rotate(pose.rotation, axis) for axis in axes]
    return tuple((*(column[row] for column in columns), pose.position[row]) for row in range(3))


def world(found: Sequence[Rigid]) -> list[Rigid]:
    placed: list[Rigid] = []
    for index, own in enumerate(found):
        above = bone.WORLD if index == 0 else placed[PARENTS[index]]
        placed.append(Rigid(bone.to_world(above, own.position), rot.multiply(above.rotation, own.rotation)))
    return placed


def simulated(found: Job, spring: suite.Spring) -> Recording:
    chain = Chain(tuple(entry.joint for entry in suite.chain(spring)))
    poses = [Rigid(suite.offset(index), rot.IDENTITY) for index in range(len(PARENTS))]
    tails: bone.Tails | None = None
    primary: list[list[Affine]] = []
    final: list[list[Affine]] = []
    shown: list[list[Rigid]] = []
    ticks: list[dict[str, Json]] = []
    fps = found.dt_den
    for index, tick in enumerate(found.ticks):
        for place, pose in tick.poses.items():
            poses[place] = pose
        primary.append([affine(pose) for pose in poses])
        if found.tool is not Tool.OFF:
            head = world(poses)[HEAD]
            if tails is None or tick.reset:
                tails = bone.start(chain, head, bone.WORLD)
            if tick.knobs:
                chain = Chain(tuple(tick.knobs[place] for place in humanoid.CHAIN))
            tails, moved = bone.step(chain, tails, head, bone.WORLD, (), 1.0 / fps)
            for index_in_chain, place in enumerate(humanoid.CHAIN):
                poses[place] = Rigid(suite.offset(place), moved.rotations[index_in_chain])
        final.append([affine(pose) for pose in poses])
        shown.append(world(poses))
        ticks.append({**scene.tick_row(index, fps, primary[-1], tick.teleport), "reset": tick.reset or index == 0})
    loaded = {
        "dt": arrays.of([1.0 / fps] * len(ticks), "<f8"),
        "frame_tags": arrays.of([0.0] * len(ticks), "|u1"),
        "bones/primary": arrays.of([scene.nested(found_) for found_ in primary], "<f8"),
        "bones/final": arrays.of([scene.nested(found_) for found_ in final], "<f8"),
        "bones/pos": arrays.of([[list(pose.position) for pose in row] for row in shown], "<f4"),
        "bones/rot": arrays.of([[list(pose.rotation) for pose in row] for row in shown], "<f4"),
    }
    worn = {found_.name: found_ for found_ in dress.meshes()}
    for index, tick in enumerate(found.ticks):
        for mesh in found.meshes if tick.check else ():
            loaded[f"check/{mesh.kind}/{index}"] = arrays.of(
                arrays.triples(deform.skinned(worn[mesh.name], humanoid.SKELETON, shown[index])), "<f4"
            )
    whole = header.header("unity", len(ticks), fps)
    sections: dict[str, Json] = {"schema": "yurecheck.trace/1.0.0"}
    for name, members in found.sections.items():
        given = jsonvalue.member(whole, name)
        sections[name] = {**members, **{key: given[key] for key in suite.RECEIVED.get(name, ())}}
    return Recording(sections, loaded, ticks, [], summary.count(loaded, ticks))


def spring_of(entry: Case) -> suite.Spring:
    if entry.name.endswith("stiff"):
        return suite.STIFF
    if entry.name.endswith(("still", "struck")):
        return suite.STILL
    return suite.HANGING if entry.name.endswith("hang") else suite.SWAYING
