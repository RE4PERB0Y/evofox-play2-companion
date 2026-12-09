"""Main CustomTkinter desktop GUI for EvoFox Play 2 Companion."""

from __future__ import annotations

import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox
from typing import Dict, List, Optional

import customtkinter as ctk

from ..ds4_protocol import compute_lightbar_rgb
from ..hid_manager import ControllerManager, DetectedDevice, scan_devices
from ..input_mapper import (
    AVAILABLE_KB_MOUSE_ACTIONS,
    OutputMapper,
    launch_vigembus_installer,
)
from ..models import (
    ALL_BUTTONS,
    BUTTON_LABELS,
    ConnectionMode,
    ControllerState,
    GamepadProfile,
    LightBarMode,
    VirtualOutputMode,
)
from ..profiles import ProfileStore
from .tray import SystemTrayController
from .visualizer import ControllerVisualizer

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

LIGHTBAR_PRESETS = [
    ("EvoFox Cyan", (0, 168, 255)),
    ("PS Blue", (0, 90, 255)),
    ("Crimson Red", (255, 40, 55)),
    ("Emerald", (30, 220, 110)),
    ("Neon Purple", (175, 60, 255)),
    ("Amber Gold", (255, 165, 0)),
    ("Pure White", (255, 255, 255)),
]


