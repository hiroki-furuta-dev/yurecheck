#pragma once

#include "Dom/JsonObject.h"
#include "Engine/SkeletalMesh.h"
#include "MeshDescription.h"

#include "yurecheck/bone.hpp"

#include <string>

namespace yurecheck::unreal {

struct Avatar {
    TSharedPtr<FJsonObject> root;
    std::string binary;
};

struct AvatarNode {
    int index;
    Rigid local;
};

[[nodiscard]] Avatar read_avatar(const std::string &glb);
[[nodiscard]] AvatarNode find_node(const Avatar &avatar, const std::string &name);
[[nodiscard]] USkeletalMesh *converted(const FMeshDescription &shape, const FReferenceSkeleton &bones);
[[nodiscard]] USkeletalMesh *skin_mesh(const Avatar &avatar, const std::string &name, const FReferenceSkeleton &bones);

}
