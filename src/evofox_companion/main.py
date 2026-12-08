"""Application entry point for EvoFox Play 2 Companion."""

from __future__ import annotations

import sys
from pathlib import Path

# Support both package execution and frozen PyInstaller execution
if getattr(sys, "frozen", False):
    from evofox_companion.ui.app import EvoFoxCompanionApp
else:
    src_dir = Path(__file__).resolve().parent.parent
    if str(src_dir) not in sys.path:
        sys.path.insert(0, str(src_dir))
    from evofox_companion.ui.app import EvoFoxCompanionApp


def main() -> None:
    app = EvoFoxCompanionApp()
    app.mainloop()


if __name__ == "__main__":
    main()
