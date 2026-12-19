"""
desktop.py - NBA Lab in its own window: no browser tab, no terminal.

Run it:   python desktop.py      (or the NBA Lab icon that setup_windows.ps1 puts on the desktop)

How it works: Streamlit still runs the app, hidden in the background, and only this computer
can reach it. pywebview shows it in a normal window using the browser engine that's already
part of Windows / macOS. Closing the window stops everything.
"""

import ctypes
import socket
import subprocess
import sys
import time
from pathlib import Path

import psutil
import requests
import webview
from filelock import FileLock, Timeout

PROJECT_DIR = Path(__file__).parent
ICON = PROJECT_DIR / "assets" / "icon.ico"
LOG = PROJECT_DIR / "data" / "logs" / "desktop.log"
WINDOWS = sys.platform == "win32"
START_LIMIT = 90  # seconds to wait for the app before giving up

PAGE = """<body style="margin:0;height:100vh;display:flex;align-items:center;justify-content:center;
background:#0f1318;color:#e9edf1;font-family:Segoe UI,system-ui,sans-serif;text-align:center"><div>
<div style="font-size:34px;font-weight:700">NBA Lab</div>
<div style="color:#a3adb8;margin-top:8px;max-width:520px">{message}</div></div></body>"""


def free_port():
    with socket.socket() as s:
        s.bind(("localhost", 0))
        return s.getsockname()[1]


def start_server(port):
    """Start Streamlit with no window of its own. What it prints goes to data/logs/desktop.log."""
    LOG.parent.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, "-m", "streamlit", "run", "app.py"]
    cmd += ["--server.port", str(port), "--server.headless", "true", "--server.fileWatcherType", "none"]
    with open(LOG, "w", encoding="utf-8") as log:
        return subprocess.Popen(
            cmd,
            cwd=PROJECT_DIR,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW if WINDOWS else 0,
        )


def stop_server(server):
    """Stop Streamlit and anything it started (a .venv's python is a starter for the real one)."""
    try:
        family = psutil.Process(server.pid)
        family = [*family.children(recursive=True), family]
    except psutil.NoSuchProcess:
        return
    for p in family:
        try:
            p.terminate()
        except psutil.NoSuchProcess:
            pass
    _, alive = psutil.wait_procs(family, timeout=5)
    for p in alive:
        p.kill()


def open_when_ready(window, server, port):
    """Swap the loading screen for the app as soon as the server answers."""
    window.events.shown.wait()  # the real window doesn't exist until now
    if WINDOWS:
        try:
            set_icon(window)
        except Exception as e:  # a missing icon is no reason not to open the app
            print(f"Couldn't set the icon: {e}")
    url = f"http://localhost:{port}"
    give_up = time.time() + START_LIMIT
    while time.time() < give_up and server.poll() is None:
        try:
            if requests.get(f"{url}/_stcore/health", timeout=2).ok:
                window.load_url(url)
                return
        except requests.RequestException:
            time.sleep(0.2)
    window.load_html(PAGE.format(message=f"The app didn't start. What went wrong is in {LOG}"))


def set_icon(window):
    """Our icon on the window and taskbar instead of Python's."""
    import clr

    clr.AddReference("System.Drawing")
    from System import Action
    from System.Drawing import Icon

    form = window.native
    form.Invoke(Action(lambda: setattr(form, "Icon", Icon(str(ICON)))))


def main():
    if WINDOWS:  # otherwise the taskbar groups us with every other Python program
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("nbalab.desktop")
    (PROJECT_DIR / "data").mkdir(exist_ok=True)
    lock = FileLock(PROJECT_DIR / "data" / "desktop.lock")
    try:
        lock.acquire(timeout=0)
    except Timeout:
        if WINDOWS:
            ctypes.windll.user32.MessageBoxW(0, "NBA Lab is already open.", "NBA Lab", 0x40)
        return
    port = free_port()
    server = start_server(port)
    try:
        webview.settings["ALLOW_DOWNLOADS"] = True  # chart images, recaps, scouting reports
        window = webview.create_window(
            "NBA Lab",
            html=PAGE.format(message="Getting the numbers ready..."),
            width=1400,
            height=900,
            min_size=(420, 600),
            background_color="#0f1318",
        )
        webview.start(open_when_ready, (window, server, port), private_mode=False)
    finally:
        stop_server(server)
        lock.release()


if __name__ == "__main__":
    main()
