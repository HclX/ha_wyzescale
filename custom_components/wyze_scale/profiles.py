"""Member discovery: group every weigh-in into weight *tracks*, promote stable tracks to household members.

Pure Python (no Home Assistant imports) so it can be unit tested.

A track follows one person's weight over time: each weigh-in joins the track whose latest weight is closest
(within the tolerance and not idle for too long) and the track then follows that weight, so slow drift over
months or years stays on one track. A track that collected enough weigh-ins over enough days becomes a member;
one-off weigh-ins (visitors, a bag, a pet) stay guest.

A track id is derived from its first weigh-in, so identities are stable while records are only appended.
"""
from __future__ import annotations

from dataclasses import dataclass, field

GUEST_ID = "guest"
DAY = 86400
# The scale falls back to ~2019-01-01 when its clock is lost (battery change). Such records carry no usable time:
# they are kept but ignored for tracking, so they neither split a person into a second member nor look "latest".
MIN_VALID_TS = 1577836800   # 2020-01-01


@dataclass
class Record:
    ts: int                  # epoch seconds from the scale
    weight_kg: float
    data: dict = field(default_factory=dict)   # full measurement as stored by the coordinator

    @property
    def key(self) -> str:
        return f"{self.ts}:{round(self.weight_kg * 100)}"


@dataclass
class Track:
    id: str
    ref_kg: float
    first_ts: int
    last_ts: int
    count: int = 0
    records: list[Record] = field(default_factory=list)

    def summary(self) -> dict:
        ws = sorted(r.weight_kg for r in self.records)
        return {"id": self.id, "count": self.count, "first_ts": self.first_ts, "last_ts": self.last_ts,
                "latest_kg": self.ref_kg, "min_kg": ws[0], "max_kg": ws[-1]}


def build_tracks(records: list[Record], tolerance_kg: float = 3.0, max_idle_days: int = 365) -> list[Track]:
    tracks: list[Track] = []
    for rec in sorted(records, key=lambda r: (r.ts, r.weight_kg)):
        if rec.weight_kg < 2 or rec.ts < MIN_VALID_TS:   # empty-scale readings / clock not set
            continue
        best, best_d = None, None
        for t in tracks:
            if rec.ts - t.last_ts > max_idle_days * DAY:
                continue
            d = abs(rec.weight_kg - t.ref_kg)
            if d <= tolerance_kg and (best_d is None or d < best_d):
                best, best_d = t, d
        if best is None:
            best = Track(id=f"t{rec.ts}", ref_kg=rec.weight_kg, first_ts=rec.ts, last_ts=rec.ts)
            tracks.append(best)
        best.ref_kg = rec.weight_kg
        best.last_ts = max(best.last_ts, rec.ts)
        best.count += 1
        best.records.append(rec)
    return tracks


def is_stable(t: Track, min_count: int = 5, min_span_days: float = 3) -> bool:
    return t.count >= min_count and (t.last_ts - t.first_ts) >= min_span_days * DAY


@dataclass
class Assignment:
    member_of_track: dict[str, str]          # track id -> member id (unlisted tracks are guest)
    new_member_tracks: list[str]             # stable tracks not yet known as a member


def assign(tracks: list[Track], members: list[dict], min_count: int = 5, min_span_days: float = 3,
           extra_known: set[str] | None = None) -> Assignment:
    """members: [{"id", "tracks": [...], "ignored": bool}] - the persisted member table.
    extra_known: track ids that already belong somewhere (e.g. force-owned by an import) and must not be
    proposed as new members."""
    owner: dict[str, str] = {}
    for m in members:
        if m.get("ignored"):
            continue
        for tid in m.get("tracks", [m["id"]]):
            owner[tid] = m["id"]
    known = {tid for m in members for tid in m.get("tracks", [m["id"]])} | (extra_known or set())
    new = [t.id for t in tracks if t.id not in known and is_stable(t, min_count, min_span_days)]
    return Assignment(owner, new)


def record_owners(records: list[Record], tracks: list[Track], track_owner: dict[str, str],
                  rules: list[dict] | None = None) -> dict[str, str]:
    """Owner (member id or GUEST_ID) of every record.

    Order of precedence (last wins): the record's track -> a member forced on the record itself
    (``data["member"]``, e.g. imported from the Wyze cloud) -> user rules
    ``{"member", "start_ts", "end_ts", "min_kg", "max_kg"}`` in the order they were added.
    """
    by_key: dict[str, str] = {}
    for t in tracks:
        for r in t.records:
            by_key[r.key] = track_owner.get(t.id, GUEST_ID)
    out: dict[str, str] = {}
    for r in records:
        owner = by_key.get(r.key, GUEST_ID)
        if r.data.get("member"):
            owner = r.data["member"]
        for rule in rules or []:
            if (rule.get("start_ts", 0) <= r.ts <= rule.get("end_ts", 2**62)
                    and rule.get("min_kg", 0) <= r.weight_kg <= rule.get("max_kg", 1e9)):
                owner = rule["member"]
        out[r.key] = owner
    return out


def outlier_keys(per: dict[str, list[Record]], max_swing_kg: float) -> set[str]:
    """Record keys of isolated single-point spikes, per owner.

    A weigh-in that differs from BOTH the previous and the next (same owner, ordered by time) by more than
    ``max_swing_kg`` in the same direction is a physically impossible there-and-back jump (stepping off the
    scale early, a double-step, a bag on the scale). Returned so the coordinator can drop them from derived
    data (current value / recent list / chart / statistics) without ever deleting the stored record.
    Note: this runs after ownership is resolved, so a glitch that a weight rule has routed into another
    person's normal range looks in-range there and is not flagged.
    """
    bad: set[str] = set()
    if max_swing_kg <= 0:
        return bad
    for recs in per.values():
        v = sorted((r for r in recs if r.ts >= MIN_VALID_TS), key=lambda r: r.ts)
        for i in range(1, len(v) - 1):
            dp = v[i].weight_kg - v[i - 1].weight_kg
            dn = v[i].weight_kg - v[i + 1].weight_kg
            if abs(dp) > max_swing_kg and abs(dn) > max_swing_kg and (dp > 0) == (dn > 0):
                bad.add(v[i].key)
    return bad


def group_by_owner(records: list[Record], owners: dict[str, str]) -> dict[str, list[Record]]:
    out: dict[str, list[Record]] = {}
    for r in records:
        out.setdefault(owners.get(r.key, GUEST_ID), []).append(r)
    for v in out.values():
        v.sort(key=lambda r: r.ts)
    return out
