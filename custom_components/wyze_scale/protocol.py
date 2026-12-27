# Wire protocol of the Wyze Scale (iHealth HS2S), from the author's reverse-engineering study.
import logging
import math
import struct
import asyncio
from dataclasses import dataclass, field
from typing import Any, Final, Self, Tuple, Type, ClassVar, Sequence, Iterable, List
from datetime import datetime

logger = logging.getLogger(__name__)

_GENDER_MAP: Final = {
    0: "female",
    1: "male",
    0xFF: "unknown",
}

_REVERSE_GENDER_MAP: Final = {"female": 0, "male": 1, "unknown": 0xFF}


@dataclass
class Measurement:
    FORMAT_STR: ClassVar[str] = ">B5H4BI3B"
    FORMAT_STR_OPT: ClassVar[str] = ">2HB2HI"

    weight: float
    impedance: Sequence[float | None]
    user_num: int | None
    gender: str
    age: int | None
    height: int | None
    measure_time: datetime
    right_time: int
    body_building: int
    data_shape: int
    body_fit_percentage: float = 0
    muscle_mas: float = 0
    bone_salt_content: int = 0
    protein_rate: float = 0
    bipedal_encryption_impedance: int = 0
    timestamp: int = 0  # raw epoch seconds from the scale

    @classmethod
    def from_bytes(cls, data: bytes, offset: int = 0) -> "Measurement":
        parts = struct.unpack_from(cls.FORMAT_STR, data, offset)
        if parts[0]:
            opt_parts = struct.unpack_from(
                cls.FORMAT_STR_OPT,
                data,
                offset + struct.calcsize(cls.FORMAT_STR),
            )
        else:
            opt_parts = (0, 0, 0, 0, 0)

        return cls(
            weight=parts[1] / 100.0,
            impedance=tuple(x / 100.0 if x != 0xFFFF else None for x in parts[2:6]),
            user_num=parts[6] if parts[6] != 0xFF else None,
            gender=_GENDER_MAP[parts[7]],
            age=parts[8] if parts[8] != 0xFF else None,
            height=parts[9] if parts[9] != 0xFF else None,
            measure_time=datetime.fromtimestamp(parts[10]),
            right_time=parts[11],
            body_building=parts[12],
            data_shape=parts[13],
            body_fit_percentage=opt_parts[0] / 10.0 if opt_parts[0] not in (0, 0xFFFF) else 0,  # percent (cloud-calibrated 2026-12-25)
            muscle_mas=round(opt_parts[1] / 10.0 * 0.45359237, 2) if opt_parts[1] not in (0, 0xFFFF) else 0,  # scale reports 0.1 lb units -> kg
            bone_salt_content=opt_parts[2] if opt_parts[2] != 0xFFFF else 0,
            protein_rate=opt_parts[3] / 100.0 if opt_parts[3] != 0xFFFF else 0,
            bipedal_encryption_impedance=opt_parts[4],
            timestamp=parts[10],
        )


@dataclass
class UserInfo:
    FORMAT_STR: ClassVar[str] = ">16sIH5BB"

    user_id: bytes
    gender: str
    age: int
    height: int
    weight: float
    last_seen: datetime
    impedance: int
    bodybuilding: int
    unknown: int
    measurements: List[Measurement] = field(default_factory=list)

    def __str__(self) -> str:
        return f"UserInfo(id={self.user_id.hex()}, weight={self.weight:.2f}, gender={self.gender}, age={self.age}, height={self.height}, last_seen={self.last_seen:%Y-%m-%d %H:%M:%S})"

    def to_bytes(self):
        return struct.pack(
            self.FORMAT_STR,
            self.user_id,
            int(self.last_seen.timestamp()),
            math.ceil(
                self.weight * 100
            ),  # To avoid precision problem due to floating point conversion (8160 ==> 81.6 ==> 8159)
            _REVERSE_GENDER_MAP[self.gender],
            self.age,
            self.height,
            self.impedance,
            self.bodybuilding,
            self.unknown,
        )

    @classmethod
    def size(cls):
        return struct.calcsize(cls.FORMAT_STR)

    @staticmethod
    def from_bytes(data: bytes, offset: int = 0) -> "UserInfo":
        x = struct.unpack_from(UserInfo.FORMAT_STR, data, offset)
        return UserInfo(
            user_id=x[0],
            last_seen=datetime.fromtimestamp(x[1]),
            weight=x[2] / 100.0,
            gender=_GENDER_MAP[x[3]],
            age=x[4],
            height=x[5],
            impedance=x[6],
            bodybuilding=x[7],
            unknown=x[8],
        )


