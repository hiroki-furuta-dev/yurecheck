#include "Avatar.h"

#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "SkeletalMeshAttributes.h"
#if WITH_EDITOR
#include "StaticToSkeletalMeshConverter.h"
#endif

#include "yurecheck/pose.hpp"

#include <array>
#include <cstring>
#include <stdexcept>

namespace yurecheck::unreal {

namespace {

constexpr std::size_t JSON_START = 20;
constexpr std::size_t CHUNK_HEAD = 8;

using Table = TSharedPtr<FJsonObject>;

[[noreturn]] void refuse(const std::string &reason) {
    throw std::invalid_argument("素材の GLB を読めない: " + reason + "。直し方: 仕事と素材を一緒に書き出し直す");
}

Table entry(const Table &table, const TCHAR *list, int index) {
    const TArray<TSharedPtr<FJsonValue>> *items = nullptr;
    if (!table->TryGetArrayField(list, items) || !items->IsValidIndex(index)) {
        refuse(std::string(TCHAR_TO_UTF8(list)) + " の " + std::to_string(index) + " 番が無い");
    }
    return (*items)[index]->AsObject();
}

std::array<double, 4> numbers(const Table &table, const TCHAR *key, std::array<double, 4> found) {
    const TArray<TSharedPtr<FJsonValue>> *items = nullptr;
    if (table->TryGetArrayField(key, items)) {
        for (std::size_t place = 0; place < items->Num(); ++place) {
            found.at(place) = (*items)[place]->AsNumber();
        }
    }
    return found;
}

template <typename Item> std::vector<Item> items(const Avatar &avatar, const Table &from, const TCHAR *key, int type) {
    const Table accessor = entry(avatar.root, TEXT("accessors"), from->GetIntegerField(key));
    const Table view = entry(avatar.root, TEXT("bufferViews"), accessor->GetIntegerField(TEXT("bufferView")));
    const std::size_t bytes = view->GetIntegerField(TEXT("byteLength"));
    const std::size_t start = view->GetIntegerField(TEXT("byteOffset"));
    if (accessor->GetIntegerField(TEXT("componentType")) != type || view->HasField(TEXT("byteStride")) ||
        bytes % sizeof(Item) != 0 || start + bytes > avatar.binary.size()) {
        refuse(std::string(TCHAR_TO_UTF8(key)) + " の型か長さが合わない");
    }
    std::vector<Item> found(bytes / sizeof(Item));
    std::memcpy(found.data(), avatar.binary.data() + start, bytes);
    return found;
}

FMeshDescription described(const Avatar &avatar, const Table &node, const FReferenceSkeleton &bones) {
    const Table mesh = entry(avatar.root, TEXT("meshes"), node->GetIntegerField(TEXT("mesh")));
    const Table part = entry(mesh, TEXT("primitives"), 0);
    const Table named = part->GetObjectField(TEXT("attributes"));
    const auto points = items<std::array<float, 3>>(avatar, named, TEXT("POSITION"), 5126);
    const auto joints = items<std::array<std::uint16_t, 4>>(avatar, named, TEXT("JOINTS_0"), 5123);
    const auto weights = items<std::array<float, 4>>(avatar, named, TEXT("WEIGHTS_0"), 5126);
    const Table skin = entry(avatar.root, TEXT("skins"), node->GetIntegerField(TEXT("skin")));
    const TArray<TSharedPtr<FJsonValue>> &order = skin->GetArrayField(TEXT("joints"));
    FMeshDescription found;
    FSkeletalMeshAttributes shape(found);
    shape.Register();
    for (std::size_t index = 0; index < points.size(); ++index) {
        const auto &[x, y, z] = points.at(index);
        const Vec3 point = to_unreal({.position = {x, y, z}, .rotation = {0.0, 0.0, 0.0, 1.0}}).position;
        TArray<UE::AnimationCore::FBoneWeight> held;
        for (std::size_t place = 0; place < 4; ++place) {
            const int joint = static_cast<int>(order[joints.at(index).at(place)]->AsNumber());
            const FName bone(entry(avatar.root, TEXT("nodes"), joint)->GetStringField(TEXT("name")));
            held.Emplace(static_cast<FBoneIndexType>(bones.FindRawBoneIndex(bone)), weights.at(index).at(place));
        }
        const FVertexID vertex = found.CreateVertex();
        shape.GetVertexPositions().Set(vertex, FVector3f(FVector(point.x, point.y, point.z)));
        shape.GetVertexSkinWeights().Set(vertex, held);
    }
    const FPolygonGroupID group = found.CreatePolygonGroup();
    const std::vector<Triangle> triangles = items<Triangle>(avatar, part, TEXT("indices"), 5125);
    for (const Triangle &corners : reoriented(unreal_to_canonical(), triangles)) {
        TArray<FVertexInstanceID> placed;
        for (const std::uint32_t corner : corners) {
            placed.Add(found.CreateVertexInstance(FVertexID(static_cast<int32>(corner))));
        }
        found.CreateTriangle(group, placed);
    }
    return found;
}

}

Avatar read_avatar(const std::string &glb) {
    std::uint32_t size = 0;
    if (glb.size() < JSON_START + CHUNK_HEAD || !glb.starts_with("glTF")) {
        refuse("glTF の頭書きが無い");
    }
    std::memcpy(&size, glb.data() + JSON_START - CHUNK_HEAD, sizeof(size));
    if (glb.size() - JSON_START - CHUNK_HEAD < size) {
        refuse("JSON の長さがファイルを超える");
    }
    const FUTF8ToTCHAR text(glb.data() + JSON_START, static_cast<int32>(size));
    Avatar found{.root = nullptr, .binary = glb.substr(JSON_START + size + CHUNK_HEAD)};
    if (!FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(FString(text.Length(), text.Get())), found.root)) {
        refuse("JSON が壊れている");
    }
    return found;
}

