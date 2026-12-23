#!/usr/bin/env python3
"""Export your Wyze Scale history from the Wyze cloud (one-time back-fill for Home Assistant).

The scale only keeps weigh-ins the Wyze app has not uploaded yet; everything older lives in the cloud.
Run this on your own computer - credentials are asked interactively and never written to disk.

    pip install wyze-sdk
    python wyze_cloud_export.py --since 2020-01-01

A Wyze API key is required for logins (https://developer-api-console.wyze.com/). The script writes one
JSON file per profile (you and each family member of the scale): wyze_cloud_<name>.json. Copy a file into
Home Assistant's config folder and call the service ``wyze_scale.import_records`` with ``member`` and ``file``.
"""
from __future__ import annotations

import argparse
import getpass
import json
import re
from datetime import datetime, timedelta

from wyze_sdk import Client

FIELDS = ("measure_ts", "weight", "body_fat", "muscle", "bone_mineral", "protein", "body_water", "bmi",
          "user_id", "family_member_id")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--since", default="2018-01-01", help="oldest date to fetch (YYYY-MM-DD)")
    ap.add_argument("--window-days", type=int, default=90, help="query window size")
    args = ap.parse_args()

    client = Client(email=input("Wyze email: "), password=getpass.getpass("Wyze password: "),
                    key_id=input("Wyze API key id: "), api_key=getpass.getpass("Wyze API key: "),
                    totp_key=getpass.getpass("TOTP secret (blank if none): ") or None)
    scales = client.scales.list()
    if not scales:
        raise SystemExit("no scale in this Wyze account")
    scale = client.scales.info(device_mac=scales[0].mac)
    profiles = [(None, "me")]
    for fm in getattr(scale, "family_members", None) or []:
        fid = fm.get("id") if isinstance(fm, dict) else getattr(fm, "id", None)
        name = (fm.get("nickname") if isinstance(fm, dict) else getattr(fm, "nickname", None)) or str(fid)
        if fid:
            profiles.append((fid, name))
    since = datetime.fromisoformat(args.since)
    for uid, name in profiles:
        rows, end = {}, datetime.now()
        while end > since:
            start = max(since, end - timedelta(days=args.window_days))
            for rec in client.scales.get_records(user_id=uid, start_time=start, end_time=end):
                row = {k: getattr(rec, k, None) for k in FIELDS}
                if row["measure_ts"] and row["weight"]:
                    rows[(row["measure_ts"], row["weight"])] = row
            end = start
        out = sorted(rows.values(), key=lambda r: r["measure_ts"])
        fn = f"wyze_cloud_{re.sub(r'[^A-Za-z0-9_-]+', '_', name)}.json"
        with open(fn, "w", encoding="utf-8") as f:
            json.dump({"profile": name, "records": out}, f, ensure_ascii=False, indent=1, default=str)
        print(f"{name}: {len(out)} records -> {fn}")


if __name__ == "__main__":
    main()
