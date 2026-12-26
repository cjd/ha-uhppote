"""Async UDP integration tests against a local mock UHPPOTE UT0311-L04 controller."""

from __future__ import annotations

import asyncio
from datetime import date, datetime
import ipaddress
import struct
import unittest

from _loader import load_modules

const, proto, _ = load_modules()


class MockUhppoteProtocol(asyncio.DatagramProtocol):
    """Simulates a 4-door UHPPOTE controller on 127.0.0.1."""

    def __init__(
        self,
        serial: int = 400000001,
        payload_ip: str = "192.0.2.10",
        magic: int = 0x17,
    ) -> None:
        self.serial = serial
        self.payload_ip = payload_ip
        self.magic = magic
        self.transport: asyncio.DatagramTransport | None = None
        self.system_error = 0x04
        self.clock: datetime | None = None
        self.doors = {d: (3, 3) for d in (1, 2, 3, 4)}
        self.relays = 0
        self.opened_doors: list[int] = []
        self.cards: dict[int, tuple[bytes, bytes, bytes, bytes]] = {}
        self.events: list[bytes] = []
        self.add_event(door=2, card_id=1000004, granted=True, reason=1)
        self.add_event(door=4, card_id=1000003, granted=False, reason=18)

    def add_event(
        self, door: int, card_id: int, granted: bool, reason: int, ts: datetime | None = None
    ) -> None:
        idx = len(self.events) + 1
        ev = bytearray(20)
        struct.pack_into("<I", ev, 0, idx)
        ev[4] = 1
        ev[5] = 1 if granted else 0
        ev[6] = door
        ev[7] = 1
        struct.pack_into("<I", ev, 8, card_id)
        if ts is not None:
            ev[12:19] = proto.encode_bcd_datetime(ts)
        else:
            ev[12:19] = bytes.fromhex("20000000000000")
        ev[19] = reason
        self.events.append(bytes(ev))

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.transport = transport  # type: ignore[assignment]

    def _base(self, cmd: int) -> bytearray:
        buf = bytearray(64)
        buf[0] = self.magic
        buf[1] = cmd
        struct.pack_into("<I", buf, 4, self.serial)
        return buf

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        if len(data) != 64 or self.transport is None:
            return
        cmd = data[1]
        resp = self._base(cmd)

        if cmd == proto.CMD_GET_CONTROLLER:
            resp[8:12] = ipaddress.IPv4Address(self.payload_ip).packed
            resp[12:16] = ipaddress.IPv4Address("255.255.255.0").packed
            resp[16:20] = ipaddress.IPv4Address("192.0.2.1").packed
            resp[20:26] = bytes.fromhex("006619d78401")
            resp[26:28] = bytes.fromhex("0662")
            resp[28:32] = bytes.fromhex("20151215")
        elif cmd == proto.CMD_GET_STATUS:
            if self.events:
                resp[8:28] = self.events[-1]
            resp[28:32] = b"\x01\x01\x01\x01"
            resp[32:36] = b"\x00\x00\x00\x00"
            resp[36] = self.system_error
            if self.clock is not None:
                dt_bcd = proto.encode_bcd_datetime(self.clock)
                resp[51:54] = dt_bcd[1:4]
                resp[37:40] = dt_bcd[4:7]
            resp[49] = self.relays
        elif cmd == proto.CMD_GET_TIME:
            if self.clock is not None:
                resp[8:15] = proto.encode_bcd_datetime(self.clock)
            else:
                resp[8:15] = bytes.fromhex("20000000000000")
        elif cmd == proto.CMD_SET_TIME:
            dt = proto.decode_bcd_datetime(data[8:15])
            if dt is not None:
                self.clock = dt
                self.system_error = 0
                resp[8:15] = data[8:15]
        elif cmd == proto.CMD_OPEN_DOOR:
            door = data[8]
            self.opened_doors.append(door)
            self.relays |= 1 << (door - 1)
            resp[8] = 1
        elif cmd == proto.CMD_GET_DOOR_CONTROL:
            door = data[8]
            mode, delay = self.doors[door]
            resp[8:11] = bytes([door, mode, delay])
        elif cmd == proto.CMD_SET_DOOR_CONTROL:
            door, mode, delay = data[8], data[9], data[10]
            self.doors[door] = (mode, delay)
            resp[8:11] = bytes([door, mode, delay])
        elif cmd == proto.CMD_GET_CARDS_COUNT:
            struct.pack_into("<I", resp, 8, len(self.cards))
        elif cmd == proto.CMD_PUT_CARD:
            cid = struct.unpack_from("<I", data, 8)[0]
            self.cards[cid] = (data[8:12], data[12:16], data[16:20], data[20:27])
            resp[8] = 1
        elif cmd == proto.CMD_DELETE_CARD:
            cid = struct.unpack_from("<I", data, 8)[0]
            self.cards.pop(cid, None)
            resp[8] = 1
        elif cmd == proto.CMD_GET_CARD_BY_ID:
            cid = struct.unpack_from("<I", data, 8)[0]
            if cid in self.cards:
                c = self.cards[cid]
                resp[8:12], resp[12:16], resp[16:20], resp[20:27] = c
        elif cmd == proto.CMD_GET_CARD_BY_INDEX:
            idx = struct.unpack_from("<I", data, 8)[0]
            keys = list(self.cards.keys())
            if 1 <= idx <= len(keys):
                c = self.cards[keys[idx - 1]]
                resp[8:12], resp[12:16], resp[16:20], resp[20:27] = c
        elif cmd == proto.CMD_GET_EVENT:
            idx = struct.unpack_from("<I", data, 8)[0]
            if idx == 0 and self.events:
                resp[8:28] = self.events[0]
            elif idx == 0xFFFFFFFF and self.events:
                resp[8:28] = self.events[-1]
            elif 1 <= idx <= len(self.events):
                resp[8:28] = self.events[idx - 1]
        elif cmd == proto.CMD_GET_EVENT_INDEX:
            struct.pack_into("<I", resp, 8, 1)
        elif cmd == proto.CMD_GET_LISTENER:
            resp[8:12] = b"\x00\x00\x00\x00"
            struct.pack_into("<H", resp, 12, 0)
            resp[14] = 0
        else:
            return

        self.transport.sendto(bytes(resp), addr)


