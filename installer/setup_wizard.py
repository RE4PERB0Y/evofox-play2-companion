"""Windows Setup Wizard installer for EvoFox Play 2 Companion."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Callable, Optional, Tuple

import customtkinter as ctk

APP_NAME = "EvoFox Play 2 Companion"
APP_VERSION = "1.0.0"
APP_PUBLISHER = "EvoFox Companion"
EXE_FILENAME = "EvoFoxPlay2Companion.exe"
UNINSTALL_REG_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\EvoFoxPlay2Companion"


def get_bundled_resource(relative_path: str) -> Optional[Path]:
    """Resolve bundled files in frozen PyInstaller mode or source tree."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidate = Path(meipass) / relative_path
        if candidate.exists():
            return candidate
    root = Path(__file__).resolve().parent.parent
    for base in (root, root / "dist"):
        candidate = base / relative_path
        if candidate.exists():
            return candidate
    return None


def default_install_dir() -> Path:
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        return Path(local_app) / "Programs" / "EvoFoxPlay2Companion"
    return Path.home() / "EvoFoxPlay2Companion"


def is_vigembus_installed() -> bool:
    """Quickly check Windows registry/driver store for ViGEmBus."""
    if sys.platform != "win32":
        return False
    try:
        import winreg

        for root_key in (winreg.HKEY_LOCAL_MACHINE,):
            for sub in (
                r"SYSTEM\CurrentControlSet\Services\ViGEmBus",
                r"SOFTWARE\Nefarius Software Solutions e.U.\ViGEm Bus Driver",
            ):
                try:
                    with winreg.OpenKey(root_key, sub):
                        return True
                except OSError:
                    continue
    except Exception:
        pass
    return False


def create_windows_shortcut(
    shortcut_path: Path,
    target_path: Path,
    icon_path: Optional[Path] = None,
    description: str = APP_NAME,
) -> None:
    """Create a Windows .lnk shortcut using WScript.Shell via PowerShell."""
    shortcut_path.parent.mkdir(parents=True, exist_ok=True)
    sc = str(shortcut_path).replace("'", "''")
    tgt = str(target_path).replace("'", "''")
    wd = str(target_path.parent).replace("'", "''")
    desc = description.replace("'", "''")
    ico = str(icon_path or target_path).replace("'", "''")

    ps_script = (
        f"$ws = New-Object -ComObject WScript.Shell; "
        f"$s = $ws.CreateShortcut('{sc}'); "
        f"$s.TargetPath = '{tgt}'; "
        f"$s.WorkingDirectory = '{wd}'; "
        f"$s.Description = '{desc}'; "
        f"$s.IconLocation = '{ico}'; "
        f"$s.Save()"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
        check=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def register_windows_uninstaller(
    install_dir: Path,
    installed_exe: Path,
    uninstall_bat: Path,
    icon_path: Optional[Path] = None,
) -> None:
    """Register application in HKCU Uninstall so it appears in Windows Settings -> Apps."""
    if sys.platform != "win32":
        return
    import winreg

    size_kb = max(1, installed_exe.stat().st_size // 1024)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_REG_KEY) as key:
        winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
        winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, APP_VERSION)
        winreg.SetValueEx(key, "Publisher", 0, winreg.REG_SZ, APP_PUBLISHER)
        winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, str(install_dir))
        winreg.SetValueEx(key, "DisplayIcon", 0, winreg.REG_SZ, str(icon_path or installed_exe))
        winreg.SetValueEx(key, "UninstallString", 0, winreg.REG_SZ, f'cmd.exe /c "{uninstall_bat}"')
        winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(key, "EstimatedSize", 0, winreg.REG_DWORD, size_kb)


def write_uninstaller_script(
    uninstall_bat: Path,
    install_dir: Path,
    desktop_lnk: Optional[Path],
    start_menu_dir: Optional[Path],
) -> None:
    """Generate a clean Uninstall.bat script."""
    lines = [
        "@echo off",
        "echo Uninstalling EvoFox Play 2 Companion...",
        f'taskkill /IM "{EXE_FILENAME}" /F >nul 2>&1',
        f'reg delete "HKCU\\{UNINSTALL_REG_KEY}" /f >nul 2>&1',
    ]
    if desktop_lnk:
        lines.append(f'if exist "{desktop_lnk}" del /f /q "{desktop_lnk}"')
    if start_menu_dir:
        lines.append(f'if exist "{start_menu_dir}" rmdir /s /q "{start_menu_dir}"')
    lines.extend([
        "echo Removal complete.",
        f'start "" /b cmd /c "timeout /t 2 >nul & rmdir /s /q ""{install_dir}"""',
    ])
    uninstall_bat.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")


