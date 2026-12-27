"""Coordinator: short read-only syncs when the scale is heard, a permanent local copy of every weigh-in,
automatic member discovery, and the member table the user completes through a repair flow / options."""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from bleak_retry_connector import BleakClientWithServiceCache, establish_connection
from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .client import ScaleAuthError, ScaleRecord, ScaleSession
from .const import (CONF_DEVICE_KEY, CONF_LANGUAGE, CONF_MIN_COUNT, CONF_MIN_SPAN_DAYS, CONF_SYNC_TIMES,
                    CONF_TOLERANCE, DEFAULT_MIN_COUNT, DEFAULT_MIN_SPAN_DAYS, DEFAULT_SYNC_TIMES, DEFAULT_TOLERANCE_KG,
                    DOMAIN, EVENT_MEASUREMENT, GUEST_ID, ISSUE_NEW_MEMBERS, LABELS, RETRY_MINUTES, RETRY_WINDOW_HOURS, CONF_MAX_SWING, DEFAULT_MAX_SWING_KG)
from .util import parse_times
from .profiles import Record, assign, build_tracks, group_by_owner, outlier_keys, record_owners

_LOGGER = logging.getLogger(__name__)
STORE_VERSION = 1
MEMBER_FIELDS = ("name", "person", "height_cm", "age", "sex")


def _measurement_dict(rec: ScaleRecord) -> dict:
    m = rec.measurement
    return {"ts": m.timestamp, "weight_kg": m.weight, "body_fat_pct": m.body_fit_percentage or None,
            "muscle_kg": m.muscle_mas or None, "bone": m.bone_salt_content or None,
            "protein_pct": m.protein_rate or None,
            "impedance": m.impedance[0] if m.impedance and m.impedance[0] else None,
            "scale_user_id": rec.scale_user_id, "data_shape": m.data_shape}


