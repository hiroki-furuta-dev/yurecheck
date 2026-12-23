#include "bone_vector_file.hpp"
#include "yurecheck/bone.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <filesystem>
#include <fstream>
#include <limits>
#include <optional>
#include <span>
#include <sstream>
#include <stdexcept>
#include <string_view>
#include <utility>
#include <vector>

namespace {

using yurecheck::BoneResult;
using yurecheck::Tails;
using yurecheck::vectors::BoneStep;
using yurecheck::vectors::BoneVector;

std::optional<std::size_t> first_mismatch(const BoneVector &golden) {
    Tails tails = golden.tails;
    for (std::size_t count = 0; count < golden.steps.size(); ++count) {
        const BoneStep &wanted = golden.steps.at(count);
        BoneResult found = yurecheck::step(golden.chain, tails, wanted.frame, golden.dt);
        const bool same = found.pose.rotations == wanted.expect.rotations &&
                          found.pose.positions == wanted.expect.positions && found.tails.current == wanted.expect_tail;
        if (!same) {
            return count;
        }
        tails = std::move(found.tails);
    }
    return std::nullopt;
}

bool matches(const std::filesystem::path &path) {
    const BoneVector golden = yurecheck::vectors::read_bone(path);
    return !golden.steps.empty() && first_mismatch(golden) == std::nullopt;
}

bool detects_rotation_mismatch(const std::filesystem::path &path) {
    BoneVector golden = yurecheck::vectors::read_bone(path);
    double &value = golden.steps.at(2).expect.rotations.front().w;
    value = std::nextafter(value, std::numeric_limits<double>::infinity());
    return first_mismatch(golden) == 2;
}

bool detects_position_mismatch(const std::filesystem::path &path) {
    BoneVector golden = yurecheck::vectors::read_bone(path);
    double &value = golden.steps.at(3).expect.positions.back().x;
    value = std::nextafter(value, std::numeric_limits<double>::infinity());
    return first_mismatch(golden) == 3;
}

bool detects_tail_mismatch(const std::filesystem::path &path) {
    BoneVector golden = yurecheck::vectors::read_bone(path);
    double &value = golden.steps.at(1).expect_tail.back().z;
    value = std::nextafter(value, std::numeric_limits<double>::infinity());
    return first_mismatch(golden) == 1;
}

bool starts_from_rest(const std::filesystem::path &path) {
    const BoneVector golden = yurecheck::vectors::read_bone(path);
    const yurecheck::Rigid world = {
        .position = {.x = 0.0, .y = 0.0, .z = 0.0},
        .rotation = {.x = 0.0, .y = 0.0, .z = 0.0, .w = 1.0},
    };
    const Tails rest = yurecheck::start(golden.chain, {.driver = world, .center = world, .colliders = {}});
    const yurecheck::Pose pose = yurecheck::rest_pose(golden.chain, world);
    return rest.previous == golden.tails.previous && rest.current == golden.tails.current &&
           pose.positions.size() == golden.chain.size() && pose.rotations.back() == golden.chain.back().rotation;
}

bool rejects_tail_count(const std::filesystem::path &path) {
    const BoneVector golden = yurecheck::vectors::read_bone(path);
    Tails tails = golden.tails;
    tails.current.pop_back();
    try {
        static_cast<void>(yurecheck::step(golden.chain, tails, golden.steps.front().frame, golden.dt));
    } catch (const std::invalid_argument &) {
        return tails.previous.size() == tails.current.size() + 1;
    }
    return false;
}

bool rejects_empty_chain(const std::filesystem::path &path) {
    const BoneVector golden = yurecheck::vectors::read_bone(path);
    try {
        static_cast<void>(yurecheck::step({}, {}, golden.steps.front().frame, golden.dt));
    } catch (const std::invalid_argument &) {
        return !golden.chain.empty();
    }
    return false;
}

bool rejects_other_kind(const std::filesystem::path &path) {
    try {
        static_cast<void>(yurecheck::vectors::read_bone(path));
    } catch (const std::invalid_argument &) {
        return std::filesystem::exists(path);
    }
    return false;
}

bool rejects_blank_line(const std::filesystem::path &path) {
    const std::ifstream source(path);
    std::stringstream text;
    text << source.rdbuf() << "\n";
    try {
        static_cast<void>(yurecheck::vectors::read_bone(text));
    } catch (const std::invalid_argument &) {
        return true;
    }
    return false;
}

using Case = std::pair<std::string_view, bool (*)(const std::filesystem::path &)>;

constexpr std::array<Case, 9> cases = {
    Case{"matches", matches},
    Case{"detects_rotation_mismatch", detects_rotation_mismatch},
    Case{"detects_position_mismatch", detects_position_mismatch},
    Case{"detects_tail_mismatch", detects_tail_mismatch},
    Case{"starts_from_rest", starts_from_rest},
    Case{"rejects_tail_count", rejects_tail_count},
    Case{"rejects_empty_chain", rejects_empty_chain},
    Case{"rejects_other_kind", rejects_other_kind},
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
