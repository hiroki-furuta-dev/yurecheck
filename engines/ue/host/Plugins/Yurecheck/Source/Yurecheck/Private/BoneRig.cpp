#include "BoneRig.h"

#include "Animation/Skeleton.h"
#include "Engine/World.h"
#include "Rendering/SkeletalMeshLODModel.h"
#include "Rendering/SkeletalMeshModel.h"
#include "Rendering/SkeletalMeshRenderData.h"

#include "yurecheck/pose.hpp"

namespace yurecheck::unreal {

namespace {

FTransform engine(const Rigid &pose) {
    const auto &[place, turn] = pose;
    return FTransform(FQuat(turn.x, turn.y, turn.z, turn.w), FVector(place.x, place.y, place.z));
}

Rigid plain(const FTransform &pose) {
    const FVector place = pose.GetTranslation();
    const FQuat turn = pose.GetRotation();
    return {.position = {place.X, place.Y, place.Z}, .rotation = {turn.X, turn.Y, turn.Z, turn.W}};
}

FReferenceSkeleton skeleton(const Avatar &avatar, const Job &job) {
    FReferenceSkeleton found;
    FReferenceSkeletonModifier bones(found, nullptr);
    for (const JobBone &bone : job.bones) {
        const FString name = UTF8_TO_TCHAR(bone.name.c_str());
        const Rigid rest = to_unreal(find_node(avatar, bone.name).local);
        bones.Add(FMeshBoneInfo(FName(name), name, bone.parent), engine(rest));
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
        skins_.emplace(mesh.name, worn(skin_mesh(avatar, mesh.name, bones)));
    }
}

BoneRig::~BoneRig() { actor_->Destroy(); }

UPoseableMeshComponent *BoneRig::worn(USkeletalMesh *mesh) {
    USkeleton *made = NewObject<USkeleton>(mesh);
    made->MergeAllBonesToBoneTree(mesh);
    mesh->SetSkeleton(made);
    UPoseableMeshComponent *found = NewObject<UPoseableMeshComponent>(actor_.Get());
    found->SetSkinnedAssetAndUpdate(mesh);
    found->RegisterComponent();
    return found;
}

std::size_t BoneRig::count() const { return bones_->BoneSpaceTransforms.Num(); }

Rigid BoneRig::local(std::size_t bone) const { return plain(bones_->BoneSpaceTransforms[bone]); }

Rigid BoneRig::world(std::size_t bone) const { return plain(bones_->GetBoneTransform(static_cast<int32>(bone))); }

void BoneRig::place(std::size_t bone, const Rigid &local) {
    bones_->BoneSpaceTransforms[bone] = engine(local);
    bones_->RefreshBoneTransforms();
}

std::vector<Vec3> BoneRig::vertices(const std::string &mesh) const {
    std::vector<Vec3> found;
#if WITH_EDITOR
    UPoseableMeshComponent *skin = skins_.at(mesh).Get();
    skin->BoneSpaceTransforms = bones_->BoneSpaceTransforms;
    skin->RefreshBoneTransforms();
    const USkeletalMesh *asset = CastChecked<USkeletalMesh>(skin->GetSkinnedAsset());
    const FSkeletalMeshLODRenderData &drawn = asset->GetResourceForRendering()->LODRenderData[0];
    const FSkeletalMeshLODModel &source = asset->GetImportedModel()->LODModels[0];
    TArray<FMatrix44f> moves;
    TArray<FVector3f> points;
    skin->CacheRefToLocalMatrices(moves);
    USkinnedMeshComponent::ComputeSkinnedPositions(skin, points, moves, drawn, drawn.SkinWeightVertexBuffer);
    found.resize(source.MaxImportVertex + 1);
    for (int32 index = 0; index < points.Num(); ++index) {
        const FVector point = skin->GetComponentTransform().TransformPosition(FVector(points[index]));
        found.at(source.MeshToImportVertexMap[index]) = {point.X, point.Y, point.Z};
    }
#endif
    return found;
}

}
