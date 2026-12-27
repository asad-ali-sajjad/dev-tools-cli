from __future__ import annotations

import argparse
import os
import re
import subprocess
import time
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

# ==============================================================================
#  CONFIGURATION (Edit defaults anytime)
# ==============================================================================
DEFAULT_OUT_FILE: str = "TODOS.md"
MAX_FILE_KB: int = 512

TAGS: tuple[str, ...] = ("FIXME", "BUG", "HACK", "TODO", "OPTIMIZE", "NOTE")

IGNORE_DIRS: set[str] = {
    "node_modules",
    ".next",
    ".nuxt",
    ".svelte-kit",
    ".git",
    ".hg",
    ".svn",
    ".vercel",
    ".netlify",
    ".turbo",
    ".parcel-cache",
    "dist",
    "build",
    "out",
    "coverage",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".venv",
    "venv",
    "env",
    "vendor",
    ".cache",
    ".idea",
    ".vscode",
}

IGNORE_FILES: set[str] = {
    ".DS_Store",
    "Thumbs.db",
    "desktop.ini",
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "bun.lockb",
    "poetry.lock",
    "Pipfile.lock",
    "uv.lock",
    "Cargo.lock",
    "composer.lock",
    "TODOS.md",
    "STRUCTURE.md",
    "CONTEXT.md",
    "CONTEXT.txt",
}

IGNORE_EXTENSIONS: set[str] = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".ico",
    ".svg",
    ".bmp",
    ".mp4",
    ".mp3",
    ".wav",
    ".mov",
    ".pdf",
    ".zip",
    ".tar",
    ".gz",
    ".7z",
    ".exe",
    ".dll",
    ".so",
    ".dylib",
    ".bin",
    ".pyc",
    ".pyo",
    ".pyd",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot",
    ".otf",
    ".sqlite",
    ".sqlite3",
    ".db",
    ".tsbuildinfo",
    ".map",
    ".log",
}

# Matches comment markers followed by TAG (and optional author/scope like TODO(dev):)
TAG_PATTERN = re.compile(
    r"(?:^|\s)(?://+|#+|/\*+|\*+|<!--|--)\s*"
    r"(?P<tag>TODO|FIXME|HACK|BUG|OPTIMIZE|NOTE)\b"
    r"(?:\((?P<author>[^)]+)\))?"
    r"\s*:?\s*(?P<msg>.*?)(?:\s*\*/|\s*-->)?\s*$",
    re.IGNORECASE,
)
# ==============================================================================


class UI:
    def __init__(self) -> None:
        os.system("")
        self.enabled = os.getenv("NO_COLOR") is None

    def _wrap(self, code: str, text: str) -> str:
        return f"\033[{code}m{text}\033[0m" if self.enabled else text

    def bold(self, text: str) -> str:
        return self._wrap("1", text)

    def dim(self, text: str) -> str:
        return self._wrap("2", text)

    def teal(self, text: str) -> str:
        return self._wrap("96", text)

    def green(self, text: str) -> str:
        return self._wrap("92", text)

    def yellow(self, text: str) -> str:
        return self._wrap("93", text)

    def red(self, text: str) -> str:
        return self._wrap("91", text)

    def badge(self, tag: str) -> str:
        label = f"[{tag:<8}]"
        if tag in {"FIXME", "BUG"}:
            return self.bold(self.red(label))
        if tag == "HACK":
            return self.bold(self.yellow(label))
        if tag == "TODO":
            return self.bold(self.teal(label))
        return self.dim(label)


ui = UI()


@dataclass
class TodoItem:
    rel_path: str
    line_num: int
    tag: str
    author: str | None
    message: str


def is_unsafe_root(target: Path) -> bool:
    home = Path.home().resolve()
    desktop = (home / "Desktop").resolve()
    drive_root = Path(target.anchor).resolve()
    return target in {home, desktop, drive_root}


def is_binary_file(file_path: Path, max_bytes: int) -> bool:
    try:
        size = file_path.stat().st_size
        if size == 0 or size > max_bytes:
            return True
        with file_path.open("rb") as f:
            return b"\x00" in f.read(2048)
    except OSError:
        return True


