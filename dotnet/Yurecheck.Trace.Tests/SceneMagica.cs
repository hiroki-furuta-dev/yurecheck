using System;
using System.Collections.Generic;
using System.Threading.Tasks;
using MagicaCloth2;
using UnityEngine;

namespace Yurecheck.Trace.Tests
{
    internal sealed class SceneMagica : MagicaCloth
    {
        private readonly Progress progress;
        private readonly ClothSerializeData2 second = new();

        public SceneMagica(string name)
        {
            this.name = name;
            progress = new Progress(Born);
            Born++;
            SerializeData.selfCollisionConstraint.selfMode = SelfMode;
        }

        public static int Born { get; set; }

        public static SelfCollisionConstraint.SelfCollisionMode SelfMode { get; set; }

        public static List<string> Calls { get; } = new();

        public override string name { get; set; }

        public override ClothProcess Process => progress;

        public override Transform transform => throw new NotSupportedException();

        public override GameObject gameObject => throw new NotSupportedException();

        public override ClothSerializeData2 GetSerializeData2() => second;

        public override bool BuildAndRun()
        {
            Calls.Add($"build {name}");
            _ = Build();
            return true;
        }

        public override void ResetCloth(bool keepPose) => Calls.Add($"reset {name} {keepPose}");

        public override void SetParameterChange() => Calls.Add($"change {name}");

        public override T GetComponent<T>()
            where T : class => throw new NotSupportedException();

        public override T[] GetComponentsInChildren<T>(bool includeInactive) => throw new NotSupportedException();

        public override T[] GetComponentsInChildren<T>() => throw new NotSupportedException();

        private async Task Build()
        {
            int caller = Environment.CurrentManagedThreadId;
            await Task.Run(() => Calls.Count).ConfigureAwait(true);
            progress.Running = Environment.CurrentManagedThreadId == caller;
        }

        private sealed class Progress : ClothProcess
        {
            public Progress(int team)
            {
                TeamId = team;
            }

            public bool Running { get; set; }

            public override int TeamId { get; }

            public override bool IsRunning() => Running;
        }
    }
}
