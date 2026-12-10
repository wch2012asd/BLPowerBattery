"""Allowlisted, query-only vendor protocols. See docs/compatibility.md for sources.

Protocol constants/field layouts are independently implemented; no device settings,
pairing, firmware, LEDs or audio controls are changed.
"""
from dataclasses import dataclass
import json
import os
import tempfile
import time


@dataclass(frozen=True)
class Adapter:
    name: str
    matches: object
    query: object


def parse_arctis(response):
    # Reject unrelated notifications and short or invalid responses.
    if len(response) < 8 or response[:2] != b"\x06\x18" or response[2] > 100:
        return None
    return {"battery": response[2], "charging": None}


def arctis(device, identity):
    response = device.exchange(b"\x06\x18", lambda r: len(r) >= 8 and r[:2] == b"\x06\x18", timeout=0.8)
    value = parse_arctis(response)
    if value is None:
        return []
    return [dict(value, name=device.info["name"], instance_id=identity, source="steelseries-arctis7")]


def hidpp_request(device, slot, feature_index, function, parameters=b""):
    # Software ID 0xA distinguishes our replies from most notifications/clients.
    address = (function << 4) | 0xA
    request = bytes((0x11, slot, feature_index, address)) + parameters
    def matches(r):
        if len(r) < 7 or r[0] not in (0x10, 0x11) or r[1] != slot:
            return False
        return ((r[2] == feature_index and r[3] == address)
                or (r[2] in (0x8F, 0xFF) and r[3:5] == bytes((feature_index, address))))
    response = device.exchange(request.ljust(20, b"\x00"), matches, timeout=0.15)
    if response[2] in (0x8F, 0xFF):
        return None
    return response[4:]


def parse_hidpp_status(payload):
    # 0x1000 reports zero when the percentage is unknown; don't display it as empty.
    if payload is None or len(payload) < 3 or not 1 <= payload[0] <= 100:
        return None
    status = payload[2]
    if status not in (0, 1, 2, 3, 4):
        return None
    return dict(battery=payload[0], charging=status in (1, 2), battery_status=status)


def parse_hidpp_unified(payload):
    # Unified battery may report a coarse level instead of a percentage. Keep
    # that unknown rather than inventing 5/20/50/100 percent from a level enum.
    if payload is None or len(payload) < 4:
        return None
    return parse_hidpp_status(payload)


def logitech(device, identity):
    readings = []
    # Each paired device has its own feature table and battery; never use receiver
    # identity alone or take the highest battery among receiver slots.
    for slot in range(1, 7):
        try:
            for feature_id, function, parse in ((0x1004, 1, parse_hidpp_unified),
                                                 (0x1000, 0, parse_hidpp_status)):
                feature = hidpp_request(device, slot, 0, 0, feature_id.to_bytes(2, "big"))
                if not feature or feature[0] == 0:
                    continue
                value = parse(hidpp_request(device, slot, feature[0], function))
                if value:
                    readings.append(dict(value, name=f"Logitech 无线设备 {slot}",
                                         instance_id=f"{identity}#slot={slot}",
                                         source="logitech-hidpp20", slot=slot))
                    break
        except (OSError, ValueError) as exc:
            # An offline slot must not prevent reading another paired device.
            if hasattr(device, "vendor_errors"):
                device.vendor_errors.append(f"slot {slot}: {type(exc).__name__}: {exc}")
            continue
    return readings


def parse_asus(response):
    # Report ID 0x03; battery percentage at [5], charging flag at [10].
    if len(response) < 11 or response[0] != 0x03 or response[5] > 100:
        return None
    return {"battery": int(response[5]), "charging": bool(response[10])}


def asus(device, identity):
    # 64-byte output report: [0x03, 0x12, 0x07] queries battery (ROG Omni receiver).
    response = device.exchange(
        bytes((0x03, 0x12, 0x07)),
        lambda r: len(r) >= 11 and r[0] == 0x03 and r[5] <= 100, timeout=0.8)
    value = parse_asus(response)
    if value is None:
        return []
    return [dict(value, name=device.info["name"], instance_id=identity,
                 source="asus-rog-omni")]


def parse_machenike(response):
    # Report ID 0xA1, command 0x50 (report_device_status); battery at [8], 0xFF invalid.
    if len(response) < 9 or response[0] != 0xA1 or response[1] != 0x50:
        return None
    level = response[8]
    if level > 100:
        return None
    return {"battery": int(level), "charging": None}


def machenike(device, identity):
    # 64-byte vendor channel (0xFFA0/usage 2): [0xA0, 0x50] queries device status.
    response = device.exchange(
        b"\xa0\x50",
        lambda r: len(r) >= 9 and r[0] == 0xA1 and r[1] == 0x50 and r[8] <= 100,
        timeout=0.8)
    value = parse_machenike(response)
    if value is None:
        return []
    return [dict(value, name=device.info["name"], instance_id=identity,
                 source="machenike-l8")]


