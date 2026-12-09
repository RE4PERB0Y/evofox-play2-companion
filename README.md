<p align="center">
  <img src="docs/images/hero-banner.png" alt="EvoFox Play 2 Companion Banner" width="100%" />
</p>

<h1 align="center">EvoFox Play 2 Companion</h1>

<p align="center">
  <strong>Windows desktop companion &amp; installer for the Amkette EvoFox Play 2 wireless controller.</strong><br/>
  Monitor battery &amp; USB-C charging, customize the RGB Light Bar, and remap buttons, sticks, triggers, or keyboard/mouse actions.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011-0078D4?style=flat-square&logo=windows" alt="Windows 10/11" />
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/Installer-Inno%20Setup%206-22C55E?style=flat-square" alt="Inno Setup 6" />
  <img src="https://img.shields.io/badge/License-MIT-A855F7?style=flat-square" alt="MIT License" />
</p>

---

## What This Application Offers

The **Amkette EvoFox Play 2** does not ship with an official Windows companion utility. **EvoFox Play 2 Companion** fills that gap by giving Windows 10/11 users one lightweight app to monitor, customize, test, and remap their controller over both **Bluetooth** and **USB-C**:

| What You Can Do | How It Helps You |
| :--- | :--- |
| **Check Battery & Charging Live** | See exact battery percentage (`0–100%`), active USB-C charging status, estimated remaining hours (based on the 800 mAh / ~10h spec), and optional charging/low-battery LED alerts — stabilized against raw voltage flicker. |
| **Customize the RGB Light Bar** | Set any custom RGB color, pick from quick swatches, adjust brightness & animation speed, or switch between **Static**, **Breathing**, **Rainbow Cycle**, **Battery Indicator**, **Button Reactive**, and **Off** modes. |
| **Play Any PC Game (Xbox 360 / DS4 Mode)** | Emulate a virtual **Xbox 360** or **DualShock 4** controller via ViGEmBus so games without native PlayStation support recognize every button, trigger, and stick cleanly. |
| **Customize Your Gamepad Layout** | Remap any face button, D-pad, shoulder, touchpad click, or stick click; swap **L1 ↔ L2** / **R1 ↔ R2** or sticks; tune radial deadzones & stick sensitivity; and enable **Hair-Trigger** instant pulls for shooters. |
| **Use Your Controller as a Mouse & Remote** | Bind buttons to keyboard keys, media controls (Play/Pause, Volume), or mouse clicks — and toggle **Right Stick → Mouse Cursor** with zero extra drivers required. |
| **Save & Switch Profiles Instantly** | Includes 5 ready-to-use presets (*Default Xbox 360*, *Native DS4*, *FPS Shooter*, *Swapped Face Buttons*, *Desktop Mouse & Media Remote*) plus custom profile creation saved locally. |
| **Live Controller Tester & Diagnostics** | Watch every stick deflection, analog trigger pull, button press, and live Light Bar color in real time, plus run 1-click vibration motor and Light Bar flash tests. |
| **Traditional Windows Setup Installer** | Install via a standard Windows Setup Wizard (`EvoFoxPlay2CompanionSetup.exe`) with Desktop/Start Menu shortcuts, Windows Apps & Features uninstaller, and optional bundled **ViGEmBus** driver setup. |

---

## Under the Hood (Technical Features)

- **Battery & USB-C Charging Monitor**
  - Reads DualShock 4 HID input reports over **Bluetooth (`0x11` extended reports)** and **USB (`0x01`)**, plus fallback **XInput** detection.
  - Uses DS4Windows-compatible battery scaling (`0..11` when plugged in, `0..8` on battery) with majority-vote + hysteresis smoothing to eliminate ADC boundary flicker.
  - Displays live charging status, estimated remaining hours (800 mAh / ~10h Play 2 spec), raw HID battery byte diagnostics, and optional low-battery / charging Light Bar alerts.

- **Light Bar Studio**
  - Direct **Static RGB**, **Breathing**, **Rainbow Cycle**, **Battery Level Indicator**, **Button Reactive**, and **Off** modes.
  - Quick color swatches, brightness & effect speed sliders, hex preview, flash test, and a real-time 2D controller visualizer.
  - Sends Windows Bluetooth `0x11` output reports with `0xA2`-seeded IEEE CRC32 via `HidD_SetOutputReport` (control transfer) and USB `0x05` reports via HID write.

