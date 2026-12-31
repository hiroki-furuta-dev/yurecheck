#include "Avatar.h"

#include "Dom/JsonObject.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"

#include <cstring>
#include <stdexcept>
#include <string_view>

namespace yurecheck::unreal {

namespace {

constexpr std::size_t JSON_START = 20;
constexpr std::size_t CHUNK_HEAD = 8;
constexpr int UNSIGNED_SHORT = 5123;
constexpr int UNSIGNED_INT = 5125;
constexpr int FLOATING = 5126;

using Table = TSharedPtr<FJsonObject>;

struct Document {
    Table root;
    std::string_view binary;
};

[[noreturn]] void refuse(const std::string &reason) {
    throw std::invalid_argument("素材の GLB を読めない: " + reason + "。直し方: 仕事と素材を一緒に書き出し直す");
}

Document opened(const std::string &glb) {
    std::uint32_t size = 0;
    if (glb.size() < JSON_START || !glb.starts_with("glTF")) {
        refuse("glTF の頭書きが無い");
    }
    std::memcpy(&size, glb.data() + JSON_START - CHUNK_HEAD, sizeof(size));
    if (glb.size() - JSON_START < size) {
        refuse("JSON の長さがファイルを超える");
    }
    const FUTF8ToTCHAR text(glb.data() + JSON_START, static_cast<int32>(size));
    Document found;
    if (!FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(FString(text.Length(), text.Get())), found.root)) {
        refuse("JSON が壊れている");
    }
    found.binary = std::string_view(glb).substr(FMath::Min(glb.size(), JSON_START + size + CHUNK_HEAD));
    return found;
}

Table entry(const Table &table, const TCHAR *list, int index) {
    const TArray<TSharedPtr<FJsonValue>> *items = nullptr;
    if (!table->TryGetArrayField(list, items) || !items->IsValidIndex(index)) {
        refuse(std::string(TCHAR_TO_UTF8(list)) + " の " + std::to_string(index) + " 番が無い");
    }
    return (*items)[index]->AsObject();
}

std::vector<double> numbers(const Table &table, const TCHAR *key, std::vector<double> found) {
    const TArray<TSharedPtr<FJsonValue>> *items = nullptr;
    if (table->TryGetArrayField(key, items)) {
        found.clear();
        for (const TSharedPtr<FJsonValue> &item : *items) {
            found.push_back(item->AsNumber());
        }
    }
    return found;
}

template <typename Item> std::vector<Item> items(const Document &file, int index, int component, std::size_t width) {
    const Table accessor = entry(file.root, TEXT("accessors"), index);
    const Table view = entry(file.root, TEXT("bufferViews"), accessor->GetIntegerField(TEXT("bufferView")));
    const std::size_t bytes = accessor->GetIntegerField(TEXT("count")) * width;
    const std::size_t start = view->GetIntegerField(TEXT("byteOffset"));
    if (accessor->GetIntegerField(TEXT("componentType")) != component || view->HasField(TEXT("byteStride")) ||
        bytes % sizeof(Item) != 0 || start + bytes > file.binary.size()) {
        refuse("accessor " + std::to_string(index) + " の型か長さが合わない");
    }
    std::vector<Item> found(bytes / sizeof(Item));
    std::memcpy(found.data(), file.binary.data() + start, bytes);
    return found;
}

AvatarSkin skin(const Document &file, const Table &node) {
    const Table mesh = entry(file.root, TEXT("meshes"), node->GetIntegerField(TEXT("mesh")));
    const Table part = entry(mesh, TEXT("primitives"), 0);
    const Table named = part->GetObjectField(TEXT("attributes"));
    AvatarSkin found{
        .points = items<std::array<float, 3>>(file, named->GetIntegerField(TEXT("POSITION")), FLOATING, 12),
        .joints =
            items<std::array<std::uint16_t, 4>>(file, named->GetIntegerField(TEXT("JOINTS_0")), UNSIGNED_SHORT, 8),
        .weights = items<std::array<float, 4>>(file, named->GetIntegerField(TEXT("WEIGHTS_0")), FLOATING, 16),
        .triangles = items<Triangle>(file, part->GetIntegerField(TEXT("indices")), UNSIGNED_INT, 4),
        .bones = {},
    };
    const Table bound = entry(file.root, TEXT("skins"), node->GetIntegerField(TEXT("skin")));
    for (const double joint : numbers(bound, TEXT("joints"), {})) {
        found.bones.push_back(static_cast<std::size_t>(joint));
    }
    return found;
}

}

Avatar read_avatar(const std::string &glb) {
    const Document file = opened(glb);
    Avatar found;
    const std::size_t count = file.root->GetArrayField(TEXT("nodes")).Num();
    std::vector<std::int32_t> parents(count, -1);
    for (std::size_t index = 0; index < count; ++index) {
        const Table node = entry(file.root, TEXT("nodes"), static_cast<int>(index));
        const std::string name = TCHAR_TO_UTF8(*node->GetStringField(TEXT("name")));
        const std::vector<double> place = numbers(node, TEXT("translation"), {0.0, 0.0, 0.0});
        const std::vector<double> turn = numbers(node, TEXT("rotation"), {0.0, 0.0, 0.0, 1.0});
        found.nodes.push_back({.name = name,
                               .parent = -1,
                               .local = {.position = {place.at(0), place.at(1), place.at(2)},
                                         .rotation = {turn.at(0), turn.at(1), turn.at(2), turn.at(3)}}});
        for (const double child : numbers(node, TEXT("children"), {})) {
            parents.at(static_cast<std::size_t>(child)) = static_cast<std::int32_t>(index);
        }
        if (node->HasField(TEXT("skin"))) {
            found.skins.emplace(name, skin(file, node));
        }
    }
    for (std::size_t index = 0; index < count; ++index) {
        found.nodes.at(index).parent = parents.at(index);
    }
    return found;
}

}
