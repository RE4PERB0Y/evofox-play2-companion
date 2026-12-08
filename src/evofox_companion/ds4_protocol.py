"""DualShock 4 / EvoFox Play 2 HID report parsing, lightbar framing, and CRC32 helpers."""

from __future__ import annotations

import binascii
import colorsys
import math
from collections import Counter, deque
from typing import Deque, Dict, Iterable, Optional, Tuple

from .models import ALL_BUTTONS, ConnectionMode, ControllerState, LightBarConfig, LightBarMode

# Known Sony DualShock 4 & third-party PS4/EvoFox controller VID/PIDs
KNOWN_DS4_VID_PIDS: set[Tuple[int, int]] = {
    (0x054C, 0x05C4),  # Sony DS4 v1
    (0x054C, 0x09CC),  # Sony DS4 v2 (most third-party clones including EvoFox Play 2 BT emulate this)
    (0x054C, 0x0BA0),  # Sony DS4 USB Wireless Adaptor
    (0x0F0D, 0x00EE),  # Hori / PS4 compatible
    (0x2563, 0x0575),  # ShanWan PS4 / multi-mode controller
    (0x2563, 0x0526),  # ShanWan Gamepad
    (0x0E8F, 0x0003),  # GreenAsia / third-party controller
    (0x11C0, 0x4001),  # Betop / PS4 compatible
    (0x7545, 0x1122),  # Generic PS4 / EvoFox OEM board
}

NAME_KEYWORDS: Tuple[str, ...] = (
    "evofox",
    "play 2",
    "play2",
    "dualshock",
    "wireless controller",
    "ps4",
)

# D-Pad hat switch mapping (lower 4 bits of payload[4])
_DPAD_HAT_MAP: Dict[int, Tuple[bool, bool, bool, bool]] = {
    # value: (up, right, down, left)
    0: (True, False, False, False),
    1: (True, True, False, False),
    2: (False, True, False, False),
    3: (False, True, True, False),
    4: (False, False, True, False),
    5: (False, False, True, True),
    6: (False, False, False, True),
    7: (True, False, False, True),
}


def is_likely_evofox_or_ds4(vid: int, pid: int, product_string: str = "") -> bool:
    """Return True if VID/PID or product string matches EvoFox Play 2 / DS4."""
    if (vid, pid) in KNOWN_DS4_VID_PIDS:
        return True
    lower = (product_string or "").lower()
    return any(kw in lower for kw in NAME_KEYWORDS)


def _normalize_axis_u8(val: int) -> float:
    """Map uint8 [0, 255] with center 128 to [-1.0, 1.0]."""
    if val <= 128:
        return max(-1.0, (val - 128) / 128.0)
    return min(1.0, (val - 128) / 127.0)


