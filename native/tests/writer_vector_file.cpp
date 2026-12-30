#include "writer_vector_file.hpp"

#include "yurecheck/json.hpp"
#include "yurecheck/trace.hpp"

#include <bit>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

namespace yurecheck::vectors {

namespace {

using json::Member;
using json::Value;
using Row = std::vector<std::string>;

struct Open {
    bool table;
    std::string key;
    std::vector<Member> members;
};

class Rows {
  public:
    Rows(const std::filesystem::path &path, const std::string &kind) {
        std::ifstream file(path);
        for (std::string line; std::getline(file, line);) {
            std::istringstream stream(line);
            Row row;
            for (std::string word; stream >> word;) {
                row.push_back(word);
            }
            rows_.push_back(row);
        }
        if (next() != Row{"yurecheck.vectors/1.0.0"} || next() != Row{"kind", kind}) {
            throw std::invalid_argument(
                "試験ベクトルを読めないか、形式が違う。直し方: 物差しから作り直したファイルを渡す");
        }
    }

    [[nodiscard]] bool done() const { return place_ >= rows_.size(); }

    Row next() { return done() ? Row{} : rows_.at(place_++); }

  private:
    std::vector<Row> rows_;
    std::size_t place_ = 0;
};

std::string bytes(const std::string &word) {
    std::string found;
    for (std::size_t place = 1; place < word.size(); place += 2) {
        found += static_cast<char>(std::stoi(word.substr(place, 2), nullptr, 16));
    }
    return found;
}

Value scalar(const Row &row) {
    const std::string &word = row.at(0);
    if (word == "null") {
        return Value::null();
    }
    if (word == "true" || word == "false") {
        return Value::truth(word == "true");
    }
    if (word == "integer") {
        return Value::integer(std::stoll(row.at(1)));
    }
    if (word == "number") {
        return Value::number(std::strtod(row.at(1).c_str(), nullptr));
    }
    if (word == "text") {
        return Value::text(bytes(row.at(1)));
    }
    throw std::invalid_argument("試験ベクトルに知らない行がある: " + word);
}

Value closed(const Open &open) {
    if (open.table) {
        return Value::table(open.members);
    }
    std::vector<Value> items;
    items.reserve(open.members.size());
    for (const Member &member : open.members) {
        items.push_back(member.value);
    }
    return Value::list(items);
}

struct Parsed {
    Value value;
    std::vector<Member> members;
};

Parsed parsed(Rows &rows) {
    std::vector<Open> open = {{.table = false, .key = {}, .members = {}}};
    std::vector<Member> last;
    while (open.size() > 1 || open.back().members.empty()) {
        const Row row = rows.next();
        const std::string &word = row.at(0);
        if (word == "table" || word == "list") {
            open.push_back({.table = word == "table", .key = {}, .members = {}});
        } else if (word == "key") {
            open.back().key = bytes(row.at(1));
        } else if (word == "end") {
            const Value value = closed(open.back());
            last = open.back().members;
            open.pop_back();
            open.back().members.push_back({.key = open.back().key, .value = value});
        } else {
            open.back().members.push_back({.key = open.back().key, .value = scalar(row)});
        }
    }
    return {.value = open.back().members.back().value, .members = last};
}

trace::Block block(const Row &shape_row, const Row &bits) {
    trace::Shape shape;
    for (std::size_t place = 3; place < shape_row.size(); ++place) {
        shape.push_back(std::stoull(shape_row.at(place)));
    }
    std::vector<double> doubles;
    std::vector<float> floats;
    std::vector<std::uint8_t> small;
    for (std::size_t place = 1; place < bits.size(); ++place) {
        const std::uint64_t found = std::stoull(bits.at(place), nullptr, 16);
        doubles.push_back(std::bit_cast<double>(found));
        floats.push_back(std::bit_cast<float>(static_cast<std::uint32_t>(found)));
        small.push_back(static_cast<std::uint8_t>(found));
    }
    const std::string &descr = shape_row.at(2);
    if (descr == "<f8") {
        return trace::block(shape, doubles);
    }
    return descr == "<f4" ? trace::block(shape, floats) : trace::block(shape, small);
}

}

std::vector<JsonCase> read_json(const std::filesystem::path &path) {
    Rows rows(path, "json");
    std::vector<JsonCase> found;
    while (rows.next() == Row{"case"}) {
        const Value value = parsed(rows).value;
        found.push_back({.value = value, .expect = bytes(rows.next().at(1))});
    }
    return found;
}

std::vector<DigestCase> read_digests(const std::filesystem::path &path) {
    Rows rows(path, "sha256");
    std::vector<DigestCase> found;
    while (!rows.done()) {
        const std::string data = bytes(rows.next().at(1));
        found.push_back({.data = data, .expect = rows.next().at(1)});
    }
    return found;
}

TraceVector read_trace(const std::filesystem::path &path) {
    Rows rows(path, "trace");
    TraceVector found{
        .recording = {.header = {}, .arrays = {}, .ticks = {}, .events = {}, .summary = Value::null()},
        .expect = {},
    };
    while (!rows.done()) {
        const Row row = rows.next();
        const std::string &word = row.at(0);
        if (word == "header") {
            found.recording.header = parsed(rows).members;
        } else if (word == "array") {
            found.recording.arrays.emplace(row.at(1), block(row, rows.next()));
        } else if (word == "tick") {
            found.recording.ticks.push_back(parsed(rows).value);
        } else if (word == "event") {
            found.recording.events.push_back(parsed(rows).value);
        } else if (word == "summary") {
            found.recording.summary = parsed(rows).value;
        } else if (word == "expect") {
            found.expect.emplace(row.at(1), bytes(row.at(2)));
        } else {
            throw std::invalid_argument("試験ベクトルに知らない行がある: " + word);
        }
    }
    return found;
}

JobVector read_job(const std::filesystem::path &path) {
    Rows rows(path, "job");
    JobVector found;
    while (!rows.done()) {
        const Row row = rows.next();
        const std::string &word = row.at(0);
        if (word == "line") {
            std::string line = row.at(1);
            for (std::size_t place = 2; place < row.size(); ++place) {
                line += " " + row.at(place);
            }
            found.lines.push_back(line);
        } else if (word == "received") {
            found.received.emplace(row.at(1), parsed(rows).members);
        } else if (word == "expect") {
            found.expect.emplace(row.at(1), bytes(row.at(2)));
        } else {
            throw std::invalid_argument("試験ベクトルに知らない行がある: " + word);
        }
    }
    return found;
}

}
