#include "yurecheck/runner.hpp"

#include "yurecheck/bone.hpp"
#include "yurecheck/coordinates.hpp"
#include "yurecheck/job.hpp"
#include "yurecheck/json.hpp"
#include "yurecheck/pose.hpp"
#include "yurecheck/rig.hpp"
#include "yurecheck/sha256.hpp"
#include "yurecheck/summary.hpp"
#include "yurecheck/trace.hpp"

#include <cstddef>
#include <cstdint>
#include <map>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace yurecheck {

namespace {

using json::Member;
using json::Value;

struct Gathered {
    std::vector<double> primary;
    std::vector<double> final;
    std::vector<float> positions;
    std::vector<float> rotations;
    std::map<std::string, std::vector<float>> checks;
    std::vector<Value> ticks;
};

template <typename Item> void extend(std::vector<Item> &target, const std::vector<Item> &added) {
    target.insert(target.end(), added.begin(), added.end());
}

void add_point(std::vector<float> &target, const Vec3 &point) {
    for (const double value : {point.x, point.y, point.z}) {
        target.push_back(static_cast<float>(value));
    }
}

std::vector<double> affines(const Rig &rig) {
    std::vector<double> found;
    for (std::size_t bone = 0; bone < rig.count(); ++bone) {
        const Affine rows = affine(from_unreal(rig.local(bone)));
        found.insert(found.end(), rows.begin(), rows.end());
    }
    return found;
}

void add_world(Gathered &found, const Rig &rig) {
    for (std::size_t bone = 0; bone < rig.count(); ++bone) {
        const Rigid world = from_unreal(rig.world(bone));
        add_point(found.positions, world.position);
        for (const double value : {world.rotation.x, world.rotation.y, world.rotation.z, world.rotation.w}) {
            found.rotations.push_back(static_cast<float>(value));
        }
    }
}

std::vector<float> flat(const std::vector<Vec3> &points) {
    std::vector<float> found;
    for (const Vec3 &point : converted(unreal_to_canonical(), points)) {
        add_point(found, point);
    }
    return found;
}

Value row(std::int64_t index, const JobTick &tick, const std::string &primary, double dt,
          const std::vector<Value> &inner) {
    return Value::table({
        {.key = "tick", .value = Value::integer(index)},
        {.key = "primary_sample", .value = Value::integer(index)},
        {.key = "primary_sha256", .value = Value::text(primary)},
        {.key = "outer_dt", .value = Value::number(dt)},
        {.key = "inner_dts", .value = Value::list(inner)},
        {.key = "inner_missing_reason", .value = Value::null()},
        {.key = "solver_update", .value = Value::integer(index)},
        {.key = "skipped", .value = Value::truth(false)},
        {.key = "interpolated", .value = Value::truth(false)},
        {.key = "discarded", .value = Value::truth(false)},
        {.key = "transform_committed", .value = Value::truth(true)},
        {.key = "render_submitted", .value = Value::truth(false)},
        {.key = "readback_source_tick", .value = Value::null()},
        {.key = "readback_complete", .value = Value::truth(true)},
        {.key = "lod", .value = Value::integer(0)},
        {.key = "reset", .value = Value::truth(tick.reset || index == 0)},
        {.key = "teleport", .value = Value::truth(tick.teleport)},
    });
}

void prepare(const JobTick &tick, bool reset, Rig &rig, SpringTool *tool) {
    for (const BonePose &pose : tick.poses) {
        rig.place(pose.bone, to_unreal(pose.local));
    }
    if (tool == nullptr) {
        return;
    }
    if (reset) {
        tool->reset();
    }
    for (const ChainJoint &knob : tick.knobs) {
        tool->adjust(knob.bone, knob.joint);
    }
}

void advance(Gathered &found, const Job &job, const JobTick &tick, Rig &rig, SpringTool *tool) {
    const std::size_t index = found.ticks.size();
    prepare(tick, tick.reset || index == 0, rig, tool);
    const std::vector<double> before = affines(rig);
    std::vector<Value> inner;
    if (tool != nullptr) {
        inner.push_back(Value::number(tool->advance(tick_length(job))));
    }
    extend(found.primary, before);
    extend(found.final, affines(rig));
    add_world(found, rig);
    if (tick.check) {
        for (const JobMesh &mesh : job.meshes) {
            found.checks.emplace("check/" + mesh.kind + "/" + std::to_string(index), flat(rig.vertices(mesh.name)));
        }
    }
    const std::string primary = sha256(trace::block({before.size()}, before).data);
    found.ticks.push_back(row(static_cast<std::int64_t>(index), tick, primary, tick_length(job), inner));
}

std::vector<Member> header(const Job &job, const Sections &received) {
    Sections joined = job.sections;
    for (const auto &[name, members] : received) {
        extend(joined[name], members);
    }
    std::vector<Member> found = {{.key = "schema", .value = Value::text("yurecheck.trace/1.0.0")}};
    for (const auto &[name, members] : joined) {
        found.push_back({.key = name, .value = Value::table(members)});
    }
    return found;
}

trace::Recording finished(const Job &job, const Gathered &found, std::vector<Member> head) {
    const std::size_t frames = job.ticks.size();
    const std::size_t bones = job.bones.size();
    const std::vector<double> dt(frames, tick_length(job));
    std::map<std::string, trace::Block> arrays = {
        {"dt", trace::block({frames}, dt)},
        {"frame_tags", trace::block({frames}, std::vector<std::uint8_t>(frames))},
        {"bones/primary", trace::block({frames, bones, 3, 4}, found.primary)},
        {"bones/final", trace::block({frames, bones, 3, 4}, found.final)},
        {"bones/pos", trace::block({frames, bones, 3}, found.positions)},
        {"bones/rot", trace::block({frames, bones, 4}, found.rotations)},
    };
    Measured measured{.frames = frames, .bones = bones, .positions = found.positions, .doubles = dt, .singles = {}};
    extend(measured.doubles, found.primary);
    extend(measured.doubles, found.final);
    extend(measured.singles, found.positions);
    extend(measured.singles, found.rotations);
    for (const auto &[name, points] : found.checks) {
        arrays.emplace(name, trace::block({points.size() / 3, 3}, points));
        extend(measured.singles, points);
    }
    return {
        .header = std::move(head),
        .arrays = arrays,
        .ticks = found.ticks,
        .events = {},
        .summary = summarize(measured),
    };
}

}

trace::Recording run_job(const Job &job, Rig &rig, SpringTool *tool, const Sections &received) {
    if (rig.count() != job.bones.size()) {
        throw std::invalid_argument("骨の数が仕事と違う。直し方: 仕事の骨の一覧と同じ順で骨を渡す");
    }
    if ((tool == nullptr) != (job.tool == "off")) {
        throw std::invalid_argument("道具の有無が仕事と違う。直し方: 仕事の tool の行のとおりに道具を渡す");
    }
    const std::vector<Member> head = header(job, received);
    Gathered found;
    for (const JobTick &tick : job.ticks) {
        advance(found, job, tick, rig, tool);
    }
    return finished(job, found, head);
}

}
