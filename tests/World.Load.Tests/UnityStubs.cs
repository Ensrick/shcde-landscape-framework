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
    private readonly Dictionary<(int, int), UnityEngine.Sprite> frames = new();
    public void SetGMSprite(int group, int frame, string name) => frames[(group, frame)] = GetSprite(name);
    public UnityEngine.Sprite GetGMSprite(Enums.GM group, int frame) => frames[((int)group, frame)];
    public UnityEngine.Sprite GetSprite(string name)
    {
        UnityEngine.Object.CheckThread();
        if (!sprites.TryGetValue(name, out var sprite)) sprites[name] = sprite = new UnityEngine.Sprite();
        return sprite;
    }
}
public static class Enums { public enum GM { } }

namespace UnityEngine
{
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
        public Vector2 Pivot;
        public Rect rect;
        public static Sprite Create(Texture2D texture, Rect rect, Vector2 pivot, float scale, uint extrude, SpriteMeshType mesh)
        {
            // Do not leak the stand-in default texture.
            var result = new Sprite(); Object.Destroy(result.texture);
            result.texture = texture; result.Pivot = pivot; result.pixelsPerUnit = scale; result.rect = rect; return result;
        }
    }
    public struct Rect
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
