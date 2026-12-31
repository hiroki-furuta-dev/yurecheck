using UnrealBuildTool;

public class YurecheckHostTarget : TargetRules
{
	public YurecheckHostTarget(TargetInfo Target) : base(Target)
	{
		Type = TargetType.Game;
		DefaultBuildSettings = BuildSettingsVersion.V7;
		IncludeOrderVersion = EngineIncludeOrderVersion.Unreal5_8;
		ExtraModuleNames.Add("YurecheckHost");
	}
}
