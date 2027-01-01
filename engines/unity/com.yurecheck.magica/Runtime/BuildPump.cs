using System;
using System.Collections.Concurrent;
using System.Threading;

namespace Yurecheck.Magica
{
    internal sealed class BuildPump : SynchronizationContext
    {
        private readonly ConcurrentQueue<Action> waiting = new ConcurrentQueue<Action>();

        public static void Run(Action start, Func<bool> done, TimeSpan limit)
        {
            SynchronizationContext? before = Current;
            var pump = new BuildPump();
            SetSynchronizationContext(pump);
            try
            {
                start();
                if (!SpinWait.SpinUntil(() => pump.Drained(done), limit))
                {
                    throw new TimeoutException(
                        $"MagicaCloth の組み立てが {limit.TotalSeconds} 秒で終わらない。直し方: Player のログで MagicaCloth のエラーを読む");
                }
            }
            finally
            {
                SetSynchronizationContext(before);
            }
        }

        public override void Post(SendOrPostCallback d, object? state) => waiting.Enqueue(() => d(state));

        private bool Drained(Func<bool> done)
        {
            while (waiting.TryDequeue(out Action? work))
            {
                work();
            }

            return done();
        }
    }
}
