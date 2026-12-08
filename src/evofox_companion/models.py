"""Core data models, button constants, and profile schemas."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Dict, Tuple


class ConnectionMode(str, Enum):
    DISCONNECTED = "Disconnected"
    BT_DS4 = "Bluetooth (DS4)"
    USB_DS4 = "USB Wired (DS4)"
    USB_XINPUT = "USB Wired (XInput)"
    GENERIC_HID = "Generic HID"


class LightBarMode(str, Enum):
    STATIC = "Static"
    BREATHING = "Breathing"
    RAINBOW = "Rainbow"
    BATTERY = "Battery Indicator"
    REACTIVE = "Button Reactive"
    OFF = "Off"


class VirtualOutputMode(str, Enum):
    XBOX360 = "Virtual Xbox 360 (ViGEm)"
    DS4 = "Virtual DualShock 4 (ViGEm)"
    KB_MOUSE_ONLY = "Keyboard & Mouse Only"
    MONITOR_ONLY = "Monitor Only (No Remap)"


# Canonical EvoFox Play 2 / DS4 button identifiers
ALL_BUTTONS: Tuple[str, ...] = (
    "Cross",
    "Circle",
    "Square",
    "Triangle",
    "L1",
    "R1",
    "L2_Click",
    "R2_Click",
    "Share",
    "Options",
    "L3",
    "R3",
    "Home",
    "Touchpad",
    "DPad_Up",
    "DPad_Down",
    "DPad_Left",
    "DPad_Right",
)

BUTTON_LABELS: Dict[str, str] = {
    "Cross": "Cross (X / A)",
    "Circle": "Circle (O / B)",
    "Square": "Square ([] / X)",
    "Triangle": "Triangle (/\\ / Y)",
    "L1": "L1 (LB)",
    "R1": "R1 (RB)",
    "L2_Click": "L2 (LT Digital)",
    "R2_Click": "R2 (RT Digital)",
    "Share": "Share (Back / View)",
    "Options": "Options (Start / Menu)",
    "L3": "L3 (Left Stick Click)",
    "R3": "R3 (Right Stick Click)",
    "Home": "Home / PS Button",
    "Touchpad": "Touchpad Click",
    "DPad_Up": "D-Pad Up",
    "DPad_Down": "D-Pad Down",
    "DPad_Left": "D-Pad Left",
    "DPad_Right": "D-Pad Right",
}

DEFAULT_BUTTON_REMAPS: Dict[str, str] = {btn: btn for btn in ALL_BUTTONS}


@dataclass
class ControllerState:
    """Normalized live snapshot of the connected EvoFox Play 2 controller."""

    connected: bool = False
    mode: ConnectionMode = ConnectionMode.DISCONNECTED
    device_name: str = "No Controller Detected"
    device_path: str = ""
    vid: int = 0
    pid: int = 0

    # Normalized sticks in [-1.0, 1.0]; Y: -1.0 = Up, +1.0 = Down (raw HID convention)
    left_x: float = 0.0
    left_y: float = 0.0
    right_x: float = 0.0
    right_y: float = 0.0

    # Normalized triggers in [0.0, 1.0]
    l2_analog: float = 0.0
    r2_analog: float = 0.0

    # Digital button states keyed by ALL_BUTTONS names
    buttons: Dict[str, bool] = field(default_factory=lambda: {b: False for b in ALL_BUTTONS})

    # Battery & charging telemetry
    battery_percent: int | None = None
    is_charging: bool = False
    cable_connected: bool = False
    battery_note: str = ""
    raw_report_id: int = 0
    packet_count: int = 0


@dataclass
class LightBarConfig:
    """Light bar RGB & animation configuration."""

    mode: str = LightBarMode.STATIC.value
    red: int = 0
    green: int = 168
    blue: int = 255
    brightness: float = 1.0  # 0.0 to 1.0
    speed: float = 1.0  # 0.2 to 3.0
    low_battery_flash: bool = False
    charging_pulse: bool = False


@dataclass
class StickSettings:
    """Analog stick calibration and response curve."""

    deadzone: float = 0.08  # 0.0 to 0.45
    sensitivity: float = 1.0  # 0.5 to 2.0
    invert_y: bool = False
    swap_sticks: bool = False


@dataclass
class TriggerSettings:
    """Analog trigger deadzone and hair-trigger settings."""

    deadzone: float = 0.03
    hair_trigger: bool = False
    hair_threshold: float = 0.25


@dataclass
class GamepadProfile:
    """Complete user profile for layout, sensitivity, KB/M bindings, and light bar."""

    name: str = "Default (Xbox 360 Mode)"
    output_mode: str = VirtualOutputMode.XBOX360.value
    button_remaps: Dict[str, str] = field(default_factory=lambda: dict(DEFAULT_BUTTON_REMAPS))
    kb_mouse_bindings: Dict[str, str] = field(default_factory=dict)
    right_stick_mouse: bool = False
    mouse_sensitivity: float = 14.0
    swap_l1_l2: bool = False
    swap_r1_r2: bool = False
    left_stick: StickSettings = field(default_factory=StickSettings)
    right_stick: StickSettings = field(default_factory=StickSettings)
    left_trigger: TriggerSettings = field(default_factory=TriggerSettings)
    right_trigger: TriggerSettings = field(default_factory=TriggerSettings)
    lightbar: LightBarConfig = field(default_factory=LightBarConfig)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "GamepadProfile":
        remaps = dict(DEFAULT_BUTTON_REMAPS)
        remaps.update(data.get("button_remaps", {}))
        return cls(
            name=data.get("name", "Custom Profile"),
            output_mode=data.get("output_mode", VirtualOutputMode.XBOX360.value),
            button_remaps=remaps,
            kb_mouse_bindings=dict(data.get("kb_mouse_bindings", {})),
            right_stick_mouse=bool(data.get("right_stick_mouse", False)),
            mouse_sensitivity=float(data.get("mouse_sensitivity", 14.0)),
            swap_l1_l2=bool(data.get("swap_l1_l2", False)),
            swap_r1_r2=bool(data.get("swap_r1_r2", False)),
            left_stick=StickSettings(**data.get("left_stick", {})),
            right_stick=StickSettings(**data.get("right_stick", {})),
            left_trigger=TriggerSettings(**data.get("left_trigger", {})),
            right_trigger=TriggerSettings(**data.get("right_trigger", {})),
            lightbar=LightBarConfig(**data.get("lightbar", {})),
        )