class TestMockController(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        loop = asyncio.get_running_loop()
        self.mock = MockUhppoteProtocol(payload_ip="192.0.2.10", magic=0x19)
        self.transport, _ = await loop.create_datagram_endpoint(
            lambda: self.mock,
            local_addr=("127.0.0.1", 0),
        )
        self.port = self.transport.get_extra_info("sockname")[1]
        self.client = proto.UhppoteClient(
            host="127.0.0.1",
            port=self.port,
            serial=self.mock.serial,
            timeout=0.8,
            retries=1,
        )

    async def asyncTearDown(self) -> None:
        self.transport.close()

    async def test_controller_status_and_clock_sync(self) -> None:
        info = await self.client.get_controller()
        self.assertEqual(info.ip, "192.0.2.10")
        self.assertEqual(info.firmware_version, "6.62")

        st_before = await self.client.get_status()
        self.assertTrue(st_before.rtc_fault)
        self.assertIsNone(st_before.controller_time)

        target = datetime(2026, 12, 27, 9, 15, 30)
        echoed, raw = await self.client.set_time(target)
        self.assertEqual(echoed, target)
        self.assertEqual(raw, "2026-12-27 09:15:30")

        st_after = await self.client.get_status()
        self.assertFalse(st_after.rtc_fault)
        self.assertEqual(st_after.system_error, 0)
        self.assertEqual(st_after.controller_time, target)

    async def test_door_unlock_and_mode_control(self) -> None:
        self.assertTrue(await self.client.open_door(3))
        self.assertEqual(self.mock.opened_doors, [3])
        st = await self.client.get_status()
        self.assertTrue(st.relay_active(3))
        self.assertFalse(st.relay_active(1))

        updated = await self.client.set_door_control(
            2, const.DOOR_MODE_NORMALLY_OPEN, 7
        )
        self.assertEqual((updated.door, updated.mode, updated.delay_seconds), (2, 1, 7))
        readback = await self.client.get_door_control(2)
        self.assertEqual(readback.mode_name, "normally_open")
        self.assertEqual(readback.delay_seconds, 7)

    async def test_card_crud_and_active_door_detection(self) -> None:
        card = proto.CardRecord(
            card_id=1234567,
            start_date=date(2026, 1, 1),
            end_date=date(2029, 12, 31),
            doors=(1, 0, 1, 0),
            pin=123456,
        )
        self.assertTrue(await self.client.put_card(card))
        self.assertEqual(await self.client.get_cards_count(), 1)

        fetched = await self.client.get_card_by_id(1234567)
        self.assertEqual(fetched, card)
        listed = await self.client.list_cards()
        self.assertEqual(listed, [card])

        self.assertEqual(await self.client.detect_active_doors(sample_last=50), [2, 4])

        self.assertTrue(await self.client.delete_card(1234567))
        self.assertEqual(await self.client.get_cards_count(), 0)
        self.assertIsNone(await self.client.get_card_by_id(1234567))

    async def test_discovery_uses_payload_ip_not_source_ip(self) -> None:
        # Packet comes from 127.0.0.1, payload reports 192.0.2.10.
        found = await proto.async_discover_controllers(
            broadcast_addr="127.0.0.1",
            port=self.port,
            timeout=0.3,
            verify_unicast=False,
        )
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].serial, self.mock.serial)
        self.assertEqual(found[0].ip, "192.0.2.10")


if __name__ == "__main__":
    unittest.main()
