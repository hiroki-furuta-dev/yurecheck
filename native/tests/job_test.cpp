#include "fake_rig.hpp"
#include "job_file.hpp"
#include "writer_vector_file.hpp"
#include "yurecheck/bone.hpp"
#include "yurecheck/coordinates.hpp"
#include "yurecheck/job.hpp"
#include "yurecheck/json.hpp"
#include "yurecheck/rig.hpp"
#include "yurecheck/runner.hpp"
#include "yurecheck/summary.hpp"
#include "yurecheck/trace.hpp"

#include <algorithm>
#include <array>
#include <cstddef>
#include <filesystem>
#include <format>
#include <limits>
#include <numeric>
#include <span>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace {

using yurecheck::Job;
using yurecheck::fakes::Change;
using yurecheck::fakes::FakeRig;
using yurecheck::fakes::parsed;
using yurecheck::fakes::refusal;
using yurecheck::fakes::rest_points;
using yurecheck::vectors::JobVector;
using Path = std::filesystem::path;
using Words = std::vector<std::string>;

constexpr std::size_t NPY_HEAD = 128;
constexpr std::size_t TICK_BYTES = std::size_t{4} * 12 * 8;

class FakeTool final : public yurecheck::SpringTool {
  public:
    explicit FakeTool(yurecheck::Rig &rig) : rig_(&rig) {}

    void reset() override { calls_.emplace_back("reset"); }

    void adjust(std::size_t bone, const yurecheck::Joint &joint) override {
        calls_.push_back(std::format("knob {} {}", bone, joint.stiffness));
    }

    [[nodiscard]] double advance(double dt) override {
        calls_.push_back(std::format("step {}", dt == 1.0 / 60.0));
        rig_->place(1, {
                           .position = {.x = static_cast<double>(calls_.size()), .y = 0.0, .z = 0.0},
                           .rotation = {.x = 0.0, .y = 0.0, .z = 0.0, .w = 1.0},
                       });
        return 0.5;
    }

    [[nodiscard]] const Words &calls() const { return calls_; }

  private:
    yurecheck::Rig *rig_;
    Words calls_;
};

std::string one_to_fourteen() {
    std::vector<double> values(14);
    std::iota(values.begin(), values.end(), 1.0);
    return yurecheck::fakes::cells(values);
}

template <typename Action> std::string complaint(const Action &action) {
    try {
        static_cast<void>(action());
    } catch (const std::invalid_argument &error) {
        return error.what();
    }
    return {};
}

bool golden_matches(const Path &path) {
    const JobVector vector = yurecheck::vectors::read_job(path);
    const Job job = parsed(yurecheck::fakes::changed(vector.lines, {}));
    FakeRig rig(job.bones, rest_points());
    const yurecheck::trace::Files files =
        yurecheck::trace::files(yurecheck::run_job(job, rig, nullptr, vector.received));
    return vector.expect.size() == 10 && files == vector.expect && rig.placed() == std::vector<std::size_t>{0, 0, 3, 0};
}

bool detects_mismatch(const Path &path) {
    const JobVector vector = yurecheck::vectors::read_job(path);
    const Job job = parsed(yurecheck::fakes::changed(vector.lines, {}));
    std::vector<yurecheck::Vec3> moved = rest_points();
    moved.back().x += 0.25;
    FakeRig rig(job.bones, moved);
    const yurecheck::trace::Files files =
        yurecheck::trace::files(yurecheck::run_job(job, rig, nullptr, vector.received));
    return files.at("bones/primary.npy") != vector.expect.at("bones/primary.npy") &&
           files.at("tick.jsonl") != vector.expect.at("tick.jsonl") && files.at("dt.npy") == vector.expect.at("dt.npy");
}

