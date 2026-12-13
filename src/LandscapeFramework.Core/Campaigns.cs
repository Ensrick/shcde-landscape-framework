using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;

namespace LandscapeFramework.Core;

/// <summary>An immutable manifest-relative custom invasion identity, not a native campaign ID.</summary>
public sealed class CampaignMap
{
    public string Id { get; }
    public string RelativeMapPath { get; }
    public string Sha256 { get; }

    /// <summary>
    /// IDs use ASCII letters/digits and ._- (first character alphanumeric), at most 128 characters.
    /// The map path uses '/' separators, ends in .map, and has no absolute/traversal, control,
    /// Win32 device or ambiguous trailing-dot/space components. SHA-256 is 64 lowercase hex digits.
    /// Validation describes identity only; the file loader must enforce containment and verify bytes.
    /// </summary>
    public CampaignMap(string id, string relativeMapPath, string sha256)
    {
        Id = CampaignValidation.Id(id, nameof(id));
        RelativeMapPath = CampaignValidation.MapPath(relativeMapPath);
        Sha256 = CampaignValidation.Hash(sha256, nameof(sha256));
    }
}

/// <summary>Immutable explicit mission order. Entries are never sorted or discovered implicitly.</summary>
public sealed class CampaignDefinition
{
    public string Id { get; }
    public IReadOnlyList<CampaignMap> Maps { get; }
    public string ManifestFingerprint { get; }

    /// <summary>
    /// The bounded file loader supplies a SHA-256 fingerprint binding the campaign ID, exact
    /// ordered ID/path/map-hash tuples and manifest role/version. It must document and consistently
    /// use its byte/canonicalization scheme. Core performs no JSON or file I/O and does not compute
    /// or authenticate this supplied fingerprint. Any changed manifest needs a new fingerprint.
    /// Mission IDs are unique; distinct IDs may deliberately reference the same unchanged map file.
    /// </summary>
    public CampaignDefinition(string id, IEnumerable<CampaignMap> orderedMaps, string manifestFingerprint)
    {
        Id = CampaignValidation.Id(id, nameof(id));
        ManifestFingerprint = CampaignValidation.Hash(manifestFingerprint, nameof(manifestFingerprint));
        if (orderedMaps == null) throw new ArgumentNullException(nameof(orderedMaps));
        var copy = new List<CampaignMap>();
        var ids = new HashSet<string>(StringComparer.Ordinal);
        foreach (var map in orderedMaps)
        {
            if (map == null) throw new ArgumentException("A campaign map cannot be null.", nameof(orderedMaps));
            if (!ids.Add(map.Id)) throw new ArgumentException("Campaign mission IDs must be unique.", nameof(orderedMaps));
            copy.Add(map);
        }
        if (copy.Count == 0) throw new ArgumentException("A campaign needs an explicit nonempty map list.", nameof(orderedMaps));
        Maps = new ReadOnlyCollection<CampaignMap>(copy);
    }
}

/// <summary>Immutable persistence handoff: completed IDs are an ordered campaign prefix.</summary>
public sealed class CampaignProgressState
{
    public string CampaignId { get; }
    public string ManifestFingerprint { get; }
    public IReadOnlyList<string> CompletedMapIds { get; }

    /// <summary>
    /// Carries stable profile data only; never persist native session or attempt identities.
    /// CampaignProgress validates this snapshot's exact manifest and ordered prefix on restore.
    /// The snapshot is a proposal/data value, not evidence that a durable store accepted it.
    /// </summary>
    public CampaignProgressState(string campaignId, string manifestFingerprint, IEnumerable<string> completedMapIds)
    {
        CampaignId = CampaignValidation.Id(campaignId, nameof(campaignId));
        ManifestFingerprint = CampaignValidation.Hash(manifestFingerprint, nameof(manifestFingerprint));
        if (completedMapIds == null) throw new ArgumentNullException(nameof(completedMapIds));
        var copy = new List<string>();
        foreach (var id in completedMapIds) copy.Add(CampaignValidation.Id(id, nameof(completedMapIds)));
        CompletedMapIds = new ReadOnlyCollection<string>(copy);
    }
}

/// <summary>The adapter maps an actual terminal native outcome; UI presentation is not that evidence.</summary>
public enum CampaignOutcome { Victory = 1, Defeat = 2 }

