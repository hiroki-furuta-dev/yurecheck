#pragma once

#include "yurecheck/coordinates.hpp"
#include "yurecheck/job.hpp"

#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace yurecheck::fakes {

using Change = std::pair<std::string_view, std::string_view>;

[[nodiscard]] std::vector<Vec3> rest_points();
[[nodiscard]] std::string changed(const std::vector<std::string> &lines, const std::vector<Change> &changes);
[[nodiscard]] Job parsed(const std::string &text);
[[nodiscard]] std::string refusal(const std::string &text);
[[nodiscard]] std::string cells(const std::vector<double> &values);

}
