"""Profile persistence and built-in presets for EvoFox Play 2 Companion."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Dict, List

from .models import (
    DEFAULT_BUTTON_REMAPS,
    GamepadProfile,
    LightBarConfig,
    LightBarMode,
    StickSettings,
    TriggerSettings,
    VirtualOutputMode,
)


def get_config_dir() -> Path:
    candidates: List[Path] = []
    appdata = os.environ.get("APPDATA")
    if appdata:
        candidates.append(Path(appdata) / "EvoFoxPlay2Companion")
    local_appdata = os.environ.get("LOCALAPPDATA")
    if local_appdata:
        candidates.append(Path(local_appdata) / "EvoFoxPlay2Companion")
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).parent / "config")
    candidates.append(Path.cwd() / "config")
    candidates.append(Path(tempfile.gettempdir()) / "EvoFoxPlay2Companion")

    for candidate in candidates:
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            probe = candidate / ".write_probe"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            return candidate
        except OSError:
            continue

    return Path(tempfile.gettempdir())


def build_default_presets() -> List[GamepadProfile]:
    """Return built-in starter profiles."""
    fps_remaps = dict(DEFAULT_BUTTON_REMAPS)
    fps_profile = GamepadProfile(
        name="FPS Shooter (Hair Triggers + L1/L2 Swap)",
        output_mode=VirtualOutputMode.XBOX360.value,
        button_remaps=fps_remaps,
        swap_l1_l2=True,
        swap_r1_r2=True,
        left_stick=StickSettings(deadzone=0.06, sensitivity=1.05),
        right_stick=StickSettings(deadzone=0.05, sensitivity=1.25),
        left_trigger=TriggerSettings(deadzone=0.02, hair_trigger=True, hair_threshold=0.18),
        right_trigger=TriggerSettings(deadzone=0.02, hair_trigger=True, hair_threshold=0.18),
        lightbar=LightBarConfig(mode=LightBarMode.REACTIVE.value, red=255, green=65, blue=40),
    )

    nintendo_remaps = dict(DEFAULT_BUTTON_REMAPS)
    nintendo_remaps["Cross"] = "Circle"
    nintendo_remaps["Circle"] = "Cross"
    nintendo_remaps["Square"] = "Triangle"
    nintendo_remaps["Triangle"] = "Square"
    nintendo_profile = GamepadProfile(
        name="Swapped Face Buttons (Nintendo Style)",
        output_mode=VirtualOutputMode.XBOX360.value,
        button_remaps=nintendo_remaps,
        lightbar=LightBarConfig(mode=LightBarMode.STATIC.value, red=235, green=30, blue=60),
    )

    desktop_profile = GamepadProfile(
        name="Desktop Mouse & Media Remote",
        output_mode=VirtualOutputMode.KB_MOUSE_ONLY.value,
        right_stick_mouse=True,
        mouse_sensitivity=15.0,
        kb_mouse_bindings={
            "Cross": "Mouse_Left",
            "Circle": "Mouse_Right",
            "Square": "Space",
            "Triangle": "Enter",
            "L1": "VolumeDown",
            "R1": "VolumeUp",
            "Options": "MediaPlayPause",
            "Share": "Esc",
            "DPad_Up": "Up",
            "DPad_Down": "Down",
            "DPad_Left": "Left",
            "DPad_Right": "Right",
        },
        lightbar=LightBarConfig(mode=LightBarMode.BREATHING.value, red=120, green=90, blue=255),
    )

    return [
        GamepadProfile(name="Default (Xbox 360 Mode)", output_mode=VirtualOutputMode.XBOX360.value),
        GamepadProfile(
            name="Native PlayStation (DS4 Virtual)",
            output_mode=VirtualOutputMode.DS4.value,
            lightbar=LightBarConfig(mode=LightBarMode.STATIC.value, red=0, green=112, blue=255),
        ),
        fps_profile,
        nintendo_profile,
        desktop_profile,
    ]


class ProfileStore:
    """Loads and saves user profiles to disk."""

    def __init__(self, file_path: Path | None = None) -> None:
        self.path = file_path or (get_config_dir() / "profiles.json")
        self.profiles: Dict[str, GamepadProfile] = {}
        self.active_profile_name: str = "Default (Xbox 360 Mode)"
        self.load()

    def load(self) -> None:
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                items = [GamepadProfile.from_dict(p) for p in raw.get("profiles", [])]
                if items:
                    self.profiles = {p.name: p for p in items}
                    active = raw.get("active_profile", items[0].name)
                    self.active_profile_name = active if active in self.profiles else items[0].name
                    return
            except Exception:
                pass

        defaults = build_default_presets()
        self.profiles = {p.name: p for p in defaults}
        self.active_profile_name = defaults[0].name
        self.save()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "active_profile": self.active_profile_name,
            "profiles": [p.to_dict() for p in self.profiles.values()],
        }
        self.path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def get_active(self) -> GamepadProfile:
        return self.profiles.get(self.active_profile_name) or next(iter(self.profiles.values()))

    def upsert(self, profile: GamepadProfile, set_active: bool = True) -> None:
        self.profiles[profile.name] = profile
        if set_active:
            self.active_profile_name = profile.name
        self.save()

    def delete(self, name: str) -> None:
        if len(self.profiles) <= 1 or name not in self.profiles:
            return
        del self.profiles[name]
        if self.active_profile_name == name:
            self.active_profile_name = next(iter(self.profiles))
        self.save()
