#include "fake_rig.hpp"
#include "job_file.hpp"
#include "vec.hpp"
#include "writer_vector_file.hpp"
#include "yurecheck/bone.hpp"
#include "yurecheck/coordinates.hpp"
#include "yurecheck/job.hpp"
#include "yurecheck/pose.hpp"
#include "yurecheck/reference.hpp"
#include "yurecheck/reference_tool.hpp"
#include "yurecheck/runner.hpp"
#include "yurecheck/trace.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <span>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace {

using yurecheck::Affine;
using yurecheck::ChainJoint;
using yurecheck::Job;
using yurecheck::Joint;
using yurecheck::Quat;
using yurecheck::ReferenceTool;
using yurecheck::Rigid;
using yurecheck::Vec3;
using yurecheck::fakes::FakeRig;
using yurecheck::fakes::rest_points;
using Path = std::filesystem::path;

constexpr double tolerance = 1e-12;
constexpr Quat still = {.x = 0.0, .y = 0.0, .z = 0.0, .w = 1.0};
constexpr Quat tilted = {.x = 0.1, .y = -0.5, .z = 0.7, .w = 0.5};
constexpr std::size_t KNOB_TICK = 5;
constexpr std::size_t RESET_TICK = 9;

Joint joint(const Vec3 &translation, double stiffness) {
    return {
        .translation = translation,
        .rotation = still,
        .hit_radius = 0.02,
        .stiffness = stiffness,
        .gravity_power = 0.5,
        .gravity_dir = {.x = 0.0, .y = -1.0, .z = 0.0},
        .drag_force = 0.4,
    };
}

std::vector<ChainJoint> chain() {
    return {
        {.bone = 1, .joint = joint({.x = 0.1, .y = 0.3, .z = -0.2}, 1.5)},
        {.bone = 2, .joint = joint({.x = 0.05, .y = -0.2, .z = 0.1}, 1.0)},
        {.bone = 3, .joint = joint({.x = 0.0, .y = -0.15, .z = 0.05}, 0.5)},
    };
}

Rigid root(std::size_t index) {
    const auto place = static_cast<double>(index);
    return {.position = {.x = 0.03 * place, .y = 1.0, .z = -0.01 * place * place}, .rotation = tilted};
}

Job swinging() {
    Job job;
    job.tool = "reference";
    job.dt_numerator = 1;
    job.dt_denominator = 60;
    job.bones = {
        {.name = "a", .parent = -1},
        {.name = "b", .parent = 0},
        {.name = "c", .parent = 1},
        {.name = "d", .parent = 2},
    };
    job.chain = chain();
    for (std::size_t index = 0; index < 12; ++index) {
        job.ticks.push_back({
            .reset = index == RESET_TICK,
            .teleport = false,
            .check = false,
            .poses = {{.bone = 0, .local = root(index)}},
            .knobs = {},
        });
    }
    return job;
}

std::vector<Joint> joints(const std::vector<ChainJoint> &found) {
    std::vector<Joint> kept;
    kept.reserve(found.size());
    for (const ChainJoint &one : found) {
        kept.push_back(one.joint);
    }
    return kept;
}

std::vector<yurecheck::Pose> solved(const Job &job) {
    std::vector<Joint> links = joints(job.chain);
    yurecheck::Tails tails;
    std::vector<yurecheck::Pose> found;
    for (const yurecheck::JobTick &tick : job.ticks) {
        const yurecheck::BoneFrame frame = {
            .driver = tick.poses.front().local,
            .center = {.position = {.x = 0.0, .y = 0.0, .z = 0.0}, .rotation = still},
            .colliders = {},
        };
        if (tick.reset || found.empty()) {
            tails = yurecheck::start(links, frame);
        }
        for (const ChainJoint &knob : tick.knobs) {
            links.at(knob.bone - 1) = knob.joint;
        }
        const yurecheck::BoneResult moved = yurecheck::step(links, tails, frame, tick_length(job));
        tails = moved.tails;
        found.push_back(moved.pose);
    }
    return found;
}

yurecheck::trace::Block doubles(const std::vector<yurecheck::Pose> &poses, const Job &job, std::size_t frame) {
    std::vector<double> cells;
    for (std::size_t index = 0; index < job.chain.size(); ++index) {
        const Rigid local = {
            .position = job.chain.at(index).joint.translation,
            .rotation = poses.at(frame).rotations.at(index),
        };
        const Affine rows = yurecheck::affine(yurecheck::from_unreal(yurecheck::to_unreal(local)));
        cells.insert(cells.end(), rows.begin(), rows.end());
    }
    return yurecheck::trace::block({cells.size()}, cells);
}

std::string chain_rows(const yurecheck::trace::Recording &found, const std::string &name, std::size_t frame) {
    constexpr std::size_t row = std::size_t{12} * 8;
    return found.arrays.at(name).data.substr(((frame * 4) + 1) * row, 3 * row);
}

yurecheck::trace::Recording recorded(const Job &job) {
    FakeRig rig(job.bones, rest_points());
    ReferenceTool tool(rig, job);
    return yurecheck::run_job(job, rig, &tool, {});
}

bool follows_solver(const Job &job) {
    const yurecheck::trace::Recording found = recorded(job);
    const std::vector<yurecheck::Pose> poses = solved(job);
    for (std::size_t frame = 0; frame < job.ticks.size(); ++frame) {
        if (chain_rows(found, "bones/final", frame) != doubles(poses, job, frame).data) {
            return false;
        }
    }
    return true;
}