- **Gamepad Layout & Remapping**
  - **Virtual Controller Emulation (ViGEmBus):** Outputs as a virtual **Xbox 360** or **DualShock 4** controller with per-button remapping, `L1 ↔ L2` / `R1 ↔ R2` swaps, stick swaps, radial deadzones, sensitivity curves, Y-axis inversion, and hair-trigger snaps.
  - **Keyboard & Mouse Mapping (Driverless):** Binds any controller button to keyboard keys, media controls, or mouse clicks via Win32 `SendInput`, plus optional **Right Stick → Mouse Cursor** mode.
  - **Persistent Profiles:** Built-in presets (*Default Xbox 360*, *Native PlayStation DS4*, *FPS Shooter*, *Swapped Face Buttons*, *Desktop Mouse & Media Remote*) saved in `%APPDATA%\EvoFoxPlay2Companion\profiles.json`.

---

## Screenshots

<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/images/charging-dashboard.jpg" alt="Battery, Charging & Live Controller Preview" width="100%" /><br/>
      <sub><b>Charging &amp; Connection Dashboard</b> — Live battery telemetry, USB-C charging status, and real-time input + Light Bar preview.</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/images/gamepad-remap.png" alt="Gamepad Layout & Remapping Tab" width="100%" /><br/>
      <sub><b>Gamepad Layout &amp; Remap</b> — Virtual Xbox 360 / DS4 output, deadzones, hair-triggers, and keyboard/mouse bindings.</sub>
    </td>
  </tr>
</table>

---

## Installation (Windows)

1. Download **`EvoFoxPlay2CompanionSetup.exe`** from the **[Releases](../../releases/latest)** page.
2. Run **`EvoFoxPlay2CompanionSetup.exe`** and follow the setup wizard:
   - Choose install location, Desktop / Start Menu shortcuts, and optionally install the bundled **ViGEmBus Virtual Gamepad Driver** (recommended if you want virtual Xbox 360 / DS4 controller remapping in games).
3. Launch **EvoFox Play 2 Companion** from the Start Menu or Desktop.

### Connecting Your EvoFox Play 2
- **Bluetooth DS4 Mode (Recommended for Full Light Bar RGB & Battery %):**
  Hold **Home + Share** for 3 seconds until the Light Bar flashes rapidly, then pair **`Wireless Controller`** in Windows Bluetooth settings.
- **USB-C Wired Mode:**
  Plug in with a USB-C data cable. If Windows enumerates the controller in XInput mode rather than DS4 HID mode, standard XInput drivers do not expose Light Bar RGB or exact battery %, though full button/stick remapping and Keyboard/Mouse bindings still work.

---

## How to Use

1. **Connect Your Controller**
   - Launch **EvoFox Play 2 Companion**.
   - Pair over Bluetooth (`Home + Share`) or plug in via USB-C. The top-right badge will switch from `Disconnected` to `Bluetooth (DS4)`, `USB Wired (DS4)`, or `USB Wired (XInput)`.
   - If you have multiple controllers connected, pick the specific one from the top dropdown or click **Rescan**.

2. **Check Battery & Charging (`Charging & Connection` Tab)**
   - View the live battery percentage (`0–100%`), charging bolt indicator (`⚡ Charging`), and estimated remaining playtime in the top-left card.
   - Optionally toggle **Pulse Amber Light Bar while actively charging** or **Flash Red Light Bar below 15%**.
   - Use **Test Vibration (1s)** or **Flash Light Bar** to verify hardware communication anytime.