bool reads_fields(const Path &path) {
    const JobVector vector = yurecheck::vectors::read_job(path);
    std::string text = yurecheck::fakes::changed(vector.lines, {});
    const Job job = parsed(text);
    const bool settings = job.asset_file == "素材.vrm" && job.asset_sha256.size() == 64 && job.tool == "off" &&
                          tick_length(job) == 1.0 / 60.0 && job.chain.empty() && job.meshes.empty();
    const bool bones = job.bones.size() == 4 && job.bones.at(0).name == "根" && job.bones.at(0).parent == -1 &&
                       job.bones.at(3).name == "front" && job.bones.at(3).parent == 0;
    const bool ticks = job.ticks.size() == 4 && job.ticks.at(0).poses.empty() && job.ticks.at(1).teleport &&
                       !job.ticks.at(1).reset && !job.ticks.at(1).check && job.ticks.at(2).reset &&
                       job.ticks.at(2).poses.at(1).bone == 3 &&
                       job.ticks.at(2).poses.at(1).local.position == yurecheck::Vec3{.x = 0.375, .y = 0.125, .z = 0.5};
    for (std::size_t place = text.find('\n'); place != std::string::npos; place = text.find('\n', place + 2)) {
        text.insert(place, "\r");
    }
    return settings && bones && ticks && parsed(text).ticks.size() == 4 && parsed(text).tool == "off";
}

bool knows_tools(const Path &path) {
    const auto names = std::to_array<std::string_view>({
        "univrm",
        "kawaii",
        "unity_cloth",
        "magicacloth2_bone",
        "magicacloth2_mesh",
        "anim_dynamics",
        "chaos_cloth",
        "chiffon",
        "physbone",
    });
    const auto unknown = std::to_array<std::string_view>({"chaos", "PhysBone", "magicacloth2", "unity_cloth2"});
    const JobVector vector = yurecheck::vectors::read_job(path);
    const auto given = [&vector](std::string_view name) {
        return yurecheck::fakes::changed(vector.lines, {{"tool off", "tool " + std::string(name)}});
    };
    return std::ranges::all_of(names, [&given](std::string_view name) { return parsed(given(name)).tool == name; }) &&
           std::ranges::all_of(unknown, [&given](std::string_view name) {
               return refusal(given(name)).find("知らない道具: " + std::string(name)) != std::string::npos;
           });
}

bool reads_chain(const Path &path) {
    const JobVector vector = yurecheck::vectors::read_job(path);
    const std::string joint = "tool reference\njoint 2" + one_to_fourteen();
    const Job job = parsed(yurecheck::fakes::changed(vector.lines, {{"tool off", joint}}));
    const yurecheck::Joint &found = job.chain.at(0).joint;
    return job.tool == "reference" && job.chain.size() == 1 && job.chain.at(0).bone == 2 &&
           found.translation == yurecheck::Vec3{.x = 1, .y = 2, .z = 3} &&
           found.rotation == yurecheck::Quat{.x = 4, .y = 5, .z = 6, .w = 7} && found.hit_radius == 8 &&
           found.stiffness == 9 && found.gravity_power == 10 &&
           found.gravity_dir == yurecheck::Vec3{.x = 11, .y = 12, .z = 13} && found.drag_force == 14;
}

bool reads_nested(const Path &path) {
    const JobVector vector = yurecheck::vectors::read_job(path);
    const std::string nested = "section extra\ntable\nkey x61\nlist\nlist\nend\ntable\nkey x62\ninteger -7\nend\n"
                               "double 3fe0000000000000\ntext xf09f8c80e38182c3a9\ntrue\nnull\nend\nend\ntool off";
    const Job job = parsed(yurecheck::fakes::changed(vector.lines, {{"tool off", nested}}));
    return yurecheck::json::Value::table(job.sections.at("extra")).line() ==
           "{\"a\":[[],{\"b\":-7},0.5,\"🌀あé\",true,null]}\n";
}

