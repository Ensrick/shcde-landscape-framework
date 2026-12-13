// Focused fault cases using linked production ContentLibrary and diagnostics.
// Entitlement and diagnostic platform/sink are declared controlled boundaries.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.CompilerServices;
using System.Threading;
using System.Security.Cryptography;
using System.Text.Json;
using LandscapeFramework.Game;

internal static class ObserverFaultCases
{
    private static readonly List<object> results=new();
    private static int failed;
    internal static int FailureCount => failed;
    private static void Check(string name,bool pass)
    { results.Add(new {name,pass}); if (!pass) failed++; }
    private sealed class ProbeFailure : Exception { }
    private sealed class OriginalFailure : Exception { }
    private sealed class Platform : IContentDiagnosticsPlatform
    {
        internal int Calls;
        internal bool FailClock,FailRuntime,FailProvider,LongIdentities;
        private readonly ContentDiagnosticsPlatform actual=new();
        public long Timestamp() { Calls++; if(FailClock)throw new ProbeFailure(); return actual.Timestamp(); }
        public ContentRuntimeIdentity Runtime()
        {
            if(FailRuntime)throw new ProbeFailure();
            return LongIdentities?new ContentRuntimeIdentity(new string('r',10000),new string('c',10000),new string('p',10000)):actual.Runtime();
        }
        public string Provider(object value)
        { if(FailProvider)throw new ProbeFailure(); return LongIdentities?new string('s',10000):actual.Provider(value); }
    }
    private sealed class Fixture : IDisposable
    {
        internal readonly string Root,Pointer;
        private readonly string pack,library;
        private readonly string[] files;
        internal Fixture(string ownedRoot)
        {
            Root=Path.GetFullPath(Path.Combine(ownedRoot,"observer-fault-fixture"));
            string owner=Path.GetFullPath(ownedRoot).TrimEnd(Path.DirectorySeparatorChar)+Path.DirectorySeparatorChar;
            if(!Root.StartsWith(owner,StringComparison.OrdinalIgnoreCase)||Directory.Exists(Root))throw new InvalidOperationException("Fresh owned fixture required");
            Directory.CreateDirectory(Root);Directory.CreateDirectory(Path.Combine(Root,"pack"));
            pack=Path.Combine(Root,"pack","pack.json");library=Path.Combine(Root,"library.json");Pointer=Path.Combine(Root,"pointer.json");
            files=new[]{Pointer,library,pack};
            WriteValid();
        }
        internal void WriteValid()
        {
            File.WriteAllText(pack,"{\"schema\":1,\"pack_id\":\"sh1de:graphics-v1\",\"source_game\":\"sh1de\",\"source_fingerprint\":\"fixture\",\"assets\":[{\"id\":\"fixture:one\",\"path\":\"one.png\",\"sha256\":\""+new string('0',64)+"\",\"source_type\":\"Sprite\",\"source_name\":\"one\",\"image_size\":[1,1]}]}");
            Bind();
        }
        internal void MalformedPack() { File.WriteAllText(pack,"{");Bind(); }
        private void Bind()
        {
            File.WriteAllText(library,"{\"schema\":1,\"provider\":\"sh1de:graphics-v1\",\"source_game\":\"sh1de\",\"source_fingerprint\":\"fixture\",\"pack\":\"pack\",\"pack_manifest_sha256\":\""+PackReader.Hash(pack)+"\",\"editor_pack\":\"editor\"}");
            File.WriteAllText(Pointer,"{\"schema\":1,\"library_root\":"+JsonSerializer.Serialize(Root)+",\"library_manifest_sha256\":\""+PackReader.Hash(library)+"\"}");
        }
        public void Dispose()
        {
            foreach(string file in files)if(File.Exists(file))File.Delete(file);
            Directory.Delete(Path.Combine(Root,"pack"));Directory.Delete(Root); // Known empty owned directories; never recursive.
        }
    }
    private static Exception Error(ContentLibrary library,string pointer)
    {
        try { library.Open(pointer);throw new InvalidOperationException("Expected original error"); }
        catch(Exception error) { return error; }
    }
    private static string? ThrowOriginalFromGuard(Platform platform,Exception original)
    { platform.FailClock=true;throw original; }
    private static ContentOpenDiagnostics FullRecorder(bool longIdentities=false)
    {
        var value=new ContentOpenDiagnostics(new Platform{LongIdentities=longIdentities});
        using(var sha=SHA256.Create())
            for(int i=0;i<8;i++){using var read=value.Read(longIdentities?new string('x',2000):"fixture");read?.Provider(sha);read?.AfterBytes(1);read?.AfterHash();read?.AfterEncoding(false);read?.AfterParse();}
        for(int i=0;i<2;i++){using var rows=value.Rows(longIdentities?new string('y',2000):"fixture");rows?.Complete(1);}
        value.Finish();return value;
    }
    // Keep the measured synchronous production calls in the same warmed method.
    // AppDomain-wide totals can charge unrelated runtime threads to this window.
    [MethodImpl(MethodImplOptions.NoInlining)]
    private static void RejectCappedScopes(ContentOpenDiagnostics value)
    { for(int i=0;i<10000;i++){value.Read("overflow")?.Dispose();value.Rows("overflow")?.Dispose();} }
    [MethodImpl(MethodImplOptions.NoInlining)]
    private static void RejectSpentPublications(ContentOpenDiagnosticsLog log,ContentOpenDiagnostics value)
    { for(int i=0;i<10000;i++){log.Write(value,0);log.BeginOpen();} }
    private static byte[]? allocationControlSink;
    [MethodImpl(MethodImplOptions.NoInlining)]
    private static void AllocateControl()
    { for(int i=0;i<128;i++)Volatile.Write(ref allocationControlSink,new byte[32]); }