/// <summary>
/// Pure, serialized campaign progress. The caller owns Unity-thread serialization, validated files,
/// native admission and actual outcome evidence; this class never launches or queries a game.
/// Bind only the exact selected file after managed/native readiness. Session IDs must be the current
/// positive MissionContext.SessionId; use a fresh attempt GUID for each admission and never reuse it.
/// Recheck the real world identity before forwarding a native result. Tokens are not native authority.
/// </summary>
public sealed class CampaignProgress
{
    private readonly HashSet<AttemptKey> admitted = new();
    private AttemptKey? active;
    private CampaignProgressState? proposed;
    private bool committing;

    public CampaignDefinition Definition { get; }
    public CampaignProgressState State { get; private set; }
    public CampaignMap? CurrentMap => State.CompletedMapIds.Count == Definition.Maps.Count
        ? null : Definition.Maps[State.CompletedMapIds.Count];
    public bool HasActiveAttempt => active.HasValue;
    public bool VictoryPending => proposed != null;

    /// <summary>Restore only an exact manifest/prefix; incompatible data is refused, never reset silently.</summary>
    public CampaignProgress(CampaignDefinition definition, CampaignProgressState? savedState = null)
    {
        Definition = definition ?? throw new ArgumentNullException(nameof(definition));
        State = savedState ?? new CampaignProgressState(definition.Id, definition.ManifestFingerprint, Array.Empty<string>());
        if (State.CampaignId != definition.Id || State.ManifestFingerprint != definition.ManifestFingerprint
            || State.CompletedMapIds.Count > definition.Maps.Count)
            throw new ArgumentException("Progress belongs to a different campaign or manifest.", nameof(savedState));
        for (int i = 0; i < State.CompletedMapIds.Count; i++)
            if (State.CompletedMapIds[i] != definition.Maps[i].Id)
                throw new ArgumentException("Completed maps must be the exact ordered campaign prefix.", nameof(savedState));
    }

    /// <summary>
    /// Bind a caller-admitted exact current ID/path/hash. False leaves the current attempt/state intact
    /// for future-map, stale, duplicate, already-active or completed-campaign requests. A used pair cannot
    /// bind again in this progress object's lifetime. Null/malformed arguments throw before mutation.
    /// </summary>
    public bool TryAdmitAttempt(CampaignMap mission, long nativeSessionId, Guid attemptId)
    {
        if (mission == null) throw new ArgumentNullException(nameof(mission));
        if (nativeSessionId <= 0) throw new ArgumentOutOfRangeException(nameof(nativeSessionId));
        if (attemptId == Guid.Empty) throw new ArgumentException("A fresh attempt GUID is required.", nameof(attemptId));
        var current = CurrentMap;
        var key = new AttemptKey(nativeSessionId, attemptId);
        if (committing || active.HasValue || proposed != null || current == null || admitted.Contains(key)
            || mission.Id != current.Id || mission.RelativeMapPath != current.RelativeMapPath || mission.Sha256 != current.Sha256)
            return false;
        admitted.Add(key);
        active = key;
        return true;
    }

    /// <summary>
    /// Consume the first terminal outcome only for the bound session AND attempt. Defeat retires the
    /// attempt without progression. Victory locks a proposed one-map-longer prefix; CurrentMap/State
    /// do not advance until TryCommitVictory succeeds. Stale/unrelated/duplicate outcomes return false.
    /// Invalid enum values throw without changing state. Only the real adapter may classify native results.
    /// </summary>
    public bool TryConsumeOutcome(long nativeSessionId, Guid attemptId, CampaignOutcome outcome)
    {
        if (outcome != CampaignOutcome.Victory && outcome != CampaignOutcome.Defeat)
            throw new ArgumentOutOfRangeException(nameof(outcome));
        if (committing || proposed != null || !Matches(nativeSessionId, attemptId)) return false;
        if (outcome == CampaignOutcome.Defeat)
        {
            active = null;
            return true;
        }
        var completed = new List<string>(State.CompletedMapIds);
        completed.Add(CurrentMap!.Id);
        proposed = new CampaignProgressState(Definition.Id, Definition.ManifestFingerprint, completed);
        return true;
    }