def install_application(
    payload_exe: Path,
    install_dir: Path,
    icon_src: Optional[Path] = None,
    create_desktop_shortcut: bool = True,
    create_start_menu_shortcut: bool = True,
    register_uninstall: bool = True,
    on_progress: Optional[Callable[[float, str], None]] = None,
) -> Tuple[Path, Path]:
    """Copy application files, create shortcuts, and register Windows uninstaller."""
    def _report(pct: float, msg: str) -> None:
        if on_progress:
            on_progress(pct, msg)

    _report(0.15, "Preparing installation directory...")
    install_dir.mkdir(parents=True, exist_ok=True)
    target_exe = install_dir / EXE_FILENAME

    _report(0.40, f"Copying {EXE_FILENAME}...")
    shutil.copy2(payload_exe, target_exe)

    target_icon: Optional[Path] = None
    if icon_src and icon_src.exists():
        target_icon = install_dir / "evofox_play2.ico"
        shutil.copy2(icon_src, target_icon)

    desktop_lnk: Optional[Path] = None
    if create_desktop_shortcut:
        _report(0.60, "Creating Desktop shortcut...")
        desktop_dir = Path.home() / "Desktop"
        desktop_lnk = desktop_dir / f"{APP_NAME}.lnk"
        create_windows_shortcut(desktop_lnk, target_exe, icon_path=target_icon)

    start_menu_dir: Optional[Path] = None
    if create_start_menu_shortcut:
        _report(0.75, "Creating Start Menu shortcuts...")
        appdata = os.environ.get("APPDATA") or str(Path.home())
        start_menu_dir = Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / APP_NAME
        create_windows_shortcut(start_menu_dir / f"{APP_NAME}.lnk", target_exe, icon_path=target_icon)

    uninstall_bat = install_dir / "Uninstall.bat"
    _report(0.88, "Creating uninstaller...")
    write_uninstaller_script(uninstall_bat, install_dir, desktop_lnk, start_menu_dir)

    if start_menu_dir is not None:
        create_windows_shortcut(
            start_menu_dir / f"Uninstall {APP_NAME}.lnk",
            uninstall_bat,
            icon_path=target_icon,
            description=f"Uninstall {APP_NAME}",
        )

    if register_uninstall:
        _report(0.95, "Registering in Windows Apps & Features...")
        register_windows_uninstaller(install_dir, target_exe, uninstall_bat, icon_path=target_icon)

    _report(1.0, "Installation complete!")
    return target_exe, uninstall_bat


# ---------------------------------------------------------------------------
# Setup Wizard GUI
# ---------------------------------------------------------------------------

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


