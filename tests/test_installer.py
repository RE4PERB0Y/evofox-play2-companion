"""Unit tests for the Windows Setup Wizard installer and icon generator."""

from __future__ import annotations

from pathlib import Path

from installer.make_icon import generate_icon
from installer.setup_wizard import install_application
from evofox_companion.ui.tray import SystemTrayController, load_tray_icon_image


def test_generate_icon(tmp_path: Path) -> None:
    ico = generate_icon(tmp_path / "evofox.ico")
    assert ico.exists()
    assert ico.stat().st_size > 1000


def test_install_application_creates_files_and_uninstaller(tmp_path: Path) -> None:
    fake_payload = tmp_path / "payload" / "EvoFoxPlay2Companion.exe"
    fake_payload.parent.mkdir(parents=True)
    fake_payload.write_bytes(b"MZ-TEST-PAYLOAD")

    ico = generate_icon(tmp_path / "payload" / "evofox_play2.ico")
    install_dir = tmp_path / "installed_app"

    target_exe, uninstall_bat = install_application(
        payload_exe=fake_payload,
        install_dir=install_dir,
        icon_src=ico,
        create_desktop_shortcut=False,
        create_start_menu_shortcut=False,
        register_uninstall=False,
    )

    assert target_exe.exists()
    assert target_exe.read_bytes() == b"MZ-TEST-PAYLOAD"
    assert (install_dir / "evofox_play2.ico").exists()
    assert uninstall_bat.exists()
    bat_text = uninstall_bat.read_text(encoding="utf-8")
    assert "EvoFoxPlay2Companion.exe" in bat_text
    assert str(install_dir) in bat_text


def test_tray_icon_image_and_controller() -> None:
    img = load_tray_icon_image()
    assert img.size == (64, 64)

    tray = SystemTrayController(
        on_restore=lambda: None,
        on_exit=lambda: None,
        on_lightbar_off=lambda: None,
        get_status_text=lambda: "Battery: 81% (Charging)",
    )
    menu = tray._build_menu()
    assert menu is not None
