import sys

if __package__ in (None, ""):
    # running as a script (e.g. the PyInstaller entry point): make the package importable
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from soundboard.app import main
else:
    from .app import main

sys.exit(main())