@dataclass
class DeviceInfo:
    FORMAT_STR: ClassVar[str] = "16s16s3s3s16s16s16sBBB"

    protocol: str = ""
    accessory_name: str = ""
    fw_ver: str = ""
    hw_ver: str = ""
    manufacture: str = ""
    model: str = ""
    serial_number: str = ""
    user_count: int = 0
    battery_level: float = 0
    unit: str = "metric"

    def __str__(self) -> str:
        return (
            f"Device info: protocol={self.protocol}, accessory_name={self.accessory_name}, "
            f"fw_ver={self.fw_ver}, hw_ver={self.hw_ver}, manufacture={self.manufacture}, "
            f"model={self.model}, serial_number={self.serial_number}, "
            f"user_count={self.user_count}, unit={self.unit}, battery={self.battery_level}%"
        )

    @staticmethod
    def from_bytes(data: bytes, offset: int = 0) -> "DeviceInfo":
        parts = struct.unpack_from(DeviceInfo.FORMAT_STR, data, offset)

        assert parts[8] in (0, 1)
        return DeviceInfo(
            protocol=parts[0].decode().strip("\0"),
            accessory_name=parts[1].decode().strip("\0"),
            fw_ver=".".join(parts[2].decode()),
            hw_ver=".".join(parts[3].decode()),
            manufacture=parts[4].decode().strip("\0"),
            model=parts[5].decode().strip("\0"),
            serial_number=parts[6].decode().strip("\0"),
            user_count=parts[7],
            unit=["imperial", "metric"][parts[8]],
            battery_level=int((parts[9] / 6) * 10),
        )


class Packet(object):
    _FORMAT_STR = ">2B2H"

    def __init__(
        self, magic: int = 0, code: int = 0, seq: int = 0, payload: bytes = b""
    ):
        self.magic = magic
        self.code = code
        self.seq = seq
        self.payload = payload

    def to_bytes(self) -> bytes:
        length = struct.calcsize(self._FORMAT_STR) + len(self.payload) - 2
        assert length < 0xFF
        result = list(
            struct.pack(self._FORMAT_STR, self.magic, length, self.seq, self.code)
        )
        result.extend(self.payload)
        result.append(Packet._CHECKSUM(result[2:]))
        return bytes(result)

    @staticmethod
    def _CHECKSUM(data: Iterable[int]) -> int:
        return sum(data) & 0xFF

    @classmethod
    def _EXTRACT(cls, data: bytes) -> Tuple[int, int, int, bytes]:
        assert len(data) >= 7

        cs = cls._CHECKSUM(data[2:-1])
        assert cs == data[-1], (
            f"Mismatching checksum, expecting {cs:02x}, received {data[-1]:02x}"
        )

        magic, length, seq, code = struct.unpack_from(cls._FORMAT_STR, data)
        assert length + 3 == len(data)

        payload = data[6:-1]
        return (magic, code, seq, payload)


class Request(Packet):
    _RX_MAGIC = 0xA0
    _TX_MAGIC = 0xB0

    _CMD_CODE = 0xFFFF
    _CLASSMAP: dict[int, Type["Request"]] = {}

    def __init__(self, code: int = 0, seq: int = 0, payload: bytes = b""):
        super().__init__(self._TX_MAGIC, code, seq, payload)
        self.event = asyncio.Event()
        self.resp_code: Tuple[int, ...] = (code,)
        self.result: Any = None

    def on_result(self, code: int, data: bytes):
        logger.debug(f"received: {code=:04x}, {len(data)=}, {data.hex()=}")
        assert code in self.resp_code
        self.result = code == self.code

    def handle_result(self, data: bytes):
        magic, code, seq, payload = self._EXTRACT(data)
        assert magic == self._RX_MAGIC
        assert seq == 0
        self.on_result(code, payload)
        self.event.set()

    async def get_result(self) -> Any:
        await self.event.wait()
        return self.result

    @classmethod
    def rebuild(cls, code: int, seq: int, payload: bytes) -> Self:
        raise NotImplementedError()

    @classmethod
    def from_bytes(cls, data: bytes) -> "Request":
        magic, code, seq, payload = cls._EXTRACT(data)
        assert magic == cls._TX_MAGIC

        if len(cls._CLASSMAP) == 0:
            cls._CLASSMAP = {
                sub_class._CMD_CODE: sub_class for sub_class in cls.__subclasses__()
            }

        sub_class = cls._CLASSMAP.get(code, UnknownRequest)
        return sub_class.rebuild(code, seq, payload)