class EvoFoxSetupWizard(ctk.CTk):
    """Modern dark-themed setup wizard for EvoFox Play 2 Companion."""

    def __init__(self) -> None:
        super().__init__()
        self.title(f"{APP_NAME} Setup (v{APP_VERSION})")
        self.geometry("620x470")
        self.resizable(False, False)
        self.configure(fg_color="#0F131A")

        icon_path = get_bundled_resource("evofox_play2.ico") or get_bundled_resource("assets/evofox_play2.ico")
        if icon_path and icon_path.exists():
            try:
                self.iconbitmap(str(icon_path))
            except Exception:
                pass

        self._payload_exe = get_bundled_resource(EXE_FILENAME) or get_bundled_resource(f"dist/{EXE_FILENAME}")
        self._vigem_msi = get_bundled_resource("ViGEmBusSetup_x64.msi")
        self._icon_src = icon_path
        self._vigem_present = is_vigembus_installed()
        self._installed_exe: Optional[Path] = None
        self._installing = False

        self._build_ui()

    def _build_ui(self) -> None:
        # Banner
        banner = ctk.CTkFrame(self, fg_color="#151B26", corner_radius=12)
        banner.pack(fill="x", padx=18, pady=(16, 10))
        ctk.CTkLabel(
            banner,
            text="EVOFOX PLAY 2 COMPANION  //  SETUP",
            font=("Segoe UI", 18, "bold"),
            text_color="#F8FAFC",
        ).pack(anchor="w", padx=18, pady=(14, 2))
        ctk.CTkLabel(
            banner,
            text=f"Version {APP_VERSION}  •  Battery & Charging Monitor, Light Bar Studio, and Gamepad Remapper",
            font=("Segoe UI", 11),
            text_color="#94A3B8",
        ).pack(anchor="w", padx=18, pady=(0, 14))

        # Body Card
        body = ctk.CTkFrame(self, fg_color="#151B26", corner_radius=12)
        body.pack(fill="both", expand=True, padx=18, pady=(0, 12))

        ctk.CTkLabel(body, text="Destination Folder", font=("Segoe UI", 12, "bold"), text_color="#CBD5E1").pack(
            anchor="w", padx=18, pady=(16, 6)
        )
        dir_row = ctk.CTkFrame(body, fg_color="transparent")
        dir_row.pack(fill="x", padx=18, pady=(0, 14))
        self.dir_entry = ctk.CTkEntry(dir_row, height=34, fg_color="#0F131A", border_color="#2B374E")
        self.dir_entry.insert(0, str(default_install_dir()))
        self.dir_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(dir_row, text="Browse...", width=90, height=34, fg_color="#253044", command=self._browse_dir).pack(side="right")

        ctk.CTkLabel(body, text="Installation Options", font=("Segoe UI", 12, "bold"), text_color="#CBD5E1").pack(
            anchor="w", padx=18, pady=(0, 6)
        )

        self.chk_desktop = ctk.CTkCheckBox(body, text="Create Desktop shortcut")
        self.chk_desktop.select()
        self.chk_desktop.pack(anchor="w", padx=18, pady=4)

        self.chk_start = ctk.CTkCheckBox(body, text="Create Start Menu shortcut & uninstaller")
        self.chk_start.select()
        self.chk_start.pack(anchor="w", padx=18, pady=4)

        vigem_suffix = "(Already Installed)" if self._vigem_present else "(Recommended for Xbox/DS4 remapping)"
        self.chk_vigem = ctk.CTkCheckBox(body, text=f"Install ViGEmBus Virtual Gamepad Driver {vigem_suffix}")
        if not self._vigem_present and self._vigem_msi is not None:
            self.chk_vigem.select()
        elif self._vigem_msi is None:
            self.chk_vigem.configure(state="disabled")
        self.chk_vigem.pack(anchor="w", padx=18, pady=4)

        self.chk_launch = ctk.CTkCheckBox(body, text=f"Launch {APP_NAME} when setup finishes")
        self.chk_launch.select()
        self.chk_launch.pack(anchor="w", padx=18, pady=(4, 14))

        self.progress = ctk.CTkProgressBar(body, height=12, corner_radius=6, fg_color="#0F131A", progress_color="#00A8FF")
        self.progress.pack(fill="x", padx=18, pady=(4, 6))
        self.progress.set(0.0)

        self.status_lbl = ctk.CTkLabel(body, text="Ready to install.", font=("Segoe UI", 11), text_color="#94A3B8", anchor="w")
        self.status_lbl.pack(fill="x", padx=18, pady=(0, 12))

        # Footer Buttons
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.pack(fill="x", padx=18, pady=(0, 16))
        self.btn_cancel = ctk.CTkButton(footer, text="Cancel", width=100, fg_color="#253044", command=self.destroy)
        self.btn_cancel.pack(side="right", padx=(8, 0))
        self.btn_install = ctk.CTkButton(footer, text="Install", width=140, command=self._start_install)
        self.btn_install.pack(side="right")

    def _browse_dir(self) -> None:
        chosen = filedialog.askdirectory(initialdir=self.dir_entry.get() or str(default_install_dir()))
        if chosen:
            self.dir_entry.delete(0, "end")
            self.dir_entry.insert(0, chosen)

    def _start_install(self) -> None:
        if self._installing:
            return
        if self._payload_exe is None or not self._payload_exe.exists():
            messagebox.showerror("Missing Payload", f"Could not find bundled {EXE_FILENAME}.")
            return

        install_dir = Path(self.dir_entry.get().strip() or str(default_install_dir()))
        self._installing = True
        self.btn_install.configure(state="disabled", text="Installing...")
        self.btn_cancel.configure(state="disabled")

        thread = threading.Thread(target=self._run_install, args=(install_dir,), daemon=True)
        thread.start()

    def _run_install(self, install_dir: Path) -> None:
        try:
            assert self._payload_exe is not None
            target_exe, _ = install_application(
                payload_exe=self._payload_exe,
                install_dir=install_dir,
                icon_src=self._icon_src,
                create_desktop_shortcut=bool(self.chk_desktop.get()),
                create_start_menu_shortcut=bool(self.chk_start.get()),
                register_uninstall=True,
                on_progress=lambda pct, msg: self.after(0, lambda p=pct, m=msg: self._update_progress(p, m)),
            )
            self._installed_exe = target_exe

            if bool(self.chk_vigem.get()) and self._vigem_msi and self._vigem_msi.exists():
                self.after(0, lambda: self._update_progress(0.98, "Launching ViGEmBus driver installer..."))
                subprocess.run(["msiexec", "/i", str(self._vigem_msi)], check=False)

            self.after(0, self._on_install_done)
        except Exception as exc:
            self.after(0, lambda e=exc: self._on_install_error(str(e)))

    def _update_progress(self, pct: float, msg: str) -> None:
        self.progress.set(pct)
        self.status_lbl.configure(text=msg)

    def _on_install_done(self) -> None:
        self._installing = False
        self.progress.set(1.0)
        self.status_lbl.configure(text="Installation complete!", text_color="#34D399")
        if bool(self.chk_launch.get()) and self._installed_exe and self._installed_exe.exists():
            try:
                subprocess.Popen([str(self._installed_exe)], cwd=str(self._installed_exe.parent))
            except Exception:
                pass
            self.destroy()
        else:
            self.btn_install.configure(state="normal", text="Finish", command=self.destroy)
            self.btn_cancel.configure(state="normal")

    def _on_install_error(self, err: str) -> None:
        self._installing = False
        self.status_lbl.configure(text=f"Error: {err}", text_color="#F87171")
        self.btn_install.configure(state="normal", text="Retry")
        self.btn_cancel.configure(state="normal")
        messagebox.showerror("Installation Failed", err)


def main() -> None:
    app = EvoFoxSetupWizard()
    app.mainloop()


if __name__ == "__main__":
    main()
