"""
codex_review.py - a second opinion from OpenAI's Codex, on the free ChatGPT plan.

Claude does the work and asks; Codex only reads and answers. How it's kept safe and free:
  - Codex gets a copy of the project's files that git tracks (or would), so .env and data/ aren't in it
  - it runs locked to that copy: it can't read anything else, write anything or use the internet.
    The lock is tested before every message, and nothing is sent if the test fails
  - it only runs on a ChatGPT login, never a paid API key
  - two rounds at most, then a person decides

Both sides are saved as they happen in data/codex/ (git ignores it, so chats stay on this computer).

Run it:    python codex_review.py "Is the matching safe?"              about the changes since main
           python codex_review.py "..." --base f5432a4                 about the changes since a commit
           python codex_review.py "Names are unique, see db" --reply   answer back, same conversation
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).parent
CHATS = HERE / "data" / "codex"
STATE = CHATS / "last.json"
MAX_ROUNDS = 2
OFF = ["apps", "browser_use", "computer_use", "hooks", "image_generation", "in_app_browser", "multi_agent", "plugins"]
LOCK = [
    'default_permissions="reviewer"',
    'permissions.reviewer.filesystem={":minimal"="read",":workspace_roots"={"."="read"}}',
    "permissions.reviewer.network.enabled=false",
]
if os.name == "nt":
    LOCK.append('windows.sandbox="mxc"')  # the Windows sandbox that needs no administrator setup
BRIEF = """You are reviewing a change to this project for its main developer. You can only read files: don't try to edit,
install or use the internet. Use the context tools, they're cheap: changes() lists what changed, changes(path) shows one file's
diff, outline(path) and show(path, name) give just the part you need, find(text) searches. Don't read whole files or all of
REVIEW.diff. CLAUDE.md explains the project: look up a section only if you need it.
Report real problems only, most serious first: what goes wrong, with which input, and the file and line. Say how sure you
are. If something is fine, don't list it. Skip style. Under 400 words.

