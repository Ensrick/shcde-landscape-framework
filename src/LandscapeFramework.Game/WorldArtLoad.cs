using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Threading;

namespace LandscapeFramework.Game;

// One process-wide load. Keep the candidate private until every frame/coverage
// check succeeds; a failed partial load cannot alter existing map presentation.
internal sealed class WorldArtLoad : IDisposable
{
    private readonly WorldArtData data = new();
    private readonly EuropeanWorldArt candidate = new();
    private readonly BackgroundLoad<WorldFrameData> files;
    private readonly Stopwatch clock = Stopwatch.StartNew();
    private readonly Action<string> report;
    private readonly Timer watchdog;
    private long busySince;
    private string currentFrame = "";
    private int stallReports;
    private long nextReport;
    private bool disposed;
    /// <summary>Published after the world rows (ground, trees); named families keep loading into it.</summary>
    internal EuropeanWorldArt? Result { get; private set; }
    internal bool NamedComplete { get; private set; }
    internal Exception? Failure { get; private set; }
    internal int Count => files.Consumed;
    internal int Total => data.Total;
    internal int Slices { get; private set; }
    internal double MaximumSliceMilliseconds { get; private set; }
    internal string Status => "Loading European resources: " + Count + "/" + (Total == 0 ? "?" : Total.ToString()) + ". You can switch back to Crusader.";
    internal WorldArtLoad(string editor, string hash, string gameHash,
        Func<string, (ImportedResource Resource, byte[] Bytes)> reader, Action<string> report,
        IReadOnlyList<(string Id, string Name)>? named = null)
    {
        this.report = report;
        report("LF_LOAD stage=world-start queue_capacity=16 max_images_per_frame=8 target_slice_ms=3 named=" + (named?.Count ?? 0));
        files = new BackgroundLoad<WorldFrameData>(() => data.Read(editor, hash, gameHash, reader, named), 16);
        watchdog = new Timer(_ => {
            long since = Interlocked.Read(ref busySince);
            if (since == 0 || Interlocked.CompareExchange(ref stallReports, 0, 0) >= 30) return;
            double milliseconds = (Stopwatch.GetTimestamp() - since) * 1000.0 / Stopwatch.Frequency;
            if (milliseconds >= 2000)
            {
                Interlocked.Increment(ref stallReports);
                report("LF_LOAD stage=world-decode-stalled frame=" + currentFrame + " elapsed_ms=" + (long)milliseconds);
            }
        }, null, 2000, 2000);
    }
    // Returns whether another frame is needed. No Result/Wait, file reads or
    // Steam calls are permitted here. One image cannot itself be preempted.
    internal bool Pump()
    {
        if (disposed) return false;
        var slice = Stopwatch.StartNew();
        try
        {
            if (clock.ElapsedMilliseconds > 300000) throw new TimeoutException("European resource preparation exceeded five minutes.");
            files.Pump(row => {
                if (row.Group == WorldFrameData.PhaseEnd)
                {
                    // Ground and trees are complete: publish them now; named families follow.
                    candidate.Complete(data.Commands);
                    Result = candidate;
                    report("LF_LOAD stage=world-ready frames=" + Count + " bytes=" + data.Bytes + " slices=" + Slices + " elapsed_ms=" + clock.ElapsedMilliseconds + " max_slice_ms=" + MaximumSliceMilliseconds.ToString("F2", System.Globalization.CultureInfo.InvariantCulture));
                    return;
                }
                currentFrame = row.Name; Interlocked.Exchange(ref busySince, Stopwatch.GetTimestamp());
                try { if (row.Group == WorldFrameData.NamedRow) candidate.AddNamed(row, row.Family); else candidate.Add(row); }
                finally { Interlocked.Exchange(ref busySince, 0); }
            }, 8);
            Slices++; MaximumSliceMilliseconds = Math.Max(MaximumSliceMilliseconds, slice.Elapsed.TotalMilliseconds);
            if (clock.ElapsedMilliseconds >= nextReport)
            {
                nextReport = clock.ElapsedMilliseconds + 1000;
                report("LF_LOAD stage=world-progress frames=" + Count + "/" + Total + " queued=" + files.Pending + " reading=" + data.Reading + " elapsed_ms=" + clock.ElapsedMilliseconds + " max_slice_ms=" + MaximumSliceMilliseconds.ToString("F2", System.Globalization.CultureInfo.InvariantCulture));
            }
            if (!files.Complete) return true;
            if (files.Failure != null) throw new InvalidOperationException("World resource reader failed.", files.Failure);
            if (Result == null) throw new InvalidOperationException("World resource reader ended before the world rows completed.");
            NamedComplete = true;
            var families = new System.Text.StringBuilder();
            foreach (var pair in candidate.NamedStats) families.Append(' ').Append(pair.Key).Append('=').Append(pair.Value[0]).Append('/').Append(pair.Value[1]).Append('/').Append(pair.Value[2]);
            report("LF_LOAD stage=named-ready frames=" + candidate.NamedFrames + " of=" + data.NamedTotal + " elapsed_ms=" + clock.ElapsedMilliseconds + " families(drawn/of-which-resized/no-native):" + families);
            foreach (string sample in candidate.NamedMismatchSamples) report("LF_LOAD stage=named-size-mismatch " + sample);
            Dispose(); return false;
        }
        catch (Exception error)
        {
            Failure = error;
            report("LF_LOAD stage=world-failed frames=" + Count + " elapsed_ms=" + clock.ElapsedMilliseconds + " error=" + error);
            Dispose(); return false;
        }
    }
    public void Dispose()
    {
        if (disposed) return; disposed = true;
        watchdog.Dispose(); files.Dispose();
        if (Result == null) candidate.Dispose();
    }
}