class WyzeScaleCoordinator(DataUpdateCoordinator[dict]):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(hass, _LOGGER, name=f"{DOMAIN} {entry.unique_id}", update_interval=None)
        self.entry = entry
        self.address: str = entry.unique_id
        self._key = base64.b64decode(entry.data[CONF_DEVICE_KEY])
        self._store: Store = Store(hass, STORE_VERSION, f"{DOMAIN}.{entry.entry_id}.v2")  # v0.1 used another layout
        self._lock = asyncio.Lock()
        self._last_attempt = 0.0
        o = entry.options
        self.sync_times = parse_times(o.get(CONF_SYNC_TIMES, DEFAULT_SYNC_TIMES))
        self.tolerance = float(o.get(CONF_TOLERANCE, DEFAULT_TOLERANCE_KG))
        self.min_count = int(o.get(CONF_MIN_COUNT, DEFAULT_MIN_COUNT))
        self.min_span_days = float(o.get(CONF_MIN_SPAN_DAYS, DEFAULT_MIN_SPAN_DAYS))
        self.max_swing = float(o.get(CONF_MAX_SWING, DEFAULT_MAX_SWING_KG))
        lang = o.get(CONF_LANGUAGE) or ("zh" if hass.config.language.startswith("zh") else "en")
        self.labels = LABELS.get(lang, LABELS["en"])
        # persisted state
        self.records: dict[str, dict] = {}          # key -> measurement dict (never pruned; the scale forgets)
        self.members: list[dict] = []               # {"id","slot","tracks",name,person,height_cm,age,sex,ignored}
        self.rules: list[dict] = []                 # user re-assignments {member,start_ts,end_ts,min_kg,max_kg}
        self.device: dict = {"battery": None, "fw": None, "last_sync": None, "last_error": None}
        # derived
        self.owner: dict[str, str] = {}
        self.latest: dict[str, dict] = {}
        self.counts: dict[str, int] = {}
        self.track_summary: dict[str, dict] = {}
        self.recent: dict[str, list] = {}
        self.suspect: set[str] = set()      # record keys dropped from derived data as glitches
        self._member_listeners: list[Callable[[list[dict]], None]] = []

    # ---------------------------------------------------------------- persistence / derived state
    async def async_load(self) -> None:
        saved = await self._store.async_load() or {}
        self.records = saved.get("records", {})
        if not saved:                               # upgrade from v0.1: it only kept "<ts>:<weight*100>" keys
            old = await Store(self.hass, 1, f"{DOMAIN}.{self.entry.entry_id}").async_load() or {}
            for k in old.get("seen", []):
                ts, w = k.split(":")
                self.records[k] = {"ts": int(ts), "weight_kg": int(w) / 100}
        self.members = saved.get("members", [])
        self.rules = saved.get("rules", [])
        self.device.update(saved.get("device", {}))
        self._recompute(fire_for=set())

    def _data(self) -> dict:
        return {"records": self.records, "members": self.members, "rules": self.rules, "device": self.device}

    async def async_save_now(self) -> None:
        """Write pending changes immediately (called on unload: an options change reloads the entry at once)."""
        await self._store.async_save(self._data())

    def _save(self) -> None:
        self._store.async_delay_save(self._data, 1)

    def _recompute(self, fire_for: set[str]) -> None:
        recs = [Record(d["ts"], d["weight_kg"], d) for d in self.records.values()]
        tracks = build_tracks(recs, self.tolerance)
        self.track_summary = {t.id: t.summary() for t in tracks}
        # a track that contains any force-owned record (e.g. imported cloud history tagged data["member"])
        # belongs to that member as a whole, and must not be re-proposed as a new member.
        from collections import Counter  # noqa: PLC0415
        track_forced: dict[str, str] = {}
        for t in tracks:
            ms = [r.data["member"] for r in t.records if r.data.get("member")]
            if ms:
                track_forced[t.id] = Counter(ms).most_common(1)[0][0]
        res = assign(tracks, self.members, self.min_count, self.min_span_days, extra_known=set(track_forced))
        added = []
        for tid in res.new_member_tracks:            # automatic discovery: new unnamed members
            n = 1 + max((int(m["slot"][6:]) for m in self.members if m.get("slot", "").startswith("member")), default=0)
            m = {"id": tid, "slot": f"member{n}", "tracks": [tid], "ignored": False}
            self.members.append(m)
            res.member_of_track[tid] = tid
            added.append(m)
        self.owner = res.member_of_track
        self.owner.update(track_forced)      # force-owned tracks -> their member (covers non-forced records too)
        owners = record_owners(recs, tracks, self.owner, self.rules)
        per = group_by_owner(recs, owners)
        self.suspect = outlier_keys(per, self.max_swing)       # isolated there-and-back spikes
        # non-destructive: a glitch is kept in the store under its true owner, but in the DERIVED data it is
        # moved to guest so a person's chart/current value stays clean while the reading is still reviewable
        # (and recoverable: set max_swing_kg to 0 and it returns to its real owner).
        clean = {mid: [r for r in v if r.key not in self.suspect] for mid, v in per.items()}
        moved = [r for v in per.values() for r in v if r.key in self.suspect]
        if moved:
            clean[GUEST_ID] = sorted(clean.get(GUEST_ID, []) + moved, key=lambda r: r.ts)
        dated = {mid: [r for r in v if r.ts >= 1577836800] or v for mid, v in clean.items()}
        self.latest = {mid: v[-1].data for mid, v in dated.items() if v}
        self.counts = {mid: len(v) for mid, v in clean.items()}
        from datetime import datetime as _dt, timezone as _tz  # noqa: PLC0415
        self.recent = {}
        for mid, v in clean.items():
            rows = []
            for r in sorted(v, key=lambda r: r.ts)[-30:]:
                d = r.data
                rows.append({"t": _dt.fromtimestamp(r.ts, _tz.utc).isoformat(), "kg": round(r.weight_kg, 1),
                             "fat": d.get("body_fat_pct"), "muscle": d.get("muscle_kg")})
            self.recent[mid] = list(reversed(rows))

        for key in fire_for:                          # events for brand-new weigh-ins
            if key in self.suspect:                   # don't fire automations on a glitch reading
                continue
            d = self.records[key]
            mid = owners.get(key, GUEST_ID)
            self.hass.bus.async_fire(EVENT_MEASUREMENT, {"entry_id": self.entry.entry_id, "member": mid,
                                                         "name": self.member_label(mid), **d})
        if added:
            for cb in self._member_listeners:
                cb(added)
        self._update_issue()
        self._import_statistics(clean)
        self._save()
        try:
            self._export_webdata(clean)
        except Exception as err:  # noqa: BLE001 - export must never break setup/sync
            _LOGGER.debug('web export skipped: %s', err)
        self.async_set_updated_data({"latest": self.latest})

    def _export_webdata(self, per) -> None:
        """Write a compact JSON for the custom web chart (/config/www/scale_weight.json).

        The JSON is built in the event loop (fast) and written on the executor (file IO must not block the loop).
        """
        colors = ["#1e88e5", "#fb8c00", "#e53935", "#43a047", "#8e24aa", "#00897b"]
        order = [m for m in self.active_members() if m.get("name")]
        data = {"generated": dt_util.utcnow().isoformat(), "members": []}
        for i, m in enumerate(order):
            recs = sorted(per.get(m["id"], []), key=lambda r: r.ts)
            pts = [[int(r.ts) * 1000, round(r.weight_kg, 2),
                    (round(r.data["body_fat_pct"], 1) if r.data.get("body_fat_pct") else None)]
                   for r in recs if r.ts >= 1577836800]
            data["members"].append({"slot": m.get("slot"), "name": m.get("name"),
                                    "color": colors[i % len(colors)], "points": pts})
        payload = json.dumps(data, separators=(",", ":"))
        self.hass.async_add_executor_job(self._write_webdata, payload)

    def _write_webdata(self, payload: str) -> None:
        import os  # noqa: PLC0415
        try:
            path = self.hass.config.path("www")
            os.makedirs(path, exist_ok=True)
            tmp = os.path.join(path, "scale_weight.json.tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(payload)
            os.replace(tmp, os.path.join(path, "scale_weight.json"))
        except Exception as err:  # noqa: BLE001 - never let export break a sync
            _LOGGER.debug("web export failed: %s", err)

    @callback
    def async_refresh_derived(self) -> None:
        self._recompute(fire_for=set())

    # ---------------------------------------------------------------- members
    def active_members(self) -> list[dict]:
        return [m for m in self.members if not m.get("ignored")]

    def member(self, mid: str) -> dict | None:
        return next((m for m in self.members if m["id"] == mid), None)

    def member_label(self, mid: str) -> str:
        if mid == GUEST_ID:
            return self.labels["guest"]
        m = self.member(mid) or {}
        return m.get("name") or self.labels["member"].format(n=m.get("slot", "member?")[6:])

    def member_overview(self, m: dict) -> dict:
        """Numbers shown to the user when naming a member."""
        ts = [self.track_summary[t] for t in m.get("tracks", []) if t in self.track_summary]
        if not ts:
            return {"count": 0, "range": "-", "first": "-", "last": "-", "latest": "-"}
        last = max(ts, key=lambda s: s["last_ts"])
        fmt = lambda x: dt_util.as_local(datetime.fromtimestamp(x, timezone.utc)).strftime("%Y-%m-%d")  # noqa: E731
        return {"count": sum(s["count"] for s in ts),
                "range": f"{min(s['min_kg'] for s in ts):.1f} - {max(s['max_kg'] for s in ts):.1f} kg",
                "first": fmt(min(s["first_ts"] for s in ts)), "last": fmt(last["last_ts"]),
                "latest": f"{last['latest_kg']:.1f} kg"}

    def unnamed_members(self) -> list[dict]:
        return [m for m in self.active_members() if not m.get("name")]

    @callback
    def add_member_listener(self, cb: Callable[[list[dict]], None]) -> Callable[[], None]:
        self._member_listeners.append(cb)
        return lambda: self._member_listeners.remove(cb)

    @callback
    def update_member(self, mid: str, **fields) -> None:
        m = self.member(mid)
        if m is None:
            return
        for k in MEMBER_FIELDS:
            if k in fields:
                m[k] = fields[k] or None
        self._recompute(fire_for=set())

    @callback
    def merge_members(self, src: str, dst: str) -> None:
        """src's weigh-ins belong to dst from now on; src disappears (its entities become unavailable)."""
        s, d = self.member(src), self.member(dst)
        if not s or not d or s is d:
            return
        d["tracks"] = sorted(set(d.get("tracks", [d["id"]])) | set(s.get("tracks", [s["id"]])))
        s["ignored"] = True
        s["tracks"] = []
        s["merged_into"] = dst
        self._recompute(fire_for=set())

    @callback
    def ignore_member(self, mid: str) -> None:
        """Not a household member: its weigh-ins go back to guest and it is never proposed again."""
        m = self.member(mid)
        if m:
            m["ignored"] = True
            self._recompute(fire_for=set())

    @callback
    def add_rule(self, member: str, start_ts: int, end_ts: int, min_kg: float, max_kg: float) -> int:
        """Re-assign stored weigh-ins in a time / weight window to a member (or guest). Returns how many match."""
        rule = {"member": member, "start_ts": int(start_ts), "end_ts": int(end_ts),
                "min_kg": float(min_kg), "max_kg": float(max_kg)}
        self.rules.append(rule)
        self._recompute(fire_for=set())
        return sum(1 for d in self.records.values() if rule["start_ts"] <= d["ts"] <= rule["end_ts"]
                   and rule["min_kg"] <= d["weight_kg"] <= rule["max_kg"])

    @callback
    def clear_rules(self) -> None:
        self.rules = []
        self._recompute(fire_for=set())

    @callback
    def import_records(self, member: str, rows: list[dict]) -> int:
        """Add weigh-ins from another source (e.g. the Wyze cloud), owned by `member`. Returns how many were new."""
        added = 0
        for row in rows:
            ts, w = int(row["ts"]), float(row["weight_kg"])
            key = f"{ts}:{round(w * 100)}"
            if key in self.records:
                continue
            self.records[key] = {"ts": ts, "weight_kg": w, "body_fat_pct": row.get("body_fat_pct"),
                                 "muscle_kg": row.get("muscle_kg"), "bone": row.get("bone"),
                                 "source": row.get("source", "import"), "member": member}
            added += 1
        self._recompute(fire_for=set())
        return added

    def _update_issue(self) -> None:
        issue_id = f"{ISSUE_NEW_MEMBERS}_{self.entry.entry_id}"
        unnamed = self.unnamed_members()
        if unnamed:
            ir.async_create_issue(self.hass, DOMAIN, issue_id, is_fixable=True, is_persistent=False,
                                  severity=ir.IssueSeverity.WARNING, translation_key=ISSUE_NEW_MEMBERS,
                                  translation_placeholders={"count": str(len(unnamed)), "scale": self.entry.title},
                                  data={"entry_id": self.entry.entry_id})
        else:
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)

    # ---------------------------------------------------------------- long-term statistics
    def _import_statistics(self, per: dict[str, list[Record]]) -> None:
        """Back-fill hourly statistics for each member's weight sensor from the scale's stored history."""
        if "recorder" not in self.hass.config.components:
            return
        try:
            from homeassistant.components.recorder.models import StatisticData, StatisticMetaData  # noqa: PLC0415
            from homeassistant.components.recorder.statistics import async_import_statistics  # noqa: PLC0415
        except ImportError:
            return
        reg = er.async_get(self.hass)
        for mid, recs in per.items():
            if mid == GUEST_ID or not recs:
                continue
            entity_id = reg.async_get_entity_id("sensor", DOMAIN, f"{self.address}_{mid}_weight")
            if not entity_id:
                continue
            hours: dict[int, list[float]] = {}
            for r in recs:
                hours.setdefault(r.ts - r.ts % 3600, []).append(r.weight_kg)
            now_hour = int(time.time()) // 3600 * 3600
            stats = [StatisticData(start=datetime.fromtimestamp(h, timezone.utc), mean=sum(v) / len(v),
                                   min=min(v), max=max(v)) for h, v in sorted(hours.items()) if h < now_hour]
            if not stats:
                continue
            meta: dict = {"has_sum": False, "name": None, "source": "recorder", "statistic_id": entity_id,
                          "unit_of_measurement": "kg", "unit_class": "mass", "has_mean": True}
            try:
                from homeassistant.components.recorder.models import StatisticMeanType  # noqa: PLC0415
                meta["mean_type"] = StatisticMeanType.ARITHMETIC
                meta.pop("has_mean")
            except ImportError:
                meta.pop("unit_class")
            async_import_statistics(self.hass, StatisticMetaData(**meta), stats)

    # ---------------------------------------------------------------- BLE sync
    # ---------------------------------------------------------------- schedule
    def last_due(self, now: datetime | None = None) -> datetime:
        """Most recent scheduled sync time (local) at or before now."""
        now = dt_util.as_local(now or dt_util.now())
        cands = []
        for days in (0, 1):
            day = (now - timedelta(days=days)).date()
            for h, m in self.sync_times:
                t = dt_util.as_local(datetime(day.year, day.month, day.day, h, m, tzinfo=now.tzinfo))
                if t <= now:
                    cands.append(t)
        return max(cands)

    def sync_pending(self) -> bool:
        due = self.last_due()
        if dt_util.now() - due > timedelta(hours=RETRY_WINDOW_HOURS):
            return False                              # give up until the next scheduled time
        last = dt_util.parse_datetime(self.device["last_sync"]) if self.device.get("last_sync") else None
        return last is None or last < due

    @callback
    def async_start_schedule(self) -> Callable[[], None]:
        return async_track_time_interval(self.hass, self._async_tick, timedelta(minutes=1))

    @callback
    def _async_tick(self, _now=None) -> None:
        if self.sync_pending() and time.monotonic() - self._last_attempt >= RETRY_MINUTES * 60 and not self._lock.locked():
            self.entry.async_create_background_task(self.hass, self.async_sync(), f"{DOMAIN} scheduled sync")

    @callback
    def async_advertisement(self, service_info, change) -> None:
        """A missed scheduled sync is retried as soon as the scale is heard (still at most every RETRY_MINUTES)."""
        self._async_tick()

    async def async_sync(self, *, force: bool = False) -> None:
        if self._lock.locked():
            return
        async with self._lock:
            self._last_attempt = time.monotonic()
            device = bluetooth.async_ble_device_from_address(self.hass, self.address, connectable=True)
            if device is None:
                self._set_error("scale not in range of a connectable Bluetooth adapter/proxy")
                return
            client = None
            try:
                client = await establish_connection(BleakClientWithServiceCache, device, self.address, max_attempts=3)
                result = await ScaleSession(client, self._key).sync()
            except ScaleAuthError as err:
                self._set_error(f"authentication failed ({err}); the scale was probably re-paired - update the key")
                return
            except Exception as err:  # noqa: BLE001 - BLE failures are expected at the edge of range
                self._set_error(f"sync failed: {err!r}")
                return
            finally:
                if client is not None:
                    try:
                        await client.disconnect()
                    except Exception:  # noqa: BLE001
                        pass
            first = not self.records
            new = set()
            for rec in result.records:
                d = _measurement_dict(rec)
                key = f"{d['ts']}:{round(d['weight_kg'] * 100)}"
                if key not in self.records:
                    self.records[key] = d
                    new.add(key)
                elif "data_shape" not in self.records[key]:   # weight-only record imported from v0.1
                    self.records[key] = d
            self.device.update(battery=result.battery, fw=result.device.fw_ver if result.device else None,
                               last_sync=dt_util.utcnow().isoformat(), last_error=None)
            _LOGGER.debug("%s: sync ok, %d records on scale, %d new", self.address, len(result.records), len(new))
            self._recompute(fire_for=set() if first else new)

    def _set_error(self, msg: str) -> None:
        _LOGGER.info("%s: %s", self.address, msg)
        self.device["last_error"] = msg
        self._save()
        self.async_set_updated_data({"latest": self.latest})
