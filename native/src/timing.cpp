#include "yurecheck/timing.hpp"

#include "yurecheck/json.hpp"
#include "yurecheck/trace.hpp"

#include <chrono>
#include <utility>
#include <vector>

namespace yurecheck {

using json::Value;

StepTiming::StepTiming()
    : StepTiming([] {
          return std::chrono::duration_cast<std::chrono::nanoseconds>(
              std::chrono::steady_clock::now().time_since_epoch());
      }) {}

StepTiming::StepTiming(Clock clock) : clock_(std::move(clock)) {}

const std::vector<double> &StepTiming::step_ms() const { return step_ms_; }

trace::Files StepTiming::files() const {
    std::vector<Value> steps;
    steps.reserve(step_ms_.size());
    for (const double value : step_ms_) {
        steps.push_back(Value::number(value));
    }
    const Value whole = Value::table({
        {.key = "schema", .value = Value::text("yurecheck.timing/1.0.0")},
        {.key = "step_ms", .value = Value::list(steps)},
        {.key = "gpu_ms", .value = Value::null()},
    });
    return {{"timing.json", whole.line()}};
}

}
