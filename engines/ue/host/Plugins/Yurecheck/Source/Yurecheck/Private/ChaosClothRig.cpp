#include "ChaosClothRig.h"

#if WITH_EDITOR

#include "Stepping.h"

#include "ChaosCloth/ChaosClothConfig.h"
#include "ChaosCloth/ChaosClothingSimulation.h"
#include "ChaosCloth/ChaosClothingSimulationCloth.h"
#include "ChaosCloth/ChaosClothingSimulationSolver.h"
#include "ClothingAsset.h"
#include "ClothingSimulationInstance.h"
#include "Misc/App.h"
#include "Rendering/SkeletalMeshLODModel.h"
#include "Rendering/SkeletalMeshModel.h"
#include "SkeletalMeshAttributes.h"
#include "SkeletalRenderPublic.h"
#include "SkinnedAssetCompiler.h"

#include "yurecheck/pose.hpp"

#include <stdexcept>

namespace yurecheck::unreal {

namespace {

constexpr const char *CLOTH = "yrcf";

constexpr std::uint32_t ACROSS = 4;
constexpr std::uint32_t DOWN = 5;
constexpr double SPACING_M = 0.05;
constexpr double HEIGHT_M = 1.0;
constexpr double GRAVITY_CM = -981.0;
constexpr float LOOSE_CM = 100000.0F;

std::vector<FVector3f> sheet() {
    std::vector<FVector3f> found;
    for (std::uint32_t index = 0; index < ACROSS * DOWN; ++index) {
        const double across = (index % ACROSS - (ACROSS - 1) / 2.0) * SPACING_M;
        const Vec3 flat = {across, HEIGHT_M, index / ACROSS * SPACING_M};
        const Vec3 point = to_unreal({.position = flat, .rotation = {0.0, 0.0, 0.0, 1.0}}).position;
        found.emplace_back(FVector(point.x, point.y, point.z));
    }
    return found;
}

std::vector<Triangle> faces() {
    std::vector<Triangle> found;
    for (std::uint32_t here = 0; here < ACROSS * (DOWN - 1); ++here) {
        if (here % ACROSS + 1 < ACROSS) {
            found.push_back({here, here + ACROSS, here + ACROSS + 1});
            found.push_back({here, here + ACROSS + 1, here + 1});
        }
    }
    return reoriented(unreal_to_canonical(), found);
}

FMeshDescription described() {
    FMeshDescription found;
    FSkeletalMeshAttributes shape(found);
    shape.Register();
    for (const FVector3f &point : sheet()) {
        const FVertexID vertex = found.CreateVertex();
        TArray<UE::AnimationCore::FBoneWeight> held;
        held.Emplace(static_cast<FBoneIndexType>(0), 1.0F);
        shape.GetVertexPositions().Set(vertex, point);
        shape.GetVertexSkinWeights().Set(vertex, held);
    }
    const FPolygonGroupID group = found.CreatePolygonGroup();
    for (const Triangle &corners : faces()) {
        TArray<FVertexInstanceID> placed;
        for (const std::uint32_t corner : corners) {
            placed.Add(found.CreateVertexInstance(FVertexID(static_cast<int32>(corner))));
        }
        found.CreateTriangle(group, placed);
    }
    return found;
}

UClothingAssetCommon *simulated(USkeletalMesh *mesh) {
    struct Opened : UClothingAssetCommon {
        using UClothingAssetBase::AssetGuid;
    };
    const std::vector<FVector3f> points = sheet();
    UClothingAssetCommon *made = NewObject<UClothingAssetCommon>(mesh, CLOTH);
    made->*(&Opened::AssetGuid) = FGuid(1, 2, 3, 4);
    made->AddNewLod();
    made->UsedBoneNames = {mesh->GetRefSkeleton().GetBoneName(0)};
    FClothPhysicalMeshData &shape = made->LodData[0].PhysicalMeshData;
    shape.Reset(static_cast<int32>(points.size()), 0);
    for (const Triangle &corners : faces()) {
        shape.Indices.Append(corners.data(), static_cast<int32>(corners.size()));
    }
    FPointWeightMap &reach = shape.FindOrAddWeightMap(EWeightMapTargetCommon::MaxDistance);
    reach.Initialize(static_cast<int32>(points.size()));
    for (std::size_t index = 0; index < points.size(); ++index) {
        const int32 place = static_cast<int32>(index);
        shape.Vertices[place] = points.at(index);
        shape.Normals[place] = FVector3f::UpVector;
        shape.BoneData[place].NumInfluences = 1;
        shape.BoneData[place].BoneIndices[0] = 0;
        shape.BoneData[place].BoneWeights[0] = 1.0F;
        reach.Values[place] = index == 0 || index == ACROSS - 1 ? 0.0F : LOOSE_CM;
    }
    mesh->AddClothingAsset(made);
    made->PostUpdateAllAssets();
    UChaosClothConfig *config = made->GetClothConfig<UChaosClothConfig>();
    config->bUseGravityOverride = true;
    config->Gravity = FVector(0.0, 0.0, GRAVITY_CM);
    made->RefreshBoneMapping(mesh);
    made->InvalidateAllCachedData();
    return made;
}

bool bound(USkeletalMesh *mesh, UClothingAssetCommon *cloth) {
    FScopedSkeletalMeshPostEditChange rebuilt(mesh);
    const bool found = cloth->BindToSkeletalMesh(mesh, 0, 0, 0);
    FSkeletalMeshLODModel &model = mesh->GetImportedModel()->LODModels[0];
    const FSkelMeshSection &section = model.Sections[0];
    FSkelMeshSourceSectionUserData &kept = model.UserSectionsData.FindOrAdd(section.OriginalDataSectionIndex);
    kept.CorrespondClothAssetIndex = section.CorrespondClothAssetIndex;
    kept.ClothingData = section.ClothingData;
    return found;
}

USkeletalMesh *woven(const USkeletalMesh &worn) {
    USkeletalMesh *made = converted(described(), worn.GetRefSkeleton());
    made->SetSkeleton(const_cast<USkeleton *>(worn.GetSkeleton()));
    FSkinnedAssetCompilingManager::Get().FinishAllCompilation();
    const bool found = bound(made, simulated(made));
    FSkinnedAssetCompilingManager::Get().FinishAllCompilation();
    if (found && made->HasActiveClothingAssetsForLOD(0)) {
        return made;
    }
    throw std::runtime_error("Chaos Cloth の布を作れない。直し方: UnrealEditor-Cmd の -game で流し、ログを読む");
}

}

ChaosClothRig::ChaosClothRig(BoneRig &rig)
    : rig_(&rig), skin_(NewObject<USkeletalMeshComponent>(rig.leader().GetOwner())) {
    switch_off(TEXT("p.ChaosCloth.UseTimeStepSmoothing"));
    skin_->SetSkeletalMeshAsset(woven(*CastChecked<USkeletalMesh>(rig.leader().GetSkinnedAsset())));
    skin_->RegisterComponent();
    skin_->SetLeaderPoseComponent(&rig.leader());
    skin_->RecreateClothingActors();
    if (skin_->GetClothingSimulationInstances().IsEmpty()) {
        throw std::runtime_error("Chaos Cloth の計算が始まらない。直し方: ChaosCloth のプラグインを有効にする");
    }
    rig.wear(this);
}

ChaosClothRig::~ChaosClothRig() { rig_->wear(nullptr); }

std::vector<std::string> ChaosClothRig::solver_meshes() const { return {CLOTH}; }

std::vector<std::string> ChaosClothRig::render_meshes() const {
    return FApp::CanEverRender() ? solver_meshes() : std::vector<std::string>{};
}

std::vector<Vec3> ChaosClothRig::solver_vertices(const std::string &) const {
    PRAGMA_DISABLE_DEPRECATION_WARNINGS
    FClothingSimulationInstance &running =
        const_cast<FClothingSimulationInstance &>(skin_->GetClothingSimulationInstances()[0]);
    const Chaos::FClothingSimulationSolver *solver =
        static_cast<Chaos::FClothingSimulation *>(running.GetClothingSimulation())->GetSolver();
    PRAGMA_ENABLE_DEPRECATION_WARNINGS
    std::vector<Vec3> found;
    for (const auto &particle : solver->GetCloths()[0]->GetParticlePositions(solver)) {
        const FVector point = solver->GetLocalSpaceScale() * FVector(particle) + solver->GetLocalSpaceLocation();
        found.push_back({point.X, point.Y, point.Z});
    }
    return found;
}

std::vector<Vec3> ChaosClothRig::render_vertices(const std::string &) const {
    std::vector<Vec3> found;
    TArray<FFinalSkinVertex> drawn;
    skin_->GetCPUSkinnedVertices(drawn, 0);
    const FSkeletalMeshLODModel &source = skin_->GetSkeletalMeshAsset()->GetImportedModel()->LODModels[0];
    found.resize(source.MaxImportVertex + 1);
    for (int32 index = 0; index < drawn.Num(); ++index) {
        const FVector point = skin_->GetComponentTransform().TransformPosition(FVector(drawn[index].Position));
        found.at(source.MeshToImportVertexMap[index]) = {point.X, point.Y, point.Z};
    }
    return found;
}

void ChaosClothRig::reset() { skin_->ForceClothNextUpdateTeleportAndReset(); }

void ChaosClothRig::adjust(std::size_t, const Joint &) {
    throw std::invalid_argument("Chaos Cloth の布に、骨の関節のつまみは渡せない。直し方: つまみの無い仕事を渡す");
}

double ChaosClothRig::advance(double dt) {
    const float step = step_length(dt);
    skin_->ClothTickFunction.ExecuteTick(step, LEVELTICK_All, ENamedThreads::GameThread, nullptr);
    skin_->WaitForExistingParallelClothSimulation_GameThread();
    if (skin_->GetCurrentClothingData_AnyThread().IsEmpty()) {
        throw std::runtime_error("Chaos Cloth の計算の結果が無い。直し方: 布の計算が止められていないかを確かめる");
    }
    return step;
}

}

#endif
