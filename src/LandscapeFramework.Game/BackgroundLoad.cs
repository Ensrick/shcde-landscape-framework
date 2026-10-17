using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Diagnostics;
using System.Threading;
using System.Threading.Tasks;

namespace LandscapeFramework.Game;

// File work belongs to the producer. Pump never waits for it; Unity work belongs
// to the caller and is capped by both item count and elapsed time per frame.
internal sealed class BackgroundLoad<T> : IDisposable
{
    private readonly BlockingCollection<T> ready;
    private readonly CancellationTokenSource cancel = new();
    private readonly Task producer;
    private Exception? failure;
    private int disposed;
    internal int Consumed { get; private set; }
    internal int Pending => ready.Count;
    internal bool Complete => producer.IsCompleted && ready.Count == 0;
    internal Exception? Failure => producer.IsCompleted ? failure : null;
    internal BackgroundLoad(Func<IEnumerable<T>> read, int capacity = 8)
    {
        ready = new BlockingCollection<T>(capacity);
        producer = Task.Run(() => {
            try { foreach (var item in read()) { cancel.Token.ThrowIfCancellationRequested(); ready.Add(item, cancel.Token); } }
            catch (OperationCanceledException) when (cancel.IsCancellationRequested) { }
            catch (Exception error) { failure = error; }
        });
    }
    internal void Pump(Action<T> apply, int maximumItems = 4, double milliseconds = 3)
    {
        if (maximumItems < 1 || milliseconds <= 0) throw new ArgumentOutOfRangeException();
        var clock = Stopwatch.StartNew();
        for (int count = 0; count < maximumItems && clock.Elapsed.TotalMilliseconds < milliseconds; count++)
        {
            if (!ready.TryTake(out var item)) return;
            apply(item); Consumed++;
        }
    }
    public void Dispose()
    {
        if (Interlocked.Exchange(ref disposed, 1) != 0) return;
        cancel.Cancel();
        // Never join a file worker from the game thread, even on shutdown/error.
        _ = producer.ContinueWith(_ => { ready.Dispose(); cancel.Dispose(); }, TaskScheduler.Default);
    }
}