AvatarNode find_node(const Avatar &avatar, const std::string &name) {
    std::vector<AvatarNode> found;
    for (int index = 0; index < avatar.root->GetArrayField(TEXT("nodes")).Num(); ++index) {
        const Table node = entry(avatar.root, TEXT("nodes"), index);
        if (node->GetStringField(TEXT("name")) == UTF8_TO_TCHAR(name.c_str())) {
            const auto [x, y, z, unused] = numbers(node, TEXT("translation"), {});
            const auto [turn_x, turn_y, turn_z, turn_w] = numbers(node, TEXT("rotation"), {0.0, 0.0, 0.0, 1.0});
            found.push_back({index, {.position = {x, y, z}, .rotation = {turn_x, turn_y, turn_z, turn_w}}});
        }
    }
    if (found.size() != 1) {
        refuse("名前が " + name + " の節が " + std::to_string(found.size()) + " 個ある");
    }
    return found.front();
}

USkeletalMesh *converted(const FMeshDescription &shape, const FReferenceSkeleton &bones) {
#if WITH_EDITOR
    const FMeshDescription *shapes[] = {&shape};
    const TArray<FSkeletalMaterial> materials = {FSkeletalMaterial(nullptr, FName("skin"), FName("skin"))};
    FStaticToSkeletalMeshConverter::FInitializationParams options;
    options.Materials = materials;
    options.bRecomputeNormals = true;
    USkeletalMesh *made = NewObject<USkeletalMesh>();
    if (FStaticToSkeletalMeshConverter::InitializeSkeletalMeshFromMeshDescriptions(made, shapes, bones, options)) {
        return made;
    }
#endif
    throw std::runtime_error("UE の SkeletalMesh を作れない。直し方: UnrealEditor-Cmd の -game で流し、ログを読む");
}

USkeletalMesh *skin_mesh(const Avatar &avatar, const std::string &name, const FReferenceSkeleton &bones) {
    const Table node = entry(avatar.root, TEXT("nodes"), find_node(avatar, name).index);
    return converted(described(avatar, node, bones), bones);
}

}
