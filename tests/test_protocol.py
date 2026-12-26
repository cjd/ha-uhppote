"""Unit tests for UHPPOTE packet encoding/decoding using anonymized fixtures."""

from __future__ import annotations

from datetime import date, datetime
import unittest

from _loader import load_modules

const, proto, _ = load_modules()

# Anonymized 64-byte UHPPOTE protocol reply fixtures:
SAMPLE_CTRL_1_INFO = bytes.fromhex(
    "179400000184d717c000020affffff00c0000201006619d78401066020151109"
    "0000000000000000000000000000000000000000000000000000000000000000"
)
SAMPLE_CTRL_2_INFO = bytes.fromhex(
    "179400000284d717c000020bffffff00c0000201006619d78402066020151109"
    "0000000000000000000000000000000000000000000000000000000000000000"
)
SAMPLE_CTRL_3_INFO = bytes.fromhex(
    "179400000384d717c000020cffffff00c0000201006619d78403066220151215"
    "0000000000000000000000000000000000000000000000000000000000000000"
)
SAMPLE_RTC_FAULT_STATUS = bytes.fromhex(
    "172000000184d717002900000100040143420f00200000000000001201010101"
    "0000000004000000000000000000000000000000000000000000000000000000"
)
SAMPLE_CTRL_2_STATUS = bytes.fromhex(
    "172000000284d717645e00000101020143420f00202612261357190101010101"
    "0000000000072459000000000000000000000026122700000000000000000000"
)
SAMPLE_CTRL_3_STATUS = bytes.fromhex(
    "172000000384d717fa0400000101020144420f00202612250756500101010101"
    "0000000000071930000000000000000000000026122700000000000000000000"
)
SAMPLE_CARD_IDX_1 = bytes.fromhex(
    "175c00000184d71741420f0020240723202912310101010140e2010000000000"
    "0000000000000000000000000000000000000000000000000000000000000000"
)
SAMPLE_EVENT_FIRST = bytes.fromhex(
    "17b000000184d717010000000101040145420f00201607210916450100000000"
    "0000000000000000000000000000000000000000000000000000000000000000"
)
SAMPLE_DOOR_CTRL_1 = bytes.fromhex(
    "178200000284d717010303000000000000000000000000000000000000000000"
    "0000000000000000000000000000000000000000000000000000000000000000"
)
SAMPLE_CARDS_COUNT = bytes.fromhex(
    "175800000284d717450000000000000000000000000000000000000000000000"
    "0000000000000000000000000000000000000000000000000000000000000000"
)
SAMPLE_EVENT_INDEX = bytes.fromhex(
    "17b400000284d717e55d00000000000000000000000000000000000000000000"
    "0000000000000000000000000000000000000000000000000000000000000000"
)


