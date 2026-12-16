"""Compare saved military group commands at their original SH1 positions."""

from collections import Counter, defaultdict


def compare(source, converted, kinds, *, assault=False):
    """Compare grouped members (kind, player, x, y, orders) in SH1 coordinates.

    The caller supplies live memberships and the already remapped defending side
    for assaults. The new player-one assault force has no SH1 group counterpart.
    Moved troops count as missing at the old site and extra at the new one.
    At one site, identical orders need no actor ID. Mixed orders on either side
    leave the paired members ambiguous, even when the two histograms agree.
    """
    before, after = defaultdict(Counter), defaultdict(Counter)
    excluded = 0
    for kind, player, x, y, orders in source:
        if kind in kinds:
            before[player, kind, x, y][orders] += 1
    for kind, player, x, y, orders in converted:
        if kind not in kinds:
            continue
        if assault and player == 1:
            excluded += 1
        else:
            after[player, kind, x, y][orders] += 1

    result = dict(source=0, converted=0, matched=0, changed=0, ambiguous=0,
                  missing=0, extra=0, excluded_assault=excluded, differences=[])
    for site in sorted(before.keys() | after.keys()):
        old, new = before[site], after[site]
        expected, saved = sum(old.values()), sum(new.values())
        paired = min(expected, saved)
        result["source"] += expected
        result["converted"] += saved
        result["missing"] += expected - paired
        result["extra"] += saved - paired
        if paired:
            if len(old) > 1 or len(new) > 1:
                result["ambiguous"] += paired
            elif old.keys() == new.keys():
                result["matched"] += paired
                if expected == saved:
                    continue
            else:
                result["changed"] += paired

        # Keep reports small on crowded maps without truncating the totals.
        if len(result["differences"]) < 16:
            player, kind, x, y = site
            result["differences"].append({
                "player": player, "kind": kind, "x": x, "y": y,
                "source": {str(cmd): old[cmd] for cmd in sorted(old)},
                "converted": {str(cmd): new[cmd] for cmd in sorted(new)}})
    return result
