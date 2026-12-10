using System;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;
using LandscapeFramework.Core;
using LandscapeFramework.Game;

internal static class CampaignProfileFilesFixture
{
    internal static void Run(Action<bool, string> check)
    {
        string root = Path.Combine(Path.GetTempPath(), "CampaignProfileFixture-" + Guid.NewGuid().ToString("N"));
        string campaign = Directory.CreateDirectory(Path.Combine(root, "campaign")).FullName;
        string profiles = Path.Combine(root, "profile-store", "profiles");
        string game = Directory.CreateDirectory(Path.Combine(root, "game")).FullName;
        try
        {
            string manifest = Path.Combine(campaign, "campaign.json");
            string first = Path.Combine(campaign, "z-first.map");
            string second = Path.Combine(campaign, "a-second.map");
            byte[] firstBytes = Encoding.ASCII.GetBytes("synthetic map A");
            File.WriteAllBytes(first, firstBytes);
            File.WriteAllText(second, "synthetic map B");
            string valid = JsonSerializer.Serialize(new {
                schema = 1, campaign_id = "authored-fixture", mission_type = "invasion",
                missions = new[] { new { id = "intro", map = "z-first.map", sha256 = PackReader.Hash(first) },
                                   new { id = "finale", map = "a-second.map", sha256 = PackReader.Hash(second) } },
            });
            File.WriteAllText(manifest, "{\"schema\":1," + valid.Substring(1));
            Refuses<FormatException>(() => CampaignProfileFiles.Open(manifest, profiles, game), check, "invalid manifest refuses first-run provisioning");
            check(!Directory.Exists(Path.GetDirectoryName(profiles)), "invalid manifest creates no profile directories");
            File.WriteAllText(manifest, valid, new UTF8Encoding(encoderShouldEmitUTF8Identifier: true));
            string underCampaign = Path.Combine(campaign, "unsafe", "profiles");
            string underGame = Path.Combine(game, "unsafe", "profiles");
            Refuses<FormatException>(() => CampaignProfileFiles.Open(manifest, underCampaign, game), check, "campaign folder cannot own progress");
            Refuses<FormatException>(() => CampaignProfileFiles.Open(manifest, underGame, game), check, "game folder cannot own progress");
            check(!Directory.Exists(Path.GetDirectoryName(underCampaign)) && !Directory.Exists(Path.GetDirectoryName(underGame)),
                "refused profile overlap never creates a directory in protected roots");
            if (!OperatingSystem.IsWindows())
            {
                string alias = Path.Combine(root, "game-alias");
                Directory.CreateSymbolicLink(alias, game);
                Refuses<FormatException>(() => CampaignProfileFiles.Open(manifest, Path.Combine(alias, "profiles"), game), check,
                    "linked existing ancestor refuses profile provisioning");
                check(!Directory.Exists(Path.Combine(game, "profiles")), "linked profile refusal leaves the game unchanged");
            }
            var repository = CampaignProfileFiles.Open(manifest, profiles, game);
            check(Directory.Exists(profiles) && !Directory.EnumerateFileSystemEntries(profiles).Any(),
                "first use provisions exactly the separate requested profile directory");
            var definition = repository.Definition;
            check(definition.Maps.Select(row => row.Id).SequenceEqual(new[] { "intro", "finale" }), "campaign JSON uses author order");
            check(definition.ManifestFingerprint == PackReader.Hash(manifest), "campaign fingerprint includes the original bytes and BOM");
            using (var lease = repository.OpenVerifiedMap(definition.Maps[0]))
            using (var received = new MemoryStream())
            {
                check(!lease.CanWrite && lease.Position == 0, "verified map lease is read-only at byte zero");
                lease.CopyTo(received);
                check(firstBytes.SequenceEqual(received.ToArray()), "verified map lease contains exact source bytes");
            }
            File.AppendAllText(first, " changed");
            Refuses<FormatException>(() => repository.OpenVerifiedMap(definition.Maps[0]).Dispose(), check, "modified map body refused");
            File.WriteAllBytes(first, firstBytes);

            var one = new CampaignProgressState(definition.Id, definition.ManifestFingerprint, new[] { "intro" });
            var two = new CampaignProgressState(definition.Id, definition.ManifestFingerprint, new[] { "intro", "finale" });
            check(repository.LoadProgress("Ada") == null, "initial profile has no persisted file");
            repository.SaveProgress("Ada", null, one);
            string adaFile = Directory.GetFiles(profiles, "*.json").Single();
            byte[] firstCommit = File.ReadAllBytes(adaFile);
            repository.SaveProgress("Ada", null, one);
            check(firstCommit.SequenceEqual(File.ReadAllBytes(adaFile)), "exact durable retry leaves the file unchanged");
            var reopened = CampaignProfileFiles.Open(manifest, profiles, game);
            var prior = reopened.LoadProgress("Ada");
            check(prior?.CompletedMapIds.SequenceEqual(new[] { "intro" }) == true, "reopened profile restores one completed mission");
            string writerLock = Directory.GetFiles(profiles, "*.lock").Single();
            using (var competing = new FileStream(writerLock, FileMode.Open, FileAccess.ReadWrite, FileShare.None))
                Refuses<IOException>(() => reopened.SaveProgress("Ada", prior, two), check, "busy profile writer cannot replace progress");
            check(firstCommit.SequenceEqual(File.ReadAllBytes(adaFile)), "busy writer leaves the prior file unchanged");
            reopened.SaveProgress("Ada", prior, two);
            byte[] completed = File.ReadAllBytes(adaFile);
            Refuses<InvalidOperationException>(() => repository.SaveProgress("Ada", null, one), check, "stale writer cannot overwrite current progress");
            check(completed.SequenceEqual(File.ReadAllBytes(adaFile)), "stale save preserves the committed file bytes");
            check(reopened.LoadProgress("Ada")?.CompletedMapIds.Count == 2, "atomic replacement reopens with both wins");
            check(reopened.LoadProgress("ada") == null, "case-distinct profiles do not alias their physical outputs");
            reopened.SaveProgress("ada", null, one);
            string otherFile = Directory.GetFiles(profiles, "*.json").Single(path => path != adaFile);
            File.Copy(adaFile, otherFile, overwrite: true); // Deliberately forge cross-profile ownership in the fixture only.
            Refuses<FormatException>(() => reopened.LoadProgress("ada"), check, "copied progress cannot claim another profile");

            File.AppendAllText(manifest, "\n");
            var changed = CampaignProfileFiles.Open(manifest, profiles, game);
            Refuses<FormatException>(() => changed.LoadProgress("Ada"), check, "changed manifest bytes refuse previous progress");
            File.WriteAllText(manifest, "{\"schema\":1," + valid.Substring(1));
            Refuses<FormatException>(() => CampaignProfileFiles.Open(manifest, profiles, game), check, "duplicate schema member refused");
            File.WriteAllText(manifest, valid.Replace("z-first.map", "../outside.map"));
            Refuses<ArgumentException>(() => CampaignProfileFiles.Open(manifest, profiles, game), check, "manifest map traversal refused");
            File.WriteAllBytes(manifest, new byte[256 * 1024 + 1]);
            Refuses<FormatException>(() => CampaignProfileFiles.Open(manifest, profiles, game), check, "oversized manifest refused before parsing");
        }
        finally { Directory.Delete(root, recursive: true); }
    }

    private static void Refuses<T>(Action action, Action<bool, string> check, string name) where T : Exception
    {
        try { action(); }
        catch (T) { check(true, name); return; }
        check(false, name);
    }
}