class TestProtocol(unittest.TestCase):
    def test_decode_sample_controllers(self) -> None:
        ctrl1 = proto.decode_controller(SAMPLE_CTRL_1_INFO)
        self.assertEqual(ctrl1.serial, 400000001)
        self.assertEqual(ctrl1.ip, "192.0.2.10")
        self.assertEqual(ctrl1.subnet_mask, "255.255.255.0")
        self.assertEqual(ctrl1.gateway, "192.0.2.1")
        self.assertEqual(ctrl1.mac, "00:66:19:d7:84:01")
        self.assertEqual(ctrl1.firmware_version, "6.60")
        self.assertEqual(ctrl1.firmware_date, "2015-11-09")

        ctrl2 = proto.decode_controller(SAMPLE_CTRL_2_INFO)
        self.assertEqual(ctrl2.serial, 400000002)
        self.assertEqual(ctrl2.ip, "192.0.2.11")

        ctrl3 = proto.decode_controller(SAMPLE_CTRL_3_INFO)
        self.assertEqual(ctrl3.serial, 400000003)
        self.assertEqual(ctrl3.ip, "192.0.2.12")
        self.assertEqual(ctrl3.firmware_version, "6.62")
        self.assertEqual(ctrl3.firmware_date, "2015-12-15")

    def test_decode_rtc_fault_status(self) -> None:
        status = proto.decode_status(SAMPLE_RTC_FAULT_STATUS, expected_serial=400000001)
        self.assertEqual(status.system_error, 0x04)
        self.assertTrue(status.rtc_fault)
        self.assertIsNone(status.controller_time)
        self.assertEqual(status.raw_time, "2000-00-00 00:00:00")
        self.assertEqual(status.last_event.index, 10496)
        self.assertFalse(status.last_event.granted)
        self.assertEqual(status.last_event.door, 4)
        self.assertEqual(status.last_event.card_id, 1000003)
        self.assertIsNone(status.last_event.timestamp)
        self.assertEqual(status.last_event.raw_timestamp, "2000-00-00 00:00:00")
        self.assertEqual(status.last_event.reason_code, 18)
        self.assertEqual(status.last_event.reason, "denied_invalid_date_or_access")
        self.assertEqual(status.door_sensors, (True, True, True, True))
        self.assertEqual(status.door_buttons, (False, False, False, False))
        self.assertFalse(status.relay_active(1))

    def test_decode_ctrl2_and_ctrl3_status(self) -> None:
        ctrl2 = proto.decode_status(SAMPLE_CTRL_2_STATUS, expected_serial=400000002)
        self.assertEqual(ctrl2.system_error, 0)
        self.assertFalse(ctrl2.rtc_fault)
        self.assertEqual(ctrl2.controller_time, datetime(2026, 12, 27, 7, 24, 59))
        self.assertEqual(ctrl2.last_event.index, 24164)
        self.assertTrue(ctrl2.last_event.granted)
        self.assertEqual(ctrl2.last_event.card_id, 1000003)
        self.assertEqual(ctrl2.last_event.timestamp, datetime(2026, 12, 26, 13, 57, 19))
        self.assertEqual(ctrl2.last_event.reason, "swipe")

        ctrl3 = proto.decode_status(SAMPLE_CTRL_3_STATUS, expected_serial=400000003)
        self.assertEqual(ctrl3.controller_time, datetime(2026, 12, 27, 7, 19, 30))
        self.assertEqual(ctrl3.last_event.index, 1274)
        self.assertEqual(ctrl3.last_event.card_id, 1000004)

    def test_accepts_v662_magic_0x19(self) -> None:
        mutated = bytearray(SAMPLE_CTRL_3_STATUS)
        mutated[0] = 0x19
        status = proto.decode_status(bytes(mutated), expected_serial=400000003)
        self.assertEqual(status.serial, 400000003)

    def test_rejects_invalid_magic_or_length(self) -> None:
        with self.assertRaises(proto.UhppoteProtocolError):
            proto.decode_status(b"\x17\x20")
        bad_magic = bytearray(SAMPLE_CTRL_2_STATUS)
        bad_magic[0] = 0x99
        with self.assertRaises(proto.UhppoteProtocolError):
            proto.decode_status(bytes(bad_magic))

    def test_decode_and_encode_card(self) -> None:
        card = proto.decode_card(SAMPLE_CARD_IDX_1, proto.CMD_GET_CARD_BY_INDEX, 400000001)
        assert card is not None
        self.assertEqual(card.card_id, 1000001)
        self.assertEqual(card.start_date, date(2024, 7, 23))
        self.assertEqual(card.end_date, date(2029, 12, 31))
        self.assertEqual(card.doors, (1, 1, 1, 1))
        self.assertEqual(card.pin, 123456)

        payload = proto.encode_card_payload(card)
        req = proto.encode_request(proto.CMD_PUT_CARD, 400000001, payload)
        self.assertEqual(req[8:27], SAMPLE_CARD_IDX_1[8:27])

    def test_decode_empty_and_deleted_card_slots(self) -> None:
        empty = proto.encode_request(proto.CMD_GET_CARD_BY_INDEX, 400000001)
        self.assertIsNone(proto.decode_card(empty, proto.CMD_GET_CARD_BY_INDEX))

        deleted = bytearray(empty)
        deleted[8:12] = b"\xff\xff\xff\xff"
        self.assertIsNone(proto.decode_card(bytes(deleted), proto.CMD_GET_CARD_BY_INDEX))

    def test_decode_misc_sample_frames(self) -> None:
        ev = proto.decode_event(SAMPLE_EVENT_FIRST, 400000001)
        self.assertEqual(ev.index, 1)
        self.assertEqual(ev.card_id, 1000005)
        self.assertEqual(ev.timestamp, datetime(2016, 7, 21, 9, 16, 45))

        door = proto.decode_door_control(SAMPLE_DOOR_CTRL_1)
        self.assertEqual((door.door, door.mode, door.delay_seconds), (1, 3, 3))
        self.assertEqual(door.mode_name, "controlled")

        self.assertEqual(
            proto.decode_uint32_reply(SAMPLE_CARDS_COUNT, proto.CMD_GET_CARDS_COUNT), 69
        )
        self.assertEqual(
            proto.decode_uint32_reply(SAMPLE_EVENT_INDEX, proto.CMD_GET_EVENT_INDEX), 24037
        )

    def test_bcd_invalid_date_returns_none(self) -> None:
        self.assertIsNone(proto.decode_bcd_datetime(bytes.fromhex("20000000000000")))
        self.assertIsNone(proto.decode_bcd_datetime(bytes.fromhex("ffffffffffffff")))
        self.assertIsNone(proto.decode_bcd_date(bytes.fromhex("20261332")))
        encoded = proto.encode_bcd_datetime(datetime(2026, 12, 27, 8, 45, 12))
        self.assertEqual(encoded.hex(), "20261227084512")

    def test_reason_codes(self) -> None:
        self.assertEqual(const.reason_code_to_name(1), "swipe")
        self.assertEqual(const.reason_code_to_name(6), "denied_no_privilege")
        self.assertEqual(const.reason_code_to_name(18), "denied_invalid_date_or_access")
        self.assertEqual(const.reason_code_to_name(250), "unknown_250")


if __name__ == "__main__":
    unittest.main()
