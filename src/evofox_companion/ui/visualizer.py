"""Live 2D Canvas visualizer for EvoFox Play 2 controller inputs & glowing Light Bar."""

from __future__ import annotations

import tkinter as tk
from typing import Dict, Tuple

from ..models import ControllerState


def _rgb_hex(rgb: Tuple[int, int, int]) -> str:
    r, g, b = (max(0, min(255, int(c))) for c in rgb)
    return f"#{r:02x}{g:02x}{b:02x}"


class ControllerVisualizer(tk.Canvas):
    """Draws a stylized EvoFox Play 2 controller with live Light Bar and input highlights."""

    def __init__(self, master, width: int = 380, height: int = 260, **kwargs) -> None:
        super().__init__(
            master,
            width=width,
            height=height,
            bg="#151B26",
            highlightthickness=0,
            **kwargs,
        )
        self._canvas_width = width
        self._canvas_height = height
        self._items: Dict[str, int] = {}
        self._build_scene()

    def _build_scene(self) -> None:
        # Outer grips & body silhouette
        self.create_oval(32, 85, 130, 235, fill="#1E2636", outline="#2E3B52", width=2)
        self.create_oval(250, 85, 348, 235, fill="#1E2636", outline="#2E3B52", width=2)
        self.create_rectangle(75, 58, 305, 175, fill="#1E2636", outline="#2E3B52", width=2)
        # Smooth bridge
        self.create_oval(135, 132, 245, 185, fill="#151B26", outline="")

        # Shoulder bumpers L1 / R1 and analog L2 / R2 bars
        self._items["L1"] = self.create_rectangle(68, 38, 122, 54, fill="#263145", outline="#3E4E6C", width=1)
        self.create_text(95, 46, text="L1", fill="#9CA3AF", font=("Segoe UI", 8, "bold"))
        self._items["R1"] = self.create_rectangle(258, 38, 312, 54, fill="#263145", outline="#3E4E6C", width=1)
        self.create_text(285, 46, text="R1", fill="#9CA3AF", font=("Segoe UI", 8, "bold"))

        # L2 / R2 analog fill bars
        self.create_rectangle(68, 16, 122, 30, fill="#10151F", outline="#334155", width=1)
        self._items["L2_bar"] = self.create_rectangle(69, 17, 69, 29, fill="#00A8FF", outline="")
        self.create_text(52, 23, text="L2", fill="#94A3B8", font=("Segoe UI", 8, "bold"))

        self.create_rectangle(258, 16, 312, 30, fill="#10151F", outline="#334155", width=1)
        self._items["R2_bar"] = self.create_rectangle(259, 17, 259, 29, fill="#00A8FF", outline="")
        self.create_text(328, 23, text="R2", fill="#94A3B8", font=("Segoe UI", 8, "bold"))

        # Light Bar glow strip above touchpad
        self._items["lightbar_glow"] = self.create_rectangle(142, 49, 238, 63, fill="#00A8FF", outline="#00A8FF", width=3)
        self._items["lightbar_core"] = self.create_rectangle(145, 52, 235, 60, fill="#67D4FF", outline="")

        # Touchpad
        self._items["Touchpad"] = self.create_rectangle(140, 66, 240, 114, fill="#141923", outline="#3B4963", width=2)
        self.create_text(190, 90, text="TOUCHPAD", fill="#64748B", font=("Segoe UI", 7, "bold"))

        # Share & Options
        self._items["Share"] = self.create_oval(121, 70, 134, 86, fill="#2A3548", outline="#475569")
        self._items["Options"] = self.create_oval(246, 70, 259, 86, fill="#2A3548", outline="#475569")

        # Home / PS Button
        self._items["Home"] = self.create_oval(181, 132, 199, 150, fill="#2A3548", outline="#475569")
        self.create_text(190, 141, text="H", fill="#CBD5E1", font=("Segoe UI", 7, "bold"))

        # D-Pad
        self._items["DPad_Up"] = self.create_rectangle(82, 74, 98, 92, fill="#263145", outline="#3E4E6C")
        self._items["DPad_Down"] = self.create_rectangle(82, 108, 98, 126, fill="#263145", outline="#3E4E6C")
        self._items["DPad_Left"] = self.create_rectangle(64, 92, 82, 108, fill="#263145", outline="#3E4E6C")
        self._items["DPad_Right"] = self.create_rectangle(98, 92, 116, 108, fill="#263145", outline="#3E4E6C")

        # Face Buttons (Triangle, Circle, Cross, Square)
        face_specs = [
            ("Triangle", 290, 74, "▲", "#34D399"),
            ("Circle", 312, 96, "●", "#F87171"),
            ("Cross", 290, 118, "✕", "#60A5FA"),
            ("Square", 268, 96, "■", "#F472B6"),
        ]
        for name, cx, cy, glyph, accent in face_specs:
            self._items[name] = self.create_oval(cx - 10, cy - 10, cx + 10, cy + 10, fill="#263145", outline="#3E4E6C", width=1.5)
            self.create_text(cx, cy, text=glyph, fill=accent, font=("Segoe UI", 8, "bold"))

        # Left & Right Stick Wells
        self.create_oval(115, 130, 165, 180, fill="#111620", outline="#334155", width=2)
        self._items["L3"] = self.create_oval(131, 146, 149, 164, fill="#2F3B52", outline="#64748B", width=1.5)

        self.create_oval(215, 130, 265, 180, fill="#111620", outline="#334155", width=2)
        self._items["R3"] = self.create_oval(231, 146, 249, 164, fill="#2F3B52", outline="#64748B", width=1.5)

        # Status caption at bottom
        self._items["caption"] = self.create_text(
            190,
            238,
            text="Waiting for EvoFox Play 2...",
            fill="#94A3B8",
            font=("Segoe UI", 9),
        )

    def update_view(self, state: ControllerState, lightbar_rgb: Tuple[int, int, int]) -> None:
        """Refresh visualizer widgets from live ControllerState and Light Bar color."""
        hex_col = _rgb_hex(lightbar_rgb)
        if lightbar_rgb == (0, 0, 0):
            self.itemconfig(self._items["lightbar_glow"], fill="#1E293B", outline="#334155")
            self.itemconfig(self._items["lightbar_core"], fill="#1E293B")
        else:
            self.itemconfig(self._items["lightbar_glow"], fill=hex_col, outline=hex_col)
            self.itemconfig(self._items["lightbar_core"], fill=hex_col)

        active_fill = "#00A8FF"
        idle_fill = "#263145"

        for btn_name in (
            "L1",
            "R1",
            "Touchpad",
            "Share",
            "Options",
            "Home",
            "DPad_Up",
            "DPad_Down",
            "DPad_Left",
            "DPad_Right",
            "Triangle",
            "Circle",
            "Cross",
            "Square",
        ):
            pressed = state.buttons.get(btn_name, False)
            if btn_name == "Touchpad":
                fill = "#1E3A5F" if pressed else "#141923"
            else:
                fill = active_fill if pressed else idle_fill
            self.itemconfig(self._items[btn_name], fill=fill)

        # Analog trigger widths (52px max width)
        l2_w = int(round(state.l2_analog * 52))
        r2_w = int(round(state.r2_analog * 52))
        self.coords(self._items["L2_bar"], 69, 17, 69 + l2_w, 29)
        self.coords(self._items["R2_bar"], 259, 17, 259 + r2_w, 29)

        # Stick dot positions (center 140,155 and 240,155; max travel 15px)
        lx_c = 140 + state.left_x * 15
        ly_c = 155 + state.left_y * 15
        self.coords(self._items["L3"], lx_c - 9, ly_c - 9, lx_c + 9, ly_c + 9)
        self.itemconfig(self._items["L3"], fill=active_fill if state.buttons.get("L3") else "#2F3B52")

        rx_c = 240 + state.right_x * 15
        ry_c = 155 + state.right_y * 15
        self.coords(self._items["R3"], rx_c - 9, ry_c - 9, rx_c + 9, ry_c + 9)
        self.itemconfig(self._items["R3"], fill=active_fill if state.buttons.get("R3") else "#2F3B52")

        if state.connected:
            self.itemconfig(
                self._items["caption"],
                text=f"{state.mode.value}  |  LX:{state.left_x:+.2f} LY:{state.left_y:+.2f}  RX:{state.right_x:+.2f} RY:{state.right_y:+.2f}",
                fill="#CBD5E1",
            )
        else:
            self.itemconfig(self._items["caption"], text="No controller connected — plug in USB-C or pair via Bluetooth", fill="#64748B")
