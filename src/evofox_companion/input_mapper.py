"""Gamepad layout remapping, stick/trigger curves, ViGEmBus output, and Win32 SendInput."""

from __future__ import annotations

import ctypes
import math
import os
import subprocess
from ctypes import Structure, Union, byref, c_int, c_long, c_uint, c_ulong, c_ushort, sizeof
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

from .models import (
    ALL_BUTTONS,
    ControllerState,
    GamepadProfile,
    StickSettings,
    TriggerSettings,
    VirtualOutputMode,
)

# ---------------------------------------------------------------------------
# Pure signal processing (unit-testable, OS-independent)
# ---------------------------------------------------------------------------


def apply_stick_curve(x: float, y: float, settings: StickSettings) -> Tuple[float, float]:
    """Apply radial deadzone, sensitivity scaling, and Y-axis inversion."""
    dz = max(0.0, min(0.45, settings.deadzone))
    sens = max(0.5, min(2.0, settings.sensitivity))

    mag = math.hypot(x, y)
    if mag <= dz or mag == 0.0:
        return (0.0, 0.0)

    # Rescale magnitude smoothly from [dz, 1.0] -> [0.0, 1.0]
    norm_mag = min(1.0, (mag - dz) / max(1e-6, 1.0 - dz))
    scaled_mag = min(1.0, norm_mag * sens)

    ux = x / mag
    uy = y / mag
    out_x = max(-1.0, min(1.0, ux * scaled_mag))
    out_y = max(-1.0, min(1.0, uy * scaled_mag))
    if settings.invert_y:
        out_y = -out_y
    return (out_x, out_y)


def apply_trigger_curve(val: float, settings: TriggerSettings) -> float:
    """Apply trigger deadzone and optional hair-trigger snap."""
    v = max(0.0, min(1.0, val))
    dz = max(0.0, min(0.45, settings.deadzone))
    if v <= dz:
        return 0.0
    rescaled = (v - dz) / max(1e-6, 1.0 - dz)
    if settings.hair_trigger and rescaled >= settings.hair_threshold:
        return 1.0
    return min(1.0, rescaled)


def remap_buttons(state: ControllerState, profile: GamepadProfile) -> Dict[str, bool]:
    """Compute remapped target button dictionary from physical ControllerState."""
    out = {b: False for b in ALL_BUTTONS}
    for src_btn, is_pressed in state.buttons.items():
        if not is_pressed:
            continue
        target_btn = profile.button_remaps.get(src_btn, src_btn)
        if target_btn and target_btn != "Disabled" and target_btn in out:
            out[target_btn] = True

    if profile.swap_l1_l2:
        out["L1"], out["L2_Click"] = out["L2_Click"], out["L1"]
    if profile.swap_r1_r2:
        out["R1"], out["R2_Click"] = out["R2_Click"], out["R1"]

    return out


# ---------------------------------------------------------------------------
# Win32 SendInput keyboard & mouse injection (no external driver needed)
# ---------------------------------------------------------------------------

VK_CODE_MAP: Dict[str, int] = {
    "None": 0,
    "Space": 0x20,
    "Enter": 0x0D,
    "Esc": 0x1B,
    "Tab": 0x09,
    "Shift": 0x10,
    "Ctrl": 0x11,
    "Alt": 0x12,
    "Backspace": 0x08,
    "Up": 0x26,
    "Down": 0x28,
    "Left": 0x25,
    "Right": 0x27,
    "W": 0x57,
    "A": 0x41,
    "S": 0x53,
    "D": 0x44,
    "Q": 0x51,
    "E": 0x45,
    "R": 0x52,
    "F": 0x46,
    "G": 0x47,
    "C": 0x43,
    "V": 0x56,
    "X": 0x58,
    "Z": 0x5A,
    "1": 0x31,
    "2": 0x32,
    "3": 0x33,
    "4": 0x34,
    "F1": 0x70,
    "F5": 0x74,
    "F11": 0x7A,
    "F12": 0x7B,
    "PrintScreen": 0x2C,
    "VolumeUp": 0xAF,
    "VolumeDown": 0xAE,
    "MediaPlayPause": 0xB3,
    "Mouse_Left": -1,
    "Mouse_Right": -2,
    "Mouse_Middle": -3,
}

AVAILABLE_KB_MOUSE_ACTIONS = list(VK_CODE_MAP.keys())

_INPUT_MOUSE = 0
_INPUT_KEYBOARD = 1
_KEYEVENTF_KEYUP = 0x0002
_MOUSEEVENTF_MOVE = 0x0001
_MOUSEEVENTF_LEFTDOWN = 0x0002
_MOUSEEVENTF_LEFTUP = 0x0004
_MOUSEEVENTF_RIGHTDOWN = 0x0008
_MOUSEEVENTF_RIGHTUP = 0x0010
_MOUSEEVENTF_MIDDLEDOWN = 0x0020
_MOUSEEVENTF_MIDDLEUP = 0x0040