class UnknownRequest(Request):
    def __str__(self):
        return f"UnknownRequest(code=0x{self.code:02x}, seq=0x{self.seq:04x}, payload={self.payload.hex()})"

    def on_result(self, code: int, data: bytes):
        raise NotImplementedError()

    @classmethod
    def rebuild(cls, code: int, seq: int, payload: bytes) -> "UnknownRequest":
        return UnknownRequest(code, seq, payload)


class GetDeviceInfo(Request):
    _CMD_CODE = 0xA910

    def __init__(self, seq: int, timestamp: int):
        super().__init__(
            self._CMD_CODE, seq, timestamp.to_bytes(length=4, byteorder="big")
        )
        self.timestamp = timestamp

    def __str__(self):
        return f"GetDeviceInfo(code=0x{self.code:02x}, seq=0x{self.seq:04x}, timestamp={self.timestamp:08X})"

    def on_result(self, code: int, data: bytes):
        super().on_result(code, data)
        assert len(data) == 89, f"Invalid payload length {len(data)}"
        logger.debug(f"Received device info: {data.hex()}")

        dev_info = DeviceInfo.from_bytes(data)
        logger.debug(dev_info)
        self.result = dev_info

    @classmethod
    def rebuild(cls, code: int, seq: int, payload: bytes) -> "GetDeviceInfo":
        assert code == cls._CMD_CODE
        assert len(payload) == 4
        timestamp = int.from_bytes(payload, byteorder="big")
        return cls(seq, timestamp)


class GetBatteryInfo(Request):
    _CMD_CODE = 0xA911

    def __init__(self, seq):
        super().__init__(self._CMD_CODE, seq)

    def __str__(self):
        return f"GetBatteryInfo(code=0x{self.code:02x}, seq=0x{self.seq:04x})"

    def on_result(self, code: int, data: bytes):
        super().on_result(code, data)
        assert len(data) == 1
        # Prototype used int(raw / 6 * 10), which gave 116 % on a real scale (2026-12-22); the raw byte (~70)
        # looks like the percentage itself. Kept raw until confirmed against the Wyze app.
        self.result = data[0]


class AuthStart(Request):
    _CMD_CODE = 0xA9FA

    def __init__(self, seq: int, r1: bytes):
        super().__init__(self._CMD_CODE, seq, r1)
        assert len(r1) == 0x10
        self.resp_code = (0xA9FB,)
        self.r1 = r1

    def __str__(self):
        return f"AuthStart(code=0x{self.code:02x}, seq=0x{self.seq:04x}, r1={self.r1.hex()})"

    def on_result(self, code: int, data: bytes):
        super().on_result(code, data)
        assert len(data) == 52, f"Invalid payload length {len(data)}"
        logger.debug(f"Received auth_fb with payload {data.hex()}")

        r2 = data[:16]
        enc_r1 = data[16:36]
        device_id = data[36:].strip(b"\0").hex()

        self.result = (r2, enc_r1, device_id)

    @classmethod
    def rebuild(cls, code: int, seq: int, payload: bytes) -> "AuthStart":
        return cls(seq, payload)


class AuthVerify(Request):
    _CMD_CODE = 0xA9FC

    def __init__(self, seq, enc_r2: bytes):
        super().__init__(self._CMD_CODE, seq, enc_r2)
        assert len(enc_r2) == 0x14
        self.resp_code = (0xA9FD, 0xA9FE)
        self.enc_r2 = enc_r2

    def __str__(self):
        return f"AuthVerify(code=0x{self.code:02x}, seq=0x{self.seq:04x}, enc_r2={self.enc_r2.hex()})"

    def on_result(self, code: int, data: bytes):
        super().on_result(code, data)
        self.result = code == 0xA9FD

    @classmethod
    def rebuild(cls, code: int, seq: int, payload: bytes) -> "AuthVerify":
        return cls(seq, payload)


