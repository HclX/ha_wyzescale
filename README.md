# Wyze Scale for Home Assistant (local Bluetooth)

A Home Assistant custom integration that reads the **Wyze Scale** (iHealth HS2S hardware) directly over
Bluetooth Low Energy – no cloud. Works through any Home Assistant Bluetooth adapter or an
[ESPHome Bluetooth proxy](https://esphome.io/components/bluetooth_proxy/) with active connections.

## Features
- **Read-only sync** – authenticates with the scale's device key and reads device info, battery, every scale
  user's stored history and the anonymous (guest) records. It never deletes records or changes pairing / users,
  so the official Wyze app keeps working side by side.
- **Automatic household members** – the scale's own user matching is unreliable, so the integration keeps its
  own copy of every weigh-in and groups them into weight *tracks* that follow each person's slow drift. A track
  with enough weigh-ins (default 5) over enough days (default 3) becomes a member (*Member 1*, *Member 2*, …);
  one-off weigh-ins stay *Guest*. Weigh-ins with an unset scale clock (≈2019-01-01) are ignored for discovery.
- **Name them in the UI** – new members raise a repair issue (*Settings → Repairs*): for each one you see the
  number of weigh-ins, weight range and dates, and either name it (optionally link a Home Assistant person and add
  height / age / sex), merge it into another member, or mark it as guest. Members can be edited later from the
  integration's options.
- **Entities** per member and for guest: weight, body fat, muscle mass, impedance (disabled), last weigh-in, with
  stable entity ids (`sensor.scale_member1_weight`, `sensor.scale_guest_weight`, …) and names that follow the
  member's name (Chinese or English labels, option). Per scale: battery, last sync (with the last error) and
  *Sync now*.
- **History back-fill** – each member's past weigh-ins stored on the scale are imported into long-term statistics,
  so weight graphs start with the scale's history instead of the day you installed the integration.
- **Event** `wyze_scale_measurement` for each new weigh-in (not for records imported by the first sync).
- **Daily sync, gentle on the battery** – one short read-only connection per day at the time(s) you choose
  (default 03:00). A missed sync is retried every 15 minutes (and whenever the scale is heard) for 6 hours.
  *Sync now* is always available. Note: the Wyze app deletes a user's records from the scale when it uploads them,
  so sync before you open the app (or import the cloud history, below).
- **Fix attributions** – options → *Assign weigh-ins to a member*: give every stored weigh-in in a date range and
  weight range to a member or back to guest (e.g. a heavier week that was not recognised).
- **Import history** – service `wyze_scale.import_records` (member, file in the config folder: our JSON/JSONL/CSV
  or wyze-sdk records, kg/lb auto-detected). `tools/wyze_cloud_export.py` exports your and your family members'
  history from the Wyze cloud with [wyze-sdk](https://github.com/shauntarves/wyze-sdk); run it on your own computer.

## Installation
1. Copy `custom_components/wyze_scale` into your Home Assistant `config/custom_components/` (or add this
   repository to HACS as a custom repository) and restart Home Assistant.
2. The scale is discovered automatically; otherwise add **Wyze Scale (local Bluetooth)** manually.
3. Enter the scale's **device key** (base64, 16 bytes). The Wyze app receives it from the cloud when the scale
   is paired and caches it locally; you have to extract it from your own phone/app data.
4. After the first successful sync, open *Settings → Repairs* and name the members that were found.

## Status / known issues
- Body-fat and muscle-mass scaling has not been verified against the app yet (values may be 10× too small).
- The battery byte is reported raw; its exact meaning is still being confirmed.
- Tested with one scale (firmware 1.1.4) through an ESPHome Bluetooth proxy.

## License
MIT
