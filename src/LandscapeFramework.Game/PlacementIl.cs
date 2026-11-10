using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using Mono.Cecil.Cil;
using MonoMod.Cil;
using MonoMod.RuntimeDetour;
using UnityEngine;
using UnityEngine.Tilemaps;

namespace LandscapeFramework.Game;

/// <summary>Composes at managed call sites. Does not detour SE's native brush
/// wrappers, SpriteMapping.SetBodySprite, or the Byzantine render detours.</summary>
internal sealed class PlacementIl : IDisposable
{
    internal delegate void TileOutput(Vector3Int location, ref TileData output);
    private readonly List<ILHook> hooks = new();
    internal PlacementIl(WorldPlacement runtime)
    {
        try
        {
            Add(typeof(EngineInterface).GetMethod(nameof(EngineInterface.PlaceMapperItem))!, il => Scope(il, runtime));
            Add(typeof(SpriteMapping).GetMethod(nameof(SpriteMapping.setGenericBuildingTileGraphic))!, il => {
                var cursor = new ILCursor(il);
                for (int index = 0; index < 4; index++) cursor.Emit(OpCodes.Ldarg, index);
                cursor.EmitDelegate<Action<GameMapTile, int, int, int>>(runtime.RememberFrame);
            });
            Add(typeof(gameTile).GetMethod(nameof(gameTile.GetTileData))!, il => {
                foreach (var exit in il.Body.Instructions.Where(i => i.OpCode == OpCodes.Ret).ToArray())
                {
                    // Preserve incoming branches to the return: they must execute the callback too.
                    exit.OpCode = OpCodes.Nop;
                    var cursor = new ILCursor(il); cursor.Goto(exit, MoveType.After);
                    cursor.Emit(OpCodes.Ldarg_1); cursor.Emit(OpCodes.Ldarg_3);
                    cursor.EmitDelegate<TileOutput>(runtime.RouteTile); cursor.Emit(OpCodes.Ret);
                }
            });
            foreach (string name in new[] { "addUpdateOrg", "addUpdatePixie", "addUpdateFly" })
                Add(typeof(GameMap).GetMethod(name)!, il => {
                    var cursor = new ILCursor(il); int count = 0;
                    while (cursor.TryGotoNext(MoveType.Before, instruction => instruction.MatchCall(typeof(SpriteMapping), nameof(SpriteMapping.SetBodySprite))))
                    {
                        cursor.Remove(); cursor.Emit(OpCodes.Ldarg_0); cursor.Emit(OpCodes.Ldarg_1); cursor.Emit(OpCodes.Ldarg_2); cursor.Emit(OpCodes.Ldarg_3);
                        cursor.EmitDelegate<Action<SpriteRenderer, int, int, int, bool, int, int, GameMap, int, int, int>>(runtime.DrawObject);
                        count++;
                    }
                    if (count == 0) throw new InvalidOperationException("Native world draw call sites changed: " + name);
                });
            // 0.3.8: unit bodies (animals) and world features drawn by units.
            Add(typeof(GameMap).GetMethod(nameof(GameMap.addUpdateChimp))!, il => {
                var cursor = new ILCursor(il); int count = 0;
                while (cursor.TryGotoNext(MoveType.Before, instruction => instruction.MatchCall(typeof(SpriteMapping), nameof(SpriteMapping.SetBodySprite))))
                {
                    cursor.Remove(); cursor.Emit(OpCodes.Ldarg_0); cursor.Emit(OpCodes.Ldarg_1); cursor.Emit(OpCodes.Ldarg_2); cursor.Emit(OpCodes.Ldarg_3);
                    cursor.EmitDelegate<Action<SpriteRenderer, int, int, int, bool, int, int, GameMap, int, int, int>>(runtime.DrawUnit);
                    count++;
                }
                if (count == 0) throw new InvalidOperationException("Native unit draw call sites changed: addUpdateChimp");
            });
            foreach (var pair in new[] { ("deleteOrg", typeof(Org)), ("deletePixie", typeof(Pixie)), ("deleteFly", typeof(Fly)), ("deleteChimp", typeof(Chimp)) })
                Add(typeof(GameMap).GetMethod(pair.Item1, new[] { pair.Item2, typeof(bool) })!, il => {
                    var cursor = new ILCursor(il); cursor.Emit(OpCodes.Ldarg_1);
                    cursor.EmitDelegate<Action<GameSprite>>(runtime.DetachObject);
                });
            Add(typeof(GameMap).GetMethod("processTestMap")!, il => {
                var cursor = new ILCursor(il); int count = 0;
                while (cursor.TryGotoNext(MoveType.Before, instruction => instruction.MatchCall(typeof(SpriteMapping), nameof(SpriteMapping.SetBodySprite))))
                { cursor.Remove(); cursor.EmitDelegate<Action<SpriteRenderer, int, int, int, bool, int, int>>(runtime.DrawGhost); count++; }
                if (count != 2) throw new InvalidOperationException("Native cursor draw call sites changed.");
            });
        }
        catch { Dispose(); throw; }
    }
    private void Add(MethodInfo method, ILContext.Manipulator manipulate)
    { hooks.Add(new ILHook(method ?? throw new MissingMethodException(), manipulate)); }
    internal static void Scope(ILContext il, WorldPlacement runtime)
    {
        var original = il.Body.Instructions.ToArray();
        var start = original[0];
        var cursor = new ILCursor(il);
        // PlaceMapperItem(mapper, x, y, size, player, inGame, constructingOnly, mouseState)
        cursor.Emit(OpCodes.Ldarg_0); cursor.Emit(OpCodes.Ldarg_1); cursor.Emit(OpCodes.Ldarg_2); cursor.Emit(OpCodes.Ldarg_3);
        cursor.Emit(OpCodes.Ldarg, 5); cursor.Emit(OpCodes.Ldarg, 6); cursor.Emit(OpCodes.Ldarg, 7);
        cursor.EmitDelegate<Func<int, int, int, int, bool, bool, int, bool>>(runtime.Enter);
        cursor.Emit(OpCodes.Brtrue, start);
        cursor.EmitDelegate<Action>(runtime.Exit); cursor.Emit(OpCodes.Ret);
        // Wrap the existing Monitor finally in an outer finally. A skipped native
        // call or thrown exception cannot leak selection into another placement.
        cursor.Index = il.Body.Instructions.Count;
        var handler = cursor.Emit(OpCodes.Nop).Prev;
        cursor.EmitDelegate<Action>(runtime.Exit); cursor.Emit(OpCodes.Endfinally);
        var end = cursor.Emit(OpCodes.Nop).Prev; cursor.Emit(OpCodes.Ret);
        foreach (var instruction in original.Where(i => i.OpCode == OpCodes.Ret))
        { instruction.OpCode = OpCodes.Leave; instruction.Operand = end; }
        il.Body.ExceptionHandlers.Add(new ExceptionHandler(ExceptionHandlerType.Finally) {
            TryStart = start, TryEnd = handler, HandlerStart = handler, HandlerEnd = end });
    }
    public void Dispose() { for (int i = hooks.Count - 1; i >= 0; i--) hooks[i].Dispose(); hooks.Clear(); }
}
