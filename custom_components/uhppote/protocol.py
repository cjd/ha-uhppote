"""Zero-dependency async UDP protocol client for UHPPOTE / WGACCESS controllers.

Implements the fixed 64-byte binary protocol on UDP port 60000 for UT0311-L0x
(WG200x) 4-door access control boards. Deliberately free of Home Assistant
imports so it can be reused directly by CLI tools and standalone unit tests.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import date, datetime
import ipaddress
import logging
import socket
import struct
from typing import Callable

from .const import (
    DEFAULT_PORT,
    DIRECTION_MAP,
    DOOR_COUNT,
    DOOR_MODE_TO_NAME,
    EVENT_TYPE_MAP,
    SYSTEM_ERROR_RTC_FAULT,
    reason_code_to_name,
)

_LOGGER = logging.getLogger(__name__)

PACKET_SIZE = 64
MAGIC_STANDARD = 0x17
MAGIC_ALT_V662 = 0x19
VALID_MAGICS = (MAGIC_STANDARD, MAGIC_ALT_V662)

CMD_GET_STATUS = 0x20
CMD_SET_TIME = 0x30
CMD_GET_TIME = 0x32
CMD_OPEN_DOOR = 0x40
CMD_PUT_CARD = 0x50
CMD_DELETE_CARD = 0x52
CMD_GET_CARDS_COUNT = 0x58
CMD_GET_CARD_BY_ID = 0x5A
CMD_GET_CARD_BY_INDEX = 0x5C
CMD_SET_DOOR_CONTROL = 0x80
CMD_GET_DOOR_CONTROL = 0x82
CMD_GET_LISTENER = 0x92
CMD_GET_CONTROLLER = 0x94
CMD_GET_EVENT = 0xB0
CMD_GET_EVENT_INDEX = 0xB4

CARD_DELETED_MARKER = 0xFFFFFFFF
EVENT_FIRST_INDEX = 0
EVENT_LAST_INDEX = 0xFFFFFFFF


class UhppoteError(Exception):
    """Base error for UHPPOTE protocol communication failures."""


class UhppoteTimeoutError(UhppoteError):
    """Raised when a controller fails to respond within timeout/retries."""


class UhppoteProtocolError(UhppoteError):
    """Raised when a controller returns a malformed or mismatched packet."""


@dataclass(slots=True, frozen=True)
class ControllerInfo:
    """Identity and network configuration returned by 0x94 GetController."""

    serial: int
    ip: str
    subnet_mask: str
    gateway: str
    mac: str
    firmware_version: str
    firmware_date: str


@dataclass(slots=True, frozen=True)
class EventRecord:
    """Single access event returned by 0xB0 or embedded inside 0x20."""

    index: int
    event_type: int
    granted: bool
    door: int
    direction: int
    card_id: int
    timestamp: datetime | None
    raw_timestamp: str
    reason_code: int

    @property
    def event_type_name(self) -> str:
        """Return symbolic event type."""
        return EVENT_TYPE_MAP.get(self.event_type, f"unknown_{self.event_type}")

    @property
    def direction_name(self) -> str:
        """Return symbolic direction ('in'/'out')."""
        return DIRECTION_MAP.get(self.direction, f"unknown_{self.direction}")

    @property
    def reason(self) -> str:
        """Return symbolic event reason."""
        return reason_code_to_name(self.reason_code)


@dataclass(slots=True, frozen=True)
class DoorControlState:
    """Door control mode and unlock pulse delay returned by 0x82/0x80."""

    door: int
    mode: int
    delay_seconds: int

    @property
    def mode_name(self) -> str:
        """Return symbolic mode name."""
        return DOOR_MODE_TO_NAME.get(self.mode, f"unknown_{self.mode}")


@dataclass(slots=True, frozen=True)
class ControllerStatus:
    """Live controller status returned by 0x20 GetStatus."""

    serial: int
    last_event: EventRecord
    door_sensors: tuple[bool, bool, bool, bool]
    door_buttons: tuple[bool, bool, bool, bool]
    system_error: int
    controller_time: datetime | None
    raw_time: str
    sequence: int
    special_info: int
    relay_state: int
    input_state: int

    @property
    def rtc_fault(self) -> bool:
        """Return True if RTC fault bit is set or controller clock is invalid."""
        return bool(self.system_error & SYSTEM_ERROR_RTC_FAULT) or (
            self.controller_time is None
        )

    def relay_active(self, door: int) -> bool:
        """Return True if relay for 1-based door channel is energized."""
        if not 1 <= door <= DOOR_COUNT:
            raise ValueError(f"door must be 1..{DOOR_COUNT}, got {door}")
        return bool(self.relay_state & (1 << (door - 1)))


@dataclass(slots=True, frozen=True)
class CardRecord:
    """Authorized card entry returned by 0x5A/0x5C and sent via 0x50."""

    card_id: int
    start_date: date | None
    end_date: date | None
    doors: tuple[int, int, int, int] = (1, 1, 1, 1)
    pin: int = 0

    @property
    def raw_start_date(self) -> str:
        """Format start date as YYYY-MM-DD."""
        return self.start_date.isoformat() if self.start_date else ""

    @property
    def raw_end_date(self) -> str:
        """Format end date as YYYY-MM-DD."""
        return self.end_date.isoformat() if self.end_date else ""


@dataclass(slots=True, frozen=True)
class ListenerInfo:
    """Remote UDP push listener configured on controller (0x92)."""

    ip: str
    port: int
    interval: int


# ---------------------------------------------------------------------------
# Strict BCD encoding / decoding helpers
# ---------------------------------------------------------------------------


def encode_bcd_byte(value: int) -> int:
    """Encode an integer 0..99 into a single BCD byte."""
    if not 0 <= value <= 99:
        raise ValueError(f"BCD value out of range (0..99): {value}")
    return ((value // 10) << 4) | (value % 10)


def decode_bcd_byte(byte: int) -> int | None:
    """Decode a single BCD byte, returning None if either nibble > 9."""
    hi = (byte >> 4) & 0x0F
    lo = byte & 0x0F
    if hi > 9 or lo > 9:
        return None
    return hi * 10 + lo


def encode_bcd_date(value: date) -> bytes:
    """Encode a date into 4 BCD bytes (YYYYMMDD)."""
    century = value.year // 100
    year = value.year % 100
    return bytes(
        [
            encode_bcd_byte(century),
            encode_bcd_byte(year),
            encode_bcd_byte(value.month),
            encode_bcd_byte(value.day),
        ]
    )


def decode_bcd_date(data: bytes) -> date | None:
    """Decode 4 BCD bytes (YYYYMMDD) into a date, returning None if invalid."""
    if len(data) != 4:
        return None
    vals = [decode_bcd_byte(b) for b in data]
    if any(v is None for v in vals):
        return None
    century, year, month, day = vals  # type: ignore[misc]
    full_year = century * 100 + year
    if full_year < 1970:
        return None
    try:
        return date(full_year, month, day)
    except ValueError:
        return None


def encode_bcd_datetime(value: datetime) -> bytes:
    """Encode a datetime into 7 BCD bytes (YYYYMMDDHHMMSS)."""
    return encode_bcd_date(value.date()) + bytes(
        [
            encode_bcd_byte(value.hour),
            encode_bcd_byte(value.minute),
            encode_bcd_byte(value.second),
        ]
    )


def decode_bcd_datetime(data: bytes) -> datetime | None:
    """Decode 7 BCD bytes (YYYYMMDDHHMMSS), returning None on invalid values."""
    if len(data) != 7:
        return None
    vals = [decode_bcd_byte(b) for b in data]
    if any(v is None for v in vals):
        return None
    century, year, month, day, hour, minute, second = vals  # type: ignore[misc]
    full_year = century * 100 + year
    if full_year < 1970:
        return None
    try:
        return datetime(full_year, month, day, hour, minute, second)
    except ValueError:
        return None


def format_raw_bcd_datetime(data: bytes) -> str:
    """Format 7 raw BCD bytes as 'YYYY-MM-DD HH:MM:SS' without validating."""
    if len(data) != 7:
        return ""
    return (
        f"{data[0]:02x}{data[1]:02x}-{data[2]:02x}-{data[3]:02x} "
        f"{data[4]:02x}:{data[5]:02x}:{data[6]:02x}"
    )


def _format_raw_bcd_date_time_split(date_bytes: bytes, time_bytes: bytes) -> str:
    """Format 3-byte YYMMDD and 3-byte HHMMSS BCD fields as raw string."""
    if len(date_bytes) != 3 or len(time_bytes) != 3:
        return ""
    return (
        f"20{date_bytes[0]:02x}-{date_bytes[1]:02x}-{date_bytes[2]:02x} "
        f"{time_bytes[0]:02x}:{time_bytes[1]:02x}:{time_bytes[2]:02x}"
    )


def _decode_split_status_datetime(date_bytes: bytes, time_bytes: bytes) -> datetime | None:
    """Decode 0x20 split date (YYMMDD) + time (HHMMSS) BCD fields safely."""
    if len(date_bytes) != 3 or len(time_bytes) != 3:
        return None
    full = bytes([0x20]) + date_bytes + time_bytes
    return decode_bcd_datetime(full)


# ---------------------------------------------------------------------------
# Packet encoding / decoding
# ---------------------------------------------------------------------------


def encode_request(
    command: int,
    serial: int = 0,
    payload: bytes = b"",
    magic: int = MAGIC_STANDARD,
) -> bytes:
    """Encode a 64-byte UHPPOTE request frame."""
    if len(payload) > PACKET_SIZE - 8:
        raise ValueError(f"Payload too large ({len(payload)} bytes)")
    buf = bytearray(PACKET_SIZE)
    buf[0] = magic
    buf[1] = command
    struct.pack_into("<I", buf, 4, serial)
    buf[8 : 8 + len(payload)] = payload
    return bytes(buf)


def validate_response(
    data: bytes,
    expected_cmd: int,
    expected_serial: int | None = None,
) -> None:
    """Validate packet length, magic byte, opcode, and optional serial."""
    if len(data) != PACKET_SIZE:
        raise UhppoteProtocolError(
            f"Expected {PACKET_SIZE}-byte packet, got {len(data)}"
        )
    if data[0] not in VALID_MAGICS:
        raise UhppoteProtocolError(f"Unexpected magic byte: 0x{data[0]:02x}")
    if data[1] != expected_cmd:
        raise UhppoteProtocolError(
            f"Expected opcode 0x{expected_cmd:02x}, got 0x{data[1]:02x}"
        )
    if expected_serial:
        actual = struct.unpack_from("<I", data, 4)[0]
        if actual != expected_serial:
            raise UhppoteProtocolError(
                f"Expected serial {expected_serial}, got {actual}"
            )


def _format_ipv4(raw: bytes) -> str:
    return str(ipaddress.IPv4Address(raw))


def _format_mac(raw: bytes) -> str:
    return ":".join(f"{b:02x}" for b in raw)


def decode_controller(data: bytes) -> ControllerInfo:
    """Decode a 0x94 GetController response."""
    validate_response(data, CMD_GET_CONTROLLER)
    serial = struct.unpack_from("<I", data, 4)[0]
    ip = _format_ipv4(data[8:12])
    mask = _format_ipv4(data[12:16])
    gateway = _format_ipv4(data[16:20])
    mac = _format_mac(data[20:26])
    fw_ver = f"{data[26]:x}.{data[27]:02x}"
    fw_date = f"{data[28]:02x}{data[29]:02x}-{data[30]:02x}-{data[31]:02x}"
    return ControllerInfo(
        serial=serial,
        ip=ip,
        subnet_mask=mask,
        gateway=gateway,
        mac=mac,
        firmware_version=fw_ver,
        firmware_date=fw_date,
    )


def _decode_event_fields(data: bytes) -> EventRecord:
    index = struct.unpack_from("<I", data, 8)[0]
    event_type = data[12]
    granted = bool(data[13])
    door = data[14]
    direction = data[15]
    card_id = struct.unpack_from("<I", data, 16)[0]
    ts_raw = data[20:27]
    timestamp = decode_bcd_datetime(ts_raw)
    raw_timestamp = format_raw_bcd_datetime(ts_raw)
    reason_code = data[27]
    return EventRecord(
        index=index,
        event_type=event_type,
        granted=granted,
        door=door,
        direction=direction,
        card_id=card_id,
        timestamp=timestamp,
        raw_timestamp=raw_timestamp,
        reason_code=reason_code,
    )


def decode_event(data: bytes, expected_serial: int | None = None) -> EventRecord:
    """Decode a 0xB0 GetEvent response."""
    validate_response(data, CMD_GET_EVENT, expected_serial)
    return _decode_event_fields(data)


def decode_status(data: bytes, expected_serial: int | None = None) -> ControllerStatus:
    """Decode a 0x20 GetStatus response."""
    validate_response(data, CMD_GET_STATUS, expected_serial)
    serial = struct.unpack_from("<I", data, 4)[0]
    last_event = _decode_event_fields(data)
    door_sensors = (bool(data[28]), bool(data[29]), bool(data[30]), bool(data[31]))
    door_buttons = (bool(data[32]), bool(data[33]), bool(data[34]), bool(data[35]))
    system_error = data[36]
    time_bytes = data[37:40]
    sequence = struct.unpack_from("<I", data, 40)[0]
    special_info = data[48]
    relay_state = data[49]
    input_state = data[50]
    date_bytes = data[51:54]
    controller_time = _decode_split_status_datetime(date_bytes, time_bytes)
    raw_time = _format_raw_bcd_date_time_split(date_bytes, time_bytes)
    return ControllerStatus(
        serial=serial,
        last_event=last_event,
        door_sensors=door_sensors,
        door_buttons=door_buttons,
        system_error=system_error,
        controller_time=controller_time,
        raw_time=raw_time,
        sequence=sequence,
        special_info=special_info,
        relay_state=relay_state,
        input_state=input_state,
    )


def decode_time(
    data: bytes,
    expected_cmd: int = CMD_GET_TIME,
    expected_serial: int | None = None,
) -> tuple[datetime | None, str]:
    """Decode a 0x32 GetTime or 0x30 SetTime response."""
    validate_response(data, expected_cmd, expected_serial)
    ts_raw = data[8:15]
    return decode_bcd_datetime(ts_raw), format_raw_bcd_datetime(ts_raw)


def decode_door_control(
    data: bytes,
    expected_cmd: int = CMD_GET_DOOR_CONTROL,
    expected_serial: int | None = None,
) -> DoorControlState:
    """Decode a 0x82 GetDoorControl or 0x80 SetDoorControl response."""
    validate_response(data, expected_cmd, expected_serial)
    return DoorControlState(door=data[8], mode=data[9], delay_seconds=data[10])


def decode_uint32_reply(
    data: bytes,
    expected_cmd: int,
    expected_serial: int | None = None,
) -> int:
    """Decode a uint32 LE value at offset 8 (0x58, 0xB4)."""
    validate_response(data, expected_cmd, expected_serial)
    return struct.unpack_from("<I", data, 8)[0]


def decode_bool_reply(
    data: bytes,
    expected_cmd: int,
    expected_serial: int | None = None,
) -> bool:
    """Decode a boolean result byte at offset 8 (0x40, 0x50, 0x52)."""
    validate_response(data, expected_cmd, expected_serial)
    return bool(data[8])


def decode_listener(data: bytes, expected_serial: int | None = None) -> ListenerInfo:
    """Decode a 0x92 GetListener response."""
    validate_response(data, CMD_GET_LISTENER, expected_serial)
    ip = _format_ipv4(data[8:12])
    port = struct.unpack_from("<H", data, 12)[0]
    interval = data[14]
    return ListenerInfo(ip=ip, port=port, interval=interval)


def encode_card_payload(card: CardRecord) -> bytes:
    """Encode a CardRecord into the 19-byte payload for 0x50 PutCard."""
    if not 0 < card.card_id < CARD_DELETED_MARKER:
        raise ValueError(f"Invalid card_id: {card.card_id}")
    if len(card.doors) != DOOR_COUNT:
        raise ValueError(f"doors must have {DOOR_COUNT} entries")
    for idx, perm in enumerate(card.doors, start=1):
        if not 0 <= perm <= 254:
            raise ValueError(f"Invalid door {idx} permission: {perm}")
    if not 0 <= card.pin <= 999999:
        raise ValueError(f"PIN must be 0..999999, got {card.pin}")

    buf = bytearray(19)
    struct.pack_into("<I", buf, 0, card.card_id)
    if card.start_date is not None:
        buf[4:8] = encode_bcd_date(card.start_date)
    if card.end_date is not None:
        buf[8:12] = encode_bcd_date(card.end_date)
    buf[12:16] = bytes(card.doors)
    buf[16] = card.pin & 0xFF
    buf[17] = (card.pin >> 8) & 0xFF
    buf[18] = (card.pin >> 16) & 0xFF
    return bytes(buf)


def decode_card(
    data: bytes,
    expected_cmd: int,
    expected_serial: int | None = None,
) -> CardRecord | None:
    """Decode a 0x5A/0x5C card response. Returns None for empty/deleted slots."""
    validate_response(data, expected_cmd, expected_serial)
    card_id = struct.unpack_from("<I", data, 8)[0]
    if card_id == 0 or card_id == CARD_DELETED_MARKER:
        return None
    start_date = decode_bcd_date(data[12:16])
    end_date = decode_bcd_date(data[16:20])
    doors = (data[20], data[21], data[22], data[23])
    pin = data[24] | (data[25] << 8) | (data[26] << 16)
    return CardRecord(
        card_id=card_id,
        start_date=start_date,
        end_date=end_date,
        doors=doors,
        pin=pin,
    )


# ---------------------------------------------------------------------------
# Async UDP transport helpers
# ---------------------------------------------------------------------------


class _SingleReplyProtocol(asyncio.DatagramProtocol):
    """Minimal asyncio DatagramProtocol expecting one UDP reply."""

    def __init__(self, future: asyncio.Future[tuple[bytes, tuple[str, int]]]) -> None:
        self._future = future
        self.transport: asyncio.DatagramTransport | None = None

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.transport = transport  # type: ignore[assignment]

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        if not self._future.done():
            self._future.set_result((data, addr))

    def error_received(self, exc: Exception) -> None:
        if not self._future.done():
            self._future.set_exception(exc)


class _BroadcastCollectProtocol(asyncio.DatagramProtocol):
    """Asyncio DatagramProtocol collecting all replies during discovery."""

    def __init__(self) -> None:
        self.responses: list[tuple[bytes, tuple[str, int]]] = []
        self.transport: asyncio.DatagramTransport | None = None

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.transport = transport  # type: ignore[assignment]

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        self.responses.append((data, addr))

    def error_received(self, exc: Exception) -> None:
        _LOGGER.debug("Broadcast discovery socket error: %s", exc)


async def async_discover_controllers(
    broadcast_addr: str = "255.255.255.255",
    port: int = DEFAULT_PORT,
    timeout: float = 1.5,
    verify_unicast: bool = True,
    verifier: Callable[[ControllerInfo, int, float], object] | None = None,
) -> list[ControllerInfo]:
    """Broadcast 0x94 discovery and return unique ControllerInfo entries.

    IMPORTANT: On networks where replies arrive from an unexpected UDP source IP
    (for example when broadcast replies are relayed or NATed through another host), the
    controller's true IPv4 address is ALWAYS read from payload bytes 8..11 rather
    than ``recvfrom()``'s source address, then verified via direct unicast 0x94.
    """
    loop = asyncio.get_running_loop()
    protocol = _BroadcastCollectProtocol()
    transport, _ = await loop.create_datagram_endpoint(
        lambda: protocol,
        local_addr=("0.0.0.0", 0),
        allow_broadcast=True,
    )
    try:
        sock = transport.get_extra_info("socket")
        if sock is not None:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        transport.sendto(encode_request(CMD_GET_CONTROLLER), (broadcast_addr, port))
        await asyncio.sleep(timeout)
    finally:
        transport.close()

    by_serial: dict[int, ControllerInfo] = {}
    for data, addr in protocol.responses:
        try:
            info = decode_controller(data)
        except UhppoteError as err:
            _LOGGER.debug("Ignoring invalid discovery reply from %s: %s", addr, err)
            continue
        if addr[0] != info.ip:
            _LOGGER.debug(
                "Discovery reply for SN %s arrived from %s, payload reports %s; using payload IP",
                info.serial,
                addr[0],
                info.ip,
            )
        by_serial[info.serial] = info

    if not verify_unicast:
        return [by_serial[s] for s in sorted(by_serial)]

    verified: list[ControllerInfo] = []
    for serial in sorted(by_serial):
        candidate = by_serial[serial]
        if verifier is not None:
            result = verifier(candidate, port, timeout)
            if asyncio.iscoroutine(result):
                result = await result
            if isinstance(result, ControllerInfo):
                verified.append(result)
            continue
        client = UhppoteClient(
            host=candidate.ip,
            port=port,
            serial=candidate.serial,
            timeout=timeout,
            retries=1,
        )
        try:
            checked = await client.get_controller()
        except UhppoteError as err:
            _LOGGER.warning(
                "Discovered controller SN %s at %s failed unicast verification: %s",
                candidate.serial,
                candidate.ip,
                err,
            )
            continue
        verified.append(checked)
    return verified


class UhppoteClient:
    """Async UDP client bound to a single UHPPOTE controller."""

    def __init__(
        self,
        host: str,
        port: int = DEFAULT_PORT,
        serial: int = 0,
        timeout: float = 1.5,
        retries: int = 1,
    ) -> None:
        self.host = host
        self.port = port
        self.serial = serial
        self.timeout = timeout
        self.retries = retries
        self._lock = asyncio.Lock()

    async def _exchange(self, command: int, payload: bytes = b"") -> bytes:
        packet = encode_request(command, serial=self.serial, payload=payload)
        last_err: Exception | None = None
        async with self._lock:
            loop = asyncio.get_running_loop()
            for attempt in range(self.retries + 1):
                future: asyncio.Future[tuple[bytes, tuple[str, int]]] = (
                    loop.create_future()
                )
                transport, _ = await loop.create_datagram_endpoint(
                    lambda: _SingleReplyProtocol(future),
                    remote_addr=(self.host, self.port),
                )
                try:
                    transport.sendto(packet)
                    data, _ = await asyncio.wait_for(future, timeout=self.timeout)
                    validate_response(
                        data,
                        expected_cmd=command,
                        expected_serial=self.serial or None,
                    )
                    return data
                except (TimeoutError, OSError, UhppoteProtocolError) as err:
                    last_err = err
                    _LOGGER.debug(
                        "UHPPOTE %s:%s cmd=0x%02x attempt %d failed: %s",
                        self.host,
                        self.port,
                        command,
                        attempt + 1,
                        err,
                    )
                finally:
                    transport.close()
        if isinstance(last_err, TimeoutError):
            raise UhppoteTimeoutError(
                f"Timeout talking to {self.host}:{self.port} (cmd 0x{command:02x})"
            ) from last_err
        if isinstance(last_err, UhppoteProtocolError):
            raise last_err
        raise UhppoteError(
            f"Communication error with {self.host}:{self.port} (cmd 0x{command:02x}): {last_err}"
        ) from last_err

    async def get_controller(self) -> ControllerInfo:
        """Query controller identity and network config (0x94)."""
        data = await self._exchange(CMD_GET_CONTROLLER)
        info = decode_controller(data)
        if not self.serial:
            self.serial = info.serial
        return info

    async def get_status(self) -> ControllerStatus:
        """Query live controller status and most recent event (0x20)."""
        data = await self._exchange(CMD_GET_STATUS)
        return decode_status(data, expected_serial=self.serial or None)

    async def get_time(self) -> tuple[datetime | None, str]:
        """Read controller RTC date/time (0x32)."""
        data = await self._exchange(CMD_GET_TIME)
        return decode_time(data, CMD_GET_TIME, expected_serial=self.serial or None)

    async def set_time(self, dt: datetime) -> tuple[datetime | None, str]:
        """Set controller RTC date/time (0x30) using naive local datetime."""
        payload = encode_bcd_datetime(dt)
        data = await self._exchange(CMD_SET_TIME, payload)
        return decode_time(data, CMD_SET_TIME, expected_serial=self.serial or None)

    async def open_door(self, door: int) -> bool:
        """Trigger momentary remote unlock on 1-based door channel (0x40)."""
        if not 1 <= door <= DOOR_COUNT:
            raise ValueError(f"door must be 1..{DOOR_COUNT}, got {door}")
        data = await self._exchange(CMD_OPEN_DOOR, bytes([door]))
        return decode_bool_reply(
            data, CMD_OPEN_DOOR, expected_serial=self.serial or None
        )

    async def get_door_control(self, door: int) -> DoorControlState:
        """Read control mode and relay delay for 1-based door (0x82)."""
        if not 1 <= door <= DOOR_COUNT:
            raise ValueError(f"door must be 1..{DOOR_COUNT}, got {door}")
        data = await self._exchange(CMD_GET_DOOR_CONTROL, bytes([door]))
        return decode_door_control(
            data, CMD_GET_DOOR_CONTROL, expected_serial=self.serial or None
        )

    async def set_door_control(
        self,
        door: int,
        mode: int,
        delay_seconds: int,
    ) -> DoorControlState:
        """Set control mode (1/2/3) and unlock delay (1..60s) for a door (0x80)."""
        if not 1 <= door <= DOOR_COUNT:
            raise ValueError(f"door must be 1..{DOOR_COUNT}, got {door}")
        if mode not in DOOR_MODE_TO_NAME:
            raise ValueError(f"Invalid door mode: {mode}")
        if not 1 <= delay_seconds <= 60:
            raise ValueError(f"delay_seconds must be 1..60, got {delay_seconds}")
        data = await self._exchange(
            CMD_SET_DOOR_CONTROL, bytes([door, mode, delay_seconds])
        )
        return decode_door_control(
            data, CMD_SET_DOOR_CONTROL, expected_serial=self.serial or None
        )

    async def get_listener(self) -> ListenerInfo:
        """Read remote UDP event listener address (0x92)."""
        data = await self._exchange(CMD_GET_LISTENER)
        return decode_listener(data, expected_serial=self.serial or None)

    async def get_cards_count(self) -> int:
        """Return total number of stored card records (0x58)."""
        data = await self._exchange(CMD_GET_CARDS_COUNT)
        return decode_uint32_reply(
            data, CMD_GET_CARDS_COUNT, expected_serial=self.serial or None
        )

    async def get_card_by_id(self, card_id: int) -> CardRecord | None:
        """Fetch a single card record by card ID (0x5A)."""
        data = await self._exchange(CMD_GET_CARD_BY_ID, struct.pack("<I", card_id))
        return decode_card(
            data, CMD_GET_CARD_BY_ID, expected_serial=self.serial or None
        )

    async def get_card_by_index(self, index: int) -> CardRecord | None:
        """Fetch a single card record by 1-based slot index (0x5C)."""
        data = await self._exchange(CMD_GET_CARD_BY_INDEX, struct.pack("<I", index))
        return decode_card(
            data, CMD_GET_CARD_BY_INDEX, expected_serial=self.serial or None
        )

    async def list_cards(self) -> list[CardRecord]:
        """Enumerate all active card records on the controller."""
        total = await self.get_cards_count()
        cards: list[CardRecord] = []
        index = 1
        seen_slots = 0
        # Cap loop defensively in case deleted slots cause gaps.
        max_index = max(total * 2, total + 16)
        while len(cards) < total and index <= max_index:
            card = await self.get_card_by_index(index)
            index += 1
            seen_slots += 1
            if card is not None:
                cards.append(card)
        _LOGGER.debug(
            "Read %d/%d cards from %s in %d slot queries",
            len(cards),
            total,
            self.host,
            seen_slots,
        )
        return cards

    async def put_card(self, card: CardRecord) -> bool:
        """Add or update an authorized card record on the controller (0x50)."""
        payload = encode_card_payload(card)
        data = await self._exchange(CMD_PUT_CARD, payload)
        return decode_bool_reply(
            data, CMD_PUT_CARD, expected_serial=self.serial or None
        )

    async def delete_card(self, card_id: int) -> bool:
        """Delete a card record by ID from the controller (0x52)."""
        data = await self._exchange(CMD_DELETE_CARD, struct.pack("<I", card_id))
        return decode_bool_reply(
            data, CMD_DELETE_CARD, expected_serial=self.serial or None
        )

    async def get_event(self, index: int) -> EventRecord:
        """Read event record at index (0=oldest, 0xFFFFFFFF=newest) (0xB0)."""
        data = await self._exchange(CMD_GET_EVENT, struct.pack("<I", index))
        return decode_event(data, expected_serial=self.serial or None)

    async def get_event_index(self) -> int:
        """Read controller's stored read-pointer index (0xB4)."""
        data = await self._exchange(CMD_GET_EVENT_INDEX)
        return decode_uint32_reply(
            data, CMD_GET_EVENT_INDEX, expected_serial=self.serial or None
        )

    async def detect_active_doors(self, sample_last: int = 200) -> list[int]:
        """Inspect recent events to auto-detect which doors (1..4) are used."""
        try:
            last_ev = await self.get_event(EVENT_LAST_INDEX)
        except UhppoteError:
            return []
        if last_ev.index == 0:
            return []
        try:
            first_ev = await self.get_event(EVENT_FIRST_INDEX)
            min_idx = first_ev.index if first_ev.index > 0 else 1
        except UhppoteError:
            min_idx = 1

        start_idx = max(min_idx, last_ev.index - max(sample_last, 1) + 1)
        active: set[int] = set()
        if 1 <= last_ev.door <= DOOR_COUNT:
            active.add(last_ev.door)
        for idx in range(last_ev.index - 1, start_idx - 1, -1):
            try:
                ev = await self.get_event(idx)
            except UhppoteError:
                continue
            if 1 <= ev.door <= DOOR_COUNT:
                active.add(ev.door)
            if len(active) == DOOR_COUNT:
                break
        return sorted(active)