def decode_ds4_battery(battery_byte: int) -> Tuple[int, bool, bool]:
    """Decode DS4 battery status byte (payload offset 29: raw[30] USB, raw[32] BT).

    Uses DS4Windows-compatible scaling:
    - Cable connected: 0..11 scale (BATTERY_MAX_USB = 11; 0x19 -> 9/11 = 81%, 11 = 100% full)
    - On battery: 0..8 scale (BATTERY_MAX = 8; >=8 = 100%)

    Returns:
        (battery_percent, is_charging, cable_connected)
    """
    cable_connected = bool((battery_byte >> 4) & 0x01)
    raw_level = battery_byte & 0x0F

    if cable_connected:
        if raw_level >= 11:
            return 100, False, True
        percent = min(99, max(0, (raw_level * 100) // 11))
        return percent, True, True

    percent = min(100, max(0, (raw_level * 100) // 8))
    return percent, False, False


class BatterySmoother:
    """Stabilizes coarse 10%-step DS4 battery readings against ADC boundary flicker."""

    def __init__(self, hold_seconds: float = 4.0, window_size: int = 45) -> None:
        self._hold_seconds = hold_seconds
        self._samples: Deque[int] = deque(maxlen=window_size)
        self._stable_pct: Optional[int] = None
        self._last_cable: Optional[bool] = None
        self._candidate_pct: Optional[int] = None
        self._candidate_since: float = 0.0

    def reset(self) -> None:
        self._samples.clear()
        self._stable_pct = None
        self._last_cable = None
        self._candidate_pct = None
        self._candidate_since = 0.0

    def update(
        self,
        raw_pct: Optional[int],
        is_charging: bool,
        cable_connected: bool,
        now: float,
    ) -> Optional[int]:
        if raw_pct is None:
            return None

        # Reset smoothing window when cable state changes so charging/unplugged updates immediately
        if self._last_cable is not None and cable_connected != self._last_cable:
            self._samples.clear()
            self._stable_pct = raw_pct
            self._candidate_pct = None
        self._last_cable = cable_connected

        self._samples.append(raw_pct)
        if self._stable_pct is None:
            self._stable_pct = raw_pct
            return self._stable_pct

        # Majority vote over recent packets filters single-packet spikes
        dominant_pct = Counter(self._samples).most_common(1)[0][0]
        if dominant_pct == self._stable_pct:
            self._candidate_pct = None
            return self._stable_pct

        # While charging, resist stepping down by 1 bucket from ADC ripple unless sustained longer
        required_hold = self._hold_seconds
        if is_charging and dominant_pct < self._stable_pct:
            required_hold = max(self._hold_seconds * 2.5, 10.0)

        if self._candidate_pct != dominant_pct:
            self._candidate_pct = dominant_pct
            self._candidate_since = now
            return self._stable_pct

        if (now - self._candidate_since) >= required_hold:
            self._stable_pct = dominant_pct
            self._candidate_pct = None

        return self._stable_pct


def parse_ds4_input_report(
    data: bytes | Iterable[int],
    is_bluetooth: bool = False,
    device_name: str = "EvoFox Play 2",
    vid: int = 0,
    pid: int = 0,
    device_path: str = "",
) -> ControllerState | None:
    """Parse a raw DS4 HID input report (USB 0x01 or Bluetooth 0x01/0x11).

    Handles:
    - USB Report ID 0x01 (64 bytes, payload starts at index 1, battery at payload[30])
    - BT minimal Report ID 0x01 (10 bytes, payload starts at index 1, no battery byte)
    - BT extended Report ID 0x11 (78 bytes, payload starts at index 3, battery at payload[30])
    """
    raw = bytes(data)
    if len(raw) < 10:
        return None

    report_id = raw[0]
    if report_id == 0x11:
        payload_offset = 3
        mode = ConnectionMode.BT_DS4
    elif report_id == 0x01:
        payload_offset = 1
        mode = ConnectionMode.BT_DS4 if is_bluetooth else ConnectionMode.USB_DS4
    else:
        return None

    if len(raw) < payload_offset + 9:
        return None

    p = raw[payload_offset:]

    left_x = _normalize_axis_u8(p[0])
    left_y = _normalize_axis_u8(p[1])
    right_x = _normalize_axis_u8(p[2])
    right_y = _normalize_axis_u8(p[3])

    hat = p[4] & 0x0F
    d_up, d_right, d_down, d_left = _DPAD_HAT_MAP.get(hat, (False, False, False, False))

    buttons = {b: False for b in ALL_BUTTONS}
    buttons["DPad_Up"] = d_up
    buttons["DPad_Right"] = d_right
    buttons["DPad_Down"] = d_down
    buttons["DPad_Left"] = d_left

    buttons["Square"] = bool(p[4] & 0x10)
    buttons["Cross"] = bool(p[4] & 0x20)
    buttons["Circle"] = bool(p[4] & 0x40)
    buttons["Triangle"] = bool(p[4] & 0x80)

    buttons["L1"] = bool(p[5] & 0x01)
    buttons["R1"] = bool(p[5] & 0x02)
    buttons["L2_Click"] = bool(p[5] & 0x04)
    buttons["R2_Click"] = bool(p[5] & 0x08)
    buttons["Share"] = bool(p[5] & 0x10)
    buttons["Options"] = bool(p[5] & 0x20)
    buttons["L3"] = bool(p[5] & 0x40)
    buttons["R3"] = bool(p[5] & 0x80)

    buttons["Home"] = bool(p[6] & 0x01)
    buttons["Touchpad"] = bool(p[6] & 0x02)

    l2_analog = round(p[7] / 255.0, 4)
    r2_analog = round(p[8] / 255.0, 4)

    battery_percent: int | None = None
    is_charging = False
    cable_connected = False
    battery_note = ""

    if len(p) > 29:
        bat_raw = p[29]
        battery_percent, is_charging, cable_connected = decode_ds4_battery(bat_raw)
        if cable_connected and is_charging:
            battery_note = f"Charging via USB-C (raw 0x{bat_raw:02X})"
        elif cable_connected and not is_charging:
            battery_note = f"Fully Charged — Plugged In (raw 0x{bat_raw:02X})"
        else:
            est_hours = round((battery_percent / 100.0) * 10.0, 1)
            battery_note = f"On Battery (~{est_hours}h est. remaining | raw 0x{bat_raw:02X})"
    else:
        battery_note = "Minimal BT report (0x01) - requesting extended battery stream"

    return ControllerState(
        connected=True,
        mode=mode,
        device_name=device_name,
        device_path=device_path,
        vid=vid,
        pid=pid,
        left_x=left_x,
        left_y=left_y,
        right_x=right_x,
        right_y=right_y,
        l2_analog=l2_analog,
        r2_analog=r2_analog,
        buttons=buttons,
        battery_percent=battery_percent,
        is_charging=is_charging,
        cable_connected=cable_connected,
        battery_note=battery_note,
        raw_report_id=report_id,
    )


def compute_bt_crc32(report_without_crc: bytes) -> int:
    """Compute IEEE CRC32 for DS4 Bluetooth output reports, seeded with 0xA2 header."""
    return binascii.crc32(b"\xA2" + report_without_crc) & 0xFFFFFFFF


def build_usb_output_report(
    red: int,
    green: int,
    blue: int,
    rumble_small: int = 0,
    rumble_large: int = 0,
    flash_on: int = 0,
    flash_off: int = 0,
) -> bytes:
    """Build a 32-byte DS4 USB HID output report (Report ID 0x05)."""
    buf = bytearray(32)
    buf[0] = 0x05
    buf[1] = 0x07  # Enable rumble (0x01) + LED color (0x02) + LED blink (0x04)
    buf[2] = 0x04
    buf[3] = 0x00
    buf[4] = max(0, min(255, int(rumble_small)))
    buf[5] = max(0, min(255, int(rumble_large)))
    buf[6] = max(0, min(255, int(red)))
    buf[7] = max(0, min(255, int(green)))
    buf[8] = max(0, min(255, int(blue)))
    buf[9] = max(0, min(255, int(flash_on)))
    buf[10] = max(0, min(255, int(flash_off)))
    return bytes(buf)


def build_bt_output_report(
    red: int,
    green: int,
    blue: int,
    rumble_small: int = 0,
    rumble_large: int = 0,
    flash_on: int = 0,
    flash_off: int = 0,
) -> bytes:
    """Build a 78-byte DS4 Bluetooth HID output report (Report ID 0x11) with CRC32."""
    buf = bytearray(78)
    buf[0] = 0x11
    buf[1] = 0xC0  # DS4_OUTPUT_HWCTL_HID (0x80) | DS4_OUTPUT_HWCTL_CRC32 (0x40)
    buf[2] = 0x00
    buf[3] = 0x07  # Enable rumble (0x01) + LED color (0x02) + LED blink (0x04)
    buf[4] = 0x00
    buf[5] = 0x00
    buf[6] = max(0, min(255, int(rumble_small)))
    buf[7] = max(0, min(255, int(rumble_large)))
    buf[8] = max(0, min(255, int(red)))
    buf[9] = max(0, min(255, int(green)))
    buf[10] = max(0, min(255, int(blue)))
    buf[11] = max(0, min(255, int(flash_on)))
    buf[12] = max(0, min(255, int(flash_off)))

    crc = compute_bt_crc32(bytes(buf[:74]))
    buf[74:78] = crc.to_bytes(4, byteorder="little")
    return bytes(buf)


def compute_lightbar_rgb(
    config: LightBarConfig,
    elapsed_sec: float,
    state: ControllerState | None = None,
) -> Tuple[int, int, int]:
    """Compute effective RGB color for the selected LightBarConfig mode and animation time."""
    brightness = max(0.0, min(1.0, config.brightness))
    mode = config.mode

    if mode == LightBarMode.OFF.value:
        return (0, 0, 0)

    # Optional low-battery / charging override
    if state and state.connected and state.battery_percent is not None:
        if config.low_battery_flash and not state.is_charging and state.battery_percent <= 15:
            pulse = 1.0 if (int(elapsed_sec * 3) % 2 == 0) else 0.1
            return (int(255 * pulse * brightness), int(25 * pulse * brightness), 0)
        if config.charging_pulse and state.is_charging:
            wave = 0.25 + 0.75 * (0.5 * (1.0 + math.sin(elapsed_sec * 2.4)))
            return (int(255 * wave * brightness), int(145 * wave * brightness), 0)

    if mode == LightBarMode.STATIC.value:
        r, g, b = config.red, config.green, config.blue
    elif mode == LightBarMode.BREATHING.value:
        wave = 0.12 + 0.88 * (0.5 * (1.0 + math.sin(elapsed_sec * config.speed * 2.2)))
        r = config.red * wave
        g = config.green * wave
        b = config.blue * wave
    elif mode == LightBarMode.RAINBOW.value:
        hue = (elapsed_sec * 0.18 * config.speed) % 1.0
        rf, gf, bf = colorsys.hsv_to_rgb(hue, 1.0, 1.0)
        r, g, b = rf * 255.0, gf * 255.0, bf * 255.0
    elif mode == LightBarMode.BATTERY.value:
        pct = state.battery_percent if (state and state.battery_percent is not None) else 100
        if pct >= 60:
            r, g, b = 30, 230, 90
        elif pct >= 25:
            r, g, b = 255, 180, 0
        else:
            r, g, b = 255, 45, 45
    elif mode == LightBarMode.REACTIVE.value:
        any_pressed = bool(state and any(state.buttons.values()))
        if any_pressed:
            r, g, b = 255, 255, 255
        else:
            r, g, b = config.red * 0.35, config.green * 0.35, config.blue * 0.35
    else:
        r, g, b = config.red, config.green, config.blue

    return (
        max(0, min(255, int(r * brightness))),
        max(0, min(255, int(g * brightness))),
        max(0, min(255, int(b * brightness))),
    )
