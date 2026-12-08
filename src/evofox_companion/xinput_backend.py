"""Win32 XInput fallback backend for EvoFox Play 2 in USB XInput mode."""

from __future__ import annotations

import ctypes
from ctypes import POINTER, Structure, byref, c_ubyte, c_uint, c_ushort, c_short
from typing import List, Optional

from .models import ALL_BUTTONS, ConnectionMode, ControllerState

# XInput button masks
_XINPUT_GAMEPAD_DPAD_UP = 0x0001
_XINPUT_GAMEPAD_DPAD_DOWN = 0x0002
_XINPUT_GAMEPAD_DPAD_LEFT = 0x0004
_XINPUT_GAMEPAD_DPAD_RIGHT = 0x0008
_XINPUT_GAMEPAD_START = 0x0010
_XINPUT_GAMEPAD_BACK = 0x0020
_XINPUT_GAMEPAD_LEFT_THUMB = 0x0040
_XINPUT_GAMEPAD_RIGHT_THUMB = 0x0080
_XINPUT_GAMEPAD_LEFT_SHOULDER = 0x0100
_XINPUT_GAMEPAD_RIGHT_SHOULDER = 0x0200
_XINPUT_GAMEPAD_A = 0x1000
_XINPUT_GAMEPAD_B = 0x2000
_XINPUT_GAMEPAD_X = 0x4000
_XINPUT_GAMEPAD_Y = 0x8000

_BATTERY_DEVTYPE_GAMEPAD = 0x00
_BATTERY_TYPE_WIRED = 0x01
_BATTERY_TYPE_ALKALINE = 0x02
_BATTERY_TYPE_NIMH = 0x03
_BATTERY_TYPE_UNKNOWN = 0xFF

_BATTERY_LEVEL_MAP = {
    0x00: 5,    # EMPTY
    0x01: 30,   # LOW
    0x02: 65,   # MEDIUM
    0x03: 100,  # FULL
}


class _XINPUT_GAMEPAD(Structure):
    _fields_ = [
        ("wButtons", c_ushort),
        ("bLeftTrigger", c_ubyte),
        ("bRightTrigger", c_ubyte),
        ("sThumbLX", c_short),
        ("sThumbLY", c_short),
        ("sThumbRX", c_short),
        ("sThumbRY", c_short),
    ]


class _XINPUT_STATE(Structure):
    _fields_ = [
        ("dwPacketNumber", c_uint),
        ("Gamepad", _XINPUT_GAMEPAD),
    ]


class _XINPUT_BATTERY_INFORMATION(Structure):
    _fields_ = [
        ("BatteryType", c_ubyte),
        ("BatteryLevel", c_ubyte),
    ]


def _load_xinput_dll():
    for dll_name in ("xinput1_4.dll", "xinput1_3.dll", "xinput9_1_0.dll"):
        try:
            return ctypes.WinDLL(dll_name)
        except OSError:
            continue
    return None


