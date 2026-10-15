using System;
using System.Linq;
using System.Xml;
using System.Xml.Linq;
using System.IO;

namespace LandscapeFramework.Game;

/// <summary>Add one owned anchor while preserving all existing editor controls.</summary>
public static class EditorXaml
{
    public const string Anchor = "LandscapeFrameworkEditorRoot";
    private static readonly XNamespace P = "http://schemas.microsoft.com/winfx/2006/xaml/presentation";
    private static readonly XNamespace X = "http://schemas.microsoft.com/winfx/2006/xaml";
    public static string Inject(string text)
    {
        using var reader = XmlReader.Create(new StringReader(text), new XmlReaderSettings {
            DtdProcessing = DtdProcessing.Prohibit, XmlResolver = null, MaxCharactersInDocument = 8 * 1024 * 1024 });
        var document = XDocument.Load(reader, LoadOptions.PreserveWhitespace);
        var elements = document.Descendants().ToArray();
        if (elements.Any(e => (string?)e.Attribute(X + "Name") == Anchor || (string?)e.Attribute("Name") == Anchor)) return text;
        var roots = elements.Where(e => e.Name == P + "Grid" &&
            ((string?)e.Attribute(X + "Name") == "LayoutRoot" || (string?)e.Attribute("Name") == "LayoutRoot")).ToArray();
        if (roots.Length != 1) throw new FormatException("Expected one HUD_Main LayoutRoot; editor UI disabled.");
        roots[0].Add(new XElement(P + "Grid", new XAttribute(X + "Name", Anchor),
            new XAttribute("HorizontalAlignment", "Right"), new XAttribute("VerticalAlignment", "Top"),
            new XAttribute("Margin", "0,44,16,0"), new XAttribute("Panel.ZIndex", "100"),
            new XAttribute("Visibility", "Collapsed")));
        return document.ToString(SaveOptions.DisableFormatting);
    }
}