class EvoFoxCompanionApp(ctk.CTk):
    """Main desktop window for EvoFox Play 2 monitoring, Light Bar control, and remapping."""

    def __init__(self) -> None:
        super().__init__()
        self.title("EvoFox Play 2 Companion")
        self.geometry("1120x720")
        self.minsize(1000, 650)
        self.configure(fg_color="#0F131A")

        for ico_candidate in (
            Path(getattr(sys, "_MEIPASS", "")) / "evofox_play2.ico",
            Path(sys.executable).parent / "evofox_play2.ico",
            Path(__file__).resolve().parents[3] / "assets" / "evofox_play2.ico",
        ):
            if ico_candidate.is_file():
                try:
                    self.iconbitmap(str(ico_candidate))
                except Exception:
                    pass
                break

        self.store = ProfileStore()
        self.active_profile: GamepadProfile = self.store.get_active()
        self._state_lock = threading.Lock()
        self._latest_state = ControllerState()
        self._devices: List[DetectedDevice] = []
        self._device_label_to_id: Dict[str, Optional[str]] = {"Auto-Detect Best Controller": None}
        self._start_time = time.monotonic()
        self._minimize_to_tray = True
        self._restoring = False
        self._is_hidden_to_tray = False

        self.manager = ControllerManager(
            on_state=self._on_controller_state,
            on_devices_changed=self._on_devices_changed,
        )
        self.mapper = OutputMapper(on_rumble=self.manager.set_rumble)
        self.mapper.ensure_vigem_loaded()
        self.manager.set_lightbar_config(self.active_profile.lightbar)

        self.tray = SystemTrayController(
            on_restore=lambda: self.after(0, self._restore_from_tray),
            on_exit=lambda: self.after(0, self._on_close),
            on_lightbar_off=lambda: self.after(0, self._turn_off_lightbar),
            get_status_text=self._get_tray_status_text,
        )

        self._build_ui()
        self._load_profile_into_widgets(self.active_profile)
        self._refresh_vigem_badge()
        self._refresh_device_dropdown(scan_devices())

        self.manager.start()
        self.bind("<Unmap>", self._on_window_unmap)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(30, self._ui_tick)

    # ------------------------------------------------------------------
    # Background callbacks (thread-safe handoff)
    # ------------------------------------------------------------------

    def _on_controller_state(self, state: ControllerState) -> None:
        with self._state_lock:
            self._latest_state = state
        try:
            self.mapper.apply(state, self.active_profile)
        except Exception:
            pass

    def _on_devices_changed(self, devices: List[DetectedDevice]) -> None:
        self.after(0, lambda d=devices: self._refresh_device_dropdown(d))

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # Header Bar
        header = ctk.CTkFrame(self, fg_color="#151B26", corner_radius=12, height=62)
        header.grid(row=0, column=0, columnspan=2, sticky="ew", padx=14, pady=(12, 8))
        header.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            header,
            text="EVOFOX PLAY 2  //  COMPANION",
            font=("Segoe UI", 17, "bold"),
            text_color="#F8FAFC",
        ).grid(row=0, column=0, padx=(16, 12), pady=12, sticky="w")

        dev_frame = ctk.CTkFrame(header, fg_color="transparent")
        dev_frame.grid(row=0, column=1, padx=8, pady=8, sticky="w")

        self.device_combo = ctk.CTkOptionMenu(
            dev_frame,
            values=["Auto-Detect Best Controller"],
            width=250,
            command=self._on_device_selected,
            fg_color="#1E2636",
            button_color="#2B374E",
        )
        self.device_combo.pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            dev_frame,
            text="Rescan",
            width=84,
            command=self._manual_rescan,
            fg_color="#253044",
            hover_color="#33415C",
        ).pack(side="left")

        status_frame = ctk.CTkFrame(header, fg_color="transparent")
        status_frame.grid(row=0, column=2, padx=14, pady=8, sticky="e")

        self.conn_badge = ctk.CTkLabel(
            status_frame,
            text="Disconnected",
            fg_color="#2A1F24",
            text_color="#F87171",
            corner_radius=8,
            padx=10,
            pady=4,
            font=("Segoe UI", 11, "bold"),
        )
        self.conn_badge.pack(side="left", padx=(0, 8))

        self.vigem_badge = ctk.CTkLabel(
            status_frame,
            text="ViGEmBus...",
            fg_color="#1E2636",
            text_color="#94A3B8",
            corner_radius=8,
            padx=10,
            pady=4,
            font=("Segoe UI", 11, "bold"),
        )
        self.vigem_badge.pack(side="left", padx=(0, 6))

        self.vigem_install_btn = ctk.CTkButton(
            status_frame,
            text="Install ViGEmBus",
            width=120,
            fg_color="#D97706",
            hover_color="#B45309",
            command=self._on_install_vigem,
        )
        # Shown only when ViGEmBus is missing

        # Left Column: Battery Card + Live Visualizer
        left_col = ctk.CTkFrame(self, fg_color="transparent", width=400)
        left_col.grid(row=1, column=0, sticky="nsew", padx=(14, 8), pady=(0, 14))
        left_col.grid_propagate(False)

        # Battery Card
        bat_card = ctk.CTkFrame(left_col, fg_color="#151B26", corner_radius=12)
        bat_card.pack(fill="x", pady=(0, 10))

        bat_top = ctk.CTkFrame(bat_card, fg_color="transparent")
        bat_top.pack(fill="x", padx=16, pady=(14, 4))
        ctk.CTkLabel(bat_top, text="BATTERY & CHARGING", font=("Segoe UI", 12, "bold"), text_color="#94A3B8").pack(side="left")
        self.bat_pct_label = ctk.CTkLabel(bat_top, text="--%", font=("Segoe UI", 22, "bold"), text_color="#F8FAFC")
        self.bat_pct_label.pack(side="right")

        self.bat_progress = ctk.CTkProgressBar(bat_card, height=12, corner_radius=6, fg_color="#0F131A", progress_color="#22C55E")
        self.bat_progress.pack(fill="x", padx=16, pady=(4, 8))
        self.bat_progress.set(0.0)

        self.bat_status_label = ctk.CTkLabel(
            bat_card,
            text="Connect controller to read charging & battery status",
            font=("Segoe UI", 11),
            text_color="#CBD5E1",
            anchor="w",
            wraplength=360,
            justify="left",
        )
        self.bat_status_label.pack(fill="x", padx=16, pady=(0, 14))

        # Visualizer Card
        vis_card = ctk.CTkFrame(left_col, fg_color="#151B26", corner_radius=12)
        vis_card.pack(fill="both", expand=True)
        ctk.CTkLabel(
            vis_card,
            text="LIVE INPUT & LIGHT BAR PREVIEW",
            font=("Segoe UI", 12, "bold"),
            text_color="#94A3B8",
        ).pack(anchor="w", padx=16, pady=(12, 4))

        self.visualizer = ControllerVisualizer(vis_card, width=380, height=265)
        self.visualizer.pack(padx=10, pady=(4, 10))

        self.device_info_label = ctk.CTkLabel(
            vis_card,
            text="VID: ----  PID: ----  |  Packets: 0",
            font=("Consolas", 11),
            text_color="#64748B",
        )
        self.device_info_label.pack(pady=(0, 12))

        # Right Column: Tabbed Workspace
        self.tabs = ctk.CTkTabview(
            self,
            fg_color="#151B26",
            segmented_button_fg_color="#0F131A",
            segmented_button_selected_color="#007ACC",
            segmented_button_unselected_color="#1E2636",
            corner_radius=12,
        )
        self.tabs.grid(row=1, column=1, sticky="nsew", padx=(6, 14), pady=(0, 14))

        tab_bat = self.tabs.add("Charging & Connection")
        tab_led = self.tabs.add("Light Bar Studio")
        tab_map = self.tabs.add("Gamepad Layout & Remap")

        self._build_battery_tab(tab_bat)
        self._build_lightbar_tab(tab_led)
        self._build_mapping_tab(tab_map)

    def _build_battery_tab(self, parent) -> None:
        scroll = ctk.CTkScrollableFrame(parent, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=8, pady=8)

        # Smart Power Alerts
        alert_card = ctk.CTkFrame(scroll, fg_color="#1B2230", corner_radius=10)
        alert_card.pack(fill="x", pady=(0, 12))
        ctk.CTkLabel(alert_card, text="Smart Charging & Battery Light Bar Alerts", font=("Segoe UI", 14, "bold")).pack(anchor="w", padx=16, pady=(14, 8))

        self.sw_charging_pulse = ctk.CTkSwitch(
            alert_card,
            text="Pulse Amber Light Bar while actively charging over USB-C",
            command=self._on_lightbar_changed,
        )
        self.sw_charging_pulse.pack(anchor="w", padx=16, pady=6)

        self.sw_low_bat_flash = ctk.CTkSwitch(
            alert_card,
            text="Flash Red Light Bar when battery drops to 15% or lower",
            command=self._on_lightbar_changed,
        )
        self.sw_low_bat_flash.pack(anchor="w", padx=16, pady=6)

        self.sw_minimize_tray = ctk.CTkSwitch(
            alert_card,
            text="Minimize to System Tray (Show hidden icons) instead of taskbar",
            command=self._on_minimize_tray_toggled,
        )
        self.sw_minimize_tray.select()
        self.sw_minimize_tray.pack(anchor="w", padx=16, pady=(6, 16))

        # EvoFox Play 2 Power & Pairing Guide
        guide_card = ctk.CTkFrame(scroll, fg_color="#1B2230", corner_radius=10)
        guide_card.pack(fill="x", pady=(0, 12))
        ctk.CTkLabel(guide_card, text="EvoFox Play 2 Charging & Mode Guide", font=("Segoe UI", 14, "bold")).pack(anchor="w", padx=16, pady=(14, 8))

        guide_text = (
            "• Battery Capacity: 800 mAh Li-ion (~10 hours play time, ~3 hours 0→100% USB-C charge).\n\n"
            "• Bluetooth DS4 Mode (Recommended for Wireless + Full RGB + Battery %):\n"
            "   Hold Home + Share for 3 seconds until the Light Bar flashes rapidly, then pair\n"
            "   'Wireless Controller' in Windows Bluetooth settings.\n\n"
            "• USB-C Wired Mode:\n"
            "   Connect via Type-C cable for 1000Hz polling. If Windows enumerates the controller in\n"
            "   XInput mode instead of DualShock 4 HID mode, standard XInput drivers hide LED RGB &\n"
            "   exact battery percentage, though full button/stick remapping still works!\n\n"
            "• Auto-Sleep: Controller powers off automatically after 5 minutes of inactivity."
        )
        ctk.CTkLabel(
            guide_card,
            text=guide_text,
            font=("Segoe UI", 12),
            text_color="#CBD5E1",
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=16, pady=(0, 16))

        # Quick Rumble Test
        rumble_card = ctk.CTkFrame(scroll, fg_color="#1B2230", corner_radius=10)
        rumble_card.pack(fill="x")
        ctk.CTkLabel(rumble_card, text="Hardware Diagnostics", font=("Segoe UI", 14, "bold")).pack(anchor="w", padx=16, pady=(14, 8))
        btn_row = ctk.CTkFrame(rumble_card, fg_color="transparent")
        btn_row.pack(fill="x", padx=16, pady=(0, 14))
        ctk.CTkButton(btn_row, text="Test Vibration (1s)", command=self._test_rumble, width=160).pack(side="left", padx=(0, 10))
        ctk.CTkButton(btn_row, text="Flash Light Bar", command=self.manager.trigger_flash_test, width=160, fg_color="#253044").pack(side="left")

    def _build_lightbar_tab(self, parent) -> None:
        scroll = ctk.CTkScrollableFrame(parent, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=8, pady=8)

        mode_card = ctk.CTkFrame(scroll, fg_color="#1B2230", corner_radius=10)
        mode_card.pack(fill="x", pady=(0, 12))

        top_row = ctk.CTkFrame(mode_card, fg_color="transparent")
        top_row.pack(fill="x", padx=16, pady=(14, 10))
        ctk.CTkLabel(top_row, text="Light Bar Effect Mode", font=("Segoe UI", 14, "bold")).pack(side="left")
        self.lb_hex_preview = ctk.CTkLabel(
            top_row,
            text="  #00A8FF  ",
            font=("Consolas", 12, "bold"),
            fg_color="#00A8FF",
            text_color="#000000",
            corner_radius=6,
            padx=8,
            pady=4,
        )
        self.lb_hex_preview.pack(side="right")

        self.lb_mode_menu = ctk.CTkOptionMenu(
            mode_card,
            values=[m.value for m in LightBarMode],
            command=lambda _: self._on_lightbar_studio_edit(),
            width=260,
        )
        self.lb_mode_menu.pack(anchor="w", padx=16, pady=(0, 8))

        self.lb_output_status = ctk.CTkLabel(
            mode_card,
            text="LED Output: Idle",
            font=("Consolas", 11),
            text_color="#94A3B8",
            anchor="w",
        )
        self.lb_output_status.pack(fill="x", padx=16, pady=(0, 12))

        # Color Presets
        preset_card = ctk.CTkFrame(scroll, fg_color="#1B2230", corner_radius=10)
        preset_card.pack(fill="x", pady=(0, 12))
        ctk.CTkLabel(preset_card, text="Quick Color Presets", font=("Segoe UI", 13, "bold")).pack(anchor="w", padx=16, pady=(12, 8))
        swatch_row = ctk.CTkFrame(preset_card, fg_color="transparent")
        swatch_row.pack(fill="x", padx=16, pady=(0, 14))
        for name, (r, g, b) in LIGHTBAR_PRESETS:
            hex_c = f"#{r:02x}{g:02x}{b:02x}"
            txt_c = "#000000" if (r * 0.299 + g * 0.587 + b * 0.114) > 150 else "#FFFFFF"
            ctk.CTkButton(
                swatch_row,
                text=name,
                width=92,
                height=32,
                fg_color=hex_c,
                text_color=txt_c,
                hover_color=hex_c,
                command=lambda rr=r, gg=g, bb=b: self._apply_preset_color(rr, gg, bb),
            ).pack(side="left", padx=(0, 6), pady=2)

        # RGB + Brightness + Speed Sliders
        slider_card = ctk.CTkFrame(scroll, fg_color="#1B2230", corner_radius=10)
        slider_card.pack(fill="x", pady=(0, 12))
        ctk.CTkLabel(slider_card, text="RGB Color & Animation Controls", font=("Segoe UI", 13, "bold")).pack(anchor="w", padx=16, pady=(12, 8))

        self.sl_red, self.lbl_red = self._make_slider(slider_card, "Red", 0, 255, self._on_lightbar_studio_edit)
        self.sl_green, self.lbl_green = self._make_slider(slider_card, "Green", 0, 255, self._on_lightbar_studio_edit)
        self.sl_blue, self.lbl_blue = self._make_slider(slider_card, "Blue", 0, 255, self._on_lightbar_studio_edit)
        self.sl_brightness, self.lbl_brightness = self._make_slider(slider_card, "Brightness %", 0, 100, self._on_lightbar_studio_edit)
        self.sl_speed, self.lbl_speed = self._make_slider(slider_card, "Effect Speed (x0.1)", 2, 30, self._on_lightbar_studio_edit)

        actions = ctk.CTkFrame(slider_card, fg_color="transparent")
        actions.pack(fill="x", padx=16, pady=(6, 14))
        ctk.CTkButton(actions, text="Turn Off Light Bar", fg_color="#334155", hover_color="#475569", command=self._turn_off_lightbar).pack(side="left", padx=(0, 10))
        ctk.CTkButton(actions, text="Save Color to Profile", command=self._save_active_profile).pack(side="left")

    def _build_mapping_tab(self, parent) -> None:
        # Profile Top Bar
        prof_bar = ctk.CTkFrame(parent, fg_color="#1B2230", corner_radius=10)
        prof_bar.pack(fill="x", padx=8, pady=(8, 6))

        ctk.CTkLabel(prof_bar, text="Profile:", font=("Segoe UI", 12, "bold")).pack(side="left", padx=(12, 6), pady=10)
        self.profile_menu = ctk.CTkOptionMenu(
            prof_bar,
            values=list(self.store.profiles.keys()),
            width=240,
            command=self._on_profile_selected,
        )
        self.profile_menu.pack(side="left", padx=(0, 8), pady=10)

        ctk.CTkButton(prof_bar, text="Save", width=65, command=self._save_active_profile).pack(side="left", padx=3)
        ctk.CTkButton(prof_bar, text="New / Save As", width=105, fg_color="#253044", command=self._save_profile_as).pack(side="left", padx=3)
        ctk.CTkButton(prof_bar, text="Delete", width=70, fg_color="#7F1D1D", hover_color="#991B1B", command=self._delete_profile).pack(side="left", padx=3)

        scroll = ctk.CTkScrollableFrame(parent, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        # Output Mode & Quick Swaps
        out_card = ctk.CTkFrame(scroll, fg_color="#1B2230", corner_radius=10)
        out_card.pack(fill="x", pady=(0, 10))

        row1 = ctk.CTkFrame(out_card, fg_color="transparent")
        row1.pack(fill="x", padx=14, pady=(12, 6))
        ctk.CTkLabel(row1, text="Virtual Output / Remap Engine:", font=("Segoe UI", 13, "bold")).pack(side="left")
        self.output_mode_menu = ctk.CTkOptionMenu(
            row1,
            values=[m.value for m in VirtualOutputMode],
            width=250,
            command=lambda _: self._on_mapping_changed(),
        )
        self.output_mode_menu.pack(side="right")

        swaps = ctk.CTkFrame(out_card, fg_color="transparent")
        swaps.pack(fill="x", padx=14, pady=(4, 12))
        self.sw_swap_l = ctk.CTkSwitch(swaps, text="Swap L1 <-> L2", command=self._on_mapping_changed)
        self.sw_swap_l.pack(side="left", padx=(0, 16))
        self.sw_swap_r = ctk.CTkSwitch(swaps, text="Swap R1 <-> R2", command=self._on_mapping_changed)
        self.sw_swap_r.pack(side="left", padx=(0, 16))
        self.sw_swap_sticks = ctk.CTkSwitch(swaps, text="Swap L/R Sticks", command=self._on_mapping_changed)
        self.sw_swap_sticks.pack(side="left", padx=(0, 16))
        self.sw_rs_mouse = ctk.CTkSwitch(swaps, text="Right Stick -> Mouse", command=self._on_mapping_changed)
        self.sw_rs_mouse.pack(side="left")

        # Analog Sticks & Triggers Calibration
        cal_card = ctk.CTkFrame(scroll, fg_color="#1B2230", corner_radius=10)
        cal_card.pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(cal_card, text="Sticks & Triggers Tuning", font=("Segoe UI", 13, "bold")).pack(anchor="w", padx=14, pady=(10, 6))

        self.sl_ls_dz, self.lbl_ls_dz = self._make_slider(cal_card, "Left Stick Deadzone %", 0, 40, self._on_mapping_changed)
        self.sl_rs_dz, self.lbl_rs_dz = self._make_slider(cal_card, "Right Stick Deadzone %", 0, 40, self._on_mapping_changed)
        self.sl_ls_sens, self.lbl_ls_sens = self._make_slider(cal_card, "Left Stick Sens (x0.1)", 5, 20, self._on_mapping_changed)
        self.sl_rs_sens, self.lbl_rs_sens = self._make_slider(cal_card, "Right Stick Sens (x0.1)", 5, 20, self._on_mapping_changed)

        trig_row = ctk.CTkFrame(cal_card, fg_color="transparent")
        trig_row.pack(fill="x", padx=14, pady=(4, 12))
        self.sw_lt_hair = ctk.CTkSwitch(trig_row, text="L2 Hair-Trigger (Instant Full Pull)", command=self._on_mapping_changed)
        self.sw_lt_hair.pack(side="left", padx=(0, 20))
        self.sw_rt_hair = ctk.CTkSwitch(trig_row, text="R2 Hair-Trigger (Instant Full Pull)", command=self._on_mapping_changed)
        self.sw_rt_hair.pack(side="left", padx=(0, 20))
        self.sw_invert_ry = ctk.CTkSwitch(trig_row, text="Invert Right Y", command=self._on_mapping_changed)
        self.sw_invert_ry.pack(side="left")

        # Per-Button Remapping Table
        tbl_card = ctk.CTkFrame(scroll, fg_color="#1B2230", corner_radius=10)
        tbl_card.pack(fill="x")
        hdr = ctk.CTkFrame(tbl_card, fg_color="#141A24", corner_radius=6)
        hdr.pack(fill="x", padx=12, pady=(10, 6))
        hdr.grid_columnconfigure(0, weight=1)
        hdr.grid_columnconfigure(1, weight=1)
        hdr.grid_columnconfigure(2, weight=1)
        ctk.CTkLabel(hdr, text="Physical Controller Button", font=("Segoe UI", 12, "bold")).grid(row=0, column=0, padx=10, pady=6, sticky="w")
        ctk.CTkLabel(hdr, text="Remap to Gamepad Output", font=("Segoe UI", 12, "bold")).grid(row=0, column=1, padx=10, pady=6, sticky="w")
        ctk.CTkLabel(hdr, text="Keyboard / Mouse Action", font=("Segoe UI", 12, "bold")).grid(row=0, column=2, padx=10, pady=6, sticky="w")

        self.btn_remap_menus: Dict[str, ctk.CTkOptionMenu] = {}
        self.kb_bind_menus: Dict[str, ctk.CTkOptionMenu] = {}
        remap_choices = list(ALL_BUTTONS) + ["Disabled"]

        for btn in ALL_BUTTONS:
            row = ctk.CTkFrame(tbl_card, fg_color="transparent")
            row.pack(fill="x", padx=12, pady=2)
            row.grid_columnconfigure(0, weight=1)
            row.grid_columnconfigure(1, weight=1)
            row.grid_columnconfigure(2, weight=1)

            ctk.CTkLabel(row, text=BUTTON_LABELS[btn], font=("Segoe UI", 11), text_color="#E2E8F0").grid(row=0, column=0, padx=8, sticky="w")

            gp_menu = ctk.CTkOptionMenu(
                row,
                values=remap_choices,
                width=170,
                command=lambda _val, b=btn: self._on_mapping_changed(),
            )
            gp_menu.grid(row=0, column=1, padx=6, pady=2, sticky="w")
            self.btn_remap_menus[btn] = gp_menu

            kb_menu = ctk.CTkOptionMenu(
                row,
                values=AVAILABLE_KB_MOUSE_ACTIONS,
                width=170,
                command=lambda _val, b=btn: self._on_mapping_changed(),
            )
            kb_menu.grid(row=0, column=2, padx=6, pady=2, sticky="w")
            self.kb_bind_menus[btn] = kb_menu

    def _make_slider(self, parent, label: str, from_: int, to: int, cmd) -> tuple[ctk.CTkSlider, ctk.CTkLabel]:
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=4)
        ctk.CTkLabel(row, text=label, width=175, anchor="w", font=("Segoe UI", 12)).pack(side="left")
        val_lbl = ctk.CTkLabel(row, text="0", width=45, anchor="e", font=("Consolas", 12))
        val_lbl.pack(side="right")
        slider = ctk.CTkSlider(row, from_=from_, to=to, number_of_steps=(to - from_), command=lambda _v: cmd())
        slider.pack(side="right", fill="x", expand=True, padx=(8, 8))
        return slider, val_lbl

    # ------------------------------------------------------------------
    # Event Handlers & Sync
    # ------------------------------------------------------------------

    def _load_profile_into_widgets(self, p: GamepadProfile) -> None:
        self.profile_menu.set(p.name)
        self.lb_mode_menu.set(p.lightbar.mode)
        self.sl_red.set(p.lightbar.red)
        self.sl_green.set(p.lightbar.green)
        self.sl_blue.set(p.lightbar.blue)
        self.sl_brightness.set(int(round(p.lightbar.brightness * 100)))
        self.sl_speed.set(int(round(p.lightbar.speed * 10)))

        self._set_switch(self.sw_charging_pulse, p.lightbar.charging_pulse)
        self._set_switch(self.sw_low_bat_flash, p.lightbar.low_battery_flash)

        self.output_mode_menu.set(p.output_mode)
        self._set_switch(self.sw_swap_l, p.swap_l1_l2)
        self._set_switch(self.sw_swap_r, p.swap_r1_r2)
        self._set_switch(self.sw_swap_sticks, p.left_stick.swap_sticks)
        self._set_switch(self.sw_rs_mouse, p.right_stick_mouse)

        self.sl_ls_dz.set(int(round(p.left_stick.deadzone * 100)))
        self.sl_rs_dz.set(int(round(p.right_stick.deadzone * 100)))
        self.sl_ls_sens.set(int(round(p.left_stick.sensitivity * 10)))
        self.sl_rs_sens.set(int(round(p.right_stick.sensitivity * 10)))
        self._set_switch(self.sw_lt_hair, p.left_trigger.hair_trigger)
        self._set_switch(self.sw_rt_hair, p.right_trigger.hair_trigger)
        self._set_switch(self.sw_invert_ry, p.right_stick.invert_y)

        for btn in ALL_BUTTONS:
            self.btn_remap_menus[btn].set(p.button_remaps.get(btn, btn))
            self.kb_bind_menus[btn].set(p.kb_mouse_bindings.get(btn, "None"))

        self._sync_slider_labels()

    @staticmethod
    def _set_switch(sw: ctk.CTkSwitch, value: bool) -> None:
        if value:
            sw.select()
        else:
            sw.deselect()

    def _sync_slider_labels(self) -> None:
        r = int(self.sl_red.get())
        g = int(self.sl_green.get())
        b = int(self.sl_blue.get())
        self.lbl_red.configure(text=str(r))
        self.lbl_green.configure(text=str(g))
        self.lbl_blue.configure(text=str(b))
        self.lbl_brightness.configure(text=f"{int(self.sl_brightness.get())}%")
        self.lbl_speed.configure(text=f"{self.sl_speed.get() / 10.0:.1f}x")
        hex_c = f"#{r:02x}{g:02x}{b:02x}"
        txt_c = "#000000" if (r * 0.299 + g * 0.587 + b * 0.114) > 150 else "#FFFFFF"
        self.lb_hex_preview.configure(text=f"  {hex_c.upper()}  ", fg_color=hex_c, text_color=txt_c)

        self.lbl_ls_dz.configure(text=f"{int(self.sl_ls_dz.get())}%")
        self.lbl_rs_dz.configure(text=f"{int(self.sl_rs_dz.get())}%")
        self.lbl_ls_sens.configure(text=f"{self.sl_ls_sens.get() / 10.0:.1f}x")
        self.lbl_rs_sens.configure(text=f"{self.sl_rs_sens.get() / 10.0:.1f}x")

    def _on_lightbar_studio_edit(self) -> None:
        """Called when the user edits controls in Light Bar Studio; yields charging override."""
        if bool(self.sw_charging_pulse.get()):
            self.sw_charging_pulse.deselect()
        self._on_lightbar_changed()

    def _on_lightbar_changed(self) -> None:
        self._sync_slider_labels()
        lb = self.active_profile.lightbar
        lb.mode = self.lb_mode_menu.get()
        lb.red = int(self.sl_red.get())
        lb.green = int(self.sl_green.get())
        lb.blue = int(self.sl_blue.get())
        lb.brightness = int(self.sl_brightness.get()) / 100.0
        lb.speed = self.sl_speed.get() / 10.0
        lb.charging_pulse = bool(self.sw_charging_pulse.get())
        lb.low_battery_flash = bool(self.sw_low_bat_flash.get())
        self.manager.set_lightbar_config(lb)

    def _apply_preset_color(self, r: int, g: int, b: int) -> None:
        self.sl_red.set(r)
        self.sl_green.set(g)
        self.sl_blue.set(b)
        if self.lb_mode_menu.get() == LightBarMode.OFF.value:
            self.lb_mode_menu.set(LightBarMode.STATIC.value)
        self._on_lightbar_studio_edit()

    def _turn_off_lightbar(self) -> None:
        self.lb_mode_menu.set(LightBarMode.OFF.value)
        self._on_lightbar_studio_edit()

    def _on_mapping_changed(self) -> None:
        self._sync_slider_labels()
        p = self.active_profile
        p.output_mode = self.output_mode_menu.get()
        p.swap_l1_l2 = bool(self.sw_swap_l.get())
        p.swap_r1_r2 = bool(self.sw_swap_r.get())
        p.left_stick.swap_sticks = bool(self.sw_swap_sticks.get())
        p.right_stick_mouse = bool(self.sw_rs_mouse.get())

        p.left_stick.deadzone = int(self.sl_ls_dz.get()) / 100.0
        p.right_stick.deadzone = int(self.sl_rs_dz.get()) / 100.0
        p.left_stick.sensitivity = self.sl_ls_sens.get() / 10.0
        p.right_stick.sensitivity = self.sl_rs_sens.get() / 10.0
        p.left_trigger.hair_trigger = bool(self.sw_lt_hair.get())
        p.right_trigger.hair_trigger = bool(self.sw_rt_hair.get())
        p.right_stick.invert_y = bool(self.sw_invert_ry.get())

        for btn in ALL_BUTTONS:
            p.button_remaps[btn] = self.btn_remap_menus[btn].get()
            kb_val = self.kb_bind_menus[btn].get()
            if kb_val == "None":
                p.kb_mouse_bindings.pop(btn, None)
            else:
                p.kb_mouse_bindings[btn] = kb_val

    def _on_profile_selected(self, name: str) -> None:
        if name in self.store.profiles:
            self.store.active_profile_name = name
            self.active_profile = self.store.get_active()
            self._load_profile_into_widgets(self.active_profile)
            self.manager.set_lightbar_config(self.active_profile.lightbar)
            self.store.save()

    def _save_active_profile(self) -> None:
        self._on_lightbar_changed()
        self._on_mapping_changed()
        self.store.upsert(self.active_profile, set_active=True)

    def _save_profile_as(self) -> None:
        dlg = ctk.CTkInputDialog(text="Enter a name for the new profile:", title="Save Profile As")
        name = (dlg.get_input() or "").strip()
        if not name:
            return
        self._on_lightbar_changed()
        self._on_mapping_changed()
        cloned = GamepadProfile.from_dict(self.active_profile.to_dict())
        cloned.name = name
        self.store.upsert(cloned, set_active=True)
        self.active_profile = cloned
        self.profile_menu.configure(values=list(self.store.profiles.keys()))
        self.profile_menu.set(name)

    def _delete_profile(self) -> None:
        if len(self.store.profiles) <= 1:
            messagebox.showinfo("Cannot Delete", "At least one profile must remain.")
            return
        self.store.delete(self.active_profile.name)
        self.active_profile = self.store.get_active()
        self.profile_menu.configure(values=list(self.store.profiles.keys()))
        self._load_profile_into_widgets(self.active_profile)
        self.manager.set_lightbar_config(self.active_profile.lightbar)

    def _refresh_device_dropdown(self, devices: List[DetectedDevice]) -> None:
        self._devices = devices
        mapping: Dict[str, Optional[str]] = {"Auto-Detect Best Controller": None}
        labels = ["Auto-Detect Best Controller"]
        for d in devices:
            labels.append(d.label)
            mapping[d.label] = d.device_id
        self._device_label_to_id = mapping
        self.device_combo.configure(values=labels)
        if self.device_combo.get() not in mapping:
            self.device_combo.set("Auto-Detect Best Controller")

    def _on_device_selected(self, label: str) -> None:
        self.manager.select_device(self._device_label_to_id.get(label))

    def _manual_rescan(self) -> None:
        devices = scan_devices()
        self._refresh_device_dropdown(devices)
        self.manager.select_device(self._device_label_to_id.get(self.device_combo.get()))

    def _refresh_vigem_badge(self) -> None:
        if self.mapper.vigem_available:
            self.vigem_badge.configure(text="ViGEmBus Ready", fg_color="#143326", text_color="#34D399")
            self.vigem_install_btn.pack_forget()
        else:
            self.vigem_badge.configure(text="ViGEmBus Missing", fg_color="#3B2314", text_color="#FBBF24")
            self.vigem_install_btn.pack(side="left")

    def _on_install_vigem(self) -> None:
        if self.mapper.reset_vigem_retry():
            self._refresh_vigem_badge()
            return
        ok, msg = launch_vigembus_installer()
        if ok:
            messagebox.showinfo("ViGEmBus Installer", f"{msg}\n\nAfter installing, click 'ViGEmBus Missing' or restart the app.")
            self.after(4000, self._retry_vigem)
        else:
            messagebox.showwarning("ViGEmBus Installer", msg)

    def _retry_vigem(self) -> None:
        if self.mapper.reset_vigem_retry():
            self._refresh_vigem_badge()

    def _test_rumble(self) -> None:
        self.manager.set_rumble(180, 180)
        self.after(900, lambda: self.manager.set_rumble(0, 0))

    # ------------------------------------------------------------------
    # Periodic UI Refresh (~30 FPS)
    # ------------------------------------------------------------------

    def _ui_tick(self) -> None:
        with self._state_lock:
            st = self._latest_state

        rgb = compute_lightbar_rgb(self.active_profile.lightbar, time.monotonic() - self._start_time, st)
        self.visualizer.update_view(st, rgb)

        led_stat = self.manager.last_led_status
        if self.active_profile.lightbar.charging_pulse and st.connected and st.is_charging:
            self.lb_output_status.configure(
                text=f"LED Output: {led_stat} | Overridden by Charging Pulse (turn off in Charging tab or pick a color)",
                text_color="#FBBF24",
            )
        else:
            ok_color = "#34D399" if led_stat.startswith("OK") else ("#F87171" if "failed" in led_stat.lower() else "#94A3B8")
            self.lb_output_status.configure(text=f"LED Output: {led_stat}", text_color=ok_color)

        if st.connected:
            self.conn_badge.configure(text=st.mode.value, fg_color="#123029", text_color="#34D399")
            self.device_info_label.configure(
                text=f"{st.device_name}  |  VID:{st.vid:04X} PID:{st.pid:04X}  |  Pkts:{st.packet_count}"
            )
            if st.battery_percent is not None:
                bolt = " ⚡ Charging" if st.is_charging else (" ✓ Full" if st.cable_connected else "")
                self.bat_pct_label.configure(text=f"{st.battery_percent}%{bolt}")
                self.bat_progress.set(st.battery_percent / 100.0)
                if st.is_charging:
                    self.bat_progress.configure(progress_color="#F59E0B")
                elif st.battery_percent <= 20:
                    self.bat_progress.configure(progress_color="#EF4444")
                else:
                    self.bat_progress.configure(progress_color="#22C55E")
            else:
                self.bat_pct_label.configure(text="N/A")
                self.bat_progress.set(0.0)
            self.bat_status_label.configure(text=st.battery_note or "Connected")
        else:
            self.conn_badge.configure(text="Disconnected", fg_color="#2A1F24", text_color="#F87171")
            self.bat_pct_label.configure(text="--%")
            self.bat_progress.set(0.0)
            self.bat_status_label.configure(text="No EvoFox Play 2 controller detected. Plug in USB-C or pair via Bluetooth (Home + Share).")
            self.device_info_label.configure(text="VID: ----  PID: ----  |  Packets: 0")

        if self._is_hidden_to_tray:
            self.tray.update_tooltip(f"EvoFox Play 2 Companion — {self._get_tray_status_text()}")

        self.after(33, self._ui_tick)

    def _get_tray_status_text(self) -> str:
        with self._state_lock:
            st = self._latest_state
        if not st.connected:
            return "Controller: Disconnected"
        if st.battery_percent is not None:
            chg = " (Charging)" if st.is_charging else ""
            return f"Battery: {st.battery_percent}%{chg} • {st.mode.value}"
        return f"Connected • {st.mode.value}"

    def _on_minimize_tray_toggled(self) -> None:
        self._minimize_to_tray = bool(self.sw_minimize_tray.get())

    def _on_window_unmap(self, event) -> None:
        if (
            event.widget is self
            and self._minimize_to_tray
            and not self._restoring
            and not self._is_hidden_to_tray
            and self.state() == "iconic"
        ):
            self.after(10, self._hide_to_tray)

    def _hide_to_tray(self) -> None:
        if self._restoring or self.state() != "iconic":
            return
        self._is_hidden_to_tray = True
        self.withdraw()
        self.tray.show()
        self.tray.update_tooltip(f"EvoFox Play 2 Companion — {self._get_tray_status_text()}")

    def _restore_from_tray(self) -> None:
        self._restoring = True
        self._is_hidden_to_tray = False
        self.tray.hide()
        self.deiconify()
        self.state("normal")
        self.lift()
        self.focus_force()
        self.after(200, lambda: setattr(self, "_restoring", False))

    def _on_close(self) -> None:
        self.tray.stop()
        self.manager.stop()
        self.mapper.release_virtual_device()
        self.destroy()