def build_razer_request():
    # 90-byte Razer report (openrazer razerchromacommon.c:
    # razer_chroma_misc_get_battery_level -> class 0x07, id 0x80).
    report = bytearray(90)
    report[1] = 0xFF           # transaction id (Viper Ultimate)
    report[5] = 0x02           # data size
    report[6] = 0x07           # command class: battery
    report[7] = 0x80           # command id: get battery level
    crc = 0
    for byte in report[2:88]:
        crc ^= byte
    report[88] = crc
    return bytes(report)


def parse_razer(response):
    # Feature report: [0] report id, [1..90] 90-byte Razer report
    # (openrazer razercommon.h). Battery = arguments[1], raw 0-255.
    if len(response) < 91:
        return None
    report = response[1:]
    if report[6] != 0x07 or report[7] != 0x80:
        return None
    if report[0] not in (0x01, 0x02):   # 0x04 = receiver timeout (mouse asleep)
        return None
    return {"battery": round(report[9] * 100 / 255), "charging": None}


def razer(device, identity):
    def matches(response):
        # Correlate the echoed frame only; a status=0x04 reply parses to
        # None ("no-battery") instead of spinning until TimeoutError.
        return (len(response) > 8 and response[7] == 0x07 and response[8] == 0x80
                and response[3:5] == b"\x00\x00")
    value = parse_razer(device.feature(build_razer_request(), matches, timeout=0.8))
    if value is None:
        return []
    return [dict(value, name=device.info["name"], instance_id=identity,
                 source="razer-viper-ultimate")]


def parse_mchose(frame):
    # The receiver pushes 64-byte status records while the mouse is awake.
    # Record 0x0d with [8]=0x02/[9]=0x00 carries battery% at [11] ([21]=level+8);
    # asleep variants use [8]=0x00/[9]=0x02 and report no level.
    if len(frame) < 22 or frame[3] != 0x0D or frame[8] != 0x02 or frame[9] != 0x00:
        return None
    level = frame[11]
    if not 1 <= level <= 100 or frame[21] != level + 8:
        return None
    return {"battery": int(level), "charging": None}


def mchose(device, identity):
    # Passive listen only: Windows blocks the official reportId-0 query
    # (err87) and feature reads are NAKed; battery arrives only in pushes,
    # which stream while the mouse is awake (use a near-budget window).
    deadline = time.monotonic() + 2.8
    try:
        while True:
            value = parse_mchose(device.read_input(deadline))
            if value:
                mchose_cache_write(value)
                return [dict(value, name=device.info["name"], instance_id=identity,
                             source="mchose-k7v2pro")]
    except TimeoutError:
        # No push in this window (asleep, or mid-usage silence): show the
        # last pushed reading the way the official M HUB client caches it.
        value = mchose_cache_read()
        if value:
            return [dict(value, name=device.info["name"], instance_id=identity,
                         source="mchose-k7v2pro")]
        return []


# The receiver never answers queries on Windows, so a missed push window
# falls back to the last pushed value (like the official client), bounded
# to 24h so a long-docked mouse cannot show a stale level forever.
_MC_CACHE_DIR = tempfile.gettempdir()
_MC_CACHE_MAX_AGE = 86400


def mchose_cache_write(value):
    try:
        payload = dict(value, ts=int(time.time()))
        with open(os.path.join(_MC_CACHE_DIR, "blpower_mchose_3837_1018.json"),
                  "w", encoding="utf-8") as handle:
            json.dump(payload, handle)
    except (OSError, TypeError, ValueError):
        pass


def mchose_cache_read():
    try:
        with open(os.path.join(_MC_CACHE_DIR, "blpower_mchose_3837_1018.json"),
                  encoding="utf-8") as handle:
            payload = json.load(handle)
        if time.time() - payload.get("ts", 0) > _MC_CACHE_MAX_AGE:
            return None
        if not isinstance(payload.get("battery"), int) or not 1 <= payload["battery"] <= 100:
            return None
        return {"battery": payload["battery"], "charging": payload.get("charging")}
    except (OSError, ValueError, TypeError, KeyError):
        return None


def parse_ausdom(frame):
    # AUSDOM Nona receiver pushes 17-byte frames on the FF02 channel:
    # [0] report id 0x08, [1] command, [2] status (0 = ok), [16] checksum.
    # Checksum: sum of all 17 bytes == 0x55 (mod 256) - the official driver's
    # Ue() computes (85 - sum(data[0..14])) and subtracts the report id.
    # Command 4 = BatteryLevel: [6] raw level, [7] charging, [8..9] voltage mV.
    # The driver displays the voltage-derived level (O1) whenever voltage > 0:
    # its raw level read 50 while the page showed 56%.
    if len(frame) != 17 or frame[0] != 0x08 or frame[1] != 0x04 or frame[2] != 0x00:
        return None
    if sum(frame) % 256 != 0x55:
        return None
    voltage = (frame[8] << 8) + frame[9]
    charging = frame[7] == 1
    level = ausdom_level(voltage, charging) if voltage > 0 else frame[6]
    if not 1 <= level <= 100:
        return None
    return {"battery": int(level), "charging": charging}


