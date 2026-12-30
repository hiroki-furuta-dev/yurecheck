#include "vector_file.hpp"
#include "yurecheck/coordinates.hpp"
#include "yurecheck/ribbon.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <filesystem>
#include <fstream>
#include <istream>
#include <limits>
#include <optional>
#include <span>
#include <sstream>
#include <stdexcept>
#include <string_view>
#include <utility>
#include <vector>

namespace {

using yurecheck::Pin;
using yurecheck::RibbonState;
using yurecheck::Vec3;
using yurecheck::vectors::Frame;
using yurecheck::vectors::RibbonVector;

std::optional<std::size_t> first_mismatch(const RibbonVector &golden) {
    RibbonState state = yurecheck::at_rest(golden.start);
    for (std::size_t frame = 0; frame < golden.frames.size(); ++frame) {
        const Frame &wanted = golden.frames.at(frame);
        state = yurecheck::step(golden.cloth, state, {.pins = wanted.pins, .spheres = golden.spheres}, golden.dt);
        if (state.positions != wanted.expect) {
            return frame;
        }
    }
    return std::nullopt;
}

bool matches(const std::filesystem::path &path) {
    const RibbonVector golden = yurecheck::vectors::read_ribbon(path);
    return !golden.frames.empty() && first_mismatch(golden) == std::nullopt;
}

bool detects_mismatch(const std::filesystem::path &path) {
    RibbonVector golden = yurecheck::vectors::read_ribbon(path);
    double &value = golden.frames.at(1).expect.back().y;
    value = std::nextafter(value, std::numeric_limits<double>::infinity());
    return first_mismatch(golden) == 1;
}

bool rejects_missing_pin(const std::filesystem::path &path) {
    const RibbonVector golden = yurecheck::vectors::read_ribbon(path);
    try {
        static_cast<void>(
            yurecheck::step(golden.cloth, yurecheck::at_rest(golden.start), {.pins = {}, .spheres = {}}, golden.dt));
    } catch (const std::invalid_argument &) {
        return golden.frames.front().pins.size() == 2;
    }
    return false;
}

bool rejects_stray_pin(const std::filesystem::path &path) {
    const RibbonVector golden = yurecheck::vectors::read_ribbon(path);
    std::vector<Pin> pins = golden.frames.front().pins;
    pins.push_back({.index = 2, .position = {.x = 0.0, .y = 0.0, .z = 0.0}});
    try {
        static_cast<void>(
            yurecheck::step(golden.cloth, yurecheck::at_rest(golden.start), {.pins = pins, .spheres = {}}, golden.dt));
    } catch (const std::invalid_argument &) {
        return pins.size() == 3;
    }
    return false;
}

bool rejects_count_mismatch(const std::filesystem::path &path) {
    const RibbonVector golden = yurecheck::vectors::read_ribbon(path);
    RibbonState state = yurecheck::at_rest(golden.start);
    state.velocities.pop_back();
    try {
        static_cast<void>(
            yurecheck::step(golden.cloth, state, {.pins = golden.frames.front().pins, .spheres = {}}, golden.dt));
    } catch (const std::invalid_argument &) {
        return state.positions.size() == state.velocities.size() + 1;
    }
    return false;
}

bool rejects_bad_dt(const std::filesystem::path &path) {
    const RibbonVector golden = yurecheck::vectors::read_ribbon(path);
    const RibbonState state = yurecheck::at_rest(golden.start);
    const std::vector<Pin> &pins = golden.frames.front().pins;
    const double infinity = std::numeric_limits<double>::infinity();
    const std::array<double, 6> refused = {
        0.0, -0.0, -golden.dt, std::numeric_limits<double>::quiet_NaN(), infinity, -infinity,
    };
    const bool all_refused = std::ranges::all_of(refused, [&](double dt) {
        try {
            static_cast<void>(yurecheck::step(golden.cloth, state, {.pins = pins, .spheres = golden.spheres}, dt));
        } catch (const std::invalid_argument &) {
            return true;
        }
        return false;
    });
    return all_refused && first_mismatch(golden) == std::nullopt;
}

bool rejects(std::istream &text) {
    try {
        static_cast<void>(yurecheck::vectors::read_ribbon(text));
    } catch (const std::invalid_argument &) {
        return true;
    }
    return false;
}

bool rejects_other_format(const std::filesystem::path &path) {
    const std::ifstream source(path);
    std::stringstream text;
    text << "yurecheck.vectors/2.0.0\n" << source.rdbuf();
    return rejects(text);
}

bool rejects_blank_line(const std::filesystem::path &path) {
    const std::ifstream source(path);
    std::stringstream text;
    text << source.rdbuf() << "\n";
    return rejects(text);
}

using Case = std::pair<std::string_view, bool (*)(const std::filesystem::path &)>;

constexpr std::array<Case, 8> cases = {
    Case{"matches", matches},
    Case{"detects_mismatch", detects_mismatch},
    Case{"rejects_missing_pin", rejects_missing_pin},
    Case{"rejects_stray_pin", rejects_stray_pin},
    Case{"rejects_count_mismatch", rejects_count_mismatch},
    Case{"rejects_bad_dt", rejects_bad_dt},
    Case{"rejects_other_format", rejects_other_format},
    Case{"rejects_blank_line", rejects_blank_line},
};

}

int main(int argc, char **argv) {
    const std::span<char *> arguments(argv, static_cast<std::size_t>(argc));
    const std::vector<std::string_view> words(arguments.begin(), arguments.end());
    if (words.size() != 3) {
        return 1;
    }
    const bool passed = std::ranges::any_of(
        cases, [&words](const Case &entry) { return entry.first == words.at(1) && entry.second(words.at(2)); });
    return passed ? 0 : 1;
}
