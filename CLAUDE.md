# SoundBoard — instructions for Claude

- Read `DESIGN.md` first: it is the source of truth for requirements, architecture, UI and milestones.
- UI mockups live in `design/*.dc.html` (HTML with inline styles; `{{t.xxx}}` holes map to tokens in `design/theme.json`). Use them as the visual reference for layout, spacing, colors and Thai copy. Build the real UI with PySide6 widgets + QSS, not a web view.
- Stack: Python 3.11+, PySide6, sounddevice (WASAPI), PyAudioWPatch (loopback), soundfile, soxr, numpy, pynput, watchdog. Package with PyInstaller (onedir) + Inno Setup.
- Target OS: Windows 10/11 only. Virtual mic = VB-CABLE (installed separately, never bundled).
- Work milestone by milestone (DESIGN.md §9). Keep the audio callback allocation-free and Qt-free.
- UI text is Thai. Code, identifiers and comments in English.
- Run `pytest` before finishing each milestone.