class XInputReader:
    """Reads controller state and battery info via Windows XInput DLLs."""

    def __init__(self) -> None:
        self._dll = _load_xinput_dll()
        self._has_battery_api = False
        if self._dll is not None:
            self._dll.XInputGetState.argtypes = [c_uint, POINTER(_XINPUT_STATE)]
            self._dll.XInputGetState.restype = c_uint
            if hasattr(self._dll, "XInputGetBatteryInformation"):
                self._dll.XInputGetBatteryInformation.argtypes = [
                    c_uint,
                    c_ubyte,
                    POINTER(_XINPUT_BATTERY_INFORMATION),
                ]
                self._dll.XInputGetBatteryInformation.restype = c_uint
                self._has_battery_api = True

    @property
    def available(self) -> bool:
        return self._dll is not None

    def connected_slots(self) -> List[int]:
        if self._dll is None:
            return []
        slots: List[int] = []
        state = _XINPUT_STATE()
        for idx in range(4):
            if self._dll.XInputGetState(idx, byref(state)) == 0:
                slots.append(idx)
        return slots

    def read_slot(self, slot: int = 0) -> Optional[ControllerState]:
        if self._dll is None:
            return None
        raw = _XINPUT_STATE()
        res = self._dll.XInputGetState(slot, byref(raw))
        if res != 0:
            return None

        gp = raw.Gamepad
        w = gp.wButtons
        buttons = {b: False for b in ALL_BUTTONS}
        buttons["DPad_Up"] = bool(w & _XINPUT_GAMEPAD_DPAD_UP)
        buttons["DPad_Down"] = bool(w & _XINPUT_GAMEPAD_DPAD_DOWN)
        buttons["DPad_Left"] = bool(w & _XINPUT_GAMEPAD_DPAD_LEFT)
        buttons["DPad_Right"] = bool(w & _XINPUT_GAMEPAD_DPAD_RIGHT)
        buttons["Options"] = bool(w & _XINPUT_GAMEPAD_START)
        buttons["Share"] = bool(w & _XINPUT_GAMEPAD_BACK)
        buttons["L3"] = bool(w & _XINPUT_GAMEPAD_LEFT_THUMB)
        buttons["R3"] = bool(w & _XINPUT_GAMEPAD_RIGHT_THUMB)
        buttons["L1"] = bool(w & _XINPUT_GAMEPAD_LEFT_SHOULDER)
        buttons["R1"] = bool(w & _XINPUT_GAMEPAD_RIGHT_SHOULDER)
        buttons["Cross"] = bool(w & _XINPUT_GAMEPAD_A)
        buttons["Circle"] = bool(w & _XINPUT_GAMEPAD_B)
        buttons["Square"] = bool(w & _XINPUT_GAMEPAD_X)
        buttons["Triangle"] = bool(w & _XINPUT_GAMEPAD_Y)

        l2 = round(gp.bLeftTrigger / 255.0, 4)
        r2 = round(gp.bRightTrigger / 255.0, 4)
        buttons["L2_Click"] = l2 > 0.5
        buttons["R2_Click"] = r2 > 0.5

        # Normalize XInput signed 16-bit thumbsticks; invert Y to match raw DS4 convention (-1 = Up)
        lx = max(-1.0, gp.sThumbLX / 32767.0) if gp.sThumbLX >= 0 else max(-1.0, gp.sThumbLX / 32768.0)
        ly = -(max(-1.0, gp.sThumbLY / 32767.0) if gp.sThumbLY >= 0 else max(-1.0, gp.sThumbLY / 32768.0))
        rx = max(-1.0, gp.sThumbRX / 32767.0) if gp.sThumbRX >= 0 else max(-1.0, gp.sThumbRX / 32768.0)
        ry = -(max(-1.0, gp.sThumbRY / 32767.0) if gp.sThumbRY >= 0 else max(-1.0, gp.sThumbRY / 32768.0))

        battery_pct: int | None = None
        is_charging = False
        cable_connected = True
        battery_note = "USB Wired (XInput mode — switch to Bluetooth/DS4 mode for exact % & Light Bar)"

        if self._has_battery_api:
            bat = _XINPUT_BATTERY_INFORMATION()
            if self._dll.XInputGetBatteryInformation(slot, _BATTERY_DEVTYPE_GAMEPAD, byref(bat)) == 0:
                if bat.BatteryType == _BATTERY_TYPE_WIRED:
                    battery_pct = _BATTERY_LEVEL_MAP.get(bat.BatteryLevel)
                    battery_note = "USB Wired (XInput — LED/Charging managed by controller hardware)"
                elif bat.BatteryType in (_BATTERY_TYPE_ALKALINE, _BATTERY_TYPE_NIMH):
                    battery_pct = _BATTERY_LEVEL_MAP.get(bat.BatteryLevel)
                    cable_connected = False
                    battery_note = "Wireless XInput battery estimate"

        return ControllerState(
            connected=True,
            mode=ConnectionMode.USB_XINPUT,
            device_name=f"XInput Controller (Slot {slot + 1})",
            device_path=f"xinput://{slot}",
            left_x=lx,
            left_y=ly,
            right_x=rx,
            right_y=ry,
            l2_analog=l2,
            r2_analog=r2,
            buttons=buttons,
            battery_percent=battery_pct,
            is_charging=is_charging,
            cable_connected=cable_connected,
            battery_note=battery_note,
            packet_count=raw.dwPacketNumber,
        )