    internal static object Run(string ownedRoot)
    {
        results.Clear(); failed=0;
        using var fixture=new Fixture(ownedRoot);
        var disabled=new ContentLibrary(()=>null,()=>null);disabled.Open(fixture.Pointer);
        Check("explicitly disabled observer preserves Open and captures nothing",disabled.Count==1&&disabled.LastOpenDiagnostics==null&&disabled.DiagnosticCaptureFailures==0);
        var factoryFailure=new ContentLibrary(()=>null,()=>throw new ProbeFailure());factoryFailure.Open(fixture.Pointer);
        Check("observer creation failure preserves successful Open",factoryFailure.Count==1&&factoryFailure.LastOpenDiagnostics==null&&factoryFailure.DiagnosticCaptureFailures==1);

        var identityPlatform=new Platform{FailRuntime=true};var identity=new ContentOpenDiagnostics(identityPlatform);
        var identityLibrary=new ContentLibrary(()=>null,()=>identity);identityLibrary.Open(fixture.Pointer);
        Check("identity failure disables scopes while retaining original catalog",identityLibrary.Count==1&&identity.Faults==1&&identity.ReadScopeAllocations==0&&identity.RowsScopeAllocations==0&&identity.Closed);

        var clockPlatform=new Platform();var clock=new ContentOpenDiagnostics(clockPlatform);clockPlatform.FailClock=true;
        var clockLibrary=new ContentLibrary(()=>null,()=>clock);clockLibrary.Open(fixture.Pointer);
        Check("clock failure cannot replace a successful Open",clockLibrary.Count==1&&clock.Faults==1&&clock.Closed&&clock.ReadScopeAllocations<=1);

        var providerPlatform=new Platform{FailProvider=true};var provider=new ContentOpenDiagnostics(providerPlatform);
        var providerLibrary=new ContentLibrary(()=>null,()=>provider);providerLibrary.Open(fixture.Pointer);
        Check("actual-object identity failure preserves existing hash/parse path",providerLibrary.Count==1&&provider.Faults==1&&provider.Published&&provider.Closed);

