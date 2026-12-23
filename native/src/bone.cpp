#include "yurecheck/bone.hpp"

#include "rot.hpp"
#include "vec.hpp"
#include "yurecheck/coordinates.hpp"

#include <cstddef>
#include <stdexcept>
#include <utility>
#include <vector>

namespace yurecheck {

namespace {

struct Swing {
    Vec3 head;
    Vec3 resting;
    double length;
};

struct Moved {
    Vec3 tail;
    Quat local;
};

Vec3 to_world(const Rigid &frame, const Vec3 &point) {
    return vec::add(frame.position, rot::rotate(frame.rotation, point));
}

Vec3 to_local(const Rigid &frame, const Vec3 &point) {
    return rot::rotate(rot::conjugate(frame.rotation), vec::sub(point, frame.position));
}

Vec3 constrained(const Swing &swing, const Vec3 &point) {
    return vec::add(swing.head, vec::scale(rot::unit(vec::sub(point, swing.head), swing.resting), swing.length));
}

Vec3 offset(const Capsule &collider, const Vec3 &tail) {
    const Vec3 delta = vec::sub(tail, collider.head);
    const Vec3 along = vec::sub(collider.tail, collider.head);
    const double reach = vec::dot(along, delta);
    const double whole = vec::dot(along, along);
    if (reach < 0.0) {
        return delta;
    }
    if (reach > whole) {
        return vec::sub(delta, along);
    }
    if (whole == 0.0) {
        return delta;
    }
    return vec::sub(delta, vec::scale(along, reach / whole));
}

Vec3 collided(const Swing &swing, const Vec3 &tail, double radius, const std::vector<Capsule> &colliders) {
    Vec3 found = tail;
    for (const Capsule &collider : colliders) {
        const Vec3 delta = offset(collider, found);
        const double distance = (vec::length(delta) - collider.radius) - radius;
        if (distance < 0.0) {
            const Vec3 pushed = vec::sub(found, vec::scale(rot::unit(delta, rot::axis_y), distance));
            found = constrained(swing, pushed);
        }
    }
    return found;
}

Vec3 swung(const Joint &joint, const Swing &swing, const Vec3 &previous, const Vec3 &current, double dt) {
    const Vec3 inertia = vec::scale(vec::sub(current, previous), 1.0 - joint.drag_force);
    const Vec3 stiffness = vec::scale(swing.resting, dt * joint.stiffness);
    const Vec3 external = vec::scale(joint.gravity_dir, dt * joint.gravity_power);
    return vec::add(vec::add(vec::add(current, inertia), stiffness), external);
}

void validate(const std::vector<Joint> &chain, const Tails &tails) {
    if (chain.empty() || tails.previous.size() != chain.size() - 1 || tails.current.size() != chain.size() - 1) {
        throw std::invalid_argument("先端の数が合わない。直し方: 先端は、末端を除く関節の数だけ渡す");
    }
}

}

Pose rest_pose(const std::vector<Joint> &chain, const Rigid &driver) {
    Pose found;
    Rigid parent = driver;
    for (const Joint &joint : chain) {
        parent = {
            .position = to_world(parent, joint.translation),
            .rotation = rot::multiply(parent.rotation, joint.rotation),
        };
        found.rotations.push_back(joint.rotation);
        found.positions.push_back(parent.position);
    }
    return found;
}

Tails start(const std::vector<Joint> &chain, const BoneFrame &frame) {
    const Pose rest = rest_pose(chain, frame.driver);
    std::vector<Vec3> tails;
    for (std::size_t index = 1; index < rest.positions.size(); ++index) {
        tails.push_back(to_local(frame.center, rest.positions.at(index)));
    }
    return {.previous = tails, .current = tails};
}

BoneResult step(const std::vector<Joint> &chain, const Tails &tails, const BoneFrame &frame, double dt) {
    validate(chain, tails);
    Rigid parent = frame.driver;
    Pose pose;
    std::vector<Vec3> moved;
    for (std::size_t index = 0; index + 1 < chain.size(); ++index) {
        const Joint &joint = chain.at(index);
        const Vec3 &child = chain.at(index + 1).translation;
        const Vec3 head = to_world(parent, joint.translation);
        const Quat rest = rot::multiply(parent.rotation, joint.rotation);
        const double length = vec::length(child);
        Moved found = {.tail = head, .local = joint.rotation};
        if (length != 0.0) {
            const Vec3 axis = vec::over(child, length);
            const Swing swing = {.head = head, .resting = rot::rotate(rest, axis), .length = length};
            const Vec3 free = swung(joint, swing, to_world(frame.center, tails.previous.at(index)),
                                    to_world(frame.center, tails.current.at(index)), dt);
            found.tail = collided(swing, constrained(swing, free), joint.hit_radius, frame.colliders);
            const Vec3 aim = rot::rotate(rot::conjugate(rest), vec::sub(found.tail, head));
            found.local = rot::multiply(joint.rotation, rot::from_to(axis, rot::unit(aim, axis)));
        }
        moved.push_back(to_local(frame.center, found.tail));
        pose.rotations.push_back(found.local);
        pose.positions.push_back(head);
        parent = {.position = head, .rotation = rot::multiply(parent.rotation, found.local)};
    }
    pose.rotations.push_back(chain.back().rotation);
    pose.positions.push_back(to_world(parent, chain.back().translation));
    return {.tails = {.previous = tails.current, .current = std::move(moved)}, .pose = std::move(pose)};
}

}