# Voltage table (mV) from the official AUSDOM HUB driver; one entry per 5%.
AUSDOM_VOLTAGE_STEPS = (3050, 3420, 3480, 3540, 3600, 3660, 3720, 3760, 3800,
                        3840, 3880, 3920, 3940, 3960, 3980, 4000, 4020, 4040,
                        4060, 4080, 4110)


def ausdom_level(voltage, charging):
    # Port of the driver's O1(): interpolate the 5%-per-step voltage table.
    steps = AUSDOM_VOLTAGE_STEPS
    if voltage > steps[-1]:
        return 99 if charging else 100
    index = next((i for i, step in enumerate(steps) if voltage < step), -1)
    if index <= 0:
        return 0
    span = (steps[index] - steps[index - 1]) / 5
    level = (voltage - steps[index - 1]) / span + (index - 1) * 5
    if level in (0, 15):
        level += 1
    return int(level + 0.5)  # Math.round rounds halves up


def build_ausdom_query():
    # Official driver's Lt(Q.BatteryLevel): 16 data bytes after the report id,
    # checksum = (85 - sum(data[0..14])) - report id, i.e. sum(all 17) == 0x55.
    packet = bytearray(17)
    packet[0], packet[1] = 0x08, 0x04
    packet[16] = (0x55 - sum(packet[:16])) & 0xFF
    return bytes(packet)


def ausdom(device, identity):
    # The receiver only pushes while the mouse is active, so ask for the level
    # exactly like the official driver (it polls every 1.5 s). The answer comes
    # back as a normal BatteryLevel frame, usually within milliseconds.
    try:
        device.output(build_ausdom_query())
    except (OSError, ValueError):
        # Output reports unavailable: fall back to whatever is pushed.
        pass
    deadline = time.monotonic() + 2.0
    try:
        while True:
            value = parse_ausdom(device.read_input(deadline))
            if value:
                return [dict(value, name=device.info["name"], instance_id=identity,
                             source="ausdom-nona")]
    except TimeoutError:
        # Mouse asleep: no answer inside the window, so no reading (not an error).
        return []


ADAPTERS = (
    Adapter("steelseries-arctis7", lambda d: d["vid"] == 0x1038
            and d["pid"] in (0x1260, 0x12AD) and d.get("interface") == 5
            and d["usage_page"] >= 0xFF00, arctis),
    Adapter("logitech-hidpp20", lambda d: d["vid"] == 0x046D
            and d["pid"] in (0xC52B, 0xC532, 0xC539)
            and (d["usage_page"], d["usage"]) == (0xFF00, 2), logitech),
    # ROG Omni receiver control channel: MI_02 vendor collection (COL03, 0xFF01).
    Adapter("asus-rog-omni", lambda d: d["vid"] == 0x0B05
            and d["pid"] == 0x1ACE and d.get("interface") == 2
            and d["usage_page"] >= 0xFF00, asus),
    # MACHENIKE L8 receiver vendor channel: 0xFFA0/usage 2, PID list from the
    # official Iton HID library log.
    Adapter("machenike-l8", lambda d: d["vid"] == 0x369B
            and d["pid"] in (0x00A3, 0x00B4, 0x0013, 0x0014, 0x0053, 0x0054,
                             0x0043, 0x0044, 0x0133, 0x0154, 0x0123, 0x0144)
            and (d["usage_page"], d["usage"]) == (0xFFA0, 2), machenike),
    # Razer Viper Ultimate receiver: MI_00 mouse collection carries the
    # 91-byte feature report (90-byte Razer report + report id).
    Adapter("razer-viper-ultimate", lambda d: d["vid"] == 0x1532
            and d["pid"] in (0x007A, 0x007B) and d.get("interface") == 0
            and d["usage_page"] == 0x0001 and d["usage"] == 0x02, razer),
    # MCHOSE K7 V2 Pro 2.4G receiver: vendor collection 0xFF01/usage 1 pushes
    # the 0x0d battery record while the mouse is awake.
    Adapter("mchose-k7v2pro", lambda d: d["vid"] == 0x3837
            and d["pid"] == 0x1018
            and d["usage_page"] == 0xFF01 and d["usage"] == 0x01, mchose),
    # AUSDOM Nona 2.4G receiver: MI_01 vendor collection 0xFF02/usage 2 streams
    # 17-byte status frames; the 0x04 sub-command carries battery% at [6].
    Adapter("ausdom-nona", lambda d: d["vid"] == 0x3554
            and d["pid"] == 0xF517 and d.get("interface") == 1
            and d["usage_page"] == 0xFF02 and d["usage"] == 0x02, ausdom),
)


def match_adapter(info):
    return next((adapter for adapter in ADAPTERS if adapter.matches(info)), None)


def read_vendor(device, identity, adapter=None):
    selected = match_adapter(device.info)
    if selected is None or (adapter is not None and selected is not adapter):
        return []
    return selected.query(device, identity)
