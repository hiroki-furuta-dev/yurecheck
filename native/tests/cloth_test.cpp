#include "cloth_rig.hpp"
#include "job_file.hpp"
#include "writer_vector_file.hpp"
#include "yurecheck/bone.hpp"
#include "yurecheck/job.hpp"
#include "yurecheck/rig.hpp"
#include "yurecheck/runner.hpp"
#include "yurecheck/timing.hpp"
#include "yurecheck/trace.hpp"

#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstddef>
#include <filesystem>
#include <fstream>
#include <ios>
#include <iterator>
#include <span>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace {

using yurecheck::Job;
using yurecheck::StepTiming;
using yurecheck::fakes::ClothedRig;
using yurecheck::fakes::rest_points;
using yurecheck::fakes::Wardrobe;
using yurecheck::vectors::JobVector;
using Path = std::filesystem::path;

class SlowTool final : public yurecheck::SpringTool {
  public:
    explicit SlowTool(std::chrono::nanoseconds &now) : now_(&now) {}

    void reset() override { *now_ += std::chrono::seconds(1); }

    void adjust(std::size_t bone, const yurecheck::Joint &joint) override {
        *now_ += std::chrono::seconds(bone + static_cast<std::size_t>(joint.stiffness));
    }

    [[nodiscard]] double advance(double dt) override {
        *now_ += std::chrono::microseconds(2500);
        return dt;
    }

  private:
    std::chrono::nanoseconds *now_;
};

Wardrobe wardrobe() { return {.solver = {"yrcf"}, .render = {"yrcf", "cape@0.1-b_2"}, .shed = 0}; }

Job job_of(const JobVector &vector) { return yurecheck::fakes::parsed(yurecheck::fakes::changed(vector.lines, {})); }

bool golden_matches(const Path &path) {
    const JobVector vector = yurecheck::vectors::read_job(path);
    const Job job = job_of(vector);
    ClothedRig rig(job.bones, rest_points(), wardrobe());
    const yurecheck::trace::Files files =
        yurecheck::trace::files(yurecheck::run_job(job, rig, nullptr, vector.received));
    return vector.expect.size() == 13 && files == vector.expect;
}

std::string complaint(const Path &path, const Wardrobe &worn, bool before_flow) {
    const JobVector vector = yurecheck::vectors::read_job(path);
    const Job job = job_of(vector);
    ClothedRig rig(job.bones, rest_points(), worn);
    try {
        static_cast<void>(yurecheck::run_job(job, rig, nullptr, vector.received));
    } catch (const std::invalid_argument &error) {
        return rig.placed().empty() == before_flow ? error.what() : "";
    }
    return {};
}

bool refuses_names(const Path &path) {
    const std::vector<std::string> wrong = {"", "a/b", "髪", "cape\n"};
    const bool refused = std::ranges::all_of(wrong, [&path](const std::string &name) {
        Wardrobe worn = wardrobe();
        worn.render.push_back(name);
        return complaint(path, worn, true).starts_with("布の名前を配列の名前に使えない");
    });
    Wardrobe twice = wardrobe();
    twice.solver.emplace_back("yrcf");
    return refused && complaint(path, twice, true).starts_with("同じ名前の布が2回ある: mesh/solver/yrcf");
}

bool refuses_changed_count(const Path &path) {
    Wardrobe fewer = wardrobe();
    fewer.shed = 1;
    Wardrobe none = wardrobe();
    none.shed = 4;
    Wardrobe absent = wardrobe();
    absent.solver = {"empty"};
    return complaint(path, fewer, false).starts_with("mesh/solver/yrcf の頂点の数が 3 で") &&
           complaint(path, none, false).starts_with("mesh/solver/yrcf の頂点の数が 0 で") &&
           complaint(path, absent, true).starts_with("mesh/solver/empty の頂点の数が 0 で");
}

bool writes_timing(const Path &path) {
    const JobVector vector = yurecheck::vectors::read_job(path);
    const Job job = job_of(vector);
    ClothedRig rig(job.bones, rest_points(), wardrobe());
    const std::vector<int> marks = {0, 1500, 2000, 2250, 3000, 3500, 5000, 9000};
    std::size_t read = 0;
    StepTiming timing([&marks, &read] { return std::chrono::microseconds(marks.at(read++)); });
    static_cast<void>(yurecheck::run_job(job, rig, nullptr, vector.received, timing));
    const yurecheck::trace::Files expected = {
        {"timing.json", "{\"gpu_ms\":null,\"schema\":\"yurecheck.timing/1.0.0\",\"step_ms\":[1.5,0.25,0.5,4.0]}\n"},
    };
    return read == marks.size() && timing.step_ms() == std::vector<double>{1.5, 0.25, 0.5, 4.0} &&
           timing.files() == expected;
}

bool times_only_tool(const Path &path) {
    const JobVector vector = yurecheck::vectors::read_job(path);
    const Job job =
        yurecheck::fakes::parsed(yurecheck::fakes::changed(vector.lines, {{"tool off", "tool chaos_cloth"}}));
    ClothedRig rig(job.bones, rest_points(), wardrobe());
    std::chrono::nanoseconds now{0};
    SlowTool tool(now);
    StepTiming timing([&now] { return now; });
    static_cast<void>(yurecheck::run_job(job, rig, &tool, vector.received, timing));
    return timing.step_ms() == std::vector<double>(4, 2.5);
}

std::string content(const Path &path) {
    std::ifstream file(path, std::ios::binary);
    return {std::istreambuf_iterator<char>(file), std::istreambuf_iterator<char>()};
}

bool keeps_trace(const Path &path) {
    const JobVector vector = yurecheck::vectors::read_job(path);
    const Job job = job_of(vector);
    ClothedRig rig(job.bones, rest_points(), wardrobe());
    StepTiming timing;
    const yurecheck::trace::Recording found = yurecheck::run_job(job, rig, nullptr, vector.received, timing);
    const Path directory = std::filesystem::temp_directory_path() / "yurecheck_cloth_test";
    std::filesystem::remove_all(directory);
    yurecheck::trace::write(directory, found);
    yurecheck::trace::write(directory, timing.files());
    const bool kept = std::ranges::all_of(
        vector.expect, [&directory](const auto &file) { return content(directory / file.first) == file.second; });
    const bool written = content(directory / "timing.json") == timing.files().at("timing.json");
    std::filesystem::remove_all(directory);
    return kept && written && timing.step_ms().size() == 4 &&
           std::ranges::all_of(timing.step_ms(), [](double value) { return std::isfinite(value) && value >= 0.0; });
}

using Case = std::pair<std::string_view, bool (*)(const Path &)>;

constexpr std::array<Case, 6> cases = {
    Case{"golden_matches", golden_matches},
    Case{"refuses_names", refuses_names},
    Case{"refuses_changed_count", refuses_changed_count},
    Case{"writes_timing", writes_timing},
    Case{"times_only_tool", times_only_tool},
    Case{"keeps_trace", keeps_trace},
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