class GetUserInfo(Request):
    _CMD_CODE = 0xA920

    def __init__(self, seq: int):
        super().__init__(self._CMD_CODE, seq)

    def __str__(self):
        return f"GetUserInfo(code=0x{self.code:02x}, seq=0x{self.seq:04x})"

    def on_result(self, code: int, data: bytes):
        super().on_result(code, data)
        count = data[0]
        logger.debug(f"{count} registered users:")
        assert count * 28 + 1 == len(data), f"Invalid payload length {len(data)}"

        users = []
        for i in range(count):
            user = UserInfo.from_bytes(data, i * 28 + 1)
            logger.debug(f"User {i + 1}: {user}")
            users.append(user)
        self.result = users

    @classmethod
    def rebuild(cls, code: int, seq: int, payload: bytes) -> "GetUserInfo":
        return cls(seq)


class UpdateUserInfo(Request):
    _CMD_CODE = 0xA921

    def __init__(self, seq: int, user_info: UserInfo):
        super().__init__(self._CMD_CODE, seq, user_info.to_bytes())
        self.user_info = user_info

    def __str__(self):
        return f"UpdateUserInfo(code=0x{self.code:02x}, seq=0x{self.seq:04x}, user_info={self.user_info})"

    def on_result(self, code: int, data: bytes):
        super().on_result(code, data)
        assert len(data) == 1
        self.result = data[0] == 0

    @classmethod
    def rebuild(cls, code: int, seq: int, payload: bytes) -> "UpdateUserInfo":
        assert len(payload) == UserInfo.size()
        return cls(seq, UserInfo.from_bytes(payload))


class DelUserInfo(Request):
    _CMD_CODE = 0xA922

    def __init__(self, seq: int, user_id: bytes):
        super().__init__(self._CMD_CODE, seq, user_id)
        self.user_id = user_id

    def __str__(self):
        return f"DelUserInfo(code=0x{self.code:02x}, seq=0x{self.seq:04x}, user_id={self.user_id.hex()})"


class SpecifyUser(Request):
    _CMD_CODE = 0xA923

    def __init__(self, seq: int, user_info: UserInfo, flag: bool):
        super().__init__(
            self._CMD_CODE, seq, bytes([1 if flag else 0]) + user_info.to_bytes()
        )
        self.user_info = user_info
        self.flag = flag

    def __str__(self):
        return f"SpecifyUser(code=0x{self.code:02x}, seq=0x{self.seq:04x}, user_info={self.user_info}, flag={self.flag})"

    def on_result(self, code: int, data: bytes):
        super().on_result(code, data)
        assert len(data) == 1
        self.result = data[0] == 0

    @classmethod
    def rebuild(cls, code: int, seq: int, payload: bytes) -> "SpecifyUser":
        flag = bool(payload[0])
        user_info = UserInfo.from_bytes(payload[1:])
        return cls(seq, user_info, flag)


class GetHistoryData(Request):
    _CMD_CODE = 0xA931

    def __init__(self, seq: int, user_id: bytes, start: int):
        super().__init__(
            self._CMD_CODE, seq, user_id + start.to_bytes(length=2, byteorder="big")
        )
        self.user_id = user_id
        self.start = start

    def __str__(self):
        return f"GetHistoryData(code=0x{self.code:02x}, seq=0x{self.seq:04x}, user_id={self.user_id.hex()}, start=0x{self.start:04x})"

    def on_result(self, code: int, data: bytes):
        super().on_result(code, data)

        assert len(data) >= 3, f"Invalid payload length {len(data)}"
        logger.debug(f"Received 0x31 with payload {data.hex()}")

        count = data[2]
        idx = 3
        measurements = []
        for x in range(count):
            measurement = Measurement.from_bytes(data, idx)
            logger.debug(measurement)
            measurements.append(measurement)
            if data[idx] == 1:
                idx += 35
            else:
                idx += 22
        self.result = (measurements, bool(data[-1]))

    @classmethod
    def rebuild(cls, code: int, seq: int, payload: bytes) -> "GetHistoryData":
        user_id = payload[:16]
        number = int.from_bytes(payload[-2:], byteorder="big")
        return GetHistoryData(seq, user_id, number)


