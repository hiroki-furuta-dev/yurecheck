#pragma once

#include "CoreMinimal.h"

namespace yurecheck::unreal {

void switch_off(const TCHAR *variable);
[[nodiscard]] float step_length(double dt);

}
