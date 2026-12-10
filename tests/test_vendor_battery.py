import sys
from pathlib import Path
import shutil
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from blpower import vendor_battery
from blpower.vendor_battery import (match_adapter, read_vendor, hidpp_request,
                                    parse_arctis, parse_hidpp_status,
                                    parse_hidpp_unified, parse_asus,
                                    parse_machenike, build_razer_request,
                                    parse_razer, parse_mchose, parse_ausdom,
                                    ausdom_level, build_ausdom_query)
from blpower.battery import merge_readings


class VendorTests(unittest.TestCase):
    def setUp(self):
        # Isolate the MCHOSE push cache in a per-test temp directory.
        self._cache_dir = vendor_battery._MC_CACHE_DIR
        vendor_battery._MC_CACHE_DIR = tempfile.mkdtemp(prefix="blpower-test-")

    def tearDown(self):
        vendor_battery._MC_CACHE_DIR = self._cache_dir
        shutil.rmtree(self._cache_dir, ignore_errors=True)


    def test_unknown_vendor_and_wrong_interface_never_receive_commands(self):
        class Fake:
            info = dict(vid=0x1038, pid=0x1260, interface=0, usage_page=0xFF00, usage=1)
            def exchange(self, *args, **kwargs):
                raise AssertionError("Must not send")
        self.assertEqual(read_vendor(Fake(), "test"), [])
        self.assertIsNone(match_adapter(dict(vid=0x1234, pid=0x5678)))

    def test_arctis_fixtures(self):
        self.assertEqual(parse_arctis(bytes.fromhex("06 18 4b 00 00 00 00 00"))["battery"], 75)
        self.assertEqual(parse_arctis(bytes.fromhex("06 18 00 00 00 00 00 00"))["battery"], 0)
        for value in (b"", b"\x06\x18\x32", bytes.fromhex("06 24 32 00 00 00 00 00"),
                      bytes.fromhex("06 18 ff 00 00 00 00 00")):
            self.assertIsNone(parse_arctis(value))

    def test_arctis_command_and_match(self):
        class Fake:
            info = dict(vid=0x1038, pid=0x12AD, interface=5, usage_page=0xFF00, usage=1, name="Arctis")
            def exchange(self, request, matches, timeout):
                self_request = bytes.fromhex("06 18 64 00 00 00 00 00")
                assert request == b"\x06\x18"
                assert matches(self_request)
                return self_request
        self.assertEqual(read_vendor(Fake(), "headset")[0]["battery"], 100)

    def test_asus_fixtures(self):
        good = bytes((0x03, 0x12, 0x07, 0, 0, 64)) + bytes(4) + bytes((1,)) + bytes(53)
        parsed = parse_asus(good)
        self.assertEqual(parsed["battery"], 64)
        self.assertTrue(parsed["charging"])
        self.assertFalse(parse_asus(good[:10] + bytes(54))["charging"])
        self.assertIsNone(parse_asus(good[:5]))
        self.assertIsNone(parse_asus(b"\x04" + good[1:]))
        self.assertIsNone(parse_asus(good[:5] + bytes((101,)) + good[6:]))

    def test_asus_adapter_match_and_query(self):
        info = dict(vid=0x0B05, pid=0x1ACE, interface=2, usage_page=0xFF01,
                    usage=1, name="ROG Keris II Ace")
        self.assertEqual(match_adapter(info).name, "asus-rog-omni")
        self.assertIsNone(match_adapter(dict(info, usage_page=0x01)))
        self.assertIsNone(match_adapter(dict(info, interface=0)))
        self.assertIsNone(match_adapter(dict(info, pid=0x1ADF)))
        response = bytes((0x03, 0x12, 0x07, 0, 0, 92)) + bytes(58)

        class Fake:
            def exchange(self, request, matches, timeout):
                assert request == bytes((0x03, 0x12, 0x07))
                assert matches(response)
                return response
        Fake.info = info
        reading = read_vendor(Fake(), "receiver#mi=02")[0]
        self.assertEqual(reading["battery"], 92)
        self.assertEqual(reading["instance_id"], "receiver#mi=02")
        self.assertEqual(reading["source"], "asus-rog-omni")

    def test_machenike_fixtures(self):
        # Real reply captured from the L8 Air receiver: battery 98 at [8].
        good = bytes.fromhex("a1 50 01 03 0d 02 04 25 62 44 03 02 02 06 04 01 00 2b")
        self.assertEqual(parse_machenike(good)["battery"], 98)
        self.assertIsNone(parse_machenike(good[:8] + bytes((0xFF,)) + good[9:]))
        self.assertIsNone(parse_machenike(good[:8] + bytes((101,)) + good[9:]))
        self.assertIsNone(parse_machenike(good[:5]))
        self.assertIsNone(parse_machenike(b"\xa0\x50" + good[2:]))
        self.assertIsNone(parse_machenike(b"\xa1\x40" + good[2:]))

    def test_machenike_adapter_match_and_query(self):
        info = dict(vid=0x369B, pid=0x0054, usage_page=0xFFA0, usage=2, name="L8 Air")
        self.assertEqual(match_adapter(info).name, "machenike-l8")
        self.assertIsNone(match_adapter(dict(info, usage_page=0x0001)))
        self.assertIsNone(match_adapter(dict(info, usage=1)))
        self.assertIsNone(match_adapter(dict(info, pid=0x0055)))
        self.assertEqual(match_adapter(dict(info, pid=0x0144)).name, "machenike-l8")
        response = bytes.fromhex("a1 50 01 03 0d 02 04 25 5c 44 03 02 02 06 04 01 00 2b")

        class Fake:
            def exchange(self, request, matches, timeout):
                assert request == b"\xa0\x50"
                assert not matches(response[:8] + bytes((0xFF,)) + response[9:])
                assert matches(response)
                return response
        Fake.info = info
        reading = read_vendor(Fake(), "receiver#mi=04")[0]
        self.assertEqual(reading["battery"], 92)
        self.assertIsNone(reading["charging"])
        self.assertEqual(reading["instance_id"], "receiver#mi=04")
        self.assertEqual(reading["source"], "machenike-l8")

    def test_hidpp_invalid_and_unknown_battery(self):
        for data in (None, b"", b"\x00\x00\x00", b"\xff\x00\x00", b"\x50\x00\x07"):
            self.assertIsNone(parse_hidpp_status(data))
        self.assertTrue(parse_hidpp_status(b"\x50\x00\x01")["charging"])
        self.assertIsNone(parse_hidpp_unified(b"\x00\x08\x00\x00"))
        self.assertEqual(parse_hidpp_unified(b"\x64\x08\x03\x00")["battery"], 100)

    def test_hidpp_response_correlation_and_errors(self):
        class Fake:
            def exchange(self, request, matches, timeout):
                assert request[:4] == bytes((0x11, 2, 5, 0x1A))
                assert not matches(bytes((0x11, 1, 5, 0x1A, 40, 0, 0)))
                assert not matches(bytes((0x11, 2, 5, 0x10, 40, 0, 0)))
                error = bytes((0x11, 2, 0xFF, 5, 0x1A, 2, 0))
                assert matches(error)
                return error
        self.assertIsNone(hidpp_request(Fake(), 2, 5, 1))

    def test_hidpp_multiple_slots_and_dynamic_indices(self):
        class Fake:
            info = dict(vid=0x046D, pid=0xC52B, usage_page=0xFF00, usage=2)
            def exchange(self, request, matches, timeout):
                slot, index = request[1:3]
                if slot > 2:
                    raise TimeoutError("Offline")
                if index == 0:
                    # Feature 0x1004 at a different index on each paired device.
                    assert request[4:6] == b"\x10\x04"
                    payload = bytes((slot + 5, 0, 1))
                else:
                    assert index == slot + 5
                    assert request[3] == 0x1A
                    payload = bytes((slot * 30, 4, 0, 0))
                response = (request[:4] + payload).ljust(20, b"\x00")
                assert matches(response)
                return response
        readings = merge_readings(read_vendor(Fake(), "receiver"))
        self.assertEqual([r["battery"] for r in readings], [30, 60])
        self.assertNotEqual(readings[0]["instance_id"], readings[1]["instance_id"])

    def test_legacy_feature_fallback(self):
        class Fake:
            info = dict(vid=0x046D, pid=0xC539, usage_page=0xFF00, usage=2)
            def exchange(self, request, matches, timeout):
                if request[1] != 1:
                    raise TimeoutError()
                if request[2] == 0:
                    payload = bytes((0 if request[4:6] == b"\x10\x04" else 7, 0, 0))
                else:
                    assert request[2:4] == b"\x07\x0a"
                    payload = b"\x32\x14\x00"
                return (request[:4] + payload).ljust(20, b"\x00")
        self.assertEqual(read_vendor(Fake(), "receiver")[0]["battery"], 50)

    def test_razer_request_layout_and_crc(self):
        # Live-probed frame: 90-byte report, CRC 0x85 (0x02^0x07^0x80).
        request = build_razer_request()
        self.assertEqual(len(request), 90)
        self.assertEqual(request[1], 0xFF)
        self.assertEqual(request[5:8], bytes((0x02, 0x07, 0x80)))
        self.assertEqual(request[88], 0x85)
        crc = 0
        for byte in request[2:88]:
            crc ^= byte
        self.assertEqual(crc, request[88])

    @staticmethod
    def _razer_response(status=0x02, level=0x99, command=(0x07, 0x80)):
        # [0] report id, then 90-byte struct; battery = arguments[1] = [9].
        report = bytearray(90)
        report[0] = status
        report[1] = 0xFF
        report[5] = 0x02
        report[6], report[7] = command
        report[9] = level
        return bytes((0x00,)) + bytes(report)

    def test_razer_parse_fixtures(self):
        self.assertEqual(parse_razer(self._razer_response(level=255))["battery"], 100)
        self.assertEqual(parse_razer(self._razer_response(level=0))["battery"], 0)
        # Receiver timeout while the mouse sleeps: no reading, not an error.
        self.assertIsNone(parse_razer(self._razer_response(status=0x04, level=0)))
        self.assertIsNone(parse_razer(self._razer_response(command=(0x07, 0x81))))
        self.assertIsNone(parse_razer(self._razer_response()[:40]))
        self.assertIsNone(parse_razer(b""))

    def test_razer_adapter_match_and_query(self):
        info = dict(vid=0x1532, pid=0x007B, interface=0, usage_page=0x0001,
                    usage=0x02, name="Razer Viper Ultimate")
        self.assertEqual(match_adapter(info).name, "razer-viper-ultimate")
        self.assertEqual(match_adapter(dict(info, pid=0x007A)).name, "razer-viper-ultimate")
        self.assertIsNone(match_adapter(dict(info, usage_page=0xFF00)))
        self.assertIsNone(match_adapter(dict(info, interface=1)))
        self.assertIsNone(match_adapter(dict(info, pid=0x007C)))
        self.assertIsNone(match_adapter(dict(info, vid=0x046D)))
        response = self._razer_response(status=0x02, level=184)

        class Fake:
            def feature(self, request, matches, timeout):
                assert request == build_razer_request()
                assert matches(response)
                assert not matches(response[:3] + b"\x00\x01" + response[5:])
                assert not matches(response[:8] + bytes((0x04,)) + response[9:])
                return response
        Fake.info = info
        reading = read_vendor(Fake(), "mouse#mi=00")[0]
        self.assertEqual(reading["battery"], 72)
        self.assertIsNone(reading["charging"])
        self.assertEqual(reading["instance_id"], "mouse#mi=00")
        self.assertEqual(reading["source"], "razer-viper-ultimate")

    def test_razer_sleeping_mouse_returns_no_readings(self):
        info = dict(vid=0x1532, pid=0x007B, interface=0, usage_page=0x0001,
                    usage=0x02, name="Razer Viper Ultimate")

        class Fake:
            def feature(self, request, matches, timeout):
                response = VendorTests._razer_response(status=0x04, level=0)
                assert matches(response)
                return response
        Fake.info = info
        self.assertEqual(read_vendor(Fake(), "mouse#mi=00"), [])

    @staticmethod
    def _mchose_frame(level=81, record=0x0D, flag8=0x02, flag9=0x00,
                      level_byte=None, check=None):
        # Captured push: [3]=0x0d, [8]=0x02/[9]=0x00, battery at [11], [21]=level+8.
        frame = bytearray(64)
        frame[1] = frame[2] = 0x01
        frame[3] = record
        frame[5] = 0x06
        frame[8] = flag8
        frame[9] = flag9
        frame[11] = level if level_byte is None else level_byte
        frame[21] = check if check is not None else level + 8
        return bytes(frame)

    def test_mchose_fixtures(self):
        # Real push captured while official M HUB showed 81%.
        self.assertEqual(parse_mchose(self._mchose_frame())["battery"], 81)
        self.assertEqual(parse_mchose(self._mchose_frame(level=100))["battery"], 100)
        # Asleep variant ([8]=0x00/[9]=0x02) carries no level.
        self.assertIsNone(parse_mchose(self._mchose_frame(flag8=0x00, flag9=0x02)))
        self.assertIsNone(parse_mchose(self._mchose_frame(record=0x0C)))
        self.assertIsNone(parse_mchose(self._mchose_frame(level=0)))
        self.assertIsNone(parse_mchose(self._mchose_frame(level=101)))
        self.assertIsNone(parse_mchose(self._mchose_frame(check=88)))
        self.assertIsNone(parse_mchose(self._mchose_frame(flag9=0x01)))
        self.assertIsNone(parse_mchose(self._mchose_frame()[:20]))

    def test_mchose_adapter_match_and_query(self):
        info = dict(vid=0x3837, pid=0x1018, usage_page=0xFF01, usage=1,
                    name="MCHOSE K7 V2 Pro")
        self.assertEqual(match_adapter(info).name, "mchose-k7v2pro")
        self.assertIsNone(match_adapter(dict(info, usage_page=0x0001)))
        self.assertIsNone(match_adapter(dict(info, usage=2)))
        self.assertIsNone(match_adapter(dict(info, pid=0x1019)))
        self.assertIsNone(match_adapter(dict(info, vid=0x046D)))
        sleeping = self._mchose_frame(flag8=0x00, flag9=0x02)
        awake = self._mchose_frame(level=81)

        class Fake:
            frames = [sleeping, awake]
            def read_input(self, deadline):
                if not self.frames:
                    raise TimeoutError("No frame in window")
                return self.frames.pop(0)
        Fake.info = info
        reading = read_vendor(Fake(), "receiver#mi=02")[0]
        self.assertEqual(reading["battery"], 81)
        self.assertIsNone(reading["charging"])
        self.assertEqual(reading["instance_id"], "receiver#mi=02")
        self.assertEqual(reading["source"], "mchose-k7v2pro")

    def test_mchose_sleeping_mouse_returns_no_readings(self):
        info = dict(vid=0x3837, pid=0x1018, usage_page=0xFF01, usage=1,
                    name="MCHOSE K7 V2 Pro")

        class Fake:
            def read_input(self, deadline):
                raise TimeoutError("No push while asleep")
        Fake.info = info
        self.assertEqual(read_vendor(Fake(), "receiver#mi=02"), [])

    def test_mchose_cache_survives_missed_push_windows(self):
        info = dict(vid=0x3837, pid=0x1018, usage_page=0xFF01, usage=1,
                    name="MCHOSE K7 V2 Pro")
        frame = self._mchose_frame(level=81)

        class Live:
            def read_input(self, deadline):
                return frame
        Live.info = info
        class Dead:
            def read_input(self, deadline):
                raise TimeoutError("No push in window")
        Dead.info = info

        # First hit stores the pushed value...
        self.assertEqual(read_vendor(Live(), "receiver#mi=02")[0]["battery"], 81)
        # ...a later window without a push serves the cached reading.
        cached = read_vendor(Dead(), "receiver#mi=02")[0]
        self.assertEqual(cached["battery"], 81)
        self.assertEqual(cached["source"], "mchose-k7v2pro")
        self.assertEqual(cached["instance_id"], "receiver#mi=02")

    def test_mchose_cache_expires_and_rejects_invalid_payloads(self):
        import json
        import os
        import time
        info = dict(vid=0x3837, pid=0x1018, usage_page=0xFF01, usage=1,
                    name="MCHOSE K7 V2 Pro")

        class Dead:
            def read_input(self, deadline):
                raise TimeoutError("No push")
        Dead.info = info

        path = os.path.join(vendor_battery._MC_CACHE_DIR, "blpower_mchose_3837_1018.json")
        stale = dict(battery=77, charging=None, ts=int(time.time()) - 90000)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(stale, handle)
        self.assertEqual(read_vendor(Dead(), "id"), [])

        for bad in ({"battery": 0, "ts": int(time.time())},
                    {"battery": 101, "ts": int(time.time())},
                    {"ts": int(time.time())},
                    {"battery": "81", "ts": int(time.time())}):
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(bad, handle)
            self.assertEqual(read_vendor(Dead(), "id"), [])

    def test_ausdom_fixtures(self):
        # Real frames from the Nona receiver. The device level at [6] is
        # ignored when voltage is present: 3922 mV -> 56% (what the official
        # page showed), 3918 mV -> 55%.
        first = bytes.fromhex("08 04 00 00 00 02 3c 00 0f 52 00 00 00 00 00 00 aa")
        second = bytes.fromhex("08 04 00 00 00 02 37 00 0f 52 00 00 00 00 00 00 af")
        third = bytes.fromhex("08 04 00 00 00 02 32 00 0f 4e 00 00 00 00 00 00 b8")
        for frame, expected in ((first, 56), (second, 56), (third, 55)):
            parsed = parse_ausdom(frame)
            self.assertEqual(parsed["battery"], expected)
            self.assertFalse(parsed["charging"])
        # Other sub-commands (0x03 device info, 0x08 config dump) carry no level.
        self.assertIsNone(parse_ausdom(bytes.fromhex(
            "08 03 00 00 00 01 01 35 71 0f 00 00 00 00 00 00 93")))
        self.assertIsNone(parse_ausdom(bytes.fromhex(
            "08 08 00 00 00 0a 01 54 01 54 00 55 00 55 00 55 92")))
        self.assertIsNone(parse_ausdom(first[:16]))              # truncated
        self.assertIsNone(parse_ausdom(first[:-1] + b"\xab"))    # bad checksum
        self.assertIsNone(parse_ausdom(b"\x09" + first[1:]))     # other report id
        self.assertIsNone(parse_ausdom(first[:2] + b"\x01" + first[3:]))  # status

    def test_ausdom_voltage_table(self):
        # Vectors from the official driver's O1() interpolation.
        self.assertEqual(ausdom_level(3922, False), 56)
        self.assertEqual(ausdom_level(3918, False), 55)
        self.assertEqual(ausdom_level(3927, False), 57)
        self.assertEqual(ausdom_level(3720, False), 30)
        self.assertEqual(ausdom_level(3800, False), 40)
        self.assertEqual(ausdom_level(4000, False), 75)
        self.assertEqual(ausdom_level(4100, False), 98)
        self.assertEqual(ausdom_level(3050, False), 1)
        self.assertEqual(ausdom_level(3049, False), 0)
        self.assertEqual(ausdom_level(4110, False), 0)   # driver quirk: no step above
        self.assertEqual(ausdom_level(4111, False), 100)
        self.assertEqual(ausdom_level(4111, True), 99)

    def test_ausdom_checksum_and_range_guard(self):
        def frame(level, sub=0x04, status=0x00, charging=0, voltage=0):
            body = bytearray(17)
            body[0], body[1], body[2], body[5] = 0x08, sub, status, 0x02
            body[6], body[7] = level, charging
            body[8], body[9] = voltage >> 8, voltage & 0xFF
            body[16] = (0x55 - sum(body[:16])) & 0xFF
            return bytes(body)
        # voltage 0 falls back to the raw device level
        self.assertEqual(parse_ausdom(frame(56))["battery"], 56)
        self.assertEqual(parse_ausdom(frame(100))["battery"], 100)
        for level in (0, 101, 255):
            self.assertIsNone(parse_ausdom(frame(level)))
        self.assertIsNone(parse_ausdom(frame(56, sub=0x03)))
        self.assertIsNone(parse_ausdom(frame(56, status=0x01)))
        # voltage overrides the raw level, charging comes from [7]
        charged = parse_ausdom(frame(50, charging=1, voltage=3922))
        self.assertEqual(charged["battery"], 56)
        self.assertTrue(charged["charging"])
        idle = parse_ausdom(frame(50, voltage=3922))
        self.assertEqual(idle["battery"], 56)
        self.assertFalse(idle["charging"])

    def test_ausdom_query_packet(self):
        # Official driver's battery poll: report id 8, command 4, checksum 0x49.
        self.assertEqual(build_ausdom_query().hex(), "0804" + "00" * 14 + "49")
        self.assertEqual(sum(build_ausdom_query()) % 256, 0x55)

    def test_ausdom_adapter_match_and_query(self):
        info = dict(vid=0x3554, pid=0xF517, interface=1, usage_page=0xFF02,
                    usage=2, name="AUSDOM Nona Receiver")
        self.assertEqual(match_adapter(info).name, "ausdom-nona")
        self.assertIsNone(match_adapter(dict(info, usage_page=0xFF06)))
        self.assertIsNone(match_adapter(dict(info, usage=1)))
        self.assertIsNone(match_adapter(dict(info, interface=2)))
        self.assertIsNone(match_adapter(dict(info, pid=0xF518)))
        self.assertIsNone(match_adapter(dict(info, vid=0x3555)))
        frames = [bytes.fromhex("08 03 00 00 00 01 01 35 71 0f 00 00 00 00 00 00 93"),
                  bytes.fromhex("08 04 00 00 00 02 32 00 0f 4e 00 00 00 00 00 00 b8")]

        class Fake:
            sent = []

            def output(self, report):
                Fake.sent.append(report)

            def read_input(self, deadline):
                if not frames:
                    raise TimeoutError("No more frames")
                return frames.pop(0)
        Fake.info = info
        reading = read_vendor(Fake(), "receiver#mi=01")[0]
        self.assertEqual(Fake.sent, [build_ausdom_query()])
        self.assertEqual(reading["battery"], 55)
        self.assertFalse(reading["charging"])
        self.assertEqual(reading["instance_id"], "receiver#mi=01")
        self.assertEqual(reading["source"], "ausdom-nona")

    def test_ausdom_falls_back_to_pushes_when_output_fails(self):
        info = dict(vid=0x3554, pid=0xF517, interface=1, usage_page=0xFF02,
                    usage=2, name="AUSDOM Nona Receiver")
        frame = bytes.fromhex("08 04 00 00 00 02 3c 00 0f 52 00 00 00 00 00 00 aa")

        class Fake:
            def output(self, report):
                raise OSError("Output reports unavailable")

            def read_input(self, deadline):
                return frame
        Fake.info = info
        self.assertEqual(read_vendor(Fake(), "receiver#mi=01")[0]["battery"], 56)

    def test_ausdom_sleeping_mouse_returns_no_readings(self):
        info = dict(vid=0x3554, pid=0xF517, interface=1, usage_page=0xFF02,
                    usage=2, name="AUSDOM Nona Receiver")

        class Fake:
            def output(self, report):
                return None

            def read_input(self, deadline):
                raise TimeoutError("No answer while asleep")
        Fake.info = info
        self.assertEqual(read_vendor(Fake(), "receiver#mi=01"), [])