"""


def find_codex():
    """Codex on the PATH, or where winget puts it (a window opened before the install doesn't know it yet)."""
    winget = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/WinGet/Packages"
    found = shutil.which("codex") or next(map(str, winget.glob("OpenAI.Codex_*/codex*msvc.exe")), None)
    if not found:
        sys.exit("Codex isn't installed.")
    return found


def run(args, cwd, text=None, timeout=60):
    env = {k: v for k, v in os.environ.items() if k not in ("OPENAI_API_KEY", "CODEX_API_KEY")}  # those cost money
    return subprocess.run(
        args, cwd=cwd, input=text, env=env, capture_output=True, encoding="utf-8", errors="replace", timeout=timeout
    )


def settings():
    return [x for line in LOCK for x in ("-c", line)]


def copy_project(folder, base):
    """Fresh copy of every file git tracks or would track, plus the change itself as REVIEW.diff."""
    shutil.rmtree(folder, ignore_errors=True)
    listed = run(["git", "ls-files", "-co", "--exclude-standard", "-z"], HERE).stdout.split("\0")
    for name in filter(None, listed):
        if (HERE / name).is_file():
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(HERE / name, folder / name)
    diff = run(["git", "diff", base], HERE)
    if diff.returncode:
        sys.exit(f"Can't compare with {base}: {diff.stderr.strip()}")
    (folder / "REVIEW.diff").write_text(diff.stdout, encoding="utf-8")


def check_lock(codex, folder):
    """Try the lock for real: a file in the copy must open, a file next to it must not, and nothing can be written."""
    outside = folder.parent / "outside.txt"
    outside.write_text("secret-canary", encoding="utf-8")
    (folder / "inside.txt").write_text("inside-canary", encoding="utf-8")

    def attempt(command):  # the same shell Codex uses
        shell = ["powershell.exe", "-NoProfile", "-Command", command] if os.name == "nt" else ["/bin/sh", "-c", command]
        return run([codex, "sandbox", *settings(), "-P", "reviewer", "--", *shell], folder).stdout

    can_read = "inside-canary" in attempt("cat inside.txt")
    leaked = "secret-canary" in attempt("cat ../outside.txt")
    attempt("echo hi> written.txt")
    wrote = (folder / "written.txt").exists()
    (folder / "inside.txt").unlink()
    if not can_read or leaked or wrote:
        sys.exit(
            f"The lock isn't working (reads the copy: {can_read}, leaks: {leaked}, writes: {wrote}). Nothing was sent."
        )


def ask(codex, folder, prompt, thread=None):
    """Send one message. Returns (answer, conversation id)."""
    args = [codex, "exec", "--json", "--skip-git-repo-check", "--ignore-user-config", *settings()]
    args += ["-c", 'approval_policy="never"', "-c", 'web_search="disabled"']
    args += [x for name in OFF for x in ("--disable", name)]
    # the context tools run outside the lock, so they're pointed at the copy and can't serve anything else
    tools = {"command": sys.executable, "args": [str(HERE / "context_mcp.py"), str(folder)]}
    args += [x for key, value in tools.items() for x in ("-c", f"mcp_servers.context.{key}={json.dumps(value)}")]
    args += [
        "-c",
        'mcp_servers.context.default_tools_approval_mode="approve"',
        "-c",
        "mcp_servers.context.required=true",
    ]
    args += ["resume", thread, "-"] if thread else ["-"]
    result = run(args, folder, prompt, timeout=900)
    answer, problem = "", result.stderr.strip()[-500:]
    for line in result.stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        item = event.get("item") or {}
        if event.get("type") == "thread.started":
            thread = event["thread_id"]
        elif event.get("type") == "item.completed" and item.get("type") == "agent_message":
            answer = item["text"]
        elif event.get("type") in ("error", "turn.failed"):
            problem = event.get("message") or json.dumps(event.get("error"))
    if result.returncode or not answer:
        raise RuntimeError(problem or "no answer")
    return answer, thread


def allowance(thread):
    """How much of the plan is used, from Codex's own record of the chat. Empty if it isn't there."""
    home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
    for file in home.glob(f"sessions/**/*{thread}.jsonl"):
        for line in reversed(file.read_text(encoding="utf-8").splitlines()):
            limit = ((json.loads(line).get("payload") or {}).get("rate_limits") or {}).get("primary")
            if limit:
                return f"{limit['used_percent']:.0f}% of the allowance used, resets {datetime.fromtimestamp(limit['resets_at']):%b %d}"
    return ""


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Ask Codex for a second opinion")
    parser.add_argument("message")
    parser.add_argument("--base", default="main", help="compare with this branch or commit (default: main)")
    parser.add_argument("--reply", action="store_true", help="continue the last conversation")
    args = parser.parse_args()

    codex = find_codex()
    login = run([codex, "login", "status"], HERE)
    if "using ChatGPT" not in login.stdout + login.stderr:
        sys.exit("Codex isn't logged in with ChatGPT. Run: codex login")

    CHATS.mkdir(parents=True, exist_ok=True)
    if args.reply:
        if not STATE.exists():
            sys.exit("No conversation to continue.")
        chat = json.loads(STATE.read_text(encoding="utf-8"))
        if chat["rounds"] >= MAX_ROUNDS:
            sys.exit(f"That's {MAX_ROUNDS} rounds: time for a person to decide.")
    else:
        chat = {"log": f"{datetime.now():%Y-%m-%d_%H%M%S}.md", "base": args.base, "rounds": 0, "thread": None}
    log = CHATS / chat["log"]

    def note(who, text):
        with log.open("a", encoding="utf-8") as f:
            f.write(f"## {who}, {datetime.now():%b %d %H:%M}\n\n{text}\n\n")

    # same place every time: a reply needs it there. resolve() turns Windows' short COMPUT~1 names into full ones,
    # because PowerShell can't open the short ones inside the lock
    folder = Path(tempfile.gettempdir()).resolve() / "codex-review" / "copy"
    copy_project(folder, chat["base"])
    check_lock(codex, folder)
    note("Claude", args.message)
    try:
        prompt = args.message if chat["thread"] else BRIEF + args.message
        answer, chat["thread"] = ask(codex, folder, prompt, chat["thread"])
    except (RuntimeError, subprocess.TimeoutExpired) as e:
        note("Codex didn't answer", str(e))
        sys.exit(f"Codex didn't answer: {e}")
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    note("Codex", answer)
    chat["rounds"] += 1
    STATE.write_text(json.dumps(chat), encoding="utf-8")
    print(answer)
    print(f"\n[round {chat['rounds']} of {MAX_ROUNDS}. {allowance(chat['thread'])}. Log: data/codex/{chat['log']}]")


if __name__ == "__main__":
    main()
