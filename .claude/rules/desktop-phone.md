---
paths:
  - "desktop.py"
  - "phone.py"
  - "daily.py"
  - "setup_windows.ps1"
---

# Desktop window, phone copy and setup

- In `desktop.py`, wait for `window.events.shown` before touching `window.native`.
- A `.venv` breaks if the folder moves: delete and rebuild it.
