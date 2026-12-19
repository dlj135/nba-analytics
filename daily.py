"""
daily.py - the morning update, unattended.

Windows Task Scheduler runs this every day (setup_windows.ps1 sets that up). It does what
`python update.py` does, but writes what happened to data/logs/ because nobody is watching.

Exits with an error code if any step failed, so Task Scheduler shows the run as failed.
"""

import contextlib
import sys
import traceback
from datetime import datetime
from pathlib import Path

import update

LOG_DIR = Path(__file__).parent / "data" / "logs"
KEEP = 30  # logs to keep, newest first


def main():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log = LOG_DIR / f"update_{datetime.now():%Y-%m-%d_%H%M%S}.log"
    with (
        open(log, "w", encoding="utf-8", buffering=1) as f,
        contextlib.redirect_stdout(f),
        contextlib.redirect_stderr(f),
    ):
        try:
            finished = update.main()
        except Exception:
            traceback.print_exc()
            finished = False
    for old in sorted(LOG_DIR.glob("update_*.log"), reverse=True)[KEEP:]:
        old.unlink()
    text = log.read_text(encoding="utf-8")
    return 0 if finished and "FAILED" not in text and " failed (" not in text else 1


if __name__ == "__main__":
    sys.exit(main())
