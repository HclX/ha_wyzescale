"""Read-only BLE session with the scale (adapted from main.py in the repository root).

Never sends delete, pairing, user-update or factory-reset commands, so the Wyze app keeps syncing normally."""
from __future__ import annotations

import asyncio
import logging
import random
import time
from dataclasses import dataclass, field

from bleak import BleakClient

from . import xxtea
from .const import NOTIFY_UUID, WRITE_UUID
from .protocol import (AuthStart, AuthVerify, DeviceInfo, GetAnonymousData, GetAnonymousDataCount, GetBatteryInfo,
                       GetDeviceInfo, GetHistoryData, GetUserInfo, Measurement, Request, UserInfo)

_LOGGER = logging.getLogger(__name__)
REQUEST_TIMEOUT = 15
CHUNK = 20


class ScaleAuthError(Exception):
    """The device key does not match the scale (it was re-paired)."""


@dataclass
class ScaleRecord:
    """One weigh-in as stored on the scale."""
    measurement: Measurement
    scale_user_id: str | None          # hex user id for user history, None for anonymous records

    @property
    def key(self) -> str:
        return f"{self.measurement.timestamp}:{round(self.measurement.weight * 100)}"


@dataclass
class SyncResult:
    device: DeviceInfo | None = None
    battery: int | None = None
    users: list[UserInfo] = field(default_factory=list)
    records: list[ScaleRecord] = field(default_factory=list)


class ScaleSession:
    def __init__(self, client: BleakClient, key: bytes) -> None:
        self._client = client
        self._key = key
        self._seq = 0
        self._rx: bytes | None = None
        self._pending: Request | None = None

    def _on_notify(self, _sender, data: bytearray) -> None:
        data = bytes(data)
        if not self._rx:
            if not data or data[0] != 0xA0 or len(data) < 7:
                _LOGGER.debug("ignoring stray notification %s", data.hex())
                return
            self._rx = data
        else:
            self._rx += data
        if len(self._rx) < self._rx[1] + 3:
            return
        frame, self._rx = self._rx, None
        if self._pending:
            self._seq += 1
            try:
                self._pending.handle_result(frame)
            except AssertionError as err:
                _LOGGER.warning("unexpected reply %s: %s", frame.hex(), err)

    async def _send(self, req: Request):
        self._pending, self._rx = req, None
        self._seq += 1
        data = req.to_bytes()
        for i in range(0, len(data), CHUNK):
            await self._client.write_gatt_char(WRITE_UUID, data[i:i + CHUNK], response=False)
            await asyncio.sleep(0.05)
        return await asyncio.wait_for(req.get_result(), REQUEST_TIMEOUT)

    async def sync(self, *, include_anonymous: bool = True) -> SyncResult:
        await self._client.start_notify(NOTIFY_UUID, self._on_notify)
        try:
            r1 = random.randbytes(16)
            r2, enc_r1, _device_id = await self._send(AuthStart(self._seq, r1))
            if xxtea.decrypt(enc_r1, self._key) != r1:
                raise ScaleAuthError("device key rejected")
            if not await self._send(AuthVerify(self._seq, xxtea.encrypt(r2, self._key))):
                raise ScaleAuthError("verification rejected")
            res = SyncResult()
            res.device = await self._send(GetDeviceInfo(self._seq, int(time.time())))
            res.battery = await self._send(GetBatteryInfo(self._seq))
            res.users = await self._send(GetUserInfo(self._seq)) or []
            for user in res.users:
                start, more = 0, True
                while more:
                    ms, more = await self._send(GetHistoryData(self._seq, user.user_id, start))
                    res.records += [ScaleRecord(m, user.user_id.hex()) for m in ms]
                    start += len(ms)
                    if not ms:
                        break
            if include_anonymous:
                count = await self._send(GetAnonymousDataCount(self._seq))
                idx = 0
                while idx < count:
                    ms, more = await self._send(GetAnonymousData(self._seq, idx))
                    res.records += [ScaleRecord(m, None) for m in ms]
                    idx += len(ms)
                    if not ms or not more:
                        break
            return res
        finally:
            try:
                await self._client.stop_notify(NOTIFY_UUID)
            except Exception:  # noqa: BLE001 - best effort on a link that may already be gone
                pass
