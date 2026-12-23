#include "writer_vector_file.hpp"
#include "yurecheck/json.hpp"
#include "yurecheck/sha256.hpp"
#include "yurecheck/trace.hpp"

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <format>
#include <fstream>
#include <ios>
#include <iterator>
#include <limits>
#include <random>
#include <span>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace {

using yurecheck::json::Value;
using yurecheck::vectors::DigestCase;
using yurecheck::vectors::JsonCase;
using yurecheck::vectors::TraceVector;

std::filesystem::path fresh_directory() {
    std::random_device source;
    return std::filesystem::temp_directory_path() / std::format("yurecheck_{:08x}{:08x}", source(), source());
}

template <typename Action> bool refuses(const Action &action) {
    try {
        action();
    } catch (const std::invalid_argument &) {
        return true;
    }
    return false;
}

bool json_matches(const std::filesystem::path &path) {
    const std::vector<JsonCase> cases = yurecheck::vectors::read_json(path);
    return cases.size() >= 19 &&
           std::ranges::all_of(cases, [](const JsonCase &found) { return found.value.line() == found.expect; });
}

bool digests_match(const std::filesystem::path &path) {
    const std::vector<DigestCase> cases = yurecheck::vectors::read_digests(path);
    return cases.size() == 11 && std::ranges::all_of(cases, [](const DigestCase &found) {
               return yurecheck::sha256(found.data) == found.expect;
           });
}

bool trace_matches(const std::filesystem::path &path) {
    const TraceVector found = yurecheck::vectors::read_trace(path);
    return found.expect.size() == 10 && yurecheck::trace::files(found.recording) == found.expect;
}

bool detects_mismatch(const std::filesystem::path &path) {
    TraceVector found = yurecheck::vectors::read_trace(path);
    std::string &data = found.recording.arrays.at("bones/pos").data;
    data.back() = data.back() == '\0' ? '\1' : '\0';
    const yurecheck::trace::Files written = yurecheck::trace::files(found.recording);
    return written.at("bones/pos.npy") != found.expect.at("bones/pos.npy") &&
           written.at("manifest.json") != found.expect.at("manifest.json") &&
           written.at("bones/rot.npy") == found.expect.at("bones/rot.npy");
}

bool writes_files(const std::filesystem::path &path) {
    const TraceVector found = yurecheck::vectors::read_trace(path);
    const std::filesystem::path directory = fresh_directory();
    yurecheck::trace::write(directory, found.recording);
    yurecheck::trace::Files read;
    for (const auto &entry : std::filesystem::recursive_directory_iterator(directory)) {
        if (entry.is_regular_file()) {
            std::ifstream file(entry.path(), std::ios::binary);
            read[entry.path().lexically_relative(directory).generic_string()] =
                std::string(std::istreambuf_iterator<char>(file), {});
        }
    }
    std::filesystem::remove_all(directory);
    return read == found.expect;
}

bool reports_unwritable(const std::filesystem::path &path) {
    const TraceVector found = yurecheck::vectors::read_trace(path);
    const std::filesystem::path directory = fresh_directory();
    std::filesystem::create_directories(directory / "tick.jsonl");
    try {
        yurecheck::trace::write(directory, found.recording);
    } catch (const std::runtime_error &) {
        return std::filesystem::remove_all(directory) > 0;
    }
    return false;
}

bool refuses_nonfinite(const std::filesystem::path &path) {
    constexpr double infinite = std::numeric_limits<double>::infinity();
    return !path.empty() &&
           refuses([] { static_cast<void>(Value::number(std::numeric_limits<double>::quiet_NaN())); }) &&
           refuses([] { static_cast<void>(Value::number(infinite)); }) &&
           refuses([] { static_cast<void>(Value::number(-infinite)); });
}

bool refuses_repeated_key(const std::filesystem::path &path) {
    TraceVector found = yurecheck::vectors::read_trace(path);
    found.recording.header.push_back({.key = "arrays", .value = Value::null()});
    return refuses([&found] { static_cast<void>(yurecheck::trace::files(found.recording)); });
}

bool refuses_wrong_shape(const std::filesystem::path &path) {
    const std::vector<double> six(6);
    const std::vector<std::uint8_t> one(1);
    return !path.empty() && refuses([&six] { static_cast<void>(yurecheck::trace::block({2, 2}, six)); }) &&
           refuses([&one] { static_cast<void>(yurecheck::trace::block({}, one)); }) &&
           yurecheck::trace::block({2, 3}, six).data.size() == 48;
}

using Case = std::pair<std::string_view, bool (*)(const std::filesystem::path &)>;

constexpr std::array<Case, 9> cases = {
    Case{"json_matches", json_matches},
    Case{"digests_match", digests_match},
    Case{"trace_matches", trace_matches},
    Case{"detects_mismatch", detects_mismatch},
    Case{"writes_files", writes_files},
    Case{"reports_unwritable", reports_unwritable},
    Case{"refuses_nonfinite", refuses_nonfinite},
    Case{"refuses_repeated_key", refuses_repeated_key},
    Case{"refuses_wrong_shape", refuses_wrong_shape},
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
