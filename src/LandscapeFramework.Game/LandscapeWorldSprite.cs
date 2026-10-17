using UnityEngine;

namespace LandscapeFramework.Game;

/// <summary>Camera callback after ordinary world-draw modifiers; no file work.</summary>
internal sealed class LandscapeWorldSprite : MonoBehaviour
{
    internal WorldPlacement? Owner;
    internal SpriteRenderer? Renderer;
    internal GameMap? Map;
    internal int X, Y, File, Frame, DrawId, SceneEpoch, MetadataEpoch;
    internal string Landscape = LandscapeFramework.Core.Identity.NativeLandscape;
    internal Sprite? AppliedSprite, PreviousSprite;
    internal Material? PreviousMaterial;
    internal Color PreviousColor;
    private void OnEnable() { Owner = null; }
    private void OnDisable() { Owner = null; }
    private void OnWillRenderObject() { if (Owner != null) Owner.RouteObject(this); }
}
