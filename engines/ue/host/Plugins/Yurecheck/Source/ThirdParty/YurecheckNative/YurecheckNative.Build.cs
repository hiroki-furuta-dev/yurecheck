using System.IO;
using UnrealBuildTool;

public class YurecheckNative : ModuleRules
{
	private static readonly string[] Libraries =
	{
		"yurecheck_reference_tool.lib",
		"yurecheck_job.lib",
		"yurecheck_trace.lib",
		"yurecheck_coordinates.lib",
		"yurecheck_refsolver.lib",
	};

	public YurecheckNative(ReadOnlyTargetRules Target) : base(Target)
	{
		const string Solver = "yurecheck_refsolver.dll";
		string Placed = Path.Combine(ModuleDirectory, "lib", "Win64");
		Type = ModuleType.External;
		PublicSystemIncludePaths.Add(Path.Combine(ModuleDirectory, "include"));
		foreach (string Library in Libraries)
		{
			PublicAdditionalLibraries.Add(Path.Combine(Placed, Library));
		}

		PublicDelayLoadDLLs.Add(Solver);
		RuntimeDependencies.Add(Path.Combine("$(BinaryOutputDir)", Solver), Path.Combine(Placed, Solver));
	}
}