bool tool_order(const Path &path) {
    const JobVector vector = yurecheck::vectors::read_job(path);
    const Job job = parsed(yurecheck::fakes::changed(vector.lines, {{"tool off", "tool chaos_cloth"}}));
    FakeRig rig(job.bones, rest_points());
    FakeTool tool(rig);
    const yurecheck::trace::Recording found = yurecheck::run_job(job, rig, &tool, vector.received);
    const yurecheck::trace::Files files = yurecheck::trace::files(found);
    const std::string &primary = files.at("bones/primary.npy");
    const std::string &expected = vector.expect.at("bones/primary.npy");
    return tool.calls() == Words{"reset", "step true", "step true", "reset", "step true", "step true"} &&
           found.ticks.at(1).line().find("\"inner_dts\":[0.5]") != std::string::npos &&
           primary.substr(0, NPY_HEAD + TICK_BYTES) == expected.substr(0, NPY_HEAD + TICK_BYTES) &&
           primary.substr(NPY_HEAD + TICK_BYTES) != expected.substr(NPY_HEAD + TICK_BYTES) &&
           files.at("bones/final.npy").substr(NPY_HEAD, TICK_BYTES) != expected.substr(NPY_HEAD, TICK_BYTES);
}

bool knob_order(const Path &path) {
    const JobVector vector = yurecheck::vectors::read_job(path);
    const std::string knob = "knob 3" + one_to_fourteen() + "\ntick reset";
    const Job job =
        parsed(yurecheck::fakes::changed(vector.lines, {{"tool off", "tool chaos_cloth"}, {"tick reset", knob}}));
    FakeRig rig(job.bones, rest_points());
    FakeTool tool(rig);
    const yurecheck::trace::Recording found = yurecheck::run_job(job, rig, &tool, vector.received);
    return found.ticks.size() == 4 &&
           tool.calls() == Words{"reset", "step true", "knob 3 9", "step true", "reset", "step true", "step true"};
}

bool checks_vertices(const Path &path) {
    const JobVector vector = yurecheck::vectors::read_job(path);
    const Job job = parsed(yurecheck::fakes::changed(
        vector.lines, {{"dt 1 60", "dt 1 60\nmesh spring x616263"}, {"tick teleport", "tick teleport check"}}));
    FakeRig rig(job.bones, rest_points());
    const yurecheck::trace::Recording found = yurecheck::run_job(job, rig, nullptr, vector.received);
    const yurecheck::trace::Block &block = found.arrays.at("check/spring/1");
    const std::vector<float> expected = {-1.0F, 0.5F, 3.0F, 0.375F, 1.0F, 0.5625F};
    return found.arrays.size() == 7 && block.shape == yurecheck::trace::Shape{2, 3} &&
           block.data == yurecheck::trace::block({2, 3}, expected).data;
}

bool refuses_mismatched(const Path &path) {
    const JobVector vector = yurecheck::vectors::read_job(path);
    const Job job = parsed(yurecheck::fakes::changed(vector.lines, {}));
    const Job tooled = parsed(yurecheck::fakes::changed(vector.lines, {{"tool off", "tool chaos_cloth"}}));
    FakeRig rig(job.bones, rest_points());
    FakeRig small(job.bones, {rest_points().front()});
    FakeTool tool(rig);
    const std::string bones = complaint([&] { return yurecheck::run_job(job, small, nullptr, vector.received); });
    const std::string extra = complaint([&] { return yurecheck::run_job(job, rig, &tool, vector.received); });
    const std::string absent = complaint([&] { return yurecheck::run_job(tooled, rig, nullptr, vector.received); });
    return bones.starts_with("骨の数が仕事と違う") && extra.starts_with("道具の有無が仕事と違う") && extra == absent &&
           rig.placed().empty() && small.placed().empty() && tool.calls().empty();
}

bool refuses_repeated_header(const Path &path) {
    JobVector vector = yurecheck::vectors::read_job(path);
    const Job job = parsed(yurecheck::fakes::changed(vector.lines, {}));
    vector.received["tool"] = {{.key = "name", .value = yurecheck::json::Value::null()}};
    FakeRig rig(job.bones, rest_points());
    const std::string found = complaint([&] { return yurecheck::run_job(job, rig, nullptr, vector.received); });
    return found.starts_with("同じキーが2回ある: name") && rig.placed().empty();
}

struct Refusal {
    std::string_view before;
    std::string_view after;
    std::string_view problem;
};

bool all_refused(const Path &path, std::span<const Refusal> wanted) {
    const JobVector vector = yurecheck::vectors::read_job(path);
    return std::ranges::all_of(wanted, [&vector](const Refusal &found) {
        const std::string text = yurecheck::fakes::changed(vector.lines, {{found.before, found.after}});
        return refusal(text).find(found.problem) != std::string::npos;
    });
}

