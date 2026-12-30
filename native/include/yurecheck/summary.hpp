#pragma once

#include "yurecheck/json.hpp"

#include <cstddef>
#include <vector>

namespace yurecheck {

struct Measured {
    std::size_t frames;
    std::size_t bones;
    std::vector<float> positions;
    std::vector<double> doubles;
    std::vector<float> singles;
};

[[nodiscard]] json::Value summarize(const Measured &found);

}