        var finishPlatform=new Platform();var finish=new ContentOpenDiagnostics(finishPlatform);var original=new OriginalFailure();
        var originalLibrary=new ContentLibrary(()=>ThrowOriginalFromGuard(finishPlatform,original),()=>finish);
        Exception caught=Error(originalLibrary,fixture.Pointer);
        Check("failure in final diagnostic clock retains original exception instance and throwing frame",
            ReferenceEquals(caught,original)&&caught.StackTrace!.Contains(nameof(ThrowOriginalFromGuard))&&!caught.StackTrace.Contains(nameof(ProbeFailure))&&finish.Faults==1&&finish.Closed);

        bool deny=false,faultFactory=false;
        var denied=new ContentLibrary(()=>deny?"fixture access denied":null,()=>faultFactory?throw new ProbeFailure():ContentOpenDiagnostics.CreateDefault());
        denied.Open(fixture.Pointer);var old=denied.LastOpenDiagnostics;deny=true;faultFactory=true;
        Exception deniedError=Error(denied,fixture.Pointer);
        Check("denied reopen neither republishes metadata nor reuses prior diagnostics",
            old!=null&&deniedError is InvalidOperationException&&deniedError.Message=="fixture access denied"&&denied.Count==1&&denied.LastOpenDiagnostics==null&&denied.DiagnosticCaptureFailures==1);

        fixture.MalformedPack();
        Exception plainJson=Error(new ContentLibrary(()=>null,()=>null),fixture.Pointer);
        var jsonPlatform=new Platform{FailProvider=true};var jsonDiagnostics=new ContentOpenDiagnostics(jsonPlatform);
        Exception observedJson=Error(new ContentLibrary(()=>null,()=>jsonDiagnostics),fixture.Pointer);
        Check("diagnostic failure retains original JSON exception message and top throwing frame",
            plainJson is JsonException&&observedJson.GetType()==plainJson.GetType()&&observedJson.Message==plainJson.Message&&
            observedJson.StackTrace!.Split('\n')[0]==plainJson.StackTrace!.Split('\n')[0]&&jsonDiagnostics.Closed&&!jsonDiagnostics.Published);
        fixture.WriteValid();

        var capPlatform=new Platform();var capped=new ContentOpenDiagnostics(capPlatform);
        for(int i=0;i<8;i++){using var read=capped.Read("fixture");read?.AfterBytes(1);read?.AfterHash();read?.AfterEncoding(false);read?.AfterParse();}
        for(int i=0;i<2;i++){using var rows=capped.Rows("fixture");rows?.Complete(1);}
        int calls=capPlatform.Calls;
        _=GC.GetAllocatedBytesForCurrentThread();
        RejectCappedScopes(capped); // Warm the exact rejected branches and loop before measuring.
        AllocateControl();
        long controlBefore=GC.GetAllocatedBytesForCurrentThread();
        AllocateControl();
        long allocationControlAllocated=GC.GetAllocatedBytesForCurrentThread()-controlBefore;
        allocationControlSink=null;
        Check("allocation counter observes escaping control allocations",allocationControlAllocated>=128L*32);
        long before=GC.GetAllocatedBytesForCurrentThread();
        RejectCappedScopes(capped);
        long overflowAllocated=GC.GetAllocatedBytesForCurrentThread()-before;
        Check("scope caps reject excess calls before clock or scope allocation",
            capped.ReadScopeAllocations==8&&capped.RowsScopeAllocations==2&&capPlatform.Calls==calls&&overflowAllocated==0);
        capped.Finish();int afterFinishCalls=capPlatform.Calls;
        capped.Read("closed")?.Dispose();capped.Rows("closed")?.Dispose();capped.Finish();
        Check("closed recorder does not allocate scopes or query the clock again",capPlatform.Calls==afterFinishCalls&&capped.ReadScopeAllocations==8&&capped.RowsScopeAllocations==2);

