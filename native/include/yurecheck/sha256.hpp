#pragma once

#include <string>
#include <string_view>

namespace yurecheck {

[[nodiscard]] std::string sha256(std::string_view data);

}