class DelHistoryData(Request):
    _CMD_CODE = 0xA932

    def __init__(self, seq: int, user_id: bytes):
        super().__init__(self._CMD_CODE, seq, user_id)
        assert len(user_id) == 0x10, f"user_id is not 16 byte-long: {user_id.hex()}"
        self.user_id = user_id

    def __str__(self):
        return f"DelHistoryData(code=0x{self.code:02x}, seq=0x{self.seq:04x}, user_id={self.user_id.hex()})"

    def on_result(self, code: int, data: bytes):
        super().on_result(code, data)
        assert len(data) == 1
        self.result = data[0] == 0

    @classmethod
    def rebuild(cls, code: int, seq: int, payload: bytes) -> "DelHistoryData":
        return DelHistoryData(seq, payload)


class GetAnonymousDataCount(Request):
    _CMD_CODE = 0xA933

    def __init__(self, seq: int):
        super().__init__(self._CMD_CODE, seq)

    def __str__(self):
        return f"GetAnonymousDataCount(code=0x{self.code:02x}, seq=0x{self.seq:04x})"

    def on_result(self, code: int, data: bytes):
        super().on_result(code, data)
        assert len(data) == 2, f"Invalid payload length {len(data)}"
        logger.debug(f"Received anonymous data: {data.hex()}")

        count = int.from_bytes(data, byteorder="big")
        self.result = count


class GetAnonymousData(Request):
    _CMD_CODE = 0xA934

    def __init__(self, seq: int, start: int):
        super().__init__(self._CMD_CODE, seq, start.to_bytes(length=2, byteorder="big"))
        self.start = start

    def __str__(self):
        return f"GetAnonymousData(code=0x{self.code:02x}, seq=0x{self.seq:04x}, start={self.start})"

    def on_result(self, code: int, data: bytes):
        super().on_result(code, data)
        assert len(data) >= 3, f"Invalid payload length {len(data)}"
        logger.debug(f"Received anonymous data: {data.hex()}")

        count = data[2]
        idx = 3
        measurements = []
        for x in range(count):
            measurement = Measurement.from_bytes(data, idx)
            logger.debug(measurement)
            if data[idx] == 1:
                idx += 35
            else:
                idx += 22
            measurements.append(measurement)
        self.result = (measurements, bool(data[-1]))


class DelAnonymousData(Request):
    _CMD_CODE = 0xA935

    def __init__(self, seq: int):
        super().__init__(self._CMD_CODE, seq)

    def __str__(self):
        return f"DelAnonymousData(code=0x{self.code:02x}, seq=0x{self.seq:04x})"

    def on_result(self, code: int, data: bytes):
        super().on_result(code, data)
        assert len(data) == 1, f"Invalid payload length {len(data)}"
        logger.debug(f"Received anonymous data: {data.hex()}")
        self.result = data[0] == 0


class StartPairing(Request):
    _CMD_CODE = 0xA916

    def __init__(self, seq: int):
        super().__init__(self._CMD_CODE, seq)

    def __str__(self):
        return f"StartPairing(code=0x{self.code:02x}, seq=0x{self.seq:04x})"

    @classmethod
    def rebuild(cls, code: int, seq: int, payload: bytes) -> "StartPairing":
        assert code == cls._CMD_CODE
        assert len(payload) == 0
        return cls(seq)


class SetMode(Request):
    _CMD_CODE = 0xA912

    def __init__(self, seq: int, mode: int = 1):
        super().__init__(self._CMD_CODE, seq, bytes([mode]))
        self.mode = mode

    def __str__(self):
        return f"SetMode(code=0x{self.code:02x}, seq=0x{self.seq:04x}, mode={self.mode})"

    def on_result(self, code: int, data: bytes):
        super().on_result(code, data)
        assert len(data) == 0
        self.result = True

    @classmethod
    def rebuild(cls, code: int, seq: int, payload: bytes) -> "SetMode":
        assert code == cls._CMD_CODE
        assert len(payload) == 1
        return cls(seq, payload[0])


class LiveWeightStream(Request):
    _CMD_CODE = 0xA940

    def __init__(self, seq: int, weight: float):
        weight_int = int(weight * 100)
        super().__init__(self._CMD_CODE, seq, weight_int.to_bytes(length=2, byteorder="big"))
        self.weight = weight

    def __str__(self):
        return f"LiveWeightStream(code=0x{self.code:02x}, seq=0x{self.seq:04x}, weight={self.weight:.2f}kg)"

    def on_result(self, code: int, data: bytes):
        super().on_result(code, data)
        assert len(data) == 2
        self.weight = int.from_bytes(data, byteorder="big") / 100.0
        self.result = self.weight

    @classmethod
    def rebuild(cls, code: int, seq: int, payload: bytes) -> "LiveWeightStream":
        assert code == cls._CMD_CODE
        assert len(payload) == 2
        weight = int.from_bytes(payload, byteorder="big") / 100.0
        return cls(seq, weight)


