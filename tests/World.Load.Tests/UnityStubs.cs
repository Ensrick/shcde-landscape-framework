// Original offline stand-ins. No game assemblies or Unity runtime are loaded.
// GDI+ forces real PNG pixel decoding; GPU upload and Unity lifetime stay untested.
using System;
using System.IO;
using System.Collections.Generic;
using System.Drawing.Imaging;
using System.Threading;

public sealed class spriteLoader
{
    public static spriteLoader instance = new();
    public bool spritesLoaded = true;
    private readonly Dictionary<string, UnityEngine.Sprite> sprites = new();
    public UnityEngine.Sprite GetSprite(string name)
    {
        UnityEngine.Object.CheckThread();
        if (!sprites.TryGetValue(name, out var sprite)) sprites[name] = sprite = new UnityEngine.Sprite();
        return sprite;
    }
}
namespace BepInEx.Logging
{
    public sealed class ManualLogSource
    {
        public object? Last;
        public int Errors;
        public void LogInfo(object message) => Last = message;
        public void LogError(object message) => ++Errors;
    }
}
namespace UnityEngine
{
    public static class Application
    {
        public static bool isBatchMode;
        public static int? ExitCode;
        public static void Quit(int code) => ExitCode = code;
    }
    public static class AudioListener
    {
        public static bool IgnoreWrites;
        public static bool Unavailable;
        private static float level = 0.6f;
        public static float volume
        {
            get { Object.CheckThread(); return level; }
            set
            {
                Object.CheckThread();
                if (Unavailable) throw new InvalidOperationException("No mixer");
                if (!IgnoreWrites) level = value;
            }
        }
    }
    public class Object
    {
        public static int ThreadId = Thread.CurrentThread.ManagedThreadId;
        public static int Live;
        public string name = "";
        public HideFlags hideFlags;
        public Object() { CheckThread(); Live++; }
        public static void CheckThread() { if (Thread.CurrentThread.ManagedThreadId != ThreadId) throw new Exception("Unity work escaped main thread"); }
        public static void Destroy(Object item) { CheckThread(); Live--; }
    }
    public enum HideFlags { HideAndDontSave }
    public enum TextureFormat { RGBA32 }
    public enum TextureWrapMode { Clamp }
    public enum SpriteMeshType { FullRect }
    public class Shader { public static Shader Find(string name) { Object.CheckThread(); return new Shader(); } }
    public class Material : Object { public Material(Shader shader) { } }
    public class Texture2D : Object
    {
        public int width, height, filterMode;
        public TextureWrapMode wrapMode;
        public Texture2D(int w, int h, TextureFormat format, bool mipmap) { width = w; height = h; }
    }
    public class Sprite : Object
    {
        public Texture2D texture = new(1, 1, TextureFormat.RGBA32, false);
        public float pixelsPerUnit = 100;
        public Rect rect { get; private set; } = new(0, 0, 1, 1);
        public Vector2 Pivot;
        public static Sprite Create(Texture2D texture, Rect rect, Vector2 pivot, float scale, uint extrude, SpriteMeshType mesh)
        {
            // Do not leak the stand-in default texture.
            var result = new Sprite(); Object.Destroy(result.texture);
            result.texture = texture; result.rect = rect; result.Pivot = pivot; result.pixelsPerUnit = scale; return result;
        }
    }
    public readonly struct Rect
    {
        public readonly float width, height;
        public Rect(int x, int y, int width, int height) { this.width = width; this.height = height; }
    }
    public struct Vector2 { public float x, y; public Vector2(float x, float y) { this.x = x; this.y = y; } }
    public static class ImageConversion
    {
        public static int Decoded;
        public static bool LoadImage(Texture2D target, byte[] bytes, bool nonReadable)
        {
            Object.CheckThread();
            using var input = new MemoryStream(bytes, false);
            using var bitmap = new System.Drawing.Bitmap(input);
            var pixels = bitmap.LockBits(new System.Drawing.Rectangle(0, 0, bitmap.Width, bitmap.Height), ImageLockMode.ReadOnly, PixelFormat.Format32bppArgb);
            bitmap.UnlockBits(pixels);
            target.width = bitmap.Width; target.height = bitmap.Height; Decoded++; return true;
        }
    }
}
