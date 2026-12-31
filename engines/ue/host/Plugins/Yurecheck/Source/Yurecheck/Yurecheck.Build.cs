using UnrealBuildTool;

public class Yurecheck : ModuleRules
{
	public Yurecheck(ReadOnlyTargetRules Target) : base(Target)
	{
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;
		bEnableExceptions = true;
		PrivateDependencyModuleNames.AddRange(new string[]
		{
			"Core", "CoreUObject", "Engine", "Json", "RHI", "YurecheckNative",
		});
		if (Target.bBuildEditor)
		{
			PrivateDependencyModuleNames.AddRange(new string[]
			{
				"AnimationCore", "MeshDescription", "SkeletalMeshDescription", "SkeletalMeshUtilitiesCommon",
				"StaticMeshDescription",
			});
		}
	}
}