def get_git_files(root_dir: Path) -> list[Path] | None:
    commands = (
        ["diff", "--name-only", "--relative", "-z"],
        ["diff", "--name-only", "--relative", "--cached", "-z"],
        ["ls-files", "--others", "--exclude-standard", "-z"],
    )
    names: set[str] = set()
    try:
        for args in commands:
            res = subprocess.run(["git", *args], cwd=root_dir, capture_output=True, check=True)
            names.update(n for n in res.stdout.decode("utf-8", "replace").split("\0") if n)
    except (subprocess.SubprocessError, OSError):
        return None
    files = (root_dir / n for n in names if (root_dir / n).is_file())
    return sorted(files, key=lambda p: p.as_posix().lower())


def collect_files(root_dir: Path, targets: list[str], max_bytes: int) -> list[Path]:
    found: set[Path] = set()
    search_roots: list[Path] = []

    if targets:
        for t in targets:
            p = (root_dir / t).resolve()
            if not p.exists() or (p != root_dir and root_dir not in p.parents):
                continue
            if p.is_file():
                found.add(p)
            elif p.is_dir():
                search_roots.append(p)
    else:
        search_roots.append(root_dir)

    for base in search_roots:
        for dirpath, dirs, files in os.walk(base):
            dirs[:] = sorted(d for d in dirs if d not in IGNORE_DIRS)
            for fname in sorted(files):
                if fname in IGNORE_FILES:
                    continue
                fpath = Path(dirpath) / fname
                ext = fpath.suffix.lower()
                if (
                    ext in IGNORE_EXTENSIONS
                    or fname.endswith(".min.js")
                    or fname.endswith(".min.css")
                ):
                    continue
                if not is_binary_file(fpath, max_bytes):
                    found.add(fpath.resolve())

    return sorted(found, key=lambda p: p.relative_to(root_dir).as_posix().lower())


def scan_file(root_dir: Path, file_path: Path, allowed_tags: set[str]) -> list[TodoItem]:
    items: list[TodoItem] = []
    rel = file_path.relative_to(root_dir).as_posix()
    try:
        lines = file_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return items

    for idx, line in enumerate(lines, start=1):
        match = TAG_PATTERN.search(line)
        if not match:
            continue
        tag = match.group("tag").upper()
        if tag not in allowed_tags:
            continue
        author = match.group("author").strip() if match.group("author") else None
        msg = match.group("msg").strip() or "(no description)"
        items.append(TodoItem(rel_path=rel, line_num=idx, tag=tag, author=author, message=msg))

    return items


def export_markdown(
    root_dir: Path, items: list[TodoItem], tag_counts: Counter[str], out_path: Path
) -> None:
    grouped: dict[str, list[TodoItem]] = defaultdict(list)
    for item in items:
        grouped[item.rel_path].append(item)

    summary_parts = [f"**{tag}:** {tag_counts[tag]}" for tag in TAGS if tag_counts[tag] > 0]
    summary_line = " • ".join(summary_parts)
    lines = [
        "<!-- AUTO-GENERATED FILE. Run 'todo -o' to update. -->\n",
        f"# Codebase Action Items (`{root_dir.name}`)\n",
        f"> **Total:** {len(items)} items across {len(grouped)} files ({summary_line})\n",
    ]

    for rel_path, file_items in grouped.items():
        lines.append(f"## `{rel_path}`\n")
        for it in file_items:
            author_str = f" _({it.author})_" if it.author else ""
            lines.append(f"- [ ] Line `{it.line_num}` — **[{it.tag}]**{author_str} {it.message}")
        lines.append("")

    out_path.write_text("\n".join(lines), encoding="utf-8")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="todo",
        description="Scan source files for TODO, FIXME, HACK, BUG, OPTIMIZE, and NOTE comments.",
    )
    parser.add_argument("paths", nargs="*", help="Optional specific files or folders to scan")
    parser.add_argument(
        "-t",
        "--tag",
        nargs="+",
        type=str.lower,
        choices=[t.lower() for t in TAGS],
        metavar="TAG",
        help="Filter by tag(s): todo, fixme, hack, bug, optimize, note",
    )
    parser.add_argument(
        "-g", "--git", action="store_true", help="Only scan uncommitted Git modified/new files"
    )
    parser.add_argument(
        "-o",
        "--out",
        nargs="?",
        const=DEFAULT_OUT_FILE,
        default=None,
        metavar="FILE",
        help="Export checklist to Markdown (default: TODOS.md)",
    )
    parser.add_argument(
        "--strict", action="store_true", help="Exit with code 1 if any FIXME or BUG tags are found"
    )
    return parser.parse_args(argv)


