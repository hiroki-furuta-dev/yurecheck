#pragma once

#include "yurecheck/job.hpp"

#include <filesystem>
#include <string>

namespace yurecheck::unreal {

[[nodiscard]] std::string contents(const std::filesystem::path &path);
[[nodiscard]] Sections received(const Job &job);

}
