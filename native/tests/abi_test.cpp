#include "yurecheck/reference.hpp"

#include <array>
#include <cstddef>
#include <cstring>
#include <fstream>
#include <map>
#include <span>
#include <sstream>
#include <string>
#include <vector>

namespace {

struct Sample {
    std::map<std::string, double> values;
    std::vector<std::byte> bytes;
};

template <typename Item> std::vector<std::byte> copied(const Item &item) {
    std::vector<std::byte> found(sizeof(Item));
    std::memcpy(found.data(), &item, sizeof(Item));
    return found;
}

std::map<std::string, Sample> samples() {
    const yrc_rigid rigid = {
        .position = {.x = 1, .y = 2, .z = 3},
        .rotation = {.x = 4, .y = 5, .z = 6, .w = 7},
    };
    const yrc_joint joint = {
        .translation = {.x = 1, .y = 2, .z = 3},
        .rotation = {.x = 4, .y = 5, .z = 6, .w = 7},
        .hit_radius = 8,
        .stiffness = 9,
        .gravity_power = 10,
        .gravity_dir = {.x = 11, .y = 12, .z = 13},
        .drag_force = 14,
    };
    const yrc_frame frame = {
        .driver = rigid,
        .center = {.position = {.x = 8, .y = 9, .z = 10}, .rotation = {.x = 11, .y = 12, .z = 13, .w = 14}},
    };
    const yrc_capsule capsule = {
        .head = {.x = 1, .y = 2, .z = 3},
        .tail = {.x = 4, .y = 5, .z = 6},
        .radius = 7,
    };
    const std::map<std::string, double> turned = {
        {"position.x", 1}, {"position.y", 2}, {"position.z", 3}, {"rotation.x", 4},
        {"rotation.y", 5}, {"rotation.z", 6}, {"rotation.w", 7},
    };
    std::map<std::string, double> framed;
    for (const auto &[path, value] : turned) {
        framed["driver." + path] = value;
        framed["center." + path] = value + 7;
    }
    const std::map<std::string, double> jointed = {
        {"translation.x", 1},  {"translation.y", 2},  {"translation.z", 3},  {"rotation.x", 4},  {"rotation.y", 5},
        {"rotation.z", 6},     {"rotation.w", 7},     {"hit_radius", 8},     {"stiffness", 9},   {"gravity_power", 10},
        {"gravity_dir.x", 11}, {"gravity_dir.y", 12}, {"gravity_dir.z", 13}, {"drag_force", 14},
    };
    const std::map<std::string, double> capped = {
        {"head.x", 1}, {"head.y", 2}, {"head.z", 3}, {"tail.x", 4}, {"tail.y", 5}, {"tail.z", 6}, {"radius", 7},
    };
    std::map<std::string, Sample> found;
    found["yrc_rigid"] = {.values = turned, .bytes = copied(rigid)};
    found["yrc_joint"] = {.values = jointed, .bytes = copied(joint)};
    found["yrc_frame"] = {.values = framed, .bytes = copied(frame)};
    found["yrc_capsule"] = {.values = capped, .bytes = copied(capsule)};
    return found;
}

double read(const Sample &sample, std::size_t offset) {
    std::array<std::byte, sizeof(double)> part{};
    for (std::size_t place = 0; place < part.size(); ++place) {
        part.at(place) = sample.bytes.at(offset + place);
    }
    double found{};
    std::memcpy(&found, part.data(), sizeof(double));
    return found;
}

std::size_t mismatches(const std::string &path, std::size_t moved) {
    const std::map<std::string, Sample> known = samples();
    std::ifstream file(path);
    std::string line;
    std::getline(file, line);
    std::getline(file, line);
    std::size_t wrong = line == "kind abi" ? 0 : 1;
    std::size_t fields = 0;
    std::string current;
    while (std::getline(file, line)) {
        std::istringstream row(line);
        std::string word;
        std::string name;
        std::size_t place{};
        row >> word >> name >> place;
        if (word == "struct") {
            current = name;
            wrong += known.at(name).bytes.size() == place ? 0 : 1;
        } else {
            ++fields;
            const Sample &sample = known.at(current);
            const std::size_t offset = (place + moved) % sample.bytes.size();
            wrong += read(sample, offset) == sample.values.at(name) ? 0 : 1;
        }
    }
    return fields == 42 ? wrong : wrong + 1;
}

}

int main(int argc, char **argv) {
    const std::span<char *> arguments(argv, static_cast<std::size_t>(argc));
    const std::vector<std::string> words(arguments.begin(), arguments.end());
    if (words.size() == 2) {
        return mismatches(words.at(1), 0) == 0 ? 0 : 1;
    }
    return mismatches(words.at(1), sizeof(double)) == 42 ? 0 : 1;
}