class WeightLockNotification(Request):
    _CMD_CODE = 0xA941

    def __init__(self, seq: int, status: int = 0, weight: float = 0.0, ack: bool = True):
        if ack:
            super().__init__(self._CMD_CODE, seq)
        else:
            weight_int = int(weight * 100)
            super().__init__(
                self._CMD_CODE,
                seq,
                bytes([status]) + weight_int.to_bytes(length=2, byteorder="big"),
            )
        self.status = status
        self.weight = weight
        self.ack = ack

    def __str__(self):
        if self.ack:
            return f"WeightLockNotificationACK(code=0x{self.code:02x}, seq=0x{self.seq:04x})"
        return f"WeightLockNotification(code=0x{self.code:02x}, seq=0x{self.seq:04x}, status={self.status}, weight={self.weight:.2f}kg)"

    def on_result(self, code: int, data: bytes):
        super().on_result(code, data)
        assert len(data) == 3
        self.status = data[0]
        self.weight = int.from_bytes(data[1:3], byteorder="big") / 100.0
        self.result = (self.status, self.weight)

    @classmethod
    def rebuild(cls, code: int, seq: int, payload: bytes) -> "WeightLockNotification":
        assert code == cls._CMD_CODE
        if len(payload) == 0:
            return cls(seq, ack=True)
        assert len(payload) == 3
        status = payload[0]
        weight = int.from_bytes(payload[1:3], byteorder="big") / 100.0
        return cls(seq, status, weight, ack=False)


class PairingMeasurementBroadcast(Request):
    _CMD_CODE = 0xA942

    def __init__(self, seq: int, measurement: Measurement | None = None, ack: bool = True):
        if ack:
            super().__init__(self._CMD_CODE, seq)
        else:
            super().__init__(self._CMD_CODE, seq)
        self.measurement = measurement
        self.ack = ack

    def __str__(self):
        if self.ack:
            return f"PairingMeasurementBroadcastACK(code=0x{self.code:02x}, seq=0x{self.seq:04x})"
        return f"PairingMeasurementBroadcast(code=0x{self.code:02x}, seq=0x{self.seq:04x}, measurement={self.measurement})"

    def on_result(self, code: int, data: bytes):
        super().on_result(code, data)
        assert len(data) >= 36
        self.measurement = Measurement.from_bytes(data, offset=1)
        self.result = self.measurement

    @classmethod
    def rebuild(cls, code: int, seq: int, payload: bytes) -> "PairingMeasurementBroadcast":
        assert code == cls._CMD_CODE
        if len(payload) == 0:
            return cls(seq, ack=True)
        assert len(payload) >= 36
        measurement = Measurement.from_bytes(payload, offset=1)
        return cls(seq, measurement, ack=False)


class FactoryReset(Request):
    _CMD_CODE = 0xA960

    def __init__(self, seq: int):
        super().__init__(self._CMD_CODE, seq)

    def __str__(self):
        return f"FactoryReset(code=0x{self.code:02x}, seq=0x{self.seq:04x})"

    def on_result(self, code: int, data: bytes):
        super().on_result(code, data)
        assert len(data) == 1, f"Invalid payload length {len(data)}"
        logger.debug(f"Received anonymous data: {data.hex()}")
        self.result = data[0] == 0


def test():
    import sys

    req = None
    for line in sys.stdin:
        line = line.strip()
        print(line)
        line = line.replace(" ", "")
        if line[:3] not in ("TX:", "RX:"):
            print(line)
            continue

        data = bytes.fromhex(line[3:])
        if line.startswith("TX:"):
            req = Request.from_bytes(bytes.fromhex(line[3:]))
            if req is UnknownRequest:
                print("Unknown packet...")
            else:
                print(req)
            assert data == req.to_bytes(), (
                f"mismatch: {data.hex()=} vs {req.to_bytes().hex()=}"
            )
        else:
            if req not in (UnknownRequest, None):
                req.handle_result(bytes.fromhex(line[3:]))
                print(req.result)
            else:
                print("Unknown packet:")


if __name__ == "__main__":
    test()
