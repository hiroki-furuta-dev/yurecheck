#include "vector_file.hpp"

#include "yurecheck/coordinates.hpp"
#include "yurecheck/ribbon.hpp"

#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <istream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

namespace yurecheck::vectors {

namespace {

std::vector<std::string> words(const std::string &line) {
    std::istringstream stream(line);
    std::vector<std::string> found;
    for (std::string word; stream >> word;) {
        found.push_back(word);
    }
    if (found.empty()) {
        throw std::invalid_argument("試験ベクトルに空の行がある。直し方: 物差しから作り直したファイルを渡す");
    }
    return found;
}

double number(const std::vector<std::string> &row, std::size_t place) { return std::stod(row.at(place)); }

std::uint32_t whole(const std::vector<std::string> &row, std::size_t place) {
    return static_cast<std::uint32_t>(std::stoul(row.at(place)));
}

Vec3 point(const std::vector<std::string> &row, std::size_t place) {
    return {.x = number(row, place), .y = number(row, place + 1), .z = number(row, place + 2)};
}

void setup(RibbonVector &found, const std::vector<std::string> &row) {
    const std::string &word = row.front();
    if (word == "dt") {
        found.dt = number(row, 1);
    } else if (word == "gravity") {
        found.cloth.gravity = point(row, 1);
    } else if (word == "iterations") {
        found.cloth.iterations = whole(row, 1);
    } else if (word == "inverse_mass") {
        for (std::size_t place = 1; place < row.size(); ++place) {
            found.cloth.inverse_mass.push_back(number(row, place));
        }
    } else if (word == "constraint") {
        found.cloth.constraints.push_back(
            {.first = whole(row, 1), .second = whole(row, 2), .rest = number(row, 3), .compliance = number(row, 4)});
    } else if (word == "sphere") {
        found.spheres.push_back({.center = point(row, 1), .radius = number(row, 4)});
    } else if (word == "position") {
        found.start.push_back(point(row, 1));
    } else {
        throw std::invalid_argument("試験ベクトルに知らない行がある: " + word);
    }
}

void record(RibbonVector &found, const std::vector<std::string> &row) {
    const std::string &word = row.front();
    if (word == "step") {
        found.frames.emplace_back();
    } else if (word == "pin" && !found.frames.empty()) {
        found.frames.back().pins.push_back({.index = whole(row, 1), .position = point(row, 2)});
    } else if (word == "expect" && !found.frames.empty()) {
        found.frames.back().expect.push_back(point(row, 1));
    } else {
        setup(found, row);
    }
}

}

RibbonVector read_ribbon(std::istream &file) {
    std::string format;
    std::string kind;
    std::getline(file, format);
    std::getline(file, kind);
    if (!file || format != "yurecheck.vectors/1.0.0" || kind != "kind ribbon") {
        throw std::invalid_argument("試験ベクトルを読めないか、形式が違う。直し方: 物差しから作り直したファイルを渡す");
    }
    RibbonVector found{};
    for (std::string line; std::getline(file, line);) {
        record(found, words(line));
    }
    return found;
}

RibbonVector read_ribbon(const std::filesystem::path &path) {
    std::ifstream file(path);
    return read_ribbon(file);
}

}
