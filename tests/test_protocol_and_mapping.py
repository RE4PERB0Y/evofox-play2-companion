"""Unit tests for DS4/EvoFox HID protocol, Light Bar engine, remapping, and profiles."""

from __future__ import annotations

import binascii
from pathlib import Path

import pytest

from evofox_companion.ds4_protocol import (
    BatterySmoother,
    build_bt_output_report,
    build_usb_output_report,
    compute_bt_crc32,
    compute_lightbar_rgb,
    decode_ds4_battery,
    is_likely_evofox_or_ds4,
    parse_ds4_input_report,
)
from evofox_companion.input_mapper import (
    apply_stick_curve,
    apply_trigger_curve,
    remap_buttons,
)
from evofox_companion.models import (
    ConnectionMode,
    ControllerState,
    GamepadProfile,
    LightBarConfig,
    LightBarMode,
    StickSettings,
    TriggerSettings,
)
from evofox_companion.profiles import ProfileStore


def test_usb_ds4_input_report_parsing() -> None:
    pkt = bytearray(64)
    pkt[0] = 0x01  # USB report ID
    pkt[1] = 0x00  # LX = -1.0
    pkt[2] = 0xFF  # LY = +1.0
    pkt[3] = 0x80  # RX = 0.0
    pkt[4] = 0x80  # RY = 0.0
    # D-pad East (2) + Cross (0x20) + Triangle (0x80) -> 0xA2
    pkt[5] = 0xA2
    # L1 (0x01) + Options (0x20) -> 0x21
    pkt[6] = 0x21
    # Home (0x01) + Touchpad (0x02) -> 0x03
    pkt[7] = 0x03
    pkt[8] = 255  # L2 full
    pkt[9] = 128  # R2 half
    # Battery at payload[29] -> pkt[30]: cable connected (0x10) | level 5 (0x05) = 0x15
    pkt[30] = 0x15
    pkt[31] = 0x00  # Next status byte should not be read as battery

    st = parse_ds4_input_report(pkt, is_bluetooth=False)
    assert st is not None
    assert st.connected is True
    assert st.mode == ConnectionMode.USB_DS4
    assert st.left_x == pytest.approx(-1.0)
    assert st.left_y == pytest.approx(1.0)
    assert st.right_x == pytest.approx(0.0)
    assert st.buttons["DPad_Right"] is True
    assert st.buttons["DPad_Up"] is False
    assert st.buttons["Cross"] is True
    assert st.buttons["Triangle"] is True
    assert st.buttons["Square"] is False
    assert st.buttons["L1"] is True
    assert st.buttons["Options"] is True
    assert st.buttons["Home"] is True
    assert st.buttons["Touchpad"] is True
    assert st.l2_analog == pytest.approx(1.0)
    assert st.r2_analog == pytest.approx(128 / 255.0, abs=1e-3)
    assert st.cable_connected is True
    assert st.is_charging is True
    assert st.battery_percent == (5 * 100) // 11  # 45%


def test_bt_ds4_extended_report_parsing() -> None:
    pkt = bytearray(78)
    pkt[0] = 0x11
    pkt[1] = 0xC0
    pkt[2] = 0x00
    pkt[3] = 0x80
    pkt[4] = 0x80
    pkt[5] = 0x80
    pkt[6] = 0x80
    pkt[7] = 0x48  # Dpad neutral (8) + Circle (0x40)
    pkt[8] = 0x02  # R1
    pkt[9] = 0x00
    pkt[10] = 0x00
    pkt[11] = 200
    # Battery at payload[29] -> pkt[32]: unplugged (0) | level 8 -> 85%
    pkt[32] = 0x08
    pkt[33] = 0x00  # Next status byte must not overwrite battery

    st = parse_ds4_input_report(pkt, is_bluetooth=True)
    assert st is not None
    assert st.mode == ConnectionMode.BT_DS4
    assert st.buttons["Circle"] is True
    assert st.buttons["R1"] is True
    assert st.r2_analog == pytest.approx(200 / 255.0, abs=1e-3)
    assert st.cable_connected is False
    assert st.is_charging is False
    assert st.battery_percent == 100


def test_bt_ds4_minimal_report_parsing() -> None:
    pkt = bytes([0x01, 0x80, 0x80, 0x80, 0x80, 0x18, 0x00, 0x00, 0x00, 0x00])
    st = parse_ds4_input_report(pkt, is_bluetooth=True)
    assert st is not None
    assert st.mode == ConnectionMode.BT_DS4
    assert st.buttons["Square"] is True
    assert st.battery_percent is None


def test_decode_ds4_battery_variants() -> None:
    assert decode_ds4_battery(0x1B) == (100, False, True)  # Full while plugged in
    assert decode_ds4_battery(0x1A) == (90, True, True)    # 10/11 charging
    assert decode_ds4_battery(0x19) == (81, True, True)    # 9/11 charging (matches DS4Windows)
    assert decode_ds4_battery(0x10) == (0, True, True)     # 0/11 charging
    assert decode_ds4_battery(0x08) == (100, False, False) # Unplugged 8/8 = 100%
    assert decode_ds4_battery(0x06) == (75, False, False)  # Unplugged 6/8 = 75%
    assert decode_ds4_battery(0x00) == (0, False, False)   # Unplugged 0/8 = 0%


