#include "SkinMesh.h"

#include "Components/SkinnedMeshComponent.h"

#include "yurecheck/pose.hpp"

#include <stdexcept>

#if WITH_EDITOR
#include "BoneWeights.h"
#include "MeshDescription.h"
#include "Rendering/SkeletalMeshLODModel.h"
#include "Rendering/SkeletalMeshModel.h"
#include "Rendering/SkeletalMeshRenderData.h"
#include "SkeletalMeshAttributes.h"
#include "StaticToSkeletalMeshConverter.h"
#endif

namespace yurecheck::unreal {

#if WITH_EDITOR

namespace {

void add_bones(FSkeletalMeshAttributes &shape, const FReferenceSkeleton &bones) {
    for (int32 bone = 0; bone < bones.GetRawBoneNum(); ++bone) {
        const FBoneID made = shape.CreateBone();
        shape.GetBoneNames().Set(made, bones.GetRawRefBoneInfo()[bone].Name);
        shape.GetBoneParentIndices().Set(made, bones.GetRawRefBoneInfo()[bone].ParentIndex);
        shape.GetBonePoses().Set(made, bones.GetRawRefBonePose()[bone]);
    }
}

FMeshDescription described(const AvatarSkin &skin, const Avatar &avatar, const FReferenceSkeleton &bones) {
    FMeshDescription mesh;
    FSkeletalMeshAttributes shape(mesh);
    shape.Register();
    add_bones(shape, bones);
    for (std::size_t index = 0; index < skin.points.size(); ++index) {
        const auto &[x, y, z] = skin.points.at(index);
        const Vec3 point = to_unreal({.position = {x, y, z}, .rotation = {0.0, 0.0, 0.0, 1.0}}).position;
        TArray<UE::AnimationCore::FBoneWeight> weights;
        for (std::size_t place = 0; place < 4; ++place) {
            const std::string &name = avatar.nodes.at(skin.bones.at(skin.joints.at(index).at(place))).name;
            const int32 bone = bones.FindRawBoneIndex(FName(UTF8_TO_TCHAR(name.c_str())));
            weights.Emplace(static_cast<FBoneIndexType>(bone), skin.weights.at(index).at(place));
        }
        const FVertexID vertex = mesh.CreateVertex();
        shape.GetVertexPositions().Set(vertex, FVector3f(FVector(point.x, point.y, point.z)));
        shape.GetVertexSkinWeights().Set(vertex, weights);
    }
    const FPolygonGroupID group = mesh.CreatePolygonGroup();
    for (const Triangle &triangle : reoriented(unreal_to_canonical(), skin.triangles)) {
        TArray<FVertexInstanceID> corners;
        for (const std::uint32_t corner : triangle) {
            corners.Add(mesh.CreateVertexInstance(FVertexID(static_cast<int32>(corner))));
        }
        mesh.CreateTriangle(group, corners);
    }
    return mesh;
}

}

USkeletalMesh *skin_mesh(const AvatarSkin &skin, const Avatar &avatar, const FReferenceSkeleton &bones) {
    const FMeshDescription shape = described(skin, avatar, bones);
    const FMeshDescription *shapes[] = {&shape};
    const TArray<FSkeletalMaterial> materials = {FSkeletalMaterial(nullptr, FName("skin"), FName("skin"))};
    FStaticToSkeletalMeshConverter::FInitializationParams options;
    options.Materials = materials;
    options.bRecomputeNormals = true;
    USkeletalMesh *made = NewObject<USkeletalMesh>();
    if (!FStaticToSkeletalMeshConverter::InitializeSkeletalMeshFromMeshDescriptions(made, shapes, bones, options)) {
        throw std::runtime_error("UE の SkeletalMesh を作れない。直し方: ログの StaticToSkeletalMeshConverter の行を読む");
    }
    return made;
}

std::vector<Vec3> skinned_points(USkinnedMeshComponent &component) {
    const USkeletalMesh *mesh = CastChecked<USkeletalMesh>(component.GetSkinnedAsset());
    const FSkeletalMeshLODRenderData &drawn = mesh->GetResourceForRendering()->LODRenderData[0];
    const FSkeletalMeshLODModel &source = mesh->GetImportedModel()->LODModels[0];
    TArray<FMatrix44f> moves;
    TArray<FVector3f> points;
    component.CacheRefToLocalMatrices(moves);
    USkinnedMeshComponent::ComputeSkinnedPositions(&component, points, moves, drawn, drawn.SkinWeightVertexBuffer);
    std::vector<Vec3> found(source.MaxImportVertex + 1);
    for (int32 index = 0; index < points.Num(); ++index) {
        const FVector point = component.GetComponentTransform().TransformPosition(FVector(points[index]));
        found.at(source.MeshToImportVertexMap[index]) = {point.X, point.Y, point.Z};
    }
    return found;
}

#else

USkeletalMesh *skin_mesh(const AvatarSkin &, const Avatar &, const FReferenceSkeleton &) {
    throw std::runtime_error("素材のメッシュはエディタのビルドだけで作れる。直し方: UnrealEditor-Cmd の -game で流す");
}

std::vector<Vec3> skinned_points(USkinnedMeshComponent &) { return {}; }

#endif

}
