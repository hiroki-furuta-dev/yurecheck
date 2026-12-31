#pragma once

#include "yurecheck/json.hpp"

#include <cstdint>
#include <filesystem>
#include <map>
#include <string>
#include <vector>

namespace yurecheck::trace {

using Shape = std::vector<std::uint64_t>;
using Files = std::map<std::string, std::string>;

struct Block {
    std::string descr;
    Shape shape;
    std::string data;
};

struct Recording {
    std::vector<json::Member> header;
    std::map<std::string, Block> arrays;
    std::vector<json::Value> ticks;
    std::vector<json::Value> events;
    json::Value summary;
};

[[nodiscard]] Block block(const Shape &shape, const std::vector<double> &values);
[[nodiscard]] Block block(const Shape &shape, const std::vector<float> &values);
[[nodiscard]] Block block(const Shape &shape, const std::vector<std::uint8_t> &values);
[[nodiscard]] std::string npy(const Block &block);
[[nodiscard]] Files files(const Recording &recording);
void write(const std::filesystem::path &directory, const Recording &recording);
void write(const std::filesystem::path &directory, const Files &files);

}
