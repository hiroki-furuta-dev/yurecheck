#include "job_file.hpp"

#include "yurecheck/coordinates.hpp"
#include "yurecheck/job.hpp"

#include <algorithm>
#include <bit>
#include <cstdint>
#include <format>
#include <iterator>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

namespace yurecheck::fakes {

std::vector<Vec3> rest_points() {
    return {
        {.x = 0.25, .y = 1.0, .z = 0.5},
        {.x = 0.5, .y = 0.25, .z = 0.125},
        {.x = 0.125, .y = 0.5, .z = 0.25},
        {.x = 0.375, .y = 0.125, .z = 0.5},
    };
}

std::string changed(const std::vector<std::string> &lines, const std::vector<Change> &changes) {
    std::vector<std::string> kept = lines;
    for (const auto &[before, after] : changes) {
        const auto place = std::ranges::find(kept, before);
        if (place == kept.end()) {
            throw std::logic_error("変える行が試験ベクトルに無い: " + std::string(before));
        }
        *place = after;
    }
    std::string text;
    for (const std::string &line : kept) {
        text += line.empty() ? "" : line + "\n";
    }
    return text;
}

Job parsed(const std::string &text) {
    std::istringstream source(text);
    return parse_job(source);
}

std::string refusal(const std::string &text) {
    try {
        static_cast<void>(parsed(text));
    } catch (const std::invalid_argument &error) {
        return error.what();
    }
    return {};
}

std::string cells(const std::vector<double> &values) {
    std::string text;
    for (const double value : values) {
        std::format_to(std::back_inserter(text), " {:016x}", std::bit_cast<std::uint64_t>(value));
    }
    return text;
}

}