3. **Customize the Light Bar (`Light Bar Studio` Tab)**
   - Pick an effect mode: **Static**, **Breathing**, **Rainbow**, **Battery Indicator**, **Button Reactive**, or **Off**.
   - Click a quick color preset or drag the **Red / Green / Blue**, **Brightness %**, and **Effect Speed** sliders — the live controller preview and your physical Light Bar update in real time.
   - Click **Save Color to Profile** to remember your look. *(Note: stop DS4Windows if it is running simultaneously so both apps don't compete for the Light Bar LED.)*

4. **Customize Gamepad Layout & Keyboard/Mouse Mapping (`Gamepad Layout & Remap` Tab)**
   - **Virtual Controller Mode:** Choose `Virtual Xbox 360 (ViGEm)` (recommended for PC games) or `Virtual DualShock 4 (ViGEm)`. If the top bar shows `ViGEmBus Missing`, click **Install ViGEmBus** once to install the bundled driver.
   - **Swap & Tune:** Toggle `Swap L1 ↔ L2`, `Swap R1 ↔ R2`, `Swap L/R Sticks`, `L2/R2 Hair-Trigger`, and adjust stick deadzones & sensitivity curves.
   - **Remap Buttons & KB/M:** Use the per-button table to remap any physical button to another controller button and/or trigger a keyboard key, media control, or mouse click. Enable **Right Stick → Mouse** to control your desktop cursor with the controller.
   - Click **Save** or **New / Save As** to store custom profiles per game.

5. **Minimize to System Tray ("Show hidden icons")**
   - Keep **Minimize to System Tray** enabled (default) in the **Charging & Connection** tab.
   - Clicking the window's **Minimize (`—`)** button tucks the app cleanly into the Windows taskbar **Show hidden icons (`^`)** area while keeping your active profile, Light Bar effect, and remapping running in the background.
   - Click the tray icon to restore the window, or right-click it to check live battery status, turn off the Light Bar, or exit completely.

---

## Building from Source

### Prerequisites
- Windows 10 / 11 (64-bit)
- Python 3.11+
- [Inno Setup 6](https://jrsoftware.org/isinfo.php) (only required to compile `EvoFoxPlay2CompanionSetup.exe`)

### Setup & Run
```powershell
git clone https://github.com/RE4PERB0Y/evofox-play2-companion.git
cd evofox-play2-companion

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install customtkinter hidapi pillow pystray pytest pyinstaller
# Install vgamepad without blocking on its interactive MSI prompt:
$env:VGAMEPAD_SKIP_VIGEMBUS_INSTALL = "true"
.\.venv\Scripts\python.exe -m pip install --no-build-isolation vgamepad

# Run from source
.\.venv\Scripts\python.exe -m evofox_companion.main
```

### Run Unit Tests
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

### Build `.exe` and Windows Setup Installer
```powershell
.\.venv\Scripts\python.exe build_exe.py
```
Outputs:
- `dist\EvoFoxPlay2Companion.exe` — Standalone portable executable
- `dist\EvoFoxPlay2CompanionSetup.exe` — Inno Setup 6 Windows installer

---

## Project Structure

```text
evofox-play2-companion/
├── assets/
│   └── evofox_play2.ico               # Multi-resolution application icon
├── docs/images/
│   ├── hero-banner.png                # README hero banner
│   ├── logo.png                       # App icon PNG
│   ├── charging-dashboard.jpg         # Charging & Connection screenshot
│   └── gamepad-remap.png              # Gamepad Layout & Remap screenshot
├── installer/
│   ├── EvoFoxPlay2Companion.iss       # Inno Setup 6 installer script
│   ├── make_icon.py                   # Generates multi-size .ico asset
│   └── setup_wizard.py                # Alternative Python setup helper
├── src/evofox_companion/
│   ├── ds4_protocol.py                # DS4 USB/BT HID reports, CRC32 & BatterySmoother
│   ├── hid_manager.py                 # Device discovery, polling & HidD_SetOutputReport
│   ├── xinput_backend.py              # Win32 XInput fallback reader
│   ├── input_mapper.py                # Stick/trigger curves, ViGEmBus & SendInput KB/M
│   ├── models.py                      # State, Light Bar & Profile dataclasses
│   ├── profiles.py                    # Presets & JSON persistence
│   ├── main.py                        # Entry point
│   └── ui/
│       ├── app.py                     # Main CustomTkinter GUI
│       ├── tray.py                    # Windows system tray minimize/restore controller
│       └── visualizer.py              # Live 2D controller & Light Bar canvas
├── tests/
│   ├── test_installer.py
│   └── test_protocol_and_mapping.py
├── build_exe.py                       # PyInstaller + Inno Setup build pipeline
├── LICENSE.txt
└── pyproject.toml
```

---

## License

Released under the [MIT License](LICENSE.txt).
