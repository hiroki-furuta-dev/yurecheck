#include "Received.h"

#include "Async/TaskGraphInterfaces.h"
#include "DynamicRHI.h"
#include "HAL/PlatformMisc.h"
#include "HAL/PlatformProcess.h"
#include "Interfaces/IPluginManager.h"
#include "Misc/CommandLine.h"
#include "Misc/DateTime.h"
#include "Misc/EngineVersion.h"
#include "Misc/Parse.h"
#include "Misc/Paths.h"
#include "RHIGlobals.h"
#include "Windows/WindowsHWrapper.h"

#include "yurecheck/sha256.hpp"

#include <fstream>
#include <iterator>
#include <stdexcept>

namespace yurecheck::unreal {

namespace {

constexpr const char *VERSION = "0.1.0";
constexpr const TCHAR *SOLVER = TEXT("yurecheck_refsolver.dll");
constexpr const TCHAR *ANIM_DYNAMICS = IS_MONOLITHIC ? nullptr : TEXT("UnrealEditor-AnimGraphRuntime.dll");
constexpr const TCHAR *CHAOS_CLOTH = IS_MONOLITHIC ? nullptr : TEXT("UnrealEditor-ChaosCloth.dll");
constexpr const TCHAR *KAWAII = IS_MONOLITHIC ? nullptr : TEXT("UnrealEditor-KawaiiPhysics.dll");

json::Value text(const FString &value) {
    return json::Value::text(value.IsEmpty() ? "unknown" : TCHAR_TO_UTF8(*value));
}

std::string digest(const TCHAR *library) {
    void *loaded = library == nullptr ? ::GetModuleHandleW(nullptr) : FPlatformProcess::GetDllHandle(library);
    TCHAR path[MAX_PATH] = {};
    if (loaded == nullptr || ::GetModuleFileNameW(static_cast<HMODULE>(loaded), path, MAX_PATH) == 0) {
        throw std::runtime_error("道具の DLL を読めない。直し方: ue_station で台を作り直す");
    }
    return sha256(contents(path));
}

bool built_in(const std::string &tool) { return tool == "anim_dynamics" || tool == "chaos_cloth"; }

std::string source_digest(const std::string &tool) {
    if (tool == "kawaii") {
        return digest(KAWAII);
    }
    if (built_in(tool)) {
        return digest(tool == "chaos_cloth" ? CHAOS_CLOTH : ANIM_DYNAMICS);
    }
    return digest(SOLVER);
}

json::Value tool_version(const std::string &tool, const json::Value &engine) {
    if (tool == "kawaii") {
        return text(IPluginManager::Get().FindPlugin(TEXT("KawaiiPhysics"))->GetDescriptor().VersionName);
    }
    return built_in(tool) ? engine : json::Value::text(VERSION);
}

FString commit() {
    const std::string found = contents(*FPaths::Combine(FPaths::ProjectDir(), TEXT("commit.txt")));
    return FString(UTF8_TO_TCHAR(found.c_str())).TrimStartAndEnd();
}

}

std::string contents(const std::filesystem::path &path) {
    std::ifstream file(path, std::ios::binary);
    std::string found{std::istreambuf_iterator<char>(file), {}};
    if (!file) {
        throw std::runtime_error("ファイルを読めない: " + path.filename().string() + "。直し方: ue_station で書き直す");
    }
    return found;
}

Sections received(const Job &job) {
    const bool offscreen = FParse::Param(FCommandLine::Get(), TEXT("RenderOffscreen"));
    const TCHAR *shown = offscreen ? TEXT("offscreen") : TEXT("normal");
    const json::Value solver = json::Value::text(source_digest(job.tool));
    const json::Value version = text(FEngineVersion::Current().ToString(EVersionComponent::Changelist));
    const json::Value cpu = json::Value::text("cpu");
    FString system;
    FString release;
    FPlatformMisc::GetOSVersions(system, release);
    return {
        {"run", {{"created_at", text(FDateTime::UtcNow().ToString(TEXT("%Y-%m-%dT%H:%M:%SZ")))}}},
        {"engine",
         {{"version", version},
          {"render", text(GUsingNullRHI ? TEXT("none") : shown)},
          {"rhi", text(GDynamicRHI->GetName())},
          {"job_workers", json::Value::integer(FTaskGraphInterface::Get().GetNumWorkerThreads())}}},
        {"tool",
         {{"version", tool_version(job.tool, version)},
          {"source_sha256", solver},
          {"reference_library_sha256", job.tool == "reference" ? solver : json::Value::null()},
          {"solver_mode", json::Value::table({{"requested", cpu}, {"actual", cpu}})}}},
        {"receiver", {{"version", json::Value::text(VERSION)}, {"commit", text(commit())}}},
        {"machine",
         {{"cpu", text(FPlatformMisc::GetCPUBrand())},
          {"gpu", text(GRHIAdapterName)},
          {"driver", text(GRHIAdapterUserDriverVersion)},
          {"os", text(system + TEXT(" ") + release)}}},
    };
}

}
