"""
phone.py - NBA Lab on your phone, free and private.

The app keeps running on this computer. Tailscale (tailscale.com, free for personal use) links
your own devices, and only devices signed in to your account can open it. Nothing is open to
the Wi-Fi or the internet: the app itself still only answers to this computer, and
`tailscale serve` passes it along.

    python phone.py link     connect the app to Tailscale, print the address and a QR code (once)
    python phone.py          run the copy of the app the phone uses (setup_windows.ps1 -Phone
                             starts this every time you log in). Log: data/logs/phone.log
"""

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

PROJECT_DIR = Path(__file__).parent
LOG = PROJECT_DIR / "data" / "logs" / "phone.log"
PORT = 8765  # fixed, so the address never changes
NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


def tailscale():
    """Where the Tailscale command is, or None if it isn't installed."""
    usual = [
        Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Tailscale" / "tailscale.exe",
        Path("/Applications/Tailscale.app/Contents/MacOS/Tailscale"),
    ]
    return shutil.which("tailscale") or next((str(p) for p in usual if p.exists()), None)


def my_name():
    """This computer's Tailscale name, like my-pc.tail1234.ts.net. None if it isn't connected."""
    exe = tailscale()
    if not exe:
        return None
    try:
        out = subprocess.run(
            [exe, "status", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
            creationflags=NO_WINDOW,
        )
        status = json.loads(out.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    if status.get("BackendState") != "Running":
        return None
    return (status.get("Self") or {}).get("DNSName", "").rstrip(".") or None


def link():
    """Tell Tailscale to pass this computer's address on to the app. It remembers, so once is enough."""
    if not tailscale():
        sys.exit("Tailscale isn't installed yet. Get it at https://tailscale.com/download")
    name = my_name()
    if not name:
        sys.exit("Tailscale isn't connected. Open it, sign in, then run this again.")
    # http, not https: traffic between your devices is already encrypted by Tailscale, and an https
    # certificate would put this computer's name on a public list
    done = subprocess.run([tailscale(), "serve", "--bg", "--http=80", f"http://127.0.0.1:{PORT}"])
    if done.returncode:
        sys.exit("Tailscale said no (see above). On Windows this needs a Terminal opened as administrator.")
    import segno

    url = f"http://{name}/"
    print(f"\nOn your phone, with Tailscale on, open:  {url}\n")
    segno.make(url).terminal(compact=True)


def run():
    """Run the app for the phone. Waits for Tailscale, which may start after we do."""
    LOG.parent.mkdir(parents=True, exist_ok=True)
    sys.stdout = sys.stderr = open(LOG, "w", encoding="utf-8", buffering=1)  # no window to print to
    name = my_name()
    while not name:
        print("Waiting for Tailscale...")
        time.sleep(15)
        name = my_name()
    serve(name)


def serve(name):
    """Streamlit only talks to pages opened from addresses it knows, so give it the Tailscale one."""
    from streamlit.web import cli

    os.chdir(PROJECT_DIR)
    options = {
        "server.port": PORT,
        "server.address": "localhost",
        "server.headless": "true",
        "server.corsAllowedOrigins": f"http://{name}",
    }
    sys.argv = ["streamlit", "run", "app.py", *(x for k, v in options.items() for x in (f"--{k}", str(v)))]
    print(f"Running for http://{name}/")
    cli.main()


if __name__ == "__main__":
    link() if sys.argv[1:] == ["link"] else run()
