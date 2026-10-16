using System;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using RedBird.Abstractions.Hooks;
using RedBird.Abstractions.Hooks.Transaction;
using RedBird.Backends.NativeX64;
using RedBird.Core.Memory;
using RedBird.X64.Hooks;
using RedBird.X64.Assembly;
using RedBird.X64.Hooks.Context;
using RedBird.X64.Hooks.Transaction;
using SHCDESE.API.LowLevel;

namespace LandscapeFramework.Game;

/// <summary>Observes writes after native rejection tests, without replacing brush
/// functions or the refresh helper already owned by the Byzantine reference.
/// These distinct sites neither change registers nor reproduce brush geometry.</summary>
internal sealed unsafe class AcceptedTerrainHook : IDisposable
{
    internal const string NativeHash = "fbcb93195fc7efca9bdac5204852efdd76f9818f59a6711750d77c9cef2831e2";
    internal const int SurfaceSite = 0x7082e, ClearSite = 0x7aff0;
    internal static readonly byte[] SurfaceBytes = { 0x41,0x81,0x26,0x3e,0xff,0xc5,0x1f,0x41,0x83,0xff,0x02,0x74,0x04,0x41,0x83,0x26,0xf7 };
    internal static readonly byte[] ClearBytes = { 0x48,0x8d,0x0d,0x69,0x26,0x03,0x06,0x44,0x8b,0xc5,0xc6,0x84,0x3d,0xe0,0xaf,0xe1,0x00,0x00 };
    private readonly HookHandle<X64InlineHook> surface = new(), clear = new();
    private readonly ContextHookDelegate surfaceCallback, clearCallback;
    private readonly HookTransaction transaction;
    internal AcceptedTerrainHook(CrusaderLibraryLoadContext context, string nativeFile, Action<int, int, bool> accept, Action<Exception> failure)
    {
        if (PackReader.Hash(nativeFile) != NativeHash) throw new InvalidOperationException("Unsupported native game build; placement hooks were not installed.");
        Verify(context, SurfaceSite, SurfaceBytes); Verify(context, ClearSite, ClearBytes);
        surfaceCallback = registers => {
            try { var cpu = registers.Pointer; if (cpu != null) accept(unchecked((int)cpu->RBP), unchecked((int)cpu->R12), false); }
            catch (Exception error) { failure(error); }
        };
        clearCallback = registers => {
            try
            {
                var cpu = registers.Pointer;
                if (cpu != null) accept(unchecked((int)cpu->RBP), unchecked((int)cpu->RDX), true);
            }
            catch (Exception error) { failure(error); }
        };
        transaction = new HookTransaction(context.Region, null, new HookTransactionOptions {
            FailureMode = TransactionFailureMode.RollbackAndThrow, OwnsHooks = true,
            Backend = new NativeDetourBackend(new NativeDetourOptions { SuspendThreadsDuringPatch = false }) });
        try
        {
            var options = new ContextHookOptions { Registers = X64SmartCPUContextRegs.All, ErrorMode = CallbackErrorMode.LogAndContinue };
            transaction.AddContextHook(surface, HookTarget.FromRva(SurfaceSite), surfaceCallback, options);
            transaction.AddContextHook(clear, HookTarget.FromRva(ClearSite), clearCallback, options);
            if (!transaction.Commit().IsCompleteSuccess || !surface.IsInstalled || !clear.IsInstalled)
                throw new InvalidOperationException("Native accepted-cell observation could not initialize.");
        }
        catch { transaction.Dispose(); throw; }
    }
    private static void Verify(CrusaderLibraryLoadContext context, int site, byte[] expected)
    {
        if (context.Memory.Length < site + expected.Length || !context.Memory.Slice(site, expected.Length).SequenceEqual(expected))
            throw new InvalidOperationException("Unrecognized native paint instructions.");
        var current = new byte[expected.Length]; Marshal.Copy(IntPtr.Add(context.ModuleHandle, site), current, 0, current.Length);
        if (!current.SequenceEqual(expected)) throw new InvalidOperationException("Accepted-cell site is already modified; refusing a competing patch.");
    }
    public void Dispose() => transaction.Dispose();
}