bool matches_solver(const Path &path) {
    const Job job = swinging();
    const std::vector<yurecheck::Pose> poses = solved(job);
    return !path.empty() && follows_solver(job) && poses.at(8).rotations != poses.at(10).rotations &&
           recorded(job).ticks.at(3).line().find("\"inner_dts\":[0.016666666666666666]") != std::string::npos;
}

bool world_positions(const Path &path) {
    const Job job = swinging();
    FakeRig rig(job.bones, rest_points());
    ReferenceTool tool(rig, job);
    static_cast<void>(yurecheck::run_job(job, rig, &tool, {}));
    const yurecheck::Pose last = solved(job).back();
    for (std::size_t index = 0; index < job.chain.size(); ++index) {
        const Vec3 found = yurecheck::from_unreal(rig.world(index + 1)).position;
        if (yurecheck::vec::length(yurecheck::vec::sub(found, last.positions.at(index))) > tolerance) {
            return false;
        }
    }
    return !path.empty() && last.positions.size() == 3;
}

bool reset_restores_rest(const Path &path) {
    const Job job = swinging();
    const yurecheck::trace::Recording found = recorded(job);
    const yurecheck::Pose rest = {.rotations = {still, still, still}, .positions = {}};
    const std::string expected = doubles({rest}, job, 0).data;
    return !path.empty() && chain_rows(found, "bones/primary", 0) == expected &&
           chain_rows(found, "bones/primary", RESET_TICK) == expected &&
           chain_rows(found, "bones/primary", RESET_TICK - 1) != expected &&
           chain_rows(found, "bones/primary", 4) == chain_rows(found, "bones/final", 3);
}

bool knob_same_tick(const Path &path) {
    const Job plain = swinging();
    Job turned = plain;
    Joint heavy = turned.chain.at(1).joint;
    heavy.stiffness = 40.0;
    turned.ticks.at(KNOB_TICK).knobs = {{.bone = 2, .joint = heavy}};
    const yurecheck::trace::Recording before = recorded(plain);
    const yurecheck::trace::Recording after = recorded(turned);
    return !path.empty() && follows_solver(turned) &&
           chain_rows(before, "bones/final", KNOB_TICK - 1) == chain_rows(after, "bones/final", KNOB_TICK - 1) &&
           chain_rows(before, "bones/primary", KNOB_TICK) == chain_rows(after, "bones/primary", KNOB_TICK) &&
           chain_rows(before, "bones/final", KNOB_TICK) != chain_rows(after, "bones/final", KNOB_TICK);
}

bool from_file(const Path &path) {
    const yurecheck::vectors::JobVector vector = yurecheck::vectors::read_job(path);
    const std::string line =
        "tool reference\njoint 1" + yurecheck::fakes::cells({0.5, 0.25, 0.125, 0, 0, 0, 1, 0, 1, 0, 0, -1, 0, 0.5});
    const Job job = yurecheck::fakes::parsed(yurecheck::fakes::changed(vector.lines, {{"tool off", line}}));
    FakeRig rig(job.bones, rest_points());
    ReferenceTool tool(rig, job);
    const yurecheck::trace::Files files = yurecheck::trace::files(yurecheck::run_job(job, rig, &tool, vector.received));
    return files.at("bones/primary.npy") == vector.expect.at("bones/primary.npy") &&
           files.at("bones/final.npy") == vector.expect.at("bones/final.npy") &&
           files.at("engine_summary.json") == vector.expect.at("engine_summary.json") &&
           files.at("tick.jsonl") != vector.expect.at("tick.jsonl");
}

template <typename Error, typename Action> std::string complaint(const Action &action) {
    try {
        action();
    } catch (const Error &error) {
        return error.what();
    }
    return {};
}

bool refuses_misuse(const Path &path) {
    Job job = swinging();
    FakeRig rig(job.bones, rest_points());
    ReferenceTool tool(rig, job);
    Joint longer = job.chain.at(0).joint;
    longer.translation.x += 1.0;
    const std::string stray = complaint<std::invalid_argument>([&] { tool.adjust(0, job.chain.at(0).joint); });
    const std::string shape = complaint<std::runtime_error>([&] { tool.adjust(1, longer); });
    job.chain.front().bone = 0;
    const std::string rootless = complaint<std::invalid_argument>([&] { const ReferenceTool made(rig, job); });
    job.chain.clear();
    const std::string empty = complaint<std::invalid_argument>([&] { const ReferenceTool made(rig, job); });
    return !path.empty() && stray.starts_with("つまみの骨 0 が鎖に無い") &&
           shape.starts_with("参照の DLL が 1 を返した") && rootless.starts_with("鎖の根元の骨に親が無い") &&
           empty.starts_with("関節が無い") && rig.placed().empty();
}

bool explains_status(const Path &path) {
    const auto said = [](std::int32_t status) {
        return complaint<std::runtime_error>([status] { yurecheck::confirm_reference(status); });
    };
    return !path.empty() && said(YRC_OK).empty() &&
           said(YRC_INVALID_ARGUMENT).starts_with("参照の DLL が 1 を返した。引数が合わない") &&
           said(YRC_ABI_MISMATCH).starts_with("参照の DLL が 2 を返した。ABI の版が違う。直し方: 版 1 の") &&
           said(YRC_INTERNAL_ERROR).starts_with("参照の DLL が 3 を返した。DLL の中で失敗した");
}

using Case = std::pair<std::string_view, bool (*)(const Path &)>;

constexpr std::array<Case, 7> cases = {
    Case{"matches_solver", matches_solver},
    Case{"world_positions", world_positions},
    Case{"reset_restores_rest", reset_restores_rest},
    Case{"knob_same_tick", knob_same_tick},
    Case{"from_file", from_file},
    Case{"refuses_misuse", refuses_misuse},
    Case{"explains_status", explains_status},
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