class _MOUSEINPUT(Structure):
    _fields_ = [
        ("dx", c_long),
        ("dy", c_long),
        ("mouseData", c_uint),
        ("dwFlags", c_uint),
        ("time", c_uint),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _KEYBDINPUT(Structure):
    _fields_ = [
        ("wVk", c_ushort),
        ("wScan", c_ushort),
        ("dwFlags", c_uint),
        ("time", c_uint),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _INPUT_UNION(Union):
    _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT)]


class _INPUT(Structure):
    _fields_ = [("type", c_uint), ("union", _INPUT_UNION)]


def _send_key_or_mouse(action_name: str, pressed: bool) -> None:
    code = VK_CODE_MAP.get(action_name, 0)
    if code == 0:
        return
    if code < 0:
        if code == -1:
            flags = _MOUSEEVENTF_LEFTDOWN if pressed else _MOUSEEVENTF_LEFTUP
        elif code == -2:
            flags = _MOUSEEVENTF_RIGHTDOWN if pressed else _MOUSEEVENTF_RIGHTUP
        else:
            flags = _MOUSEEVENTF_MIDDLEDOWN if pressed else _MOUSEEVENTF_MIDDLEUP
        inp = _INPUT(type=_INPUT_MOUSE, union=_INPUT_UNION(mi=_MOUSEINPUT(dwFlags=flags)))
    else:
        flags = 0 if pressed else _KEYEVENTF_KEYUP
        inp = _INPUT(type=_INPUT_KEYBOARD, union=_INPUT_UNION(ki=_KEYBDINPUT(wVk=code, dwFlags=flags)))
    ctypes.windll.user32.SendInput(1, byref(inp), sizeof(_INPUT))


def _move_mouse_relative(dx: int, dy: int) -> None:
    if dx == 0 and dy == 0:
        return
    inp = _INPUT(
        type=_INPUT_MOUSE,
        union=_INPUT_UNION(mi=_MOUSEINPUT(dx=dx, dy=dy, dwFlags=_MOUSEEVENTF_MOVE)),
    )
    ctypes.windll.user32.SendInput(1, byref(inp), sizeof(_INPUT))


# ---------------------------------------------------------------------------
# ViGEmBus driver availability & MSI locator
# ---------------------------------------------------------------------------


def find_vigembus_msi() -> Optional[Path]:
    """Locate ViGEmBusSetup_x64.msi bundled with vgamepad (works in PyInstaller & venv)."""
    import sys

    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        frozen_msi = Path(meipass) / "vgamepad" / "win" / "vigem" / "install" / "x64" / "ViGEmBusSetup_x64.msi"
        if frozen_msi.exists():
            return frozen_msi

    try:
        import importlib.util

        spec = importlib.util.find_spec("vgamepad")
        if spec and spec.origin:
            base = Path(spec.origin).parent / "win" / "vigem" / "install" / "x64" / "ViGEmBusSetup_x64.msi"
            if base.exists():
                return base
    except Exception:
        pass
    return None


def launch_vigembus_installer() -> Tuple[bool, str]:
    """Launch the bundled ViGEmBusSetup_x64.msi installer with Windows UAC prompt."""
    msi = find_vigembus_msi()
    if msi is None:
        return False, "Bundled ViGEmBus installer not found. Download from github.com/nefarius/ViGEmBus/releases."
    try:
        os.startfile(str(msi))
        return True, f"Launched {msi.name}. Complete the wizard, then click Reconnect ViGEm."
    except Exception as exc:
        try:
            subprocess.Popen(["msiexec", "/i", str(msi)])
            return True, f"Launched {msi.name}."
        except Exception as exc2:
            return False, f"Failed to launch installer: {exc} / {exc2}"


# ---------------------------------------------------------------------------
# Live Output Engine
# ---------------------------------------------------------------------------


