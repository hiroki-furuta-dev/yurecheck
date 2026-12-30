#include "yurecheck/summary.hpp"

#include "yurecheck/json.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <vector>

namespace yurecheck {

namespace {

using json::Value;
using Point = std::array<float, 3>;

template <typename Real> std::int64_t broken(const std::vector<Real> &values) {
    return std::ranges::count_if(values, [](Real value) { return !std::isfinite(value); });
}

std::vector<Point> finite_points(const std::vector<float> &positions) {
    std::vector<Point> found;
    for (std::size_t place = 0; place + 2 < positions.size(); place += 3) {
        const Point point = {positions.at(place), positions.at(place + 1), positions.at(place + 2)};
        if (std::ranges::all_of(point, [](float value) { return std::isfinite(value); })) {
            found.push_back(point);
        }
    }
    return found;
}

template <typename Pick> Value corner(const std::vector<Point> &points, const Pick &pick) {
    if (points.empty()) {
        return Value::null();
    }
    Point found = points.front();
    for (const Point &point : points) {
        std::ranges::transform(found, point, found.begin(), pick);
    }
    std::vector<Value> written;
    for (const float value : found) {
        written.push_back(Value::number(value));
    }
    return Value::list(written);
}

}

Value summarize(const Measured &found) {
    const std::vector<Point> points = finite_points(found.positions);
    const auto frames = static_cast<std::int64_t>(found.frames);
    return Value::table({
        {.key = "frames", .value = Value::integer(frames)},
        {.key = "bones", .value = Value::integer(static_cast<std::int64_t>(found.bones))},
        {.key = "first_tick", .value = Value::integer(0)},
        {.key = "last_tick", .value = Value::integer(frames - 1)},
        {.key = "nonfinite", .value = Value::integer(broken(found.doubles) + broken(found.singles))},
        {.key = "position_min", .value = corner(points, [](float kept, float next) { return std::min(kept, next); })},
        {.key = "position_max", .value = corner(points, [](float kept, float next) { return std::max(kept, next); })},
    });
}

}
