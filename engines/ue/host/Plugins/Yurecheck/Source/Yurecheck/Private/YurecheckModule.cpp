#include "AnimDynamicsTool.h"
#include "Avatar.h"
#include "BoneRig.h"
#include "ChaosClothRig.h"
#include "KawaiiTool.h"
#include "Received.h"

#include "Engine/World.h"
#include "HAL/PlatformMemory.h"
#include "HAL/PlatformProcess.h"
#include "HAL/PlatformTime.h"
#include "Interfaces/IPluginManager.h"
#include "Misc/CommandLine.h"
#include "Misc/CoreDelegates.h"
#include "Misc/Parse.h"
#include "Misc/Paths.h"
#include "Modules/ModuleManager.h"
#include "UObject/UObjectGlobals.h"

#include "yurecheck/reference_tool.hpp"
#include "yurecheck/runner.hpp"
#include "yurecheck/sha256.hpp"
#include "yurecheck/timing.hpp"
#include "yurecheck/trace.hpp"

#include <algorithm>
#include <exception>
#include <filesystem>
#include <fstream>
#include <memory>
#include <stdexcept>

DEFINE_LOG_CATEGORY_STATIC(LogYurecheck, Log, All);

namespace yurecheck::unreal {

namespace {

std::unique_ptr<SpringTool> tool(const Job &job, BoneRig &rig) {
    if (job.tool == "off") {
        return nullptr;
    }
    if (job.tool == "reference") {
        return std::make_unique<ReferenceTool>(rig, job);
    }
    if (job.tool == "anim_dynamics") {
        return std::make_unique<AnimDynamicsTool>(rig, job);
    }
    if (job.tool == "kawaii") {
#if WITH_KAWAII_PHYSICS
        return std::make_unique<KawaiiTool>(rig, job);
#else
        throw std::runtime_error("KawaiiPhysics のプラグインが無い台で作られている。"
                                 "直し方: engines/ue/host/Plugins/KawaiiPhysics に置き、台を作り直す");
#endif
    }
    if (job.tool == "chaos_cloth") {
#if WITH_EDITOR
        return std::make_unique<ChaosClothRig>(rig);
#else
        throw std::runtime_error("Chaos Cloth の布は Editor でだけ作れる。直し方: UnrealEditor-Cmd の -game で流す");
#endif
    }
    throw std::invalid_argument("知らない道具: " + job.tool + "。直し方: 受け口と Python の commit をそろえる");
}

void flow(const std::filesystem::path &directory, const std::filesystem::path &path) {
    const Job job = read_job(path);
    const std::string asset = contents(directory / "assets" / job.asset_file);
    if (sha256(asset) != job.asset_sha256) {
        throw std::invalid_argument("素材の SHA-256 が仕事と違う。直し方: 仕事と素材を一緒に書き出し直す");
    }
    BoneRig rig(*GWorld, read_avatar(asset), job);
    const std::unique_ptr<SpringTool> spring = tool(job, rig);
    const Sections given = received(job);
    const std::filesystem::path target = directory / "results" / path.stem();
    StepTiming timing;
    trace::write(target, run_job(job, rig, spring.get(), given, timing));
    trace::write(target, timing.files());
}

std::string attempt(const std::filesystem::path &directory, const std::filesystem::path &path) {
    try {
        flow(directory, path);
        return "";
    } catch (const std::exception &error) {
        return path.stem().string() + ": " + error.what() + "\n";
    }
}

int run(const std::filesystem::path &directory) {
    std::vector<std::filesystem::path> jobs;
    for (const auto &entry : std::filesystem::directory_iterator(directory / "jobs")) {
        if (entry.path().extension() == ".job") {
            jobs.push_back(entry.path());
        }
    }
    std::ranges::sort(jobs);
    std::ofstream failures(directory / "failures.txt", std::ios::binary);
    std::ofstream usage(directory / "usage.tsv", std::ios::binary);
    bool failed = jobs.empty();
    for (const std::filesystem::path &path : jobs) {
        const double start = FPlatformTime::Seconds();
        const std::string problem = attempt(directory, path);
        const double seconds = FPlatformTime::Seconds() - start;
        CollectGarbage(GARBAGE_COLLECTION_KEEPFLAGS);
        failures << problem;
        usage << path.stem().string() << '\t' << seconds << "\t0\t" << FPlatformMemory::GetStats().UsedPhysical << '\n';
        failed = failed || !problem.empty();
        UE_LOG(LogYurecheck, Display, TEXT("%s %s"), path.stem().c_str(), UTF8_TO_TCHAR(problem.c_str()));
    }
    return failed || !failures.flush() || !usage.flush() ? 1 : 0;
}

void begin() {
    FString directory;
    if (!FParse::Value(FCommandLine::Get(), TEXT("-yurecheck="), directory, false)) {
        return;
    }
    int code = 1;
    try {
        code = run(*directory);
    } catch (const std::exception &error) {
        UE_LOG(LogYurecheck, Error, TEXT("%s"), UTF8_TO_TCHAR(error.what()));
    }
    FPlatformMisc::RequestExitWithStatus(code != 0, static_cast<uint8>(code));
}

}

class Module final : public IModuleInterface {
  public:
    void StartupModule() override {
#if !IS_MONOLITHIC
        const FString plugin = IPluginManager::Get().FindPlugin(TEXT("Yurecheck"))->GetBaseDir();
        const FString solver = FPaths::Combine(plugin, TEXT("Binaries/Win64/yurecheck_refsolver.dll"));
        if (FPlatformProcess::GetDllHandle(*FPaths::ConvertRelativePathToFull(solver)) == nullptr) {
            UE_LOG(LogYurecheck, Error, TEXT("参照の DLL を読めない: yurecheck_refsolver.dll"));
        }
#endif
        FCoreDelegates::OnFEngineLoopInitComplete.AddStatic(&begin);
    }
};

}

IMPLEMENT_MODULE(yurecheck::unreal::Module, Yurecheck)
