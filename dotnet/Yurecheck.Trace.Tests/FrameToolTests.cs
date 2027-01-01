using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Threading.Tasks;
using Xunit;
using Yurecheck.Magica;

namespace Yurecheck.Trace.Tests
{
    public class FrameToolTests
    {
        private static readonly Vector3d[] Rest =
        {
            new Vector3d(0.25, 1.0, 0.5),
            new Vector3d(0.5, 0.25, 0.125),
            new Vector3d(0.125, 0.5, 0.25),
            new Vector3d(0.375, 0.125, 0.5),
        };

        private static readonly string[] EachTick = { "frame", "advance", "read" };

        [Fact]
        public async Task フレームをまたぐ道具は刻みごとに1フレーム待ってから布を読む()
        {
            var order = new List<string>();
            var frames = new Queue<TaskCompletionSource>();
            JobVector vector = VectorFile.Job("job_cloth.vectors");
            Job job = Framed(vector);
            var rig = new WatchedRig(job.BoneParents, () => order.Add("read"));
            long now = 0;
            var timing = new StepTiming(() => now);
            using var tool = new FrameTool(order, frames);
            Task<Recording> flowing = JobRunner.RunAsync(job, rig, tool, vector.Received, timing);
            for (int tick = 0; tick < job.Ticks.Count; tick++)
            {
                Assert.False(flowing.IsCompleted);
                Assert.Equal("frame", order.Last());
                Assert.Equal((tick * EachTick.Length) + 1, order.Count);
                now += 2 * Stopwatch.Frequency;
                frames.Dequeue().SetResult();
            }

            Recording found = await flowing.ConfigureAwait(true);
            Assert.Empty(frames);
            Assert.Equal(Enumerable.Repeat(EachTick, job.Ticks.Count).SelectMany(step => step), order);
            Assert.Equal(Enumerable.Repeat(2000.0, job.Ticks.Count), timing.StepMilliseconds);
            Assert.Equal(job.Ticks.Count, found.Ticks.Count);
        }

        [Fact]
        public void フレームの終わりが別のスレッドから届いても計算と時計と読み戻しは呼んだスレッドで続く()
        {
            int caller = Environment.CurrentManagedThreadId;
            var threads = new ConcurrentQueue<int>();
            JobVector vector = VectorFile.Job("job_cloth.vectors");
            Job job = Framed(vector);
            var rig = new WatchedRig(job.BoneParents, () => threads.Enqueue(Environment.CurrentManagedThreadId));
            var timing = new StepTiming(() =>
            {
                threads.Enqueue(Environment.CurrentManagedThreadId);
                return 0;
            });
            using var tool = new DistantTool(threads);
            Task<Recording>? flowing = null;
            BuildPump.Run(
                () => flowing = JobRunner.RunAsync(job, rig, tool, vector.Received, timing),
                () => flowing?.IsCompleted == true,
                TimeSpan.FromSeconds(30));
            Assert.Equal(job.Ticks.Count * 6, threads.Count);
            Assert.All(threads, found => Assert.Equal(caller, found));
        }

        [Fact]
        public void フレームをまたぐ道具を止まって待つ呼び方は流す前に拒む()
        {
            var order = new List<string>();
            JobVector vector = VectorFile.Job("job_cloth.vectors");
            Job job = Framed(vector);
            using var tool = new FrameTool(order, new Queue<TaskCompletionSource>());
            var error = Assert.Throws<ArgumentException>(
                () => JobRunner.Run(job, new ClothedRig(job.BoneParents, Rest), tool, vector.Received));
            Assert.Contains("RunAsync", error.Message, StringComparison.Ordinal);
            Assert.Empty(order);
        }

        private static Job Framed(JobVector vector) =>
            Job.Parse(vector.Lines.Select(line => line == "tool off" ? "tool unity_cloth" : line));

        private sealed class WatchedRig : FakeRig, IClothRig
        {
            private static readonly Vector3d[] Patch = { new Vector3d(0.125, 0.25, 0.5) };

            private readonly Action seen;

            public WatchedRig(IReadOnlyList<int> parents, Action seen)
                : base(parents, Rest)
            {
                this.seen = seen;
            }

            public IReadOnlyList<string> SolverMeshes { get; } = new[] { "yrcf" };

            public IReadOnlyList<string> RenderMeshes { get; } = Array.Empty<string>();

            public IReadOnlyList<Vector3d> SolverVertices(string mesh)
            {
                seen();
                return Patch;
            }

            public IReadOnlyList<Vector3d> RenderVertices(string mesh) => throw new NotSupportedException();
        }

        private sealed class DistantTool : IFrameTool
        {
            private readonly ConcurrentQueue<int> threads;

            public DistantTool(ConcurrentQueue<int> threads)
            {
                this.threads = threads;
            }

            public void Reset() => Assert.NotNull(threads);

            public void Adjust(int bone, ReferenceJoint joint) => throw new NotSupportedException();

            public Task Frame(double dt)
            {
                threads.Enqueue(Environment.CurrentManagedThreadId);
                return Task.Delay(1);
            }

            public double Advance(double dt) => dt;

            public void Dispose() => threads.Clear();
        }

        private sealed class FrameTool : IFrameTool
        {
            private readonly List<string> order;
            private readonly Queue<TaskCompletionSource> frames;

            public FrameTool(List<string> order, Queue<TaskCompletionSource> frames)
            {
                this.order = order;
                this.frames = frames;
            }

            public void Reset() => Assert.Empty(frames);

            public void Adjust(int bone, ReferenceJoint joint) => throw new NotSupportedException();

            public Task Frame(double dt)
            {
                order.Add("frame");
                var frame = new TaskCompletionSource();
                frames.Enqueue(frame);
                return frame.Task;
            }

            public double Advance(double dt)
            {
                order.Add("advance");
                return dt;
            }

            public void Dispose() => frames.Clear();
        }
    }
}