bool refuses_incomplete(const Path &path) {
    const std::vector<Refusal> wanted = {
        {.before = "yurecheck.job/1.1.0", .after = "yurecheck.job/1.0.0", .problem = "版が違う: yurecheck.job/1.0.0"},
        {.before = "dt 1 60", .after = "speed 1 60", .problem = "知らない行がある: speed"},
        {.before = "dt 1 60", .after = "", .problem = "途中で終わっている"},
        {.before = "tool off", .after = "", .problem = "途中で終わっている"},
        {.before = "dt 1 60", .after = "dt 1 0", .problem = "刻みの長さが正でない"},
        {.before = "dt 1 60", .after = "dt 0 60", .problem = "刻みの長さが正でない"},
        {.before = "dt 1 60", .after = "dt 1", .problem = "欄の数が合わない"},
        {.before = "dt 1 60", .after = "dt 1  60", .problem = "欄の数が合わない"},
        {.before = "dt 1 60", .after = "dt 1 6x", .problem = "整数でないか"},
        {.before = "dt 1 60", .after = "dt 1 2147483648", .problem = "範囲の外にある: 2147483648"},
    };
    const std::string whole = "yurecheck.job/1.1.0\nasset x61 ab\ntool off\ndt 1 60\nbone x61 -1\ntick\n";
    const std::string open = "yurecheck.job/1.1.0\nsection a\ntable\n";
    const std::string bare = "yurecheck.job/1.1.0\ntool off\ndt 1 60\nbone x61 -1\ntick\n";
    const std::string second = "yurecheck.job/1.1.0\nasset x61 ab\ntool off\ndt 1 1\nbone x61 -1\ntick\n";
    return all_refused(path, wanted) && refusal(whole).empty() && refusal(second).empty() &&
           refusal("").find("版が違う") != std::string::npos &&
           refusal(open).find("途中で終わっている") != std::string::npos &&
           refusal(bare).find("途中で終わっている") != std::string::npos &&
           refusal(whole.substr(0, whole.size() - 5)).find("途中で終わっている") != std::string::npos;
}

bool refuses_boneless(const Path &path) {
    const JobVector vector = yurecheck::vectors::read_job(path);
    const std::string posed = yurecheck::fakes::changed(vector.lines, {
                                                                          {"bone xe6a0b9 -1", ""},
                                                                          {"bone x6c656674 0", ""},
                                                                          {"bone x7570 0", ""},
                                                                          {"bone x66726f6e74 0", ""},
                                                                      });
    const std::string bare = "yurecheck.job/1.1.0\nasset x61 ab\ntool off\ndt 1 60\ntick\n";
    const std::string wording = "仕事のファイルを読めない: 骨が無い。直し方: 骨を1つ以上書く";
    return refusal(posed) == wording && refusal(bare) == wording;
}