        var printable=FullRecorder(true);var lines=new List<string>();var log=new ContentOpenDiagnosticsLog(lines.Add);log.Write(printable,0);
        for(int i=0;i<1000;i++)log.Write(printable,0);
        Check("one publication has at most11 bounded lines even with long metadata",lines.Count==11&&lines.All(line=>line.Length<=ContentOpenDiagnosticsLog.MaxLineLength)&&log.AttemptedLines==11&&log.PublicationAttempts==1);
        var second=FullRecorder();var third=ContentOpenDiagnostics.CreateDefault();
        log.Write(second,0);log.Write(printable,0);log.Write(third,0);
        for(int i=0;i<1000;i++){log.Write(printable,0);log.Write(second,0);log.Write(third,0);log.Write(null,i+1);}
        Check("generic A B A and fresh recorder writes stay within two publications and22 lifetime lines",
            lines.Count==22&&log.AttemptedLines==ContentOpenDiagnosticsLog.MaxLines&&log.PublicationAttempts==2&&
            printable.DiagnosticPublicationAttempted&&second.DiagnosticPublicationAttempted&&!third.DiagnosticPublicationAttempted);
        var otherLines=new List<string>();new ContentOpenDiagnosticsLog(otherLines.Add).Write(printable,0);
        Check("recorder-local once marker survives writer replacement without an identity set",otherLines.Count==0);
        RejectSpentPublications(log,third);
        long budgetBefore=GC.GetAllocatedBytesForCurrentThread();
        RejectSpentPublications(log,third);
        long budgetAllocated=GC.GetAllocatedBytesForCurrentThread()-budgetBefore;
        Check("spent publication budget returns before marking formatting or creating scopes",!third.DiagnosticPublicationAttempted&&log.OpenAttempts==0&&budgetAllocated==0);

        var writeOnlyLines=new List<string>();var writeOnly=new ContentOpenDiagnosticsLog(writeOnlyLines.Add);
        for(int i=0;i<32;i++)writeOnly.Write(ContentOpenDiagnostics.CreateDefault(),0);
        Check("write-only fresh unstarted recorders cannot evade the service publication budget",writeOnly.PublicationAttempts==2&&writeOnly.AttemptedLines==2&&writeOnlyLines.Count==2&&writeOnly.OpenAttempts==0);

        int sinkCalls=0;var disabledValue=ContentOpenDiagnostics.CreateDefault();var disabledLog=new ContentOpenDiagnosticsLog(_=>sinkCalls++,false);
        for(int i=0;i<32;i++){disabledLog.Write(disabledValue,0);disabledLog.Write(null,i+1);disabledLog.BeginOpen();}
        Check("disabled logger creates no recorder and attempts no formatting publication or output",sinkCalls==0&&disabledLog.AttemptedLines==0&&disabledLog.PublicationAttempts==0&&disabledLog.OpenAttempts==0&&!disabledValue.DiagnosticPublicationAttempted);
        var faultLog=new ContentOpenDiagnosticsLog(_=>{sinkCalls++;throw new ProbeFailure();});var faultValue=faultLog.BeginOpen()!;faultValue.Finish();faultLog.Write(faultValue,0);
        for(int i=0;i<1000;i++){faultLog.Write(third,0);faultLog.Write(null,i+1);faultLog.BeginOpen();}
        Check("faulted sink disables both later capture and publication without a warning retry",sinkCalls==1&&faultLog.Faults==1&&faultLog.Disabled&&faultLog.AttemptedLines==1&&faultLog.OpenAttempts==1&&!third.DiagnosticPublicationAttempted);
        var captureLines=new List<string>();var captureLog=new ContentOpenDiagnosticsLog(captureLines.Add);captureLog.Write(null,1);captureLog.Write(null,1);captureLog.Write(null,2);
        for(int i=0;i<1000;i++)captureLog.Write(null,i+3);
        Check("unavailable capture notices spend the same two-publication lifetime budget",captureLines.Count==2&&captureLines.All(line=>line.Length<=ContentOpenDiagnosticsLog.MaxLineLength)&&captureLog.PublicationAttempts==2&&captureLog.BeginOpen()==null);

