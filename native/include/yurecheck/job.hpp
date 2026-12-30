#pragma once

#include "yurecheck/bone.hpp"
#include "yurecheck/json.hpp"

#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <istream>
#include <map>
#include <string>
#include <vector>

namespace yurecheck {

using Sections = std::map<std::string, std::vector<json::Member>>;

struct JobBone {
    std::string name;
    std::int32_t parent;
};

struct ChainJoint {
    std::size_t bone;
    Joint joint;
};

struct BonePose {
    std::size_t bone;
    Rigid local;
};

struct JobMesh {
    std::string kind;
    std::string name;
};

struct JobTick {
    bool reset;
    bool teleport;
    bool check;
    std::vector<BonePose> poses;
    std::vector<ChainJoint> knobs;
};

struct Job {
    Sections sections;
    std::string asset_file;
    std::string asset_sha256;
    std::string tool;
    std::int32_t dt_numerator{};
    std::int32_t dt_denominator{};
    std::vector<JobBone> bones;
    std::vector<ChainJoint> chain;
    std::vector<JobMesh> meshes;
    std::vector<JobTick> ticks;
};

[[nodiscard]] double tick_length(const Job &job);
[[nodiscard]] Job parse_job(std::istream &source);
[[nodiscard]] Job read_job(const std::filesystem::path &path);

}
