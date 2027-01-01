#include "Stepping.h"

#include "HAL/IConsoleManager.h"
#include "PhysicsEngine/PhysicsSettings.h"

#include <stdexcept>
#include <string>

namespace yurecheck::unreal {

void switch_off(const TCHAR *variable) {
    IConsoleVariable *found = IConsoleManager::Get().FindConsoleVariable(variable);
    if (found == nullptr) {
        throw std::runtime_error("コンソール変数が無い: " + std::string(TCHAR_TO_UTF8(variable)) +
                                 "。直し方: UE の版を 5.8 にそろえる");
    }
    found->Set(0);
}

float step_length(double dt) {
    const float step = static_cast<float>(dt);
    if (step > UPhysicsSettings::Get()->MaxPhysicsDeltaTime) {
        throw std::invalid_argument("刻み " + std::to_string(dt) +
                                    " 秒は、UE が黙って切り詰める長さ。直し方: 1/30 秒以下の刻みで流す");
    }
    return step;
}

}
