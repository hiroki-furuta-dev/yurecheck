#pragma once

#include "Avatar.h"

#include "Engine/SkeletalMesh.h"

#include <vector>

class USkinnedMeshComponent;

namespace yurecheck::unreal {

[[nodiscard]] USkeletalMesh *skin_mesh(const AvatarSkin &skin, const Avatar &avatar, const FReferenceSkeleton &bones);
[[nodiscard]] std::vector<Vec3> skinned_points(USkinnedMeshComponent &component);

}
