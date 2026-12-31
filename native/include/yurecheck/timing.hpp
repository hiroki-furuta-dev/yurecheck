#pragma once

#include "yurecheck/trace.hpp"

#include <chrono>
#include <functional>
#include <ratio>
#include <vector>

namespace yurecheck {

class StepTiming {
  public:
    using Clock = std::function<std::chrono::nanoseconds()>;

    StepTiming();
    explicit StepTiming(Clock clock);

    template <typename Action> void measure(const Action &action) {
        const std::chrono::nanoseconds started = clock_();
        action();
        step_ms_.push_back(std::chrono::duration<double, std::milli>(clock_() - started).count());
    }

    [[nodiscard]] const std::vector<double> &step_ms() const;
    [[nodiscard]] trace::Files files() const;

  private:
    Clock clock_;
    std::vector<double> step_ms_;
};

}