def run_todo_scanner(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    start = time.perf_counter()

    root_dir = Path.cwd().resolve()
    if is_unsafe_root(root_dir):
        print(ui.red(f"\n  [SAFETY STOP] Refusing to scan '{root_dir}'."))
        print("  Navigate into a specific project folder first.\n")
        return 0

    allowed_tags = {t.upper() for t in args.tag} if args.tag else set(TAGS)

    if args.git and args.paths:
        print(ui.red("Use paths or -g, not both."))
        return 2
    if any(not (root_dir / p).exists() for p in args.paths):
        print(ui.red("A path you gave does not exist."))
        return 2

    if args.git:
        git_candidates = get_git_files(root_dir)
        if git_candidates is None:
            print(ui.red("\n  [ERROR] Not a Git repository or git is unavailable.\n"))
            return 1
        files = [
            f
            for f in git_candidates
            if f.name not in IGNORE_FILES
            and f.suffix.lower() not in IGNORE_EXTENSIONS
            and not any(part in IGNORE_DIRS for part in f.relative_to(root_dir).parts[:-1])
            and not is_binary_file(f, MAX_FILE_KB * 1024)
        ]
    else:
        files = collect_files(root_dir, args.paths, MAX_FILE_KB * 1024)

    all_items: list[TodoItem] = []
    for f in files:
        all_items.extend(scan_file(root_dir, f, allowed_tags))

    elapsed_ms = (time.perf_counter() - start) * 1000
    width = 72
    border = "=" * width
    divider = "-" * width

    if not all_items:
        print()
        print(ui.green(border))
        print(ui.bold(ui.green(f"  NO MATCHING ACTION ITEMS FOUND ({root_dir.name}/)")))
        print(ui.green(border))
        print(f"  Scanned {len(files)} source files in {elapsed_ms:.0f} ms — completely clean!")
        print(ui.green(border))
        print()
        if args.out:
            export_markdown(root_dir, [], Counter(), root_dir / args.out)
        return 0

    tag_counts: Counter[str] = Counter(it.tag for it in all_items)
    grouped: dict[str, list[TodoItem]] = defaultdict(list)
    for it in all_items:
        grouped[it.rel_path].append(it)

    breakdown = "  ".join(f"{tag}: {tag_counts[tag]}" for tag in TAGS if tag_counts[tag] > 0)

    print()
    print(ui.teal(border))
    print(ui.bold(f"  CODEBASE ACTION ITEMS ({root_dir.name}/)"))
    print(ui.teal(border))
    print(
        f"  {ui.bold('Found          :')} {len(all_items)} items across "
        f"{len(grouped)} files (scanned {len(files)} files in {elapsed_ms:.0f} ms)"
    )
    print(f"  {ui.bold('Breakdown      :')} {breakdown}")
    print(ui.dim(divider))

    for rel_path, file_items in grouped.items():
        print(f"\n  {ui.bold(rel_path)}")
        for it in file_items:
            line_col = ui.dim(f"L{it.line_num:<4}")
            author_col = ui.dim(f"({it.author}) ") if it.author else ""
            print(f"    {line_col} {ui.badge(it.tag)} {author_col}{it.message}")

    print()
    print(ui.teal(border))

    if args.out:
        out_path = (root_dir / args.out).resolve()
        export_markdown(root_dir, all_items, tag_counts, out_path)
        print(f"  {ui.green('[SAVED]')} Exported Markdown checklist to {out_path.name}")
        print(ui.teal(border))

    print()

    if args.strict and (tag_counts["FIXME"] > 0 or tag_counts["BUG"] > 0):
        return 1
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    return run_todo_scanner(argv)


if __name__ == "__main__":
    raise SystemExit(main())