def test_output_reports_and_crc32() -> None:
    usb_pkt = build_usb_output_report(10, 200, 255, rumble_small=50, rumble_large=120)
    assert len(usb_pkt) == 32
    assert usb_pkt[0] == 0x05
    assert usb_pkt[4] == 50
    assert usb_pkt[5] == 120
    assert (usb_pkt[6], usb_pkt[7], usb_pkt[8]) == (10, 200, 255)

    bt_pkt = build_bt_output_report(255, 80, 15, rumble_small=30, rumble_large=90)
    assert len(bt_pkt) == 78
    assert bt_pkt[0] == 0x11
    assert bt_pkt[1] == 0xC0
    assert bt_pkt[6] == 30
    assert bt_pkt[7] == 90
    assert (bt_pkt[8], bt_pkt[9], bt_pkt[10]) == (255, 80, 15)
    expected_crc = binascii.crc32(b"\xA2" + bt_pkt[:74]) & 0xFFFFFFFF
    assert int.from_bytes(bt_pkt[74:78], "little") == expected_crc
    assert compute_bt_crc32(bt_pkt[:74]) == expected_crc


def test_lightbar_modes_and_battery_alerts() -> None:
    cfg = LightBarConfig(mode=LightBarMode.STATIC.value, red=100, green=150, blue=200, brightness=0.5)
    assert compute_lightbar_rgb(cfg, 0.0, None) == (50, 75, 100)

    cfg_off = LightBarConfig(mode=LightBarMode.OFF.value, red=255, green=255, blue=255)
    assert compute_lightbar_rgb(cfg_off, 1.0, None) == (0, 0, 0)

    # Charging amber pulse override (when enabled)
    cfg_charge = LightBarConfig(mode=LightBarMode.STATIC.value, red=0, green=100, blue=200, charging_pulse=True)
    charging_state = ControllerState(connected=True, battery_percent=40, is_charging=True)
    r, g, b = compute_lightbar_rgb(cfg_charge, 0.5, charging_state)
    assert r > g >= 0 and b == 0

    # Reactive white flash on button press
    cfg_react = LightBarConfig(mode=LightBarMode.REACTIVE.value, red=0, green=100, blue=200, charging_pulse=False, low_battery_flash=False)
    pressed_state = ControllerState(connected=True, battery_percent=80)
    pressed_state.buttons["Cross"] = True
    assert compute_lightbar_rgb(cfg_react, 0.0, pressed_state) == (255, 255, 255)


def test_stick_trigger_curves_and_button_remap() -> None:
    stick_cfg = StickSettings(deadzone=0.10, sensitivity=1.0, invert_y=True)
    assert apply_stick_curve(0.05, 0.05, stick_cfg) == (0.0, 0.0)
    ox, oy = apply_stick_curve(0.0, 1.0, stick_cfg)
    assert ox == pytest.approx(0.0)
    assert oy == pytest.approx(-1.0)

    trig_cfg = TriggerSettings(deadzone=0.05, hair_trigger=True, hair_threshold=0.25)
    assert apply_trigger_curve(0.03, trig_cfg) == 0.0
    assert apply_trigger_curve(0.40, trig_cfg) == 1.0

    st = ControllerState(connected=True)
    st.buttons["Cross"] = True
    st.buttons["L1"] = True
    st.buttons["Square"] = True
    profile = GamepadProfile(
        button_remaps={"Cross": "Circle", "Square": "Disabled"},
        swap_l1_l2=True,
    )
    out = remap_buttons(st, profile)
    assert out["Circle"] is True
    assert out["Cross"] is False
    assert out["L2_Click"] is True
    assert out["L1"] is False
    assert out["Square"] is False


def test_device_detection_and_profile_store(tmp_path: Path) -> None:
    assert is_likely_evofox_or_ds4(0x054C, 0x09CC, "Wireless Controller") is True
    assert is_likely_evofox_or_ds4(0x1234, 0x5678, "EvoFox Play 2 Gamepad") is True
    assert is_likely_evofox_or_ds4(0x1234, 0x5678, "Generic USB Mouse") is False

    store_file = tmp_path / "profiles.json"
    store = ProfileStore(file_path=store_file)
    assert len(store.profiles) >= 4

    custom = GamepadProfile(name="My Rocket League")
    custom.lightbar.red = 222
    custom.swap_r1_r2 = True
    store.upsert(custom, set_active=True)

    reloaded = ProfileStore(file_path=store_file)
    assert reloaded.active_profile_name == "My Rocket League"
    assert reloaded.get_active().lightbar.red == 222
    assert reloaded.get_active().swap_r1_r2 is True


def test_battery_smoother_filters_adc_flicker() -> None:
    smoother = BatterySmoother(hold_seconds=4.0, window_size=5)
    # Initial reading 95% while charging
    assert smoother.update(95, True, True, 0.0) == 95
    # Brief dip to 85% does not flicker UI
    assert smoother.update(85, True, True, 0.5) == 95
    assert smoother.update(95, True, True, 1.0) == 95
    assert smoother.update(85, True, True, 1.5) == 95
    # Even sustained 85% while charging resists stepping down for 10s
    for i in range(6):
        assert smoother.update(85, True, True, 2.0 + i) == 95
    # Cable unplugged immediately resets to live unplugged reading
    assert smoother.update(85, False, False, 8.5) == 85
