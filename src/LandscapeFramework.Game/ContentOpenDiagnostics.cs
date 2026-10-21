using System;
using System.Diagnostics;
using System.Globalization;
using System.Text.Json;

namespace LandscapeFramework.Game;

internal readonly struct ContentRuntimeIdentity
{
    internal readonly string Runtime, Core, Parser;
    internal ContentRuntimeIdentity(string runtime, string core, string parser)
    { Runtime=runtime; Core=core; Parser=parser; }
}
// Public loaded-object metadata only. Injectable in focused tests, no hashing/I/O.
internal interface IContentDiagnosticsPlatform
{
    long Timestamp();
    ContentRuntimeIdentity Runtime();
    string Provider(object actual);
}
internal sealed class ContentDiagnosticsPlatform : IContentDiagnosticsPlatform
{
    public long Timestamp() => Stopwatch.GetTimestamp();
    public ContentRuntimeIdentity Runtime() => new(
        (Type.GetType("Mono.Runtime") != null ? "Mono/" : "CLR/") + Environment.Version,
        typeof(object).Assembly.FullName ?? "unknown", typeof(JsonDocument).Assembly.FullName ?? "unknown");
    public string Provider(object actual)
    { Type type=actual.GetType(); return Bound(type.FullName ?? "unknown")+", "+Bound(type.Assembly.FullName ?? "unknown"); }
    private static string Bound(string value) => value.Substring(0, Math.Min(value.Length, 256));
}
internal readonly struct ContentReadSummary
{
    internal readonly string Role, Provider;
    internal readonly long Bytes;
    internal readonly bool Completed, Legacy;
    internal readonly double ReadMs, HashMs, EncodingMs, ParseMs;
    internal ContentReadSummary(string role,string provider,long bytes,bool completed,bool legacy,double read,double hash,double encoding,double parse)
    { Role=role; Provider=provider; Bytes=bytes; Completed=completed; Legacy=legacy;
      ReadMs=read; HashMs=hash; EncodingMs=encoding; ParseMs=parse; }
}
internal readonly struct ContentRowsSummary
{
    internal readonly string Role;
    internal readonly int Count;
    internal readonly bool Completed;
    internal readonly double ElapsedMs;
    internal ContentRowsSummary(string role,int count,bool completed,double elapsed)
    { Role=role; Count=count; Completed=completed; ElapsedMs=elapsed; }
}
// One bounded recorder per Open. Finish performs no allocation and never throws.
internal sealed class ContentOpenDiagnostics
{
    private readonly IContentDiagnosticsPlatform platform;
    private readonly ContentReadSummary[] reads = new ContentReadSummary[8];
    private readonly ContentRowsSummary[] rows = new ContentRowsSummary[2];
    private long start;
    private bool disabled, closed, diagnosticPublicationAttempted;
    internal int ReadCount { get; private set; }
    internal int RowsCount { get; private set; }
    internal int ReadScopeAllocations { get; private set; }
    internal int RowsScopeAllocations { get; private set; }
    internal int Faults { get; private set; }
    internal int Dropped { get; private set; }
    internal bool Published { get; private set; }
    internal bool DiagnosticPublicationAttempted => diagnosticPublicationAttempted;
    internal bool TryMarkDiagnosticPublication()
    {
        if (diagnosticPublicationAttempted) return false;
        diagnosticPublicationAttempted=true;
        return true;
    }
    internal bool Closed => closed;
    internal double ElapsedMs { get; private set; }
    internal ContentRuntimeIdentity Identity { get; private set; } = new("unknown","unknown","unknown");
    internal static ContentOpenDiagnostics CreateDefault() => new(new ContentDiagnosticsPlatform());
    internal ContentOpenDiagnostics(IContentDiagnosticsPlatform platform)
    {
        this.platform=platform;
        try { start=platform.Timestamp(); Identity=platform.Runtime(); }
        catch (Exception) { Fail(); }
    }
    private void Fail() { if (Faults<int.MaxValue) Faults++; disabled=true; }
    private void Drop() { if (Dropped<int.MaxValue) Dropped++; }
    private bool Time(out long value)
    {
        value=0;
        if (disabled || closed) return false;
        try { value=platform.Timestamp(); return true; }
        catch (Exception) { Fail(); return false; }
    }
    private static double Ms(long ticks) => ticks * (1000.0/Stopwatch.Frequency);
    internal ReadScope? Read(string role)
    {
        if (disabled || closed) return null;
        if (ReadCount>=reads.Length) { Drop(); return null; }
        int slot=ReadCount++;
        ReadScopeAllocations++; // Reserved before new; a throwing constructor cannot bypass the cap.
        try { return new ReadScope(this,role,slot); }
        catch (Exception) { Fail(); return null; }
    }
    internal RowsScope? Rows(string role)
    {
        if (disabled || closed) return null;
        if (RowsCount>=rows.Length) { Drop(); return null; }
        int slot=RowsCount++;
        RowsScopeAllocations++;
        try { return new RowsScope(this,role,slot); }
        catch (Exception) { Fail(); return null; }
    }
    internal ContentReadSummary GetRead(int index) => reads[index];
    internal ContentRowsSummary GetRows(int index) => rows[index];
    internal void MarkPublished() { if (!closed) Published=true; }
    internal void Finish()
    {
        if (closed) return;
        if (Time(out long now))
        { if (now>=start) ElapsedMs=Ms(now-start); else Fail(); }
        closed=true; // No snapshot/string/array allocation in the original Open's finally.
    }
    internal sealed class ReadScope : IDisposable
    {
        private readonly ContentOpenDiagnostics owner;
        private readonly string role;
        private readonly int slot;
        private long last,bytes;
        private double read,hash,encoding,parse;
        private int phase;
        private bool completed,legacy,disposed;
        private string provider="not-requested";
        internal ReadScope(ContentOpenDiagnostics owner,string role,int slot)
        { this.owner=owner; this.role=role; this.slot=slot; owner.Time(out last); }
        private double Step()
        {
            if (!owner.Time(out long now)) return 0;
            if (now<last) { owner.Fail(); return 0; }
            double elapsed=Ms(now-last); last=now; return elapsed;
        }
        internal void AfterBytes(int count) { bytes=count; read=Step(); phase=1; }
        internal void Provider(object? actual)
        {
            if (owner.disabled || owner.closed) return;
            try { provider=actual==null?"null":owner.platform.Provider(actual); }
            catch (Exception) { owner.Fail(); }
        }
        internal void AfterHash() { hash=Step(); phase=2; }
        internal void AfterEncoding(bool value) { legacy=value; encoding=Step(); phase=3; }
        internal void AfterParse() { parse=Step(); phase=4; completed=true; }
        public void Dispose()
        {
            if (disposed) return; disposed=true;
            if (owner.closed) return;
            if (!completed)
            {
                double partial=Step();
                if (phase==0) read=partial; else if (phase==1) hash=partial;
                else if (phase==2) encoding=partial; else parse=partial;
            }
            owner.reads[slot]=new ContentReadSummary(role,provider,bytes,completed,legacy,read,hash,encoding,parse);
        }
    }
    internal sealed class RowsScope : IDisposable
    {
        private readonly ContentOpenDiagnostics owner;
        private readonly string role;
        private readonly int slot;
        private readonly long start;
        private int count;
        private bool completed,disposed;
        internal RowsScope(ContentOpenDiagnostics owner,string role,int slot)
        { this.owner=owner; this.role=role; this.slot=slot; owner.Time(out start); }
        internal void Complete(int value) { count=value; completed=true; }
        public void Dispose()
        {
            if (disposed) return; disposed=true;
            if (owner.closed) return;
            double elapsed=0;
            if (owner.Time(out long now))
            { if (now>=start) elapsed=Ms(now-start); else owner.Fail(); }
            owner.rows[slot]=new ContentRowsSummary(role,count,completed,elapsed);
        }
    }
}
// One instance per LocalContentService, used on its existing Unity loading thread.
// At most two Open capture attempts and two publications (including unavailable
// notices), eleven lines each. A recorder owns its once marker; no identity set.
internal sealed class ContentOpenDiagnosticsLog
{
    internal const int MaxPublications=2, MaxLinesPerPublication=11;
    internal const int MaxLines=MaxPublications*MaxLinesPerPublication;
    internal const int MaxLineLength=1536;
    private readonly Action<string> sink;
    private readonly bool enabled;
    private int lastCaptureFaults;
    private bool disabled;
    internal int Faults { get; private set; }
    internal int AttemptedLines { get; private set; }
    internal int OpenAttempts { get; private set; }
    internal int PublicationAttempts { get; private set; }
    internal bool Disabled => disabled;
    internal ContentOpenDiagnosticsLog(Action<string> sink,bool enabled=true) { this.sink=sink; this.enabled=enabled; }
    internal ContentOpenDiagnostics? BeginOpen()
    {
        if (!enabled || disabled || OpenAttempts>=MaxPublications || PublicationAttempts>=MaxPublications) return null;
        OpenAttempts++; // Reserve before creation; a failed factory still spends this attempt.
        return ContentOpenDiagnostics.CreateDefault();
    }
    private static string Identity(string? value)
    {
        value=value??"unknown";
        return value.Substring(0,Math.Min(value.Length,256)).Replace('\r',' ').Replace('\n',' ').Replace('"','\'');
    }
    private static string Number(double value) => value.ToString("F4",CultureInfo.InvariantCulture);
    private void Emit(string line)
    {
        if (!CanEmit) return;
        AttemptedLines++;
        sink(line.Length>MaxLineLength?line.Substring(0,MaxLineLength):line);
    }
    private bool CanEmit => !disabled && AttemptedLines<MaxLines;
    internal void Write(ContentOpenDiagnostics? value,int captureFaults)
    {
        // Do not gate on OpenAttempts here: the second admitted Open still has
        // its legitimate publication. These checks precede marking/formatting.
        if (!enabled || disabled || PublicationAttempts>=MaxPublications) return;
        if (value==null && captureFaults<=lastCaptureFaults) return;
        if (value!=null && !value.TryMarkDiagnosticPublication()) return;
        PublicationAttempts++; // Reserve before sink/formatter work, including re-entry.
        try
        {
            if (value==null)
            {
                lastCaptureFaults=captureFaults;
                Emit("LF_LOAD stage=open-profile state=unavailable capture_faults="+captureFaults);
                return;
            }
            ContentRuntimeIdentity identity=value.Identity;
            Emit("LF_LOAD stage=open-profile elapsed_ms="+Number(value.ElapsedMs)+" published="+(value.Published?1:0)+" closed="+(value.Closed?1:0)+" faults="+value.Faults+" capture_faults="+captureFaults+" dropped="+value.Dropped+" runtime=\""+Identity(identity.Runtime)+"\" core=\""+Identity(identity.Core)+"\" parser=\""+Identity(identity.Parser)+"\"");
            if (value.Faults!=0) return; // Invalid timing is reported once, not interpreted as phase data.
            for (int i=0;i<value.ReadCount && CanEmit;i++)
            {
                ContentReadSummary item=value.GetRead(i);
                Emit("LF_LOAD stage=metadata-profile role="+Identity(item.Role)+" bytes="+item.Bytes+" completed="+(item.Completed?1:0)+" legacy="+(item.Legacy?1:0)+" read_ms="+Number(item.ReadMs)+" hash_ms="+Number(item.HashMs)+" encoding_ms="+Number(item.EncodingMs)+" parse_ms="+Number(item.ParseMs)+" provider=\""+Identity(item.Provider)+"\"");
            }
            for (int i=0;i<value.RowsCount && CanEmit;i++)
            {
                ContentRowsSummary item=value.GetRows(i);
                Emit("LF_LOAD stage=rows-profile role="+Identity(item.Role)+" count="+item.Count+" completed="+(item.Completed?1:0)+" elapsed_ms="+Number(item.ElapsedMs));
            }
        }
        catch (Exception)
        { if (Faults<int.MaxValue) Faults++; disabled=true; }
    }
}
