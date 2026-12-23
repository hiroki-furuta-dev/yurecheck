#include "bone_vector_file.hpp"

#include "yurecheck/bone.hpp"
#include "yurecheck/coordinates.hpp"

#include <cstddef>
#include <filesystem>
#include <fstream>
#include <istream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

namespace yurecheck::vectors {

namespace {

using Row = std::vector<std::string>;

Row words(const std::string &line) {
    std::istringstream stream(line);
    Row found;
    for (std::string word; stream >> word;) {
        found.push_back(word);
    }
    if (found.empty()) {
        throw std::invalid_argument("試験ベクトルに空の行がある。直し方: 物差しから作り直したファイルを渡す");
    }
    return found;
}

double number(const Row &row, std::size_t place) { return std::stod(row.at(place)); }

Vec3 point(const Row &row, std::size_t place) {
    return {.x = number(row, place), .y = number(row, place + 1), .z = number(row, place + 2)};
}

Quat turn(const Row &row, std::size_t place) {
    return {
        .x = number(row, place),
        .y = number(row, place + 1),
        .z = number(row, place + 2),
        .w = number(row, place + 3),
    };
}

Rigid rigid(const Row &row) { return {.position = point(row, 1), .rotation = turn(row, 4)}; }

Joint joint(const Row &row) {
    return {
        .translation = point(row, 1),
        .rotation = turn(row, 4),
        .hit_radius = number(row, 8),
        .stiffness = number(row, 9),
        .gravity_power = number(row, 10),
        .gravity_dir = point(row, 11),
        .drag_force = number(row, 14),
    };
}

void setup(BoneVector &found, const Row &row) {
    const std::string &word = row.front();
    if (word == "dt") {
        found.dt = number(row, 1);
    } else if (word == "joint") {
        found.chain.push_back(joint(row));
    } else if (word == "tail") {
        found.tails.previous.push_back(point(row, 1));
        found.tails.current.push_back(point(row, 4));
    } else {
        throw std::invalid_argument("骨の試験ベクトルに知らない行がある: " + word);
    }
}

void record(BoneStep &step, const Row &row) {
    const std::string &word = row.front();
    if (word == "driver") {
        step.frame.driver = rigid(row);
    } else if (word == "center") {
        step.frame.center = rigid(row);
    } else if (word == "sphere") {
        step.frame.colliders.push_back({.head = point(row, 1), .tail = point(row, 1), .radius = number(row, 4)});
    } else if (word == "capsule") {
        step.frame.colliders.push_back({.head = point(row, 1), .tail = point(row, 4), .radius = number(row, 7)});
    } else if (word == "expect_rotation") {
        step.expect.rotations.push_back(turn(row, 1));
    } else if (word == "expect_position") {
        step.expect.positions.push_back(point(row, 1));
    } else if (word == "expect_tail") {
        step.expect_tail.push_back(point(row, 1));
    } else {
        throw std::invalid_argument("骨の試験ベクトルの刻みに知らない行がある: " + word);
    }
}

}

BoneVector read_bone(std::istream &file) {
    std::string format;
    std::string kind;
    std::getline(file, format);
    std::getline(file, kind);
    if (!file || format != "yurecheck.vectors/1.0.0" || kind != "kind bone") {
        throw std::invalid_argument(
            "骨の試験ベクトルを読めないか、形式が違う。直し方: 物差しから作り直したファイルを渡す");
    }
    BoneVector found{};
    for (std::string line; std::getline(file, line);) {
        const Row row = words(line);
        if (row.front() == "step") {
            found.steps.emplace_back();
        } else if (found.steps.empty()) {
            setup(found, row);
        } else {
            record(found.steps.back(), row);
        }
    }
    return found;
}

BoneVector read_bone(const std::filesystem::path &path) {
    std::ifstream file(path);
    return read_bone(file);
}

}
