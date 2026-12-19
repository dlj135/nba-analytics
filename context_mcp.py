"""
context_mcp.py - hands Claude and Codex just the piece of the project they need.

Reading app.py whole costs about 50,000 tokens. This is a small MCP server (the standard way to give an AI tools) that can
outline a file, show one function or page, find text, and show what changed. Both AIs use the same four tools, so
"see contracts.py, match" means the same thing to each.

It only reads, and only files git tracks or would track: never .env or data/. It runs on this computer and is free.

Set it up for Claude, once per computer, from the project folder:
    claude mcp add context -- "$PWD/.venv/Scripts/python.exe" "$PWD/context_mcp.py"       (Mac: .venv/bin/python)
Codex gets it from codex_review.py, pointed at its locked copy of the project.
"""

import ast
import re
import subprocess
import sys
from pathlib import Path

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent).resolve()
MAX_CHARS = 16_000  # one answer, about 4,000 tokens
MAX_MATCHES = 40
PAGE = re.compile(r"PAGE == '(\w+)'")  # app.py's pages are `if PAGE == ...` blocks

server = MCPServer(
    "context",
    instructions="Cheap access to this project's code. Start with changes() or outline(), then show() the one part you need. "
    "Read a whole file only if you really need all of it.",
)


def git(*args):
    r = subprocess.run(
        ["git", *args], cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace"
    )
    if r.returncode:
        raise ToolError(r.stderr.strip()[:300])
    return r.stdout


def files():
    """Every file that may be read. Codex's copy isn't a git folder, but it was made from this same list."""
    if (ROOT / ".git").exists():
        names = git("ls-files", "-co", "--exclude-standard", "-z").split("\0")
    else:
        names = [p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*")]
    return sorted(n for n in names if n and (ROOT / n).is_file() and (ROOT / n).resolve().is_relative_to(ROOT))


def text_of(path):
    name = path.replace("\\", "/").removeprefix("./")
    if name not in files():
        raise ToolError(f"{path} isn't a file in this project. outline() lists them")
    return (ROOT / name).read_text(encoding="utf-8", errors="replace")


def parts(path):
    """[(name, first line, last line, what it is)] for a Python file's functions, classes and pages, or a Markdown file's headings."""
    text = text_of(path)
    found = []
    if path.endswith(".py"):

        def add(node, name):
            first = min([node.lineno, *(d.lineno for d in getattr(node, "decorator_list", []))])
            is_code = isinstance(node, ast.FunctionDef | ast.ClassDef | ast.AsyncFunctionDef)
            about = (ast.get_docstring(node) or "").strip().split("\n")[0] if is_code else ""
            found.append((name, first, node.end_lineno, about))

        for node in ast.parse(text).body:
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                add(node, node.name)
                if isinstance(node, ast.ClassDef):
                    for inner in node.body:
                        if isinstance(inner, ast.FunctionDef | ast.AsyncFunctionDef):
                            add(inner, f"{node.name}.{inner.name}")
            elif (
                isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id.isupper()
            ):
                add(node, node.targets[0].id)
            elif isinstance(node, ast.If) and (page := PAGE.match(ast.unparse(node.test))):
                add(node, f"page:{page.group(1)}")
    elif path.endswith(".md"):
        lines, in_code, heads = text.splitlines(), False, []
        for i, line in enumerate(lines, 1):
            in_code ^= line.startswith("```")
            if not in_code and (m := re.match(r"(#+) (.+)", line)):
                heads.append((len(m.group(1)), m.group(2).strip(), i))
        for k, (level, name, i) in enumerate(heads):
            end = next((j - 1 for deeper, _, j in heads[k + 1 :] if deeper <= level), len(lines))
            found.append((name, i, end, ""))
    return found


def clip(lines, first, go_on="show(name='{n}-{last}')"):
    """Numbered lines, stopping at the size limit and saying where to go on."""
    out, size = [], 0
    for n, line in enumerate(lines, first):
        size += len(line) + 6
        if size > MAX_CHARS:
            return "\n".join(out) + "\n... cut off. Go on with " + go_on.format(n=n, last=first + len(lines) - 1)
        out.append(f"{n} {line}")
    return "\n".join(out)


@server.tool(structured_output=False)
def outline(path: str = "") -> str:
    """What's in the project (no path: every file and its size) or in one file (functions, pages or headings, with line numbers)."""
    if not path:
        return "\n".join(f"{n} {(ROOT / n).stat().st_size / 1000:.0f}KB" for n in files())
    found = parts(path)
    if not found:
        return f"No outline for this kind of file ({len(text_of(path).splitlines())} lines). Use find() or show() with lines like 1-60."
    return "\n".join(f"{a}-{b} {name}" + (f": {about[:90]}" if about else "") for name, a, b, about in found)


@server.tool(structured_output=False)
def show(path: str, name: str) -> str:
    """One part of a file. name = a function, class, CONSTANT, 'page:props' (an app.py page), a Markdown heading, or lines like '120-160'."""
    lines = text_of(path).splitlines()
    if m := re.fullmatch(r"(\d+)-(\d+)", name):
        first, last = max(int(m.group(1)), 1), int(m.group(2))
    else:
        hits = [p for p in parts(path) if p[0] == name] or [p for p in parts(path) if name.lower() in p[0].lower()]
        if not hits:
            raise ToolError(f"no '{name}' in {path}. outline('{path}') lists what's there")
        if len(hits) > 1 and hits[0][0] != name:
            return "Which one? " + ", ".join(f"{h[0]} ({h[1]}-{h[2]})" for h in hits[:20])
        _, first, last, _ = hits[0]
    return clip(lines[first - 1 : last], first)


@server.tool(structured_output=False)
def find(text: str, path: str = "") -> str:
    """Lines that contain this text (capitals don't matter), in one file or the whole project."""
    out, total = [], 0
    for name in [path] if path else files():
        for i, line in enumerate(text_of(name).splitlines(), 1):
            if text.lower() in line.lower():
                total += 1
                if len(out) < MAX_MATCHES:
                    out.append(f"{name}:{i} {line.strip()[:160]}")
    more = f"\n... {total - len(out)} more. Narrow it with path or longer text." if total > len(out) else ""
    return "\n".join(out) + more if out else "Nothing found."


@server.tool(structured_output=False)
def changes(path: str = "", base: str = "main", start: int = 1) -> str:
    """What changed since base. No path: each file with lines added and removed. With a path: that file's diff, from line start."""
    if (ROOT / ".git").exists():
        commit = git("rev-parse", "--verify", "--end-of-options", base + "^{commit}").strip()
        diff = git("diff", commit)
        new = [f"{n} (new, not committed: use show)" for n in git("ls-files", "-o", "--exclude-standard").splitlines()]
    else:  # Codex's copy: the change comes with it, base is already chosen
        diff, new = (ROOT / "REVIEW.diff").read_text(encoding="utf-8"), []
    each = {
        m.group(1): part
        for part in re.split(r"(?m)^(?=diff --git )", diff)
        if (m := re.match(r"diff --git .* b/(.+)", part))
    }
    if path:
        if path not in each:
            return f"{path} didn't change."
        return clip(each[path].splitlines()[start - 1 :], start, "changes(path, start={n})")
    count = lambda part, sign: len(re.findall(rf"(?m)^\{sign}(?!\{sign}\{sign} )", part))  # noqa: E731
    return "\n".join([f"{n} +{count(p, '+')} -{count(p, '-')}" for n, p in each.items()] + new) or "Nothing changed."


if __name__ == "__main__":
    server.run()
