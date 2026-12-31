#pragma once

#include "yurecheck/job.hpp"
#include "yurecheck/rig.hpp"
#include "yurecheck/timing.hpp"
#include "yurecheck/trace.hpp"

namespace yurecheck {

[[nodiscard]] trace::Recording run_job(const Job &job, Rig &rig, SpringTool *tool, const Sections &received);
[[nodiscard]] trace::Recording run_job(const Job &job, Rig &rig, SpringTool *tool, const Sections &received,
                                       StepTiming &timing);

}
