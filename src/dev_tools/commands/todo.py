from __future__ import annotations

import argparse
import os
import re
import subprocess
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from dev_tools._core.ignores import BASE_IGNORE_DIRS, BINARY_EXTENSIONS, GENERATED_DOCS, LOCKFILES
from dev_tools._core.safety import is_unsafe_root, is_within_root
from dev_tools._core.ui import UI

MAX_FILE_KB = 512
TAGS = ("FIXME", "BUG", "HACK", "TODO", "OPTIMIZE", "NOTE")
TAG_PATTERN = re.compile(
    r"(?:^|\s)(?://+|#+|/+\*+|\*+|<!--|--)"
    r"\s*(?P<tag>TODO|FIXME|HACK|BUG|OPTIMIZE|NOTE)"
    r"(?:\((?P<author>[^)]+)\))?"
    r"\s*:?\s*(?P<msg>.*?)(?:\s*\*/|\s*-->)?\s*$",
    re.IGNORECASE,
)


@dataclass
class TodoItem:
    rel_path: str
    line_num: int
    tag: str
    author: str | None
    message: str


def is_binary_file(file_path: Path, max_bytes: int) -> bool:
    try:
        size = file_path.stat().st_size
        if size == 0 or size > max_bytes:
            return True
        with file_path.open("rb") as f:
            return b"\x00" in f.read(2048)
    except OSError:
        return True


def collect_files(root_dir: Path, targets: list[str], max_bytes: int) -> list[Path]:
    found: set[Path] = set()
    search_roots = [(root_dir / t).resolve() for t in targets] if targets else [root_dir]
    for base in search_roots:
        if not base.exists() or not is_within_root(base, root_dir):
            continue
        if base.is_file():
            found.add(base)
            continue
        for dirpath, dirs, files in os.walk(base):
            dirs[:] = sorted(d for d in dirs if d not in BASE_IGNORE_DIRS)
            for fname in sorted(files):
                if fname in LOCKFILES | GENERATED_DOCS:
                    continue
                fpath = Path(dirpath) / fname
                if fpath.suffix.lower() in BINARY_EXTENSIONS or fname.endswith(
                    (".min.js", ".min.css")
                ):
                    continue
                if not is_binary_file(fpath, max_bytes):
                    found.add(fpath.resolve())
    return sorted(found, key=lambda p: p.relative_to(root_dir).as_posix().lower())


def get_git_files(root_dir: Path) -> list[Path] | None:
    try:
        res = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=root_dir,
            capture_output=True,
            text=True,
            check=True,
        )
        paths: list[Path] = []
        for line in res.stdout.splitlines():
            if not line.strip():
                continue
            rel = line[3:].strip()
            if " -> " in rel:
                rel = rel.split(" -> ")[-1].strip()
            candidate = (root_dir / rel.strip('"')).resolve()
            if candidate.is_file() and is_within_root(candidate, root_dir):
                paths.append(candidate)
        return sorted(set(paths), key=lambda p: p.relative_to(root_dir).as_posix().lower())
    except (subprocess.SubprocessError, FileNotFoundError, OSError):
        return None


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
        items.append(TodoItem(rel, idx, tag, author, msg))
    return items


def export_markdown(
    root_dir: Path, items: list[TodoItem], counts: Counter[str], out_path: Path
) -> None:
    grouped: dict[str, list[TodoItem]] = defaultdict(list)
    for item in items:
        grouped[item.rel_path].append(item)
    summary = ", ".join(f"{t}: {counts[t]}" for t in TAGS if counts[t] > 0)
    lines = [
        "<!-- AUTO-GENERATED FILE. Run 'todo -o' to update. -->\n",
        f"# Codebase Action Items (`{root_dir.name}`)\n",
        f"> **Total:** {len(items)} items ({summary})\n",
    ]
    for rel_path, file_items in grouped.items():
        lines.append(f"## `{rel_path}`\n")
        for it in file_items:
            author = f" _({it.author})_" if it.author else ""
            lines.append(f"- [ ] Line `{it.line_num}` — **[{it.tag}]**{author} {it.message}")
        lines.append("")
    out_path.write_text("\n".join(lines), encoding="utf-8")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="todo", description="Scan code for TODO/FIXME/BUG comments."
    )
    parser.add_argument("paths", nargs="*", help="Optional files or folders")
    parser.add_argument("-t", "--tag", nargs="+", metavar="TAG", help="Filter by tag(s)")
    parser.add_argument("-g", "--git", action="store_true", help="Only scan modified/new Git files")
    parser.add_argument(
        "-o", "--out", nargs="?", const="TODOS.md", default=None, metavar="FILE", help="Export MD"
    )
    parser.add_argument("--strict", action="store_true", help="Exit 1 if FIXME or BUG found")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    ui = UI()
    args = parse_args(argv)
    start = time.perf_counter()
    root_dir = Path.cwd().resolve()

    if is_unsafe_root(root_dir):
        print(ui.red(f"\n  [SAFETY STOP] Refusing to scan '{root_dir}'.\n"))
        return 1

    allowed_tags = {t.upper() for t in args.tag} if args.tag else set(TAGS)
    if args.git:
        git_files = get_git_files(root_dir)
        if git_files is None:
            print(ui.red("\n  [ERROR] Not a Git repository or git unavailable.\n"))
            return 1
        files = [f for f in git_files if not is_binary_file(f, MAX_FILE_KB * 1024)]
    else:
        files = collect_files(root_dir, args.paths, MAX_FILE_KB * 1024)

    all_items: list[TodoItem] = []
    for f in files:
        all_items.extend(scan_file(root_dir, f, allowed_tags))

    elapsed_ms = (time.perf_counter() - start) * 1000
    counts = Counter(it.tag for it in all_items)
    print(ui.teal(f"Found {len(all_items)} items across {len(files)} files in {elapsed_ms:.0f} ms"))
    for it in all_items:
        print(f"  {it.rel_path}:{it.line_num} [{it.tag}] {it.message}")

    if args.out:
        out_path = (root_dir / args.out).resolve()
        export_markdown(root_dir, all_items, counts, out_path)
        print(ui.green(f"Exported {out_path.name}"))

    if args.strict and (counts["FIXME"] > 0 or counts["BUG"] > 0):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
