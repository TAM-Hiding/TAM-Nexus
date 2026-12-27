"""Launch the operator-only overlay. Never loaded by the runner or root helpers."""
import os
from pathlib import Path
import sys

if not sys.flags.isolated or os.getuid() != os.geteuid() or os.getuid() in (0, 999, 1001):
    raise SystemExit("Use the isolated desktop launcher as the operator.")
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))

from nexus import desktop

if Path(desktop.__file__).resolve().parent != root / "nexus":
    raise SystemExit("Unexpected Nexus desktop installation.")
if sys.argv[1:] == ["--check"]:
    from PySide6 import __version__
    from PySide6.QtWidgets import QApplication
    from nexus import archive_reader, widgets

    app = QApplication([])
    if __version__ != "6.8.3" or widgets.icon("Nexus").pixmap(96, 96).isNull():
        raise SystemExit("Check the installed Qt environment and icon.")
    archive_reader.index_class()
    print("NX-014 desktop, icon and pinned ARC reader loaded. No source opened.")
elif len(sys.argv) == 1:
    sys.exit(desktop.main())
else:
    raise SystemExit("Unexpected desktop arguments.")
