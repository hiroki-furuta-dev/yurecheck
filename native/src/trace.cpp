#include "yurecheck/trace.hpp"

#include "yurecheck/json.hpp"
#include "yurecheck/sha256.hpp"

#include <bit>
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <ios>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

namespace yurecheck::trace {

namespace {

using json::Member;
using json::Value;

constexpr std::string_view MAGIC("\x93NUMPY\x01\x00", 8);
constexpr std::size_t PREFIX = 10;
constexpr std::size_t ALIGN = 64;

template <typename Bits> void append(std::string &data, Bits bits) {
    for (std::size_t place = 0; place < sizeof(Bits); ++place) {
        data += static_cast<char>((static_cast<std::uint64_t>(bits) >> (place * 8)) & 0xFFU);
    }
}

template <typename Bits, typename Item>
Block packed(const std::string &descr, const Shape &shape, const std::vector<Item> &values) {
    std::uint64_t count = 1;
    for (const std::uint64_t size : shape) {
        count *= size;
    }
    if (shape.empty() || count != values.size()) {
        throw std::invalid_argument("配列の形と値の数が合わない。直し方: 1次元以上の形で、各次元の積を値の数にする");
    }
    Block found{.descr = descr, .shape = shape, .data = {}};
    for (const Item value : values) {
        append(found.data, std::bit_cast<Bits>(value));
    }
    return found;
}

std::string shape_text(const Shape &shape) {
    std::string written;
    for (const std::uint64_t size : shape) {
        written += (written.empty() ? "" : ", ") + std::to_string(size);
    }
    return shape.size() == 1 ? written + "," : written;
}

Value whole(std::uint64_t value) { return Value::integer(static_cast<std::int64_t>(value)); }

Value listed(const std::string &path, const Block &block, const std::string &data) {
    std::vector<Value> sizes;
    for (const std::uint64_t size : block.shape) {
        sizes.push_back(whole(size));
    }
    const Value chunk = Value::table({
        {.key = "path", .value = Value::text(path)},
        {.key = "first_row", .value = whole(0)},
        {.key = "rows", .value = whole(block.shape.front())},
        {.key = "sha256", .value = Value::text(sha256(data))},
    });
    return Value::table({
        {.key = "dtype", .value = Value::text(block.descr)},
        {.key = "shape", .value = Value::list(sizes)},
        {.key = "chunks", .value = Value::list(std::vector<Value>{chunk})},
    });
}

Value recorded(const std::string &data) {
    return Value::table({
        {.key = "sha256", .value = Value::text(sha256(data))},
        {.key = "bytes", .value = whole(data.size())},
    });
}

std::string lines(const std::vector<Value> &rows) {
    std::string written;
    for (const Value &row : rows) {
        written += row.line();
    }
    return written;
}

}

Block block(const Shape &shape, const std::vector<double> &values) {
    return packed<std::uint64_t>("<f8", shape, values);
}

Block block(const Shape &shape, const std::vector<float> &values) {
    return packed<std::uint32_t>("<f4", shape, values);
}

Block block(const Shape &shape, const std::vector<std::uint8_t> &values) {
    return packed<std::uint8_t>("|u1", shape, values);
}

std::string npy(const Block &block) {
    std::string header =
        "{'descr': '" + block.descr + "', 'fortran_order': False, 'shape': (" + shape_text(block.shape) + "), }";
    while ((PREFIX + header.size() + 1) % ALIGN != 0) {
        header += ' ';
    }
    header += '\n';
    std::string written(MAGIC);
    append(written, static_cast<std::uint16_t>(header.size()));
    return written + header + block.data;
}

Files files(const Recording &recording) {
    Files found = {
        {"tick.jsonl", lines(recording.ticks)},
        {"events.jsonl", lines(recording.events)},
        {"engine_summary.json", recording.summary.line()},
    };
    std::vector<Member> side;
    for (const auto &[name, data] : found) {
        side.push_back({.key = name, .value = recorded(data)});
    }
    std::vector<Member> arrays;
    for (const auto &[name, block] : recording.arrays) {
        const std::string path = name + ".npy";
        const std::string data = npy(block);
        arrays.push_back({.key = name, .value = listed(path, block, data)});
        found.emplace(path, data);
    }
    std::vector<Member> members = recording.header;
    members.push_back({.key = "arrays", .value = Value::table(arrays)});
    members.push_back({.key = "files", .value = Value::table(side)});
    found.emplace("manifest.json", Value::table(members).line());
    return found;
}

void write(const std::filesystem::path &directory, const Recording &recording) { write(directory, files(recording)); }

void write(const std::filesystem::path &directory, const Files &files) {
    for (const auto &[name, data] : files) {
        const std::filesystem::path path = directory / name;
        std::filesystem::create_directories(path.parent_path());
        std::ofstream file(path, std::ios::binary | std::ios::trunc);
        file << data;
        file.close();
        if (!file) {
            throw std::runtime_error("軌跡を書けない: " + name + "。直し方: 書き先のフォルダの空きと権限を確かめる");
        }
    }
}

}
