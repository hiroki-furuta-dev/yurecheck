using UnrealBuildTool;

public class Yurecheck : ModuleRules
{
	public Yurecheck(ReadOnlyTargetRules Target) : base(Target)
	{
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;
		bEnableExceptions = true;
		PrivateDependencyModuleNames.AddRange(new string[]
		{
			"AnimationCore", "Core", "CoreUObject", "Engine", "Json", "MeshDescription", "RHI",
			"SkeletalMeshDescription", "StaticMeshDescription", "YurecheckNative",
		});
		if (Target.bBuildEditor)
		{
			PrivateDependencyModuleNames.Add("SkeletalMeshUtilitiesCommon");
		}
	}
}
