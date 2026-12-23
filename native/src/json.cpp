#include "yurecheck/json.hpp"

#include <algorithm>
#include <array>
#include <charconv>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <iterator>
#include <limits>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace yurecheck::json {

namespace {

constexpr std::size_t LONGEST_NUMBER = std::numeric_limits<double>::max_exponent10;
constexpr std::string_view HEX = "0123456789abcdef";

struct Digits {
    std::string shortest;
    int point;
};

Digits digits(double magnitude) {
    std::array<char, LONGEST_NUMBER> buffer{};
    const std::to_chars_result found = std::to_chars(buffer.data(), std::next(buffer.data(), std::ssize(buffer)),
                                                     magnitude, std::chars_format::scientific);
    const std::string written(buffer.data(), found.ptr);
    const std::size_t mark = written.find('e');
    std::string shortest = written.substr(0, mark);
    std::erase(shortest, '.');
    return {.shortest = shortest, .point = std::stoi(written.substr(mark + 1)) + 1};
}

std::string exponential(const Digits &found) {
    const int power = found.point - 1;
    const std::string size = std::to_string(std::abs(power));
    std::string written = found.shortest.substr(0, 1);
    if (found.shortest.size() > 1) {
        written += "." + found.shortest.substr(1);
    }
    written += power < 0 ? "e-" : "e+";
    written += size.size() < 2 ? "0" + size : size;
    return written;
}

std::string fixed(const Digits &found) {
    if (found.point <= 0) {
        return "0." + std::string(static_cast<std::size_t>(-found.point), '0') + found.shortest;
    }
    const auto whole = static_cast<std::size_t>(found.point);
    if (whole >= found.shortest.size()) {
        return found.shortest + std::string(whole - found.shortest.size(), '0') + ".0";
    }
    return found.shortest.substr(0, whole) + "." + found.shortest.substr(whole);
}

std::string magnitude_text(double magnitude) {
    if (magnitude == 0.0) {
        return "0.0";
    }
    const Digits found = digits(magnitude);
    return found.point > -4 && found.point <= 16 ? fixed(found) : exponential(found);
}

std::string escaped(char letter) {
    switch (letter) {
    case '"':
        return "\\\"";
    case '\\':
        return "\\\\";
    case '\b':
        return "\\b";
    case '\f':
        return "\\f";
    case '\n':
        return "\\n";
    case '\r':
        return "\\r";
    case '\t':
        return "\\t";
    default:
        break;
    }
    const auto code = static_cast<unsigned char>(letter);
    if (code >= 0x20U) {
        return {letter};
    }
    return std::string("\\u00") + HEX.at(code >> 4U) + HEX.at(code & 0xFU);
}

std::string quoted(std::string_view value) {
    std::string written = "\"";
    for (const char letter : value) {
        written += escaped(letter);
    }
    return written + "\"";
}

}

Value::Value(std::string written) : written_(std::move(written)) {}

Value Value::null() { return Value("null"); }

Value Value::truth(bool value) { return Value(value ? "true" : "false"); }

Value Value::integer(std::int64_t value) { return Value(std::to_string(value)); }

Value Value::number(double value) {
    if (!std::isfinite(value)) {
        throw std::invalid_argument("有限の数でない。直し方: NaN と無限大は JSON に書かず、診断の配列に残す");
    }
    return Value((std::signbit(value) ? "-" : "") + magnitude_text(std::abs(value)));
}

Value Value::text(std::string_view value) { return Value(quoted(value)); }

Value Value::list(const std::vector<Value> &items) {
    std::string written;
    for (const Value &item : items) {
        written += (written.empty() ? "" : ",") + item.written_;
    }
    return Value("[" + written + "]");
}

Value Value::table(std::vector<Member> members) {
    std::ranges::sort(members, {}, &Member::key);
    const auto repeated = std::ranges::adjacent_find(members, {}, &Member::key);
    if (repeated != members.end()) {
        throw std::invalid_argument("同じキーが2回ある: " + repeated->key + "。直し方: キーを1回だけ書く");
    }
    std::string written;
    for (const Member &member : members) {
        written += (written.empty() ? "" : ",") + quoted(member.key) + ":" + member.value.written_;
    }
    return Value("{" + written + "}");
}

std::string Value::line() const { return written_ + "\n"; }

}
