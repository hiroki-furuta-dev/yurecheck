#include "yurecheck/job.hpp"

#include "yurecheck/bone.hpp"
#include "yurecheck/coordinates.hpp"
#include "yurecheck/json.hpp"

#include <algorithm>
#include <array>
#include <bit>
#include <charconv>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <ios>
#include <istream>
#include <iterator>
#include <optional>
#include <set>
#include <stdexcept>
#include <string>
#include <string_view>
#include <system_error>
#include <utility>
#include <vector>

namespace yurecheck {

namespace {

using json::Member;
using json::Value;

constexpr std::string_view FORMAT = "yurecheck.job/1.1.0";
constexpr std::size_t REAL_DIGITS = 16;
constexpr std::size_t POSE_WORDS = 9;
constexpr std::size_t JOINT_WORDS = 16;
constexpr auto TOOLS = std::to_array<std::string_view>({
    "off",
    "reference",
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
constexpr auto LEAST_CODES = std::to_array<std::uint32_t>({0x0, 0x80, 0x800, 0x10000});

struct Line {
    std::size_t number;
    std::vector<std::string> words;
};

struct Open {
    bool table;
    std::optional<std::string> key;
    std::vector<Member> members;
};

std::invalid_argument refused(const std::string &problem) {
    return std::invalid_argument("仕事のファイルを読めない: " + problem);
}

std::invalid_argument refused(const Line &line, const std::string &problem) {
    return refused(std::to_string(line.number) + " 行目の " + line.words.front() + ": " + problem);
}

std::invalid_argument unknown(const Line &line) {
    return refused(std::to_string(line.number) + " 行目に知らない行がある: " + line.words.front() +
                   "。直し方: 受け口と Python の commit をそろえる");
}

std::invalid_argument cut_short() {
    return refused("途中で終わっている。直し方: 素材・道具・刻み・骨の行がそろったファイルを渡す");
}

std::vector<std::string> split(const std::string &text) {
    std::vector<std::string> words;
    std::size_t start = 0;
    for (std::size_t end = text.find(' '); end != std::string::npos; end = text.find(' ', start)) {
        words.push_back(text.substr(start, end - start));
        start = end + 1;
    }
    words.push_back(text.substr(start));
    return words;
}

void sized(const Line &line, std::size_t count) {
    if (line.words.size() != count || std::ranges::any_of(line.words, &std::string::empty)) {
        throw refused(line, "欄の数が合わない(要る数は " + std::to_string(count) +
                                ")。直し方: Python で仕事のファイルを作り直す");
    }
}

template <typename Number> std::optional<Number> number(const std::string &word, int base) {
    Number found{};
    const char *const end = std::next(word.data(), std::ssize(word));
    const std::from_chars_result read = std::from_chars(word.data(), end, found, base);
    return read.ec == std::errc{} && read.ptr == end ? std::optional<Number>(found) : std::nullopt;
}

template <typename Number> Number whole(const Line &line, std::size_t place) {
    const std::optional<Number> found = number<Number>(line.words.at(place), 10);
    if (!found) {
        throw refused(line, "整数でないか、範囲の外にある: " + line.words.at(place) + "。直し方: 範囲の中の整数を書く");
    }
    return *found;
}

double real(const Line &line, std::size_t place) {
    const std::string &word = line.words.at(place);
    const std::optional<std::uint64_t> bits =
        word.size() == REAL_DIGITS ? number<std::uint64_t>(word, 16) : std::nullopt;
    if (!bits) {
        throw refused(line, "浮動小数のビット列でない: " + word + "。直し方: 16 桁の 16 進で書く");
    }
    const auto found = std::bit_cast<double>(*bits);
    if (!std::isfinite(found)) {
        throw refused(line, "有限の数でない: " + word + "。直し方: NaN と無限大を仕事に書かない");
    }
    return found;
}

std::size_t following(std::uint32_t lead) {
    if (lead < 0x80) {
        return 0;
    }
    if (lead < 0xE0) {
        return 1;
    }
    return lead < 0xF0 ? 2 : 3;
}

bool scalar_code(std::uint32_t code, std::size_t extra) {
    const bool surrogate = code >= 0xD800 && code <= 0xDFFF;
    return code >= LEAST_CODES.at(extra) && code <= 0x10FFFF && !surrogate;
}

bool is_utf8(const std::vector<std::uint8_t> &bytes) {
    for (std::size_t place = 0; place < bytes.size(); ++place) {
        const std::uint32_t lead = bytes.at(place);
        const std::size_t extra = following(lead);
        if ((lead >= 0x80 && lead < 0xC0) || lead >= 0xF8 || extra >= bytes.size() - place) {
            return false;
        }
        std::uint32_t code = extra == 0 ? lead : lead & (0x3FU >> extra);
        for (std::size_t step = 0; step < extra; ++step) {
            const std::uint32_t next = bytes.at(++place);
            if ((next & 0xC0U) != 0x80U) {
                return false;
            }
            code = (code << 6U) | (next & 0x3FU);
        }
        if (!scalar_code(code, extra)) {
            return false;
        }
    }
    return true;
}

std::string text(const Line &line, std::size_t place) {
    const std::string &word = line.words.at(place);
    std::vector<std::uint8_t> bytes;
    bool sound = word.front() == 'x' && word.size() % 2 == 1;
    for (std::size_t start = 1; sound && start < word.size(); start += 2) {
        const std::optional<std::uint8_t> found = number<std::uint8_t>(word.substr(start, 2), 16);
        sound = found.has_value();
        if (found) {
            bytes.push_back(*found);
        }
    }
    if (!sound || !is_utf8(bytes)) {
        throw refused(line, "文字列でない: " + word + "。直し方: x の後に UTF-8 のバイト列を 16 進で書く");
    }
    return {bytes.begin(), bytes.end()};
}

Vec3 vector(const Line &line, std::size_t first) {
    return {.x = real(line, first), .y = real(line, first + 1), .z = real(line, first + 2)};
}

Quat turn(const Line &line, std::size_t first) {
    return {
        .x = real(line, first),
        .y = real(line, first + 1),
        .z = real(line, first + 2),
        .w = real(line, first + 3),
    };
}

ChainJoint joint(const Line &line) {
    sized(line, JOINT_WORDS);
    return {
        .bone = whole<std::size_t>(line, 1),
        .joint =
            {
                .translation = vector(line, 2),
                .rotation = turn(line, 5),
                .hit_radius = real(line, 9),
                .stiffness = real(line, 10),
                .gravity_power = real(line, 11),
                .gravity_dir = vector(line, 12),
                .drag_force = real(line, 15),
            },
    };
}

BonePose pose(const Line &line) {
    sized(line, POSE_WORDS);
    return {
        .bone = whole<std::size_t>(line, 1),
        .local = {.position = vector(line, 2), .rotation = turn(line, 5)},
    };
}

Value scalar(const Line &line) {
    const std::string &word = line.words.front();
    const bool bare = word == "null" || word == "true" || word == "false";
    if (!bare && word != "integer" && word != "double" && word != "text") {
        throw unknown(line);
    }
    sized(line, bare ? 1 : 2);
    if (word == "null") {
        return Value::null();
    }
    if (bare) {
        return Value::truth(word == "true");
    }
    if (word == "integer") {
        return Value::integer(whole<std::int64_t>(line, 1));
    }
    return word == "double" ? Value::number(real(line, 1)) : Value::text(text(line, 1));
}

Value closed(const Open &open) {
    if (open.table) {
        return Value::table(open.members);
    }
    std::vector<Value> items;
    items.reserve(open.members.size());
    std::ranges::transform(open.members, std::back_inserter(items), &Member::value);
    return Value::list(items);
}

void add(Open &open, const Value &value) {
    open.members.push_back({.key = open.key.value_or(""), .value = value});
    open.key.reset();
}

void name_next(Open &open, const Line &line) {
    sized(line, 2);
    const std::string key = text(line, 1);
    if (!open.table || open.key || std::ranges::find(open.members, key, &Member::key) != open.members.end()) {
        throw refused(line, "キーを置けない場所にあるか、同じ表に2回ある。直し方: 表の中で、キーと値を1組ずつ書く");
    }
    open.key = key;
}

class Lines {
  public:
    explicit Lines(std::istream &source) {
        for (std::string line; std::getline(source, line);) {
            if (line.ends_with('\r')) {
                line.pop_back();
            }
            rows_.push_back({.number = rows_.size() + 1, .words = split(line)});
        }
    }

    [[nodiscard]] bool done() const { return place_ >= rows_.size(); }

    [[nodiscard]] bool at(std::string_view word) const { return !done() && rows_.at(place_).words.front() == word; }

    Line next() {
        if (done()) {
            throw cut_short();
        }
        return rows_.at(place_++);
    }

  private:
    std::vector<Line> rows_;
    std::size_t place_ = 0;
};

std::vector<Member> members(Lines &lines) {
    const Line first = lines.next();
    if (first.words.front() != "table") {
        throw unknown(first);
    }
    sized(first, 1);
    std::vector<Open> open = {{.table = true, .key = {}, .members = {}}};
    while (true) {
        const Line line = lines.next();
        const std::string &word = line.words.front();
        if (word == "key") {
            name_next(open.back(), line);
            continue;
        }
        if (open.back().table && open.back().key.has_value() == (word == "end")) {
            throw refused(line, "キーと値の組がそろわない。直し方: 表の中で、キーと値を1組ずつ書く");
        }
        if (word == "table" || word == "list") {
            sized(line, 1);
            open.push_back({.table = word == "table", .key = {}, .members = {}});
        } else if (word == "end") {
            sized(line, 1);
            const Open last = open.back();
            open.pop_back();
            if (open.empty()) {
                return last.members;
            }
            add(open.back(), closed(last));
        } else {
            add(open.back(), scalar(line));
        }
    }
}

JobTick tick(const Line &line, Lines &lines) {
    const std::set<std::string> marks(std::next(line.words.begin()), line.words.end());
    JobTick found{
        .reset = marks.contains("reset"),
        .teleport = marks.contains("teleport"),
        .check = marks.contains("check"),
        .poses = {},
        .knobs = {},
    };
    const std::array<bool, 3> known = {found.reset, found.teleport, found.check};
    if (std::cmp_not_equal(line.words.size() - 1, std::ranges::count(known, true))) {
        throw refused(line, "知らない印か、2回ある印がある。直し方: reset・teleport・check を1回ずつまでにする");
    }
    while (lines.at("pose")) {
        found.poses.push_back(pose(lines.next()));
    }
    while (lines.at("knob")) {
        found.knobs.push_back(joint(lines.next()));
    }
    return found;
}

std::string known_tool(const Line &line) {
    sized(line, 2);
    const std::string &word = line.words.at(1);
    if (std::ranges::find(TOOLS, word) == TOOLS.end()) {
        throw refused(line, "知らない道具: " + word + "。直し方: 受け口と Python の commit をそろえる");
    }
    return word;
}

bool record_setting(Job &job, const Line &line) {
    const std::string &word = line.words.front();
    if (word == "asset") {
        sized(line, 3);
        job.asset_file = text(line, 1);
        job.asset_sha256 = line.words.at(2);
    } else if (word == "tool") {
        job.tool = known_tool(line);
    } else if (word == "dt") {
        sized(line, 3);
        job.dt_numerator = whole<std::int32_t>(line, 1);
        job.dt_denominator = whole<std::int32_t>(line, 2);
        if (job.dt_numerator <= 0 || job.dt_denominator <= 0) {
            throw refused(line, "刻みの長さが正でない。直し方: 分子と分母を 1 以上にする");
        }
    } else {
        return false;
    }
    return true;
}

void record_section(Job &job, const Line &line, Lines &lines) {
    sized(line, 2);
    if (!job.sections.emplace(line.words.at(1), members(lines)).second) {
        throw refused(line, "同じ節が2回ある: " + line.words.at(1) + "。直し方: 節を1回だけ書く");
    }
}

void record(Job &job, const Line &line, Lines &lines) {
    const std::string &word = line.words.front();
    if (word == "section") {
        record_section(job, line, lines);
    } else if (word == "bone") {
        sized(line, 3);
        job.bones.push_back({.name = text(line, 1), .parent = whole<std::int32_t>(line, 2)});
    } else if (word == "joint") {
        job.chain.push_back(joint(line));
    } else if (word == "mesh") {
        sized(line, 3);
        job.meshes.push_back({.kind = line.words.at(1), .name = text(line, 2)});
    } else if (word == "tick") {
        job.ticks.push_back(tick(line, lines));
    } else if (!record_setting(job, line)) {
        throw unknown(line);
    }
}

template <typename Item> bool distinct(const std::vector<Item> &items, std::string Item::*name) {
    std::set<std::string> seen;
    return std::ranges::all_of(items, [&seen, name](const Item &item) { return seen.insert(item.*name).second; });
}

bool parents_exist(const std::vector<JobBone> &bones) {
    return std::ranges::all_of(bones, [&bones](const JobBone &bone) {
        return bone.parent == -1 || (bone.parent >= 0 && std::cmp_less(bone.parent, bones.size()));
    });
}

bool circular(const std::vector<JobBone> &bones) {
    std::set<std::int32_t> ended = {-1};
    for (const JobBone &bone : bones) {
        std::set<std::int32_t> path;
        for (std::int32_t above = bone.parent; !ended.contains(above);
             above = bones.at(static_cast<std::size_t>(above)).parent) {
            if (!path.insert(above).second) {
                return true;
            }
        }
        ended.merge(path);
    }
    return false;
}

bool bones_exist(const Job &job) {
    const auto known = [&job](const auto &found) { return found.bone < job.bones.size(); };
    return std::ranges::all_of(job.chain, known) && std::ranges::all_of(job.ticks, [&known](const JobTick &moment) {
               return std::ranges::all_of(moment.poses, known) && std::ranges::all_of(moment.knobs, known);
           });
}

void confirm(const Job &job) {
    if (job.ticks.empty() || job.asset_sha256.empty() || job.tool.empty() || job.dt_denominator == 0) {
        throw cut_short();
    }
    if (job.bones.empty()) {
        throw refused("骨が無い。直し方: 骨を1つ以上書く");
    }
    if (!distinct(job.bones, &JobBone::name)) {
        throw refused("同じ名前の骨がある。直し方: 骨の名前を素材の中で1つずつにする");
    }
    if (!parents_exist(job.bones) || !bones_exist(job)) {
        throw refused("骨の番号が 0〜" + std::to_string(job.bones.size() - 1) +
                      " の外にある。直し方: 骨の一覧にある番号を書く(親の無い骨の親は -1)");
    }
    if (circular(job.bones)) {
        throw refused("骨の親をたどると同じ骨に戻る。直し方: 親をたどると、親の無い骨(親は -1)で必ず終わるようにする");
    }
    const bool free = job.tool == "anim_dynamics" || job.tool == "kawaii";
    const bool chained = job.tool == "reference" || (free && !job.chain.empty());
    if (chained == job.chain.empty()) {
        throw refused("道具と鎖の有無が合わない。直し方: 鎖は、reference・anim_dynamics・kawaii の仕事にだけ書く");
    }
    if (std::ranges::any_of(job.ticks, &JobTick::check) == job.meshes.empty()) {
        throw refused(
            "頂点を読む刻みとメッシュの有無が合わない。直し方: メッシュを書き、読む刻みに check の印を付ける");
    }
    if (!distinct(job.meshes, &JobMesh::kind)) {
        throw refused("同じ種類のメッシュが2つある。直し方: メッシュを種類ごとに1つ書く");
    }
    if (job.tool == "off" &&
        !std::ranges::all_of(job.ticks, [](const JobTick &moment) { return moment.knobs.empty(); })) {
        throw refused("道具の無い仕事につまみがある。直し方: つまみは、道具を入れた仕事にだけ書く");
    }
}

}

double tick_length(const Job &job) { return static_cast<double>(job.dt_numerator) / job.dt_denominator; }

Job parse_job(std::istream &source) {
    Lines lines(source);
    const std::string found = lines.done() ? "" : lines.next().words.front();
    if (found != FORMAT) {
        throw refused("版が違う: " + found + "。直し方: この受け口と同じ commit の Python で " + std::string(FORMAT) +
                      " を作り直す");
    }
    Job job;
    while (!lines.done()) {
        const Line line = lines.next();
        record(job, line, lines);
    }
    confirm(job);
    return job;
}

Job read_job(const std::filesystem::path &path) {
    std::ifstream file(path, std::ios::binary);
    if (!file) {
        throw std::runtime_error("仕事のファイルを開けない。直し方: ファイルの場所と権限を確かめる");
    }
    return parse_job(file);
}

}
