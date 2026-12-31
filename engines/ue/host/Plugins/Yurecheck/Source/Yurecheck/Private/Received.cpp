#include "Received.h"

#include "Async/TaskGraphInterfaces.h"
#include "DynamicRHI.h"
#include "HAL/PlatformMisc.h"
#include "HAL/PlatformProcess.h"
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

json::Value text(const FString &value) {
    return json::Value::text(value.IsEmpty() ? "unknown" : TCHAR_TO_UTF8(*value));
}

std::string solver_digest() {
    void *loaded = FPlatformProcess::GetDllHandle(SOLVER);
    TCHAR path[MAX_PATH] = {};
    if (loaded == nullptr || ::GetModuleFileNameW(static_cast<HMODULE>(loaded), path, MAX_PATH) == 0) {
        throw std::runtime_error("参照の DLL を読めない。直し方: ue_station で台を作り直す");
    }
    return sha256(contents(path));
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
    const json::Value solver = json::Value::text(solver_digest());
    const json::Value cpu = json::Value::text("cpu");
    FString system;
    FString release;
    FPlatformMisc::GetOSVersions(system, release);
    return {
        {"run", {{"created_at", text(FDateTime::UtcNow().ToString(TEXT("%Y-%m-%dT%H:%M:%SZ")))}}},
        {"engine",
         {{"version", text(FEngineVersion::Current().ToString(EVersionComponent::Changelist))},
          {"render", text(GUsingNullRHI ? TEXT("none") : shown)},
          {"rhi", text(GDynamicRHI->GetName())},
          {"job_workers", json::Value::integer(FTaskGraphInterface::Get().GetNumWorkerThreads())}}},
        {"tool",
         {{"version", json::Value::text(VERSION)},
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