        fixture.MalformedPack();var failedLines=new List<string>();var failedLog=new ContentOpenDiagnosticsLog(failedLines.Add);
        var retryLibrary=new ContentLibrary(()=>null,failedLog.BeginOpen);Exception expectedJson=Error(new ContentLibrary(()=>null,()=>null),fixture.Pointer);
        ContentOpenDiagnostics? priorFailure=null;bool sameOriginal=true,freshFirstTwo=true,disabledLater=true,secondPublished=false;
        for(int i=0;i<32;i++)
        {
            Exception failure=Error(retryLibrary,fixture.Pointer);var current=retryLibrary.LastOpenDiagnostics;
            sameOriginal&=failure.GetType()==expectedJson.GetType()&&failure.Message==expectedJson.Message&&failure.StackTrace!.Split('\n')[0]==expectedJson.StackTrace!.Split('\n')[0];
            if(i<2){freshFirstTwo&=current!=null&&!ReferenceEquals(current,priorFailure)&&current.Closed&&!current.Published;priorFailure=current;}
            else disabledLater&=current==null;
            failedLog.Write(current,retryLibrary.DiagnosticCaptureFailures);
            if(i==1)secondPublished=current?.DiagnosticPublicationAttempted==true&&failedLog.PublicationAttempts==2;
        }
        Check("repeated failed Open preserves original exceptions and captures only first two fresh attempts including second publication",
            sameOriginal&&freshFirstTwo&&disabledLater&&secondPublished&&retryLibrary.Count==0&&failedLog.OpenAttempts==2&&failedLog.PublicationAttempts==2&&failedLines.Count<=22);
        fixture.WriteValid();retryLibrary.Open(fixture.Pointer);failedLog.Write(retryLibrary.LastOpenDiagnostics,retryLibrary.DiagnosticCaptureFailures);
        Check("a later successful retry still publishes the catalog after diagnostics are exhausted",retryLibrary.Count==1&&retryLibrary.LastOpenDiagnostics==null&&failedLog.OpenAttempts==2&&failedLog.PublicationAttempts==2&&failedLines.Count<=22);

        int reentrantCalls=0;var nested=FullRecorder();ContentOpenDiagnosticsLog? reentrant=null;
        reentrant=new ContentOpenDiagnosticsLog(_=>{reentrantCalls++;if(reentrantCalls==1)reentrant!.Write(nested,0);else throw new ProbeFailure();});
        reentrant.Write(FullRecorder(),0);reentrant.Write(third,0);
        Check("reentrant sink failure stops outer publication before another line",reentrantCalls==2&&reentrant.Disabled&&reentrant.Faults==1&&reentrant.AttemptedLines==2&&reentrant.PublicationAttempts==2&&!third.DiagnosticPublicationAttempted);

        using(var sha=SHA256.Create())
        {
            var actual=ContentOpenDiagnostics.CreateDefault();using(var read=actual.Read("provider")){read?.Provider(sha);read?.AfterBytes(0);read?.AfterHash();read?.AfterEncoding(false);read?.AfterParse();}actual.Finish();
            Check("provider identity comes from actual hash object",actual.GetRead(0).Provider.Contains(sha.GetType().FullName!)&&actual.Identity.Parser==typeof(JsonDocument).Assembly.FullName);
        }
        return new {passed=results.Count-failed,failed,results,overflowAllocated,budgetAllocated,allocationControlAllocated,
            allocationMetric="Warmed synchronous calling thread; GC.GetAllocatedBytesForCurrentThread",
            boundary="Actual draft production classes; entitlement/platform/sink faults controlled. No Unity/Steam/game/provider speed or runtime acceptance claim."};
    }
}
