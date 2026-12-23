#pragma once

#include "yurecheck/json.hpp"
#include "yurecheck/trace.hpp"

#include <filesystem>
#include <string>
#include <vector>

namespace yurecheck::vectors {

struct JsonCase {
    json::Value value;
    std::string expect;
};

struct DigestCase {
    std::string data;
    std::string expect;
};

struct TraceVector {
    trace::Recording recording;
    trace::Files expect;
};

[[nodiscard]] std::vector<JsonCase> read_json(const std::filesystem::path &path);
[[nodiscard]] std::vector<DigestCase> read_digests(const std::filesystem::path &path);
[[nodiscard]] TraceVector read_trace(const std::filesystem::path &path);

}