class OutputMapper:
    """Applies GamepadProfile to Virtual ViGEm devices and Win32 Keyboard/Mouse."""

    def __init__(self, on_rumble: Optional[Callable[[int, int], None]] = None) -> None:
        self._on_rumble = on_rumble
        self._vg_module: Any = None
        self._virtual_dev: Any = None
        self._current_mode: str = VirtualOutputMode.MONITOR_ONLY.value
        self._vigem_error: str = ""
        self._prev_kb_states: Dict[str, bool] = {}

    @property
    def vigem_available(self) -> bool:
        return self._vigem_error == "" and self._vg_module is not None

    @property
    def vigem_status_text(self) -> str:
        if self._vg_module is not None and not self._vigem_error:
            return "ViGEmBus Ready"
        if self._vigem_error:
            return f"ViGEmBus Unavailable ({self._vigem_error})"
        return "ViGEmBus Not Initialized"

    def ensure_vigem_loaded(self) -> bool:
        if self._vg_module is not None:
            return True
        try:
            import vgamepad as vg  # Lazy import because VBus() runs at import time

            self._vg_module = vg
            self._vigem_error = ""
            return True
        except Exception as exc:
            self._vg_module = None
            self._vigem_error = str(exc)
            return False

    def reset_vigem_retry(self) -> bool:
        """Retry loading vgamepad after user installs ViGEmBus driver."""
        import sys

        for mod_name in list(sys.modules):
            if mod_name == "vgamepad" or mod_name.startswith("vgamepad."):
                del sys.modules[mod_name]
        self._vg_module = None
        self._vigem_error = ""
        return self.ensure_vigem_loaded()

    def _ensure_virtual_device(self, output_mode: str) -> None:
        if output_mode in (VirtualOutputMode.MONITOR_ONLY.value, VirtualOutputMode.KB_MOUSE_ONLY.value):
            self.release_virtual_device()
            self._current_mode = output_mode
            return

        if output_mode == self._current_mode and self._virtual_dev is not None:
            return

        self.release_virtual_device()
        self._current_mode = output_mode

        if not self.ensure_vigem_loaded():
            return

        vg = self._vg_module
        try:
            if output_mode == VirtualOutputMode.XBOX360.value:
                dev = vg.VX360Gamepad()
                if self._on_rumble:
                    def _x360_cb(client, target, large_motor, small_motor, led_num, user_data):
                        self._on_rumble(large_motor, small_motor)
                    dev.register_notification(_x360_cb)
                self._virtual_dev = dev
            elif output_mode == VirtualOutputMode.DS4.value:
                dev = vg.VDS4Gamepad()
                if self._on_rumble:
                    def _ds4_cb(client, target, large_motor, small_motor, lightbar, user_data):
                        self._on_rumble(large_motor, small_motor)
                    dev.register_notification(_ds4_cb)
                self._virtual_dev = dev
        except Exception as exc:
            self._vigem_error = str(exc)
            self._virtual_dev = None

    def release_virtual_device(self) -> None:
        if self._virtual_dev is not None:
            try:
                self._virtual_dev.reset()
                self._virtual_dev.update()
            except Exception:
                pass
            self._virtual_dev = None

        # Release any held keyboard/mouse bindings
        for btn, was_down in list(self._prev_kb_states.items()):
            if was_down:
                _send_key_or_mouse(btn, False)
        self._prev_kb_states.clear()

    def apply(self, state: ControllerState, profile: GamepadProfile) -> None:
        if not state.connected or profile.output_mode == VirtualOutputMode.MONITOR_ONLY.value:
            self.release_virtual_device()
            return

        # 1. Process sticks and triggers
        lx_raw, ly_raw = (state.right_x, state.right_y) if profile.left_stick.swap_sticks else (state.left_x, state.left_y)
        rx_raw, ry_raw = (state.left_x, state.left_y) if profile.left_stick.swap_sticks else (state.right_x, state.right_y)

        lx, ly = apply_stick_curve(lx_raw, ly_raw, profile.left_stick)
        rx, ry = apply_stick_curve(rx_raw, ry_raw, profile.right_stick)

        l2 = apply_trigger_curve(state.l2_analog, profile.left_trigger)
        r2 = apply_trigger_curve(state.r2_analog, profile.right_trigger)
        if profile.swap_l1_l2:
            l2 = 1.0 if state.buttons.get("L1") else 0.0
        if profile.swap_r1_r2:
            r2 = 1.0 if state.buttons.get("R1") else 0.0

        remapped = remap_buttons(state, profile)

        # 2. Keyboard & Mouse bindings (works in KB_MOUSE_ONLY and hybrid with Xbox360/DS4)
        for src_btn, action_name in profile.kb_mouse_bindings.items():
            if not action_name or action_name == "None":
                continue
            is_down = bool(state.buttons.get(src_btn, False))
            was_down = self._prev_kb_states.get(action_name, False)
            if is_down != was_down:
                _send_key_or_mouse(action_name, is_down)
                self._prev_kb_states[action_name] = is_down

        if profile.right_stick_mouse and (abs(rx) > 0.01 or abs(ry) > 0.01):
            dx = int(round(rx * profile.mouse_sensitivity))
            dy = int(round(ry * profile.mouse_sensitivity))
            _move_mouse_relative(dx, dy)

        if profile.output_mode == VirtualOutputMode.KB_MOUSE_ONLY.value:
            self.release_virtual_device()
            return

        # 3. Virtual ViGEmBus output
        self._ensure_virtual_device(profile.output_mode)
        if self._virtual_dev is None or self._vg_module is None:
            return

        vg = self._vg_module
        dev = self._virtual_dev
        dev.reset()

        if profile.output_mode == VirtualOutputMode.XBOX360.value:
            xusb_map = {
                "Cross": vg.XUSB_BUTTON.XUSB_GAMEPAD_A,
                "Circle": vg.XUSB_BUTTON.XUSB_GAMEPAD_B,
                "Square": vg.XUSB_BUTTON.XUSB_GAMEPAD_X,
                "Triangle": vg.XUSB_BUTTON.XUSB_GAMEPAD_Y,
                "L1": vg.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_SHOULDER,
                "R1": vg.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_SHOULDER,
                "Share": vg.XUSB_BUTTON.XUSB_GAMEPAD_BACK,
                "Options": vg.XUSB_BUTTON.XUSB_GAMEPAD_START,
                "L3": vg.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_THUMB,
                "R3": vg.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_THUMB,
                "Home": vg.XUSB_BUTTON.XUSB_GAMEPAD_GUIDE,
                "DPad_Up": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_UP,
                "DPad_Down": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_DOWN,
                "DPad_Left": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_LEFT,
                "DPad_Right": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_RIGHT,
            }
            for btn, pressed in remapped.items():
                if pressed and btn in xusb_map:
                    dev.press_button(xusb_map[btn])
            dev.left_trigger_float(l2)
            dev.right_trigger_float(r2)
            # XInput Y axis is +1.0 = Up, -1.0 = Down
            dev.left_joystick_float(lx, -ly)
            dev.right_joystick_float(rx, -ry)
            dev.update()

        elif profile.output_mode == VirtualOutputMode.DS4.value:
            ds4_map = {
                "Cross": vg.DS4_BUTTONS.DS4_BUTTON_CROSS,
                "Circle": vg.DS4_BUTTONS.DS4_BUTTON_CIRCLE,
                "Square": vg.DS4_BUTTONS.DS4_BUTTON_SQUARE,
                "Triangle": vg.DS4_BUTTONS.DS4_BUTTON_TRIANGLE,
                "L1": vg.DS4_BUTTONS.DS4_BUTTON_SHOULDER_LEFT,
                "R1": vg.DS4_BUTTONS.DS4_BUTTON_SHOULDER_RIGHT,
                "L2_Click": vg.DS4_BUTTONS.DS4_BUTTON_TRIGGER_LEFT,
                "R2_Click": vg.DS4_BUTTONS.DS4_BUTTON_TRIGGER_RIGHT,
                "Share": vg.DS4_BUTTONS.DS4_BUTTON_SHARE,
                "Options": vg.DS4_BUTTONS.DS4_BUTTON_OPTIONS,
                "L3": vg.DS4_BUTTONS.DS4_BUTTON_THUMB_LEFT,
                "R3": vg.DS4_BUTTONS.DS4_BUTTON_THUMB_RIGHT,
            }
            for btn, pressed in remapped.items():
                if pressed and btn in ds4_map:
                    dev.press_button(ds4_map[btn])

            if remapped.get("Home"):
                dev.press_special_button(vg.DS4_SPECIAL_BUTTONS.DS4_SPECIAL_BUTTON_PS)
            if remapped.get("Touchpad"):
                dev.press_special_button(vg.DS4_SPECIAL_BUTTONS.DS4_SPECIAL_BUTTON_TOUCHPAD)

            dpad_dir = _resolve_ds4_dpad(
                vg.DS4_DPAD_DIRECTIONS,
                remapped.get("DPad_Up", False),
                remapped.get("DPad_Right", False),
                remapped.get("DPad_Down", False),
                remapped.get("DPad_Left", False),
            )
            dev.directional_pad(dpad_dir)
            dev.left_trigger_float(l2)
            dev.right_trigger_float(r2)
            dev.left_joystick_float(lx, ly)
            dev.right_joystick_float(rx, ry)
            dev.update()


def _resolve_ds4_dpad(enum_cls: Any, up: bool, right: bool, down: bool, left: bool) -> Any:
    if up and right:
        return enum_cls.DS4_BUTTON_DPAD_NORTHEAST
    if right and down:
        return enum_cls.DS4_BUTTON_DPAD_SOUTHEAST
    if down and left:
        return enum_cls.DS4_BUTTON_DPAD_SOUTHWEST
    if left and up:
        return enum_cls.DS4_BUTTON_DPAD_NORTHWEST
    if up:
        return enum_cls.DS4_BUTTON_DPAD_NORTH
    if right:
        return enum_cls.DS4_BUTTON_DPAD_EAST
    if down:
        return enum_cls.DS4_BUTTON_DPAD_SOUTH
    if left:
        return enum_cls.DS4_BUTTON_DPAD_WEST
    return enum_cls.DS4_BUTTON_DPAD_NONE
