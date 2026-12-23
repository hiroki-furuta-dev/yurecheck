#pragma once

#include <cstdint>
#include <string>
#include <string_view>
#include <vector>

namespace yurecheck::json {

struct Member;

class Value {
  public:
    [[nodiscard]] static Value null();
    [[nodiscard]] static Value truth(bool value);
    [[nodiscard]] static Value integer(std::int64_t value);
    [[nodiscard]] static Value number(double value);
    [[nodiscard]] static Value text(std::string_view value);
    [[nodiscard]] static Value list(const std::vector<Value> &items);
    [[nodiscard]] static Value table(std::vector<Member> members);

    [[nodiscard]] std::string line() const;

  private:
    explicit Value(std::string written);

    std::string written_;
};

struct Member {
    std::string key;
    Value value;
};

}
