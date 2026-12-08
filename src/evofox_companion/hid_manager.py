"""Background HID + XInput device discovery, polling, and Light Bar LED writer."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import sys
import threading
import time
from dataclasses import dataclass
from typing import Callable, List, Optional, Tuple

import hid  # type: ignore

from .ds4_protocol import (
    BatterySmoother,
    build_bt_output_report,
    build_usb_output_report,
    compute_lightbar_rgb,
    is_likely_evofox_or_ds4,
    parse_ds4_input_report,
)
from .models import ConnectionMode, ControllerState, LightBarConfig
from .xinput_backend import XInputReader


@dataclass
class DetectedDevice:
    """Represents a selectable HID or XInput controller endpoint."""

    device_id: str
    label: str
    backend: str  # "hid" or "xinput"
    vid: int = 0
    pid: int = 0
    path: bytes = b""
    is_bluetooth: bool = False
    xinput_slot: int = 0
    priority: int = 10  # Lower = higher auto-select priority


def _is_bluetooth_hid_info(info: dict) -> bool:
    """Heuristically detect Bluetooth HID vs USB HID on Windows."""
    bus_type = info.get("bus_type")
    # hidapi BusType.BLUETOOTH == 2
    if bus_type == 2:
        return True
    path_str = (info.get("path") or b"").decode("utf-8", errors="ignore").lower()
    return "bth" in path_str or "{00001124-0000-1000-8000-00805f9b34fb}" in path_str


class _Win32HidControlWriter:
    """Sends HID output reports via Windows HidD_SetOutputReport (needed for BT DS4)."""

    _GENERIC_READ = 0x80000000
    _GENERIC_WRITE = 0x40000000
    _FILE_SHARE_READ = 0x00000001
    _FILE_SHARE_WRITE = 0x00000002
    _OPEN_EXISTING = 3
    _INVALID_HANDLE = wintypes.HANDLE(-1).value

    def __init__(self) -> None:
        self._handle = None
        self._ready = False
        if sys.platform != "win32":
            return
        try:
            self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            self._hid_dll = ctypes.WinDLL("hid", use_last_error=True)

            self._kernel32.CreateFileW.argtypes = [
                wintypes.LPCWSTR,
                wintypes.DWORD,
                wintypes.DWORD,
                wintypes.LPVOID,
                wintypes.DWORD,
                wintypes.DWORD,
                wintypes.HANDLE,
            ]
            self._kernel32.CreateFileW.restype = wintypes.HANDLE
            self._kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
            self._kernel32.CloseHandle.restype = wintypes.BOOL

            self._hid_dll.HidD_SetOutputReport.argtypes = [
                wintypes.HANDLE,
                wintypes.LPVOID,
                wintypes.ULONG,
            ]
            self._hid_dll.HidD_SetOutputReport.restype = wintypes.BOOL
            self._ready = True
        except Exception:
            self._ready = False

    def open(self, device_path: bytes) -> bool:
        self.close()
        if not self._ready or not device_path:
            return False
        path_str = device_path.decode("utf-8", errors="ignore")
        handle = self._kernel32.CreateFileW(
            path_str,
            self._GENERIC_READ | self._GENERIC_WRITE,
            self._FILE_SHARE_READ | self._FILE_SHARE_WRITE,
            None,
            self._OPEN_EXISTING,
            0,
            None,
        )
        if handle == self._INVALID_HANDLE or not handle:
            # Retry write-only or metadata-less access if read/write share fails
            handle = self._kernel32.CreateFileW(
                path_str,
                0,
                self._FILE_SHARE_READ | self._FILE_SHARE_WRITE,
                None,
                self._OPEN_EXISTING,
                0,
                None,
            )
        if handle == self._INVALID_HANDLE or not handle:
            return False
        self._handle = handle
        return True

    def write_output_report(self, data: bytes) -> Tuple[bool, int]:
        if not self._ready or not self._handle:
            return False, 0
        buf = ctypes.create_string_buffer(data, len(data))
        ok = bool(self._hid_dll.HidD_SetOutputReport(self._handle, buf, len(data)))
        err = 0 if ok else ctypes.get_last_error()
        return ok, err

    def close(self) -> None:
        if self._ready and self._handle:
            try:
                self._kernel32.CloseHandle(self._handle)
            except Exception:
                pass
            self._handle = None


def scan_devices(xinput_reader: Optional[XInputReader] = None) -> List[DetectedDevice]:
    """Enumerate available DS4/EvoFox HID gamepads and XInput slots."""
    results: List[DetectedDevice] = []
    seen_paths: set[bytes] = set()

    try:
        hid_list = hid.enumerate()
    except Exception:
        hid_list = []

    for info in hid_list:
        usage_page = info.get("usage_page", 0)
        usage = info.get("usage", 0)
        # Standard Generic Desktop Gamepad (usage_page=1, usage=5) or Joystick (usage=4)
        if usage_page != 1 or usage not in (4, 5):
            continue
        path = info.get("path", b"")
        if not path or path in seen_paths:
            continue
        seen_paths.add(path)

        vid = int(info.get("vendor_id", 0))
        pid = int(info.get("product_id", 0))
        product = (info.get("product_string") or "").strip() or f"HID Gamepad ({vid:04X}:{pid:04X})"
        is_bt = _is_bluetooth_hid_info(info)
        preferred = is_likely_evofox_or_ds4(vid, pid, product)
        transport_tag = "Bluetooth" if is_bt else "USB"
        priority = 1 if preferred else 5

        results.append(
            DetectedDevice(
                device_id=path.decode("utf-8", errors="ignore"),
                label=f"{product} [{transport_tag} HID {vid:04X}:{pid:04X}]",
                backend="hid",
                vid=vid,
                pid=pid,
                path=path,
                is_bluetooth=is_bt,
                priority=priority,
            )
        )

    reader = xinput_reader or XInputReader()
    for slot in reader.connected_slots():
        results.append(
            DetectedDevice(
                device_id=f"xinput://{slot}",
                label=f"XInput Controller Slot {slot + 1} [USB XInput]",
                backend="xinput",
                xinput_slot=slot,
                priority=3,
            )
        )

    results.sort(key=lambda d: (d.priority, d.label))
    return results


class ControllerManager:
    """Manages polling of the active controller and drives the Light Bar LED thread."""

    def __init__(
        self,
        on_state: Optional[Callable[[ControllerState], None]] = None,
        on_devices_changed: Optional[Callable[[List[DetectedDevice]], None]] = None,
    ) -> None:
        self._on_state = on_state
        self._on_devices_changed = on_devices_changed
        self._xinput = XInputReader()

        self._lock = threading.Lock()
        self._running = False
        self._thread: Optional[threading.Thread] = None

        self._selected_device_id: Optional[str] = None
        self._devices: List[DetectedDevice] = []
        self._active_device: Optional[DetectedDevice] = None
        self._hid_dev: Optional[hid.device] = None
        self._win32_writer = _Win32HidControlWriter()
        self._last_led_status: str = "Idle"

        self._state = ControllerState()
        self._lightbar_config = LightBarConfig()
        self._rumble_small = 0
        self._rumble_large = 0
        self._last_rgb_sent: Tuple[int, int, int] = (-1, -1, -1)
        self._last_led_write_time = 0.0
        self._start_time = time.monotonic()
        self._battery_smoother = BatterySmoother()

    @property
    def current_state(self) -> ControllerState:
        with self._lock:
            return self._state

    @property
    def available_devices(self) -> List[DetectedDevice]:
        with self._lock:
            return list(self._devices)

    @property
    def last_led_status(self) -> str:
        with self._lock:
            return self._last_led_status

    def set_lightbar_config(self, config: LightBarConfig) -> None:
        with self._lock:
            self._lightbar_config = config
            self._last_rgb_sent = (-1, -1, -1)  # Force immediate update

    def set_rumble(self, large_motor: int, small_motor: int) -> None:
        with self._lock:
            self._rumble_large = max(0, min(255, int(large_motor)))
            self._rumble_small = max(0, min(255, int(small_motor)))

    def select_device(self, device_id: Optional[str]) -> None:
        """Select a specific device ID, or None for automatic detection."""
        with self._lock:
            if device_id != self._selected_device_id:
                self._selected_device_id = device_id
                self._close_hid_locked()

    def _write_output_report(self, dev: Optional[hid.device], active: Optional[DetectedDevice], pkt: bytes) -> str:
        """Send an output report via HidD_SetOutputReport (preferred for BT) and/or hid.write."""
        if active is None:
            return "No active device"
        if active.is_bluetooth:
            ok, err = self._win32_writer.write_output_report(pkt)
            if ok:
                return "OK (HidD_SetOutputReport)"
            if dev is not None:
                try:
                    written = dev.write(pkt)
                    if written > 0:
                        return "OK (HID write)"
                except Exception:
                    pass
            return f"BT LED write failed (Win32 err {err})"

        if dev is not None:
            try:
                written = dev.write(pkt)
                if written > 0:
                    return "OK (USB HID write)"
            except Exception:
                pass
        ok, err = self._win32_writer.write_output_report(pkt)
        if ok:
            return "OK (HidD_SetOutputReport)"
        return f"USB LED write failed (Win32 err {err})"

    def trigger_flash_test(self) -> None:
        """Send a quick cyan flash to verify Light Bar communication."""
        with self._lock:
            dev = self._hid_dev
            active = self._active_device
        if dev is None or active is None or active.backend != "hid":
            return
        if active.is_bluetooth:
            pkt = build_bt_output_report(0, 255, 220, flash_on=20, flash_off=20)
        else:
            pkt = build_usb_output_report(0, 255, 220, flash_on=20, flash_off=20)
        status = self._write_output_report(dev, active, pkt)
        with self._lock:
            self._last_led_status = status
            self._last_rgb_sent = (-1, -1, -1)

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._poll_loop, daemon=True, name="EvoFoxPollThread")
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        with self._lock:
            self._close_hid_locked()

    def _close_hid_locked(self) -> None:
        self._win32_writer.close()
        if self._hid_dev is not None:
            try:
                self._hid_dev.close()
            except Exception:
                pass
            self._hid_dev = None
        self._active_device = None
        self._battery_smoother.reset()

    def _open_device(self, dev_info: DetectedDevice) -> bool:
        if dev_info.backend == "xinput":
            with self._lock:
                self._close_hid_locked()
                self._active_device = dev_info
            return True

        try:
            d = hid.device()
            d.open_path(dev_info.path)
            d.set_nonblocking(True)
            if dev_info.is_bluetooth:
                # Request calibration feature report 0x02 to unlock 0x11 extended reports (with battery)
                try:
                    d.get_feature_report(0x02, 37)
                except Exception:
                    pass
            with self._lock:
                self._close_hid_locked()
                self._hid_dev = d
                self._win32_writer.open(dev_info.path)
                self._active_device = dev_info
                self._last_rgb_sent = (-1, -1, -1)
            return True
        except Exception:
            return False

    def _maybe_update_lightbar(self, now: float, state: ControllerState) -> None:
        with self._lock:
            dev = self._hid_dev
            active = self._active_device
            cfg = self._lightbar_config
            r_small = self._rumble_small
            r_large = self._rumble_large
            last_rgb = self._last_rgb_sent
            last_time = self._last_led_write_time

        if dev is None or active is None or active.backend != "hid":
            return

        rgb = compute_lightbar_rgb(cfg, now - self._start_time, state)
        # Write at up to ~25 Hz when animating, or immediately on color change, or heartbeat every 2s
        if (rgb != last_rgb and (now - last_time) >= 0.035) or (now - last_time) >= 2.0:
            if active.is_bluetooth:
                pkt = build_bt_output_report(*rgb, rumble_small=r_small, rumble_large=r_large)
            else:
                pkt = build_usb_output_report(*rgb, rumble_small=r_small, rumble_large=r_large)
            status = self._write_output_report(dev, active, pkt)
            with self._lock:
                self._last_led_status = status
                self._last_rgb_sent = rgb
                self._last_led_write_time = now

    def _poll_loop(self) -> None:
        last_scan = 0.0
        packet_counter = 0

        while self._running:
            now = time.monotonic()

            # Periodically rescan devices every 1.5s or when disconnected
            if (now - last_scan) >= 1.5 or self._active_device is None:
                last_scan = now
                scanned = scan_devices(self._xinput)
                with self._lock:
                    prev_ids = [d.device_id for d in self._devices]
                    new_ids = [d.device_id for d in scanned]
                    self._devices = scanned
                    selected_id = self._selected_device_id
                    active = self._active_device

                if prev_ids != new_ids and self._on_devices_changed:
                    try:
                        self._on_devices_changed(scanned)
                    except Exception:
                        pass

                # Pick active device if none open, or if selected_id changed
                target: Optional[DetectedDevice] = None
                if selected_id:
                    target = next((d for d in scanned if d.device_id == selected_id), None)
                elif scanned:
                    target = scanned[0]

                if target is not None and (active is None or active.device_id != target.device_id):
                    self._open_device(target)
                elif target is None and active is not None:
                    with self._lock:
                        self._close_hid_locked()
                        self._state = ControllerState()
                    if self._on_state:
                        self._on_state(ControllerState())

            with self._lock:
                active = self._active_device
                hid_dev = self._hid_dev

            if active is None:
                time.sleep(0.15)
                continue

            if active.backend == "xinput":
                st = self._xinput.read_slot(active.xinput_slot)
                if st is None:
                    with self._lock:
                        self._close_hid_locked()
                        self._state = ControllerState()
                    if self._on_state:
                        self._on_state(ControllerState())
                    time.sleep(0.05)
                    continue
                with self._lock:
                    self._state = st
                if self._on_state:
                    self._on_state(st)
                time.sleep(0.008)
                continue

            # HID polling (drain buffered packets to keep latency minimal)
            latest_raw: Optional[List[int]] = None
            read_failed = False
            if hid_dev is not None:
                try:
                    for _ in range(12):
                        pkt = hid_dev.read(78)
                        if not pkt:
                            break
                        latest_raw = pkt
                except Exception:
                    read_failed = True

            if read_failed:
                with self._lock:
                    self._close_hid_locked()
                    self._state = ControllerState()
                if self._on_state:
                    self._on_state(ControllerState())
                time.sleep(0.1)
                continue

            if latest_raw is not None:
                parsed = parse_ds4_input_report(
                    latest_raw,
                    is_bluetooth=active.is_bluetooth,
                    device_name=active.label.split(" [")[0],
                    vid=active.vid,
                    pid=active.pid,
                    device_path=active.device_id,
                )
                if parsed is not None:
                    packet_counter += 1
                    parsed.packet_count = packet_counter
                    if parsed.battery_percent is not None:
                        stable_pct = self._battery_smoother.update(
                            parsed.battery_percent,
                            parsed.is_charging,
                            parsed.cable_connected,
                            now,
                        )
                        if stable_pct is not None:
                            parsed.battery_percent = stable_pct
                            if not parsed.cable_connected:
                                est_hours = round((stable_pct / 100.0) * 10.0, 1)
                                raw_suffix = parsed.battery_note.split("|")[-1].strip() if "|" in parsed.battery_note else ""
                                parsed.battery_note = f"On Battery (~{est_hours}h est. remaining" + (f" | {raw_suffix}" if raw_suffix else ")")
                    with self._lock:
                        self._state = parsed
                    if self._on_state:
                        self._on_state(parsed)

            with self._lock:
                cur_state = self._state
            if cur_state.connected:
                self._maybe_update_lightbar(now, cur_state)

            time.sleep(0.004)
