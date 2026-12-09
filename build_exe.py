"""Build EvoFoxPlay2Companion.exe and compile EvoFoxPlay2CompanionSetup.exe via Inno Setup."""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

from installer.make_icon import generate_icon


def _find_vgamepad_assets() -> tuple[Path | None, Path | None]:
    spec = importlib.util.find_spec("vgamepad")
    if not spec or not spec.origin:
        return None, None
    vg_dir = Path(spec.origin).parent
    dll_x64 = vg_dir / "win" / "vigem" / "client" / "x64" / "ViGEmClient.dll"
    msi_x64 = vg_dir / "win" / "vigem" / "install" / "x64" / "ViGEmBusSetup_x64.msi"
    return (dll_x64 if dll_x64.exists() else None), (msi_x64 if msi_x64.exists() else None)


def find_iscc() -> Path | None:
    """Locate Inno Setup command-line compiler (ISCC.exe)."""
    which = shutil.which("ISCC.exe") or shutil.which("iscc")
    if which:
        return Path(which)
    candidates = [
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Inno Setup 6" / "ISCC.exe",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Inno Setup 6" / "ISCC.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
    ]
    for c in candidates:
        if c.is_file():
            return c
    return None


def main() -> int:
    root = Path(__file__).resolve().parent
    icon_path = generate_icon(root / "assets" / "evofox_play2.ico")
    dll_x64, msi_x64 = _find_vgamepad_assets()

    # 1. Build main application executable
    app_entry = root / "src" / "evofox_companion" / "main.py"
    app_cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name",
        "EvoFoxPlay2Companion",
        "--icon",
        str(icon_path),
        "--paths",
        str(root / "src"),
        "--collect-all",
        "customtkinter",
        "--add-data",
        f"{icon_path};.",
        "--hidden-import",
        "hid",
        "--hidden-import",
        "pystray",
        "--hidden-import",
        "pystray._win32",
        "--hidden-import",
        "vgamepad",
        "--hidden-import",
        "vgamepad.api",
        "--hidden-import",
        "vgamepad.win",
        "--hidden-import",
        "vgamepad.win.virtual_gamepad",
        "--hidden-import",
        "vgamepad.win.vigem_client",
    ]
    if dll_x64:
        app_cmd.extend(["--add-binary", f"{dll_x64};vgamepad/win/vigem/client/x64"])
    if msi_x64:
        app_cmd.extend(["--add-data", f"{msi_x64};vgamepad/win/vigem/install/x64"])
    app_cmd.append(str(app_entry))

    print("Building main executable:", " ".join(app_cmd))
    rc = subprocess.call(app_cmd, cwd=str(root))
    if rc != 0:
        return rc

    # 2. Compile traditional Windows Setup Wizard using Inno Setup (ISCC.exe)
    iscc = find_iscc()
    if iscc is None:
        print("Error: Inno Setup 6 (ISCC.exe) not found.")
        return 1

    iss_file = root / "installer" / "EvoFoxPlay2Companion.iss"
    iscc_cmd = [str(iscc)]
    if msi_x64:
        iscc_cmd.append(f"/DViGEmMsiPath={msi_x64}")
    iscc_cmd.append(str(iss_file))

    print("Compiling Inno Setup installer:", " ".join(iscc_cmd))
    return subprocess.call(iscc_cmd, cwd=str(root))


if __name__ == "__main__":
    raise SystemExit(main())