    /// <summary>
    /// Invoke a synchronous durable-store callback with the immutable proposed completed prefix BEFORE
    /// unlocking the next map. Return true only after the store commits that exact value. A false return
    /// or exception leaves State, active binding and pending proposal intact for retry; exceptions propagate.
    /// Retrying receives the same proposal object, allowing an idempotent store to recognize a prior write.
    /// Calls without a pending victory return false without invoking the callback. Reentrant mutation during
    /// the callback is refused; callers must still serialize every operation on the same owning thread.
    /// </summary>
    public bool TryCommitVictory(Func<CampaignProgressState, bool> persist)
    {
        if (persist == null) throw new ArgumentNullException(nameof(persist));
        if (committing || proposed == null) return false;
        var next = proposed;
        committing = true;
        try
        {
            if (!persist(next)) return false;
            State = next;
            proposed = null;
            active = null;
            return true;
        }
        finally { committing = false; }
    }

    /// <summary>
    /// Retire a matching unresolved attempt on unload/replacement without progression. A pending victory
    /// is already delivered and must remain available for durable-save retry: retirement then returns false.
    /// Stale, duplicate and reentrant requests likewise leave state intact. Never reuse retired identities.
    /// </summary>
    public bool TryRetireAttempt(long nativeSessionId, Guid attemptId)
    {
        if (committing || proposed != null || !Matches(nativeSessionId, attemptId)) return false;
        active = null;
        return true;
    }

    private bool Matches(long session, Guid attempt) => active.HasValue
        && active.Value.Session == session && active.Value.Attempt == attempt;

    private readonly struct AttemptKey : IEquatable<AttemptKey>
    {
        public long Session { get; }
        public Guid Attempt { get; }
        public AttemptKey(long session, Guid attempt) { Session = session; Attempt = attempt; }
        public bool Equals(AttemptKey other) => Session == other.Session && Attempt == other.Attempt;
        public override bool Equals(object? value) => value is AttemptKey key && Equals(key);
        public override int GetHashCode() => unchecked(Session.GetHashCode() * 397 ^ Attempt.GetHashCode());
    }
}

internal static class CampaignValidation
{
    internal static string Id(string value, string parameter)
    {
        if (string.IsNullOrEmpty(value) || value.Length > 128 || !AlphaNumeric(value[0]))
            throw new ArgumentException("Expected an ASCII campaign/mission ID of at most 128 characters.", parameter);
        foreach (char c in value)
            if (!AlphaNumeric(c) && c != '.' && c != '_' && c != '-')
                throw new ArgumentException("Campaign/mission IDs use letters, digits, '.', '_' and '-'.", parameter);
        return value;
    }

    private static bool AlphaNumeric(char c) => c >= 'A' && c <= 'Z' || c >= 'a' && c <= 'z' || c >= '0' && c <= '9';

    internal static string Hash(string value, string parameter)
    {
        if (value == null || value.Length != 64) throw new ArgumentException("Expected 64 lowercase SHA-256 hex digits.", parameter);
        foreach (char c in value)
            if (!(c >= '0' && c <= '9' || c >= 'a' && c <= 'f'))
                throw new ArgumentException("Expected 64 lowercase SHA-256 hex digits.", parameter);
        return value;
    }

    internal static string MapPath(string value)
    {
        if (string.IsNullOrEmpty(value) || value.Length > 1024 || !value.EndsWith(".map", StringComparison.OrdinalIgnoreCase))
            throw new ArgumentException("Expected a relative .map path of at most 1024 characters.", nameof(value));
        foreach (string part in value.Split('/'))
        {
            if (part == "" || part == "." || part == ".." || part.EndsWith(".", StringComparison.Ordinal) || part.EndsWith(" ", StringComparison.Ordinal))
                throw new ArgumentException("Map paths must be relative with unambiguous '/' components.", nameof(value));
            foreach (char c in part)
                if (char.IsControl(c) || "<>:\\|?*\"".IndexOf(c) >= 0)
                    throw new ArgumentException("Map path contains a nonportable character.", nameof(value));
            string stem = part.Split('.')[0].ToUpperInvariant();
            if (stem == "CON" || stem == "PRN" || stem == "AUX" || stem == "NUL" || stem == "CONIN$" || stem == "CONOUT$"
                || stem.Length == 4 && (stem.StartsWith("COM", StringComparison.Ordinal) || stem.StartsWith("LPT", StringComparison.Ordinal))
                    && "123456789¹²³".IndexOf(stem[3]) >= 0)
                throw new ArgumentException("Map path uses a reserved Win32 device component.", nameof(value));
        }
        return value;
    }
}
