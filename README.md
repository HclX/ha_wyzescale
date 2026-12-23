# Wyze Scale for Home Assistant (local Bluetooth)

A Home Assistant custom integration that reads the **Wyze Scale** (iHealth HS2S hardware) directly over
Bluetooth Low Energy – no cloud. Works through any Home Assistant Bluetooth adapter or an
[ESPHome Bluetooth proxy](https://esphome.io/components/bluetooth_proxy/) with active connections.

## Features
- **Read-only sync** – authenticates with the scale's device key and reads device info, battery, every scale
  user's stored history and the anonymous (guest) records. It never deletes records or changes pairing / users,
  so the official Wyze app keeps working side by side.
- **Home Assistant profiles** – the scale's own user matching is unreliable, so every weigh-in is attributed by
  weight to profiles you define in Home Assistant: the profile whose last weight is closest (within its
  tolerance, default ±3 kg) wins and then follows that weight; everything else is *Guest*. Scale user ids can
  optionally be pinned to a profile.
- **Entities** per profile: weight, body fat, muscle mass, impedance (disabled by default), last weigh-in.
  Per scale: battery, last sync (with the last error as an attribute) and a *Sync now* button.
- **Event** `wyze_scale_measurement` for each new weigh-in (not for records imported by the first sync).
- **Gentle polling** – when the scale is heard advertising, at most one short connection per poll interval
  (default 60 min, configurable).

## Installation
1. Copy `custom_components/wyze_scale` into your Home Assistant `config/custom_components/` (or add this
   repository to HACS as a custom repository) and restart Home Assistant.
2. The scale is discovered automatically; otherwise add **Wyze Scale (local Bluetooth)** manually.
3. Enter the scale's **device key** (base64, 16 bytes). The Wyze app receives it from the cloud when the scale
   is paired and caches it locally; you have to extract it from your own phone/app data.
4. In the integration's options, add a profile for each person (name + current weight).

## Status / known issues
- Body-fat and muscle-mass scaling has not been verified against the app yet (values may be 10× too small).
- The battery byte is reported raw; its exact meaning is still being confirmed.
- Tested with one scale (firmware 1.1.4) through an ESPHome Bluetooth proxy.

## License
MIT
