"""Pure helpers (no Home Assistant imports): schedule parsing and import-file normalisation."""
from __future__ import annotations

import csv
import json
from pathlib import Path


def parse_times(text: str) -> list[tuple[int, int]]:
    out = []
    for part in str(text or "").replace("，", ",").split(","):
        part = part.strip()
        if part:
            h, m = part.split(":")[:2]
            out.append((int(h) % 24, int(m) % 60))
    return sorted(set(out)) or [(3, 0)]



def read_rows(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".csv":
        return list(csv.DictReader(text.splitlines()))
    if path.suffix == ".jsonl":
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    data = json.loads(text)
    return data if isinstance(data, list) else data.get("records", [])


def normalise_rows(rows: list[dict], unit: str) -> list[dict]:
    """Accept our own export format and wyze-sdk style keys (measure_ts in ms, weight, body_fat, muscle)."""
    out = []
    for r in rows:
        ts = r.get("ts") or r.get("measure_ts") or r.get("timestamp")
        w = r.get("weight_kg") or r.get("weight")
        if ts in (None, "") or w in (None, ""):
            continue
        ts = int(float(ts))
        if ts > 10**11:                               # milliseconds
            ts //= 1000
        out.append({"ts": ts, "weight": float(w), "body_fat_pct": to_float(r.get("body_fat_pct") or r.get("body_fat")),
                    "muscle": to_float(r.get("muscle_kg") or r.get("muscle")), "bone": to_float(r.get("bone") or r.get("bone_mineral")),
                    "source": r.get("source", "cloud")})
    if unit == "auto":                                # nobody's median weight is above 150 kg
        ws = sorted(x["weight"] for x in out)
        unit = "lb" if ws and ws[len(ws) // 2] > 150 else "kg"
    k = 0.45359237 if unit == "lb" else 1.0
    for x in out:
        x["weight_kg"] = round(x.pop("weight") * k, 2)
        if x["muscle"] is not None:
            x["muscle_kg"] = round(x.pop("muscle") * k, 2)
        else:
            x.pop("muscle")
    return out


def to_float(v):
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