bool refuses_bad_values(const Path &path) {
    const std::vector<Refusal> wanted = {
        {.before = "bone x7570 0", .after = "bone x7570 4", .problem = "骨の番号が 0〜3 の外にある"},
        {.before = "bone x7570 0", .after = "bone x7570 -2", .problem = "骨の番号が 0〜3 の外にある"},
        {.before = "bone x7570 0", .after = "bone x6c656674 0", .problem = "同じ名前の骨がある"},
        {.before = "bone x7570 0", .after = "bone x757 0", .problem = "文字列でない: x757"},
        {.before = "bone x7570 0", .after = "bone 7570 0", .problem = "文字列でない: 7570"},
        {.before = "bone x7570 0", .after = "bone 07570 0", .problem = "文字列でない: 07570"},
        {.before = "bone x7570 0", .after = "bone x75g0 0", .problem = "文字列でない: x75g0"},
        {.before = "bone x7570 0", .after = "bone xff 0", .problem = "文字列でない: xff"},
        {.before = "bone x7570 0", .after = "bone x80 0", .problem = "文字列でない: x80"},
        {.before = "bone x7570 0", .after = "bone xc3 0", .problem = "文字列でない: xc3"},
        {.before = "bone x7570 0", .after = "bone x61c3 0", .problem = "文字列でない: x61c3"},
        {.before = "bone x7570 0", .after = "bone xc328 0", .problem = "文字列でない: xc328"},
        {.before = "bone x7570 0", .after = "bone xc080 0", .problem = "文字列でない: xc080"},
        {.before = "bone x7570 0", .after = "bone xe08080 0", .problem = "文字列でない: xe08080"},
        {.before = "bone x7570 0", .after = "bone xeda080 0", .problem = "文字列でない: xeda080"},
        {.before = "bone x7570 0", .after = "bone xf4908080 0", .problem = "文字列でない: xf4908080"},
    };
    const std::string head = "yurecheck.job/1.1.0\nasset x61 ab\ntool off\ndt 1 60\nbone x61 -1\ntick\npose ";
    const std::string turn = yurecheck::fakes::cells({0.0, 0.0, 0.0, 1.0});
    constexpr double infinite = std::numeric_limits<double>::infinity();
    constexpr double broken = std::numeric_limits<double>::quiet_NaN();
    return all_refused(path, wanted) && refusal(head + "0" + yurecheck::fakes::cells({0.0, 0.0, 0.0}) + turn).empty() &&
           refusal(head + "1" + yurecheck::fakes::cells({0.0, 0.0, 0.0}) + turn).find("骨の番号が 0〜0") !=
               std::string::npos &&
           refusal(head + "0" + yurecheck::fakes::cells({0.0, infinite, 0.0}) + turn)
                   .find("7 行目の pose: 有限の数でない: 7ff0000000000000") != std::string::npos &&
           refusal(head + "0" + yurecheck::fakes::cells({0.0, 0.0, broken}) + turn).find("有限の数でない") !=
               std::string::npos &&
           refusal(head + "0" + yurecheck::fakes::cells({0.0, 0.0}) + turn).find("欄の数が合わない") !=
               std::string::npos &&
           refusal(head + "0 0 0 0" + turn).find("ビット列でない: 0。") != std::string::npos;
}

bool refuses_bad_tables(const Path &path) {
    const std::vector<Refusal> wanted = {
        {.before = "tool off", .after = "section a\nlist\nend\ntool off", .problem = "知らない行がある: list"},
        {.before = "tool off", .after = "section a\ntable\nnull\nend", .problem = "キーと値の組がそろわない"},
        {.before = "tool off", .after = "section a\ntable\nkey x61\nend", .problem = "キーと値の組がそろわない"},
        {.before = "tool off", .after = "section a\ntable\nkey x61\nkey x62", .problem = "キーを置けない場所"},
        {.before = "tool off", .after = "section a\ntable\nkey x61\nlist\nkey x62", .problem = "キーを置けない場所"},
        {.before = "tool off", .after = "section a\ntable\nkey x61\nnull\nkey x61", .problem = "同じ表に2回ある"},
        {.before = "tool off", .after = "section a\ntable\nkey x61\nnumber 1", .problem = "知らない行がある: number"},
        {.before = "tool off", .after = "section a\ntable\nkey x61\nnull 1", .problem = "null: 欄の数が合わない"},
        {.before = "tool off", .after = "section a\ntable\nkey x61\ntable 1", .problem = "table: 欄の数が合わない"},
        {
            .before = "tool off",
            .after = "section a\ntable\nkey x61\ninteger 9223372036854775808",
            .problem = "範囲の外にある",
        },
        {.before = "tool off", .after = "section tool\ntable\nend\ntool off", .problem = "同じ節が2回ある: tool"},
    };
    return all_refused(path, wanted);
}

