Vector = tuple[float, float, float]


def cross(first: Vector, second: Vector) -> Vector:
    return (
        first[1] * second[2] - first[2] * second[1],
        first[2] * second[0] - first[0] * second[2],
        first[0] * second[1] - first[1] * second[0],
    )


UP: Vector = (0.0, 1.0, 0.0)
FRONT: Vector = (0.0, 0.0, 1.0)
LEFT: Vector = cross(UP, FRONT)
LENGTH_UNIT = "m"
QUATERNION_ORDER = "xyzw"
