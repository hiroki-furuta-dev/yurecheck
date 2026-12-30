#include "yurecheck/ribbon.hpp"

#include "vec.hpp"
#include "yurecheck/coordinates.hpp"

#include <cmath>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <stdexcept>
#include <utility>
#include <vector>

namespace yurecheck {

namespace {

constexpr Vec3 up = {.x = 0.0, .y = 1.0, .z = 0.0};

std::vector<std::optional<Vec3>> targets(const Ribbon &cloth, const std::vector<Pin> &pins) {
    std::vector<std::optional<Vec3>> found(cloth.inverse_mass.size());
    for (const Pin &pin : pins) {
        if (pin.index >= found.size() || cloth.inverse_mass.at(pin.index) != 0.0 || found.at(pin.index).has_value()) {
            throw std::invalid_argument("ピンの位置が、質量の逆数が 0 の頂点と合わない。直し方: "
                                        "ピンの頂点の全部に、その刻みの位置を1つずつ渡す");
        }
        found.at(pin.index) = pin.position;
    }
    return found;
}

std::vector<Vec3> predicted(const Ribbon &cloth, const RibbonState &state, const std::vector<Pin> &pins, double dt) {
    const std::vector<std::optional<Vec3>> pinned = targets(cloth, pins);
    std::vector<Vec3> found;
    found.reserve(cloth.inverse_mass.size());
    for (std::size_t index = 0; index < cloth.inverse_mass.size(); ++index) {
        if (cloth.inverse_mass.at(index) == 0.0) {
            const std::optional<Vec3> &target = pinned.at(index);
            if (!target.has_value()) {
                throw std::invalid_argument(
                    "ピンの位置が足りない。直し方: ピンの頂点の全部に、その刻みの位置を1つずつ渡す");
            }
            found.push_back(*target);
        } else {
            const Vec3 velocity = vec::add(state.velocities.at(index), vec::scale(cloth.gravity, dt));
            found.push_back(vec::add(state.positions.at(index), vec::scale(velocity, dt)));
        }
    }
    return found;
}

void solve(std::vector<Vec3> &found, std::vector<double> &multipliers, const Ribbon &cloth, double dt) {
    for (std::size_t number = 0; number < cloth.constraints.size(); ++number) {
        const Distance &constraint = cloth.constraints.at(number);
        const double first_weight = cloth.inverse_mass.at(constraint.first);
        const double second_weight = cloth.inverse_mass.at(constraint.second);
        const Vec3 apart = vec::sub(found.at(constraint.first), found.at(constraint.second));
        const double length = vec::length(apart);
        const double scaled = constraint.compliance / (dt * dt);
        const double weight = (first_weight + second_weight) + scaled;
        if (length == 0.0 || weight == 0.0) {
            continue;
        }
        const double change = ((constraint.rest - length) - (scaled * multipliers.at(number))) / weight;
        multipliers.at(number) += change;
        const Vec3 along = vec::scale(vec::over(apart, length), change);
        found.at(constraint.first) = vec::add(found.at(constraint.first), vec::scale(along, first_weight));
        found.at(constraint.second) = vec::sub(found.at(constraint.second), vec::scale(along, second_weight));
    }
}

void collide(std::vector<Vec3> &found, const Ribbon &cloth, const std::vector<Sphere> &spheres) {
    for (const Sphere &sphere : spheres) {
        for (std::size_t index = 0; index < found.size(); ++index) {
            if (cloth.inverse_mass.at(index) != 0.0) {
                found.at(index) = pushed(found.at(index), sphere);
            }
        }
    }
}

}

RibbonState at_rest(const std::vector<Vec3> &positions) {
    return {
        .positions = positions,
        .velocities = std::vector<Vec3>(positions.size(), Vec3{.x = 0.0, .y = 0.0, .z = 0.0}),
    };
}

Vec3 pushed(const Vec3 &point, const Sphere &sphere) {
    const Vec3 apart = vec::sub(point, sphere.center);
    const double length = vec::length(apart);
    if (length >= sphere.radius) {
        return point;
    }
    const Vec3 outward = length == 0.0 ? up : vec::over(apart, length);
    return vec::add(sphere.center, vec::scale(outward, sphere.radius));
}

RibbonState step(const Ribbon &cloth, const RibbonState &state, const Surroundings &around, double dt) {
    if (!std::isfinite(dt) || dt <= 0.0) {
        throw std::invalid_argument("刻みの長さが 0 以下か有限でなく、計算を進められない。直し方: "
                                    "dt に、0 より大きい有限の秒数を渡す");
    }
    const std::size_t count = cloth.inverse_mass.size();
    if (state.positions.size() != count || state.velocities.size() != count) {
        throw std::invalid_argument("頂点の数が合わない。直し方: 質量の逆数・位置・速度を同じ頂点の数でそろえる");
    }
    std::vector<Vec3> found = predicted(cloth, state, around.pins, dt);
    std::vector<double> multipliers(cloth.constraints.size(), 0.0);
    for (std::uint32_t round = 0; round < cloth.iterations; ++round) {
        solve(found, multipliers, cloth, dt);
        collide(found, cloth, around.spheres);
    }
    std::vector<Vec3> velocities;
    velocities.reserve(count);
    for (std::size_t index = 0; index < count; ++index) {
        velocities.push_back(vec::over(vec::sub(found.at(index), state.positions.at(index)), dt));
    }
    return {.positions = std::move(found), .velocities = std::move(velocities)};
}

}