bool refuses_contradictions(const Path &path) {
    const JobVector vector = yurecheck::vectors::read_job(path);
    const std::string joint = one_to_fourteen();
    const auto problem = [&vector](const std::vector<Change> &changes) {
        return refusal(yurecheck::fakes::changed(vector.lines, changes));
    };
    const std::string chained = "tool chaos_cloth\njoint 2" + joint;
    const std::string outside = "tool reference\njoint 4" + joint;
    const std::string knob = "knob 1" + joint + "\ntick reset";
    const std::string far = "knob 4" + joint + "\ntick reset";
    const std::string twins = "dt 1 60\nmesh body x61\nmesh body x62";
    const std::string unmatched =
        "道具と鎖の有無が合わない。直し方: 鎖は、reference・anim_dynamics・kawaii の仕事にだけ書く";
    return problem({{"tool off", "tool reference"}}).find(unmatched) != std::string::npos &&
           problem({{"tool off", chained}}).find(unmatched) != std::string::npos &&
           problem({{"tool off", "tool off\njoint 2" + joint}}).find(unmatched) != std::string::npos &&
           problem({{"tool off", "tool univrm\njoint 2" + joint}}).find(unmatched) != std::string::npos &&
           problem({{"tool off", "tool anim_dynamics"}}).empty() &&
           problem({{"tool off", "tool anim_dynamics\njoint 2" + joint}}).empty() &&
           problem({{"tool off", "tool kawaii"}}).empty() &&
           problem({{"tool off", "tool kawaii\njoint 2" + joint}}).empty() &&
           problem({{"tool off", outside}}).find("骨の番号が") != std::string::npos &&
           problem({{"tick reset", knob}}).find("道具の無い仕事につまみがある") != std::string::npos &&
           problem({{"tool off", "tool chaos_cloth"}, {"tick reset", knob}}).empty() &&
           problem({{"tool off", "tool chaos_cloth"}, {"tick reset", far}}).find("骨の番号が") != std::string::npos &&
           problem({{"tick reset", "tick check"}}).find("メッシュの有無が合わない") != std::string::npos &&
           problem({{"dt 1 60", "dt 1 60\nmesh body x61"}}).find("メッシュの有無が合わない") != std::string::npos &&
           problem({{"dt 1 60", twins}, {"tick reset", "tick check"}}).find("同じ種類のメッシュ") !=
               std::string::npos &&
           problem({{"tick reset", "tick resets"}}).find("知らない印") != std::string::npos &&
           problem({{"tick reset", "tick reset reset"}}).find("2回ある印") != std::string::npos;
}

bool refuses_circular(const Path &path) {
    const JobVector vector = yurecheck::vectors::read_job(path);
    const auto problem = [&vector](const std::array<int, 4> &parents) {
        const std::string root = std::format("bone xe6a0b9 {}", parents.at(0));
        const std::string left = std::format("bone x6c656674 {}", parents.at(1));
        const std::string up = std::format("bone x7570 {}", parents.at(2));
        const std::string front = std::format("bone x66726f6e74 {}", parents.at(3));
        return refusal(yurecheck::fakes::changed(vector.lines, {
                                                                   {"bone xe6a0b9 -1", root},
                                                                   {"bone x6c656674 0", left},
                                                                   {"bone x7570 0", up},
                                                                   {"bone x66726f6e74 0", front},
                                                               }));
    };
    const auto looped = std::to_array<std::array<int, 4>>({
        {0, 0, 0, 0},
        {0, -1, -1, -1},
        {-1, 1, 0, 0},
        {-1, 0, 0, 3},
        {-1, 2, 1, 0},
        {-1, 0, 3, 2},
        {-1, 2, 3, 1},
        {1, 2, 0, -1},
    });
    const auto sound =
        std::to_array<std::array<int, 4>>({{-1, -1, -1, -1}, {-1, 0, 1, 2}, {1, 2, 3, -1}, {-1, 3, 3, 0}});
    const std::string wording = "仕事のファイルを読めない: 骨の親をたどると同じ骨に戻る。直し方: "
                                "親をたどると、親の無い骨(親は -1)で必ず終わるようにする";
    return std::ranges::all_of(looped, [&](const auto &parents) { return problem(parents) == wording; }) &&
           std::ranges::all_of(sound, [&](const auto &parents) { return problem(parents).empty(); });
}

