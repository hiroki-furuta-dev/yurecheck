#include "BoneRig.h"

#include "SkinMesh.h"

#include "Animation/Skeleton.h"
#include "Engine/World.h"

#include "yurecheck/pose.hpp"

#include <algorithm>
#include <stdexcept>

namespace yurecheck::unreal {

namespace {

FTransform engine(const Rigid &pose) {
    const auto &[position, rotation] = pose;
    return FTransform(FQuat(rotation.x, rotation.y, rotation.z, rotation.w),
                      FVector(position.x, position.y, position.z));
}

Rigid plain(const FTransform &pose) {
    const FVector position = pose.GetTranslation();
    const FQuat rotation = pose.GetRotation();
    return {.position = {position.X, position.Y, position.Z},
            .rotation = {rotation.X, rotation.Y, rotation.Z, rotation.W}};
}

const AvatarNode &only(const Avatar &avatar, const std::string &name) {
    const auto same = [&name](const AvatarNode &node) { return node.name == name; };
    if (std::ranges::count_if(avatar.nodes, same) != 1) {
        throw std::invalid_argument("骨 " + name + " が素材に1本だけでない。直し方: 仕事と同じ素材を読む");
    }
    return *std::ranges::find_if(avatar.nodes, same);
}

FReferenceSkeleton skeleton(const Avatar &avatar, const Job &job) {
    FReferenceSkeleton found;
    FReferenceSkeletonModifier bones(found, nullptr);
    for (const JobBone &bone : job.bones) {
        const AvatarNode &node = only(avatar, bone.name);
        const std::string above = node.parent < 0 ? "" : avatar.nodes.at(node.parent).name;
        if (above != (bone.parent < 0 ? "" : job.bones.at(bone.parent).name)) {
            throw std::invalid_argument("骨 " + bone.name + " の親が仕事と違う。直し方: 仕事と同じ素材を読む");
        }
        const FString name = UTF8_TO_TCHAR(bone.name.c_str());
        bones.Add(FMeshBoneInfo(FName(name), name, bone.parent), engine(to_unreal(node.local)));
    }
    return found;
}

}

BoneRig::BoneRig(UWorld &world, const Avatar &avatar, const Job &job) : actor_(world.SpawnActor<AActor>()) {
    const FReferenceSkeleton bones = skeleton(avatar, job);
    USkeletalMesh *bare = NewObject<USkeletalMesh>();
    bare->SetRefSkeleton(bones);
    bare->CalculateInvRefMatrices();
    bones_.Reset(worn(bare));
    for (const JobMesh &mesh : job.meshes) {
        skins_.emplace(mesh.name, worn(skin_mesh(avatar.skins.at(mesh.name), avatar, bones)));
    }
}

BoneRig::~BoneRig() { actor_->Destroy(); }

UPoseableMeshComponent *BoneRig::worn(USkeletalMesh *mesh) {
    USkeleton *skeleton = NewObject<USkeleton>(mesh);
    skeleton->MergeAllBonesToBoneTree(mesh);
    mesh->SetSkeleton(skeleton);
    UPoseableMeshComponent *made = NewObject<UPoseableMeshComponent>(actor_.Get());
    made->SetSkinnedAssetAndUpdate(mesh);
    made->RegisterComponent();
    return made;
}

std::size_t BoneRig::count() const { return bones_->BoneSpaceTransforms.Num(); }

Rigid BoneRig::local(std::size_t bone) const { return plain(bones_->BoneSpaceTransforms[bone]); }

Rigid BoneRig::world(std::size_t bone) const { return plain(bones_->GetBoneTransform(static_cast<int32>(bone))); }

void BoneRig::place(std::size_t bone, const Rigid &local) {
    bones_->BoneSpaceTransforms[bone] = engine(local);
    bones_->RefreshBoneTransforms();
}

std::vector<Vec3> BoneRig::vertices(const std::string &mesh) const {
    UPoseableMeshComponent &skin = *skins_.at(mesh);
    skin.BoneSpaceTransforms = bones_->BoneSpaceTransforms;
    skin.RefreshBoneTransforms();
    return skinned_points(skin);
}

}
