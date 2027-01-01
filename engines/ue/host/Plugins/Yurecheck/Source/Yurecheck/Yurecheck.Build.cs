using System.IO;
using UnrealBuildTool;

public class Yurecheck : ModuleRules
{
	public Yurecheck(ReadOnlyTargetRules Target) : base(Target)
	{
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;
		bEnableExceptions = true;
		PrivateDependencyModuleNames.AddRange(new string[]
		{
			"AnimationCore", "AnimGraphRuntime", "Chaos", "ChaosCloth", "ClothingSystemRuntimeCommon",
			"ClothingSystemRuntimeInterface", "Core", "CoreUObject", "Engine", "Json", "MeshDescription", "Projects",
			"RHI", "SkeletalMeshDescription", "StaticMeshDescription", "YurecheckNative",
		});
		if (Target.bBuildEditor)
		{
			PrivateDependencyModuleNames.Add("SkeletalMeshUtilitiesCommon");
		}

		bool Kawaii = File.Exists(Path.Combine(PluginDirectory, "..", "KawaiiPhysics", "KawaiiPhysics.uplugin"));
		PrivateDefinitions.Add("WITH_KAWAII_PHYSICS=" + (Kawaii ? "1" : "0"));
		if (Kawaii)
		{
			PrivateDependencyModuleNames.Add("KawaiiPhysics");
		}
	}
}