bool matches_wording(const Path &path) {
    const JobVector vector = yurecheck::vectors::read_job(path);
    const auto problem = [&vector](const std::vector<Change> &changes) {
        return refusal(yurecheck::fakes::changed(vector.lines, changes));
    };
    const std::string head = "仕事のファイルを読めない: ";
    const std::string unread =
        head + "頂点を読む刻みとメッシュの有無が合わない。直し方: メッシュを書き、読む刻みに check の印を付ける";
    const std::string knobbed = head + "道具の無い仕事につまみがある。直し方: つまみは、道具を入れた仕事にだけ書く";
    const std::string twins = head + "同じ種類のメッシュが2つある。直し方: メッシュを種類ごとに1つ書く";
    const std::string knob = "knob 1" + one_to_fourteen() + "\ntick reset";
    const std::string pair = "dt 1 60\nmesh body x61\nmesh body x62";
    const std::string apart = "dt 1 60\nmesh body x61\nmesh spring x62\nmesh body x63";
    const std::string sound = "dt 1 60\nmesh body x61\nmesh spring x61";
    return problem({{"tick reset", "tick reset check"}}) == unread &&
           problem({{"dt 1 60", "dt 1 60\nmesh body x61"}}) == unread && problem({{"tick reset", knob}}) == knobbed &&
           problem({{"dt 1 60", pair}, {"tick reset", "tick reset check"}}) == twins &&
           problem({{"dt 1 60", apart}, {"tick reset", "tick reset check"}}) == twins &&
           problem({{"dt 1 60", sound}, {"tick reset", "tick reset check"}}).empty();
}

bool reports_unreadable(const Path &path) {
    try {
        static_cast<void>(yurecheck::read_job(path / "no_such_file"));
    } catch (const std::runtime_error &error) {
        return std::string_view(error.what()).starts_with("仕事のファイルを開けない") &&
               complaint([&path] { return yurecheck::read_job(path); }).find("版が違う") != std::string::npos;
    }
    return false;
}

bool counts_nonfinite(const Path &path) {
    constexpr float broken = std::numeric_limits<float>::quiet_NaN();
    constexpr double infinite = std::numeric_limits<double>::infinity();
    const std::vector<float> points = {1, 2, 3, broken, 9, 9, -1, 5, 0.5F};
    const std::string found =
        yurecheck::summarize(
            {.frames = 1, .bones = 3, .positions = points, .doubles = {1.0, infinite}, .singles = points})
            .line();
    const std::string none =
        yurecheck::summarize({.frames = 1, .bones = 1, .positions = {broken, 9, 9}, .doubles = {}, .singles = {}})
            .line();
    return !path.empty() &&
           found == "{\"bones\":3,\"first_tick\":0,\"frames\":1,\"last_tick\":0,\"nonfinite\":2,"
                    "\"position_max\":[1.0,5.0,3.0],\"position_min\":[-1.0,2.0,0.5]}\n" &&
           none == "{\"bones\":1,\"first_tick\":0,\"frames\":1,\"last_tick\":0,\"nonfinite\":0,"
                   "\"position_max\":null,\"position_min\":null}\n";
}

using Case = std::pair<std::string_view, bool (*)(const Path &)>;

constexpr std::array<Case, 20> cases = {
    Case{"golden_matches", golden_matches},
    Case{"detects_mismatch", detects_mismatch},
    Case{"reads_fields", reads_fields},
    Case{"knows_tools", knows_tools},
    Case{"reads_chain", reads_chain},
    Case{"reads_nested", reads_nested},
    Case{"tool_order", tool_order},
    Case{"knob_order", knob_order},
    Case{"checks_vertices", checks_vertices},
    Case{"refuses_mismatched", refuses_mismatched},
    Case{"refuses_repeated_header", refuses_repeated_header},
    Case{"refuses_incomplete", refuses_incomplete},
    Case{"refuses_boneless", refuses_boneless},
    Case{"refuses_bad_values", refuses_bad_values},
    Case{"refuses_bad_tables", refuses_bad_tables},
    Case{"refuses_contradictions", refuses_contradictions},
    Case{"refuses_circular", refuses_circular},
    Case{"matches_wording", matches_wording},
    Case{"reports_unreadable", reports_unreadable},
    Case{"counts_nonfinite", counts_nonfinite},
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
