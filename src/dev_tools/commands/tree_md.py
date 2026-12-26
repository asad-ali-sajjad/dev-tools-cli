from __future__ import annotations

import argparse
import os
import time
from pathlib import Path

from dev_tools._core.ignores import BASE_IGNORE_DIRS, load_ignore_patterns
from dev_tools._core.safety import is_unsafe_root
from dev_tools._core.ui import UI

DEFAULT_OUTPUT_FILE = "STRUCTURE.md"
IGNORE_FILES = {".DS_Store", "Thumbs.db", "desktop.ini"}
IGNORE_EXTENSIONS = {".tsbuildinfo", ".pyc", ".pyo", ".log", ".zip"}


def build_tree(
    dir_path: Path,
    ignore_dirs: set[str],
    ignore_files: set[str],
    max_depth: int | None = None,
    prefix: str = "",
    depth: int = 1,
    stats: dict[str, int] | None = None,
) -> list[str]:
    if stats is None:
        stats = {"dirs": 0, "files": 0}

    with os.scandir(dir_path) as it:
        entries = [
            e
            for e in it
            if not (
                (e.is_dir(follow_symlinks=False) and e.name in ignore_dirs)
                or (
                    not e.is_dir(follow_symlinks=False)
                    and (
                        e.name in ignore_files
                        or os.path.splitext(e.name)[1].lower() in IGNORE_EXTENSIONS
                    )
                )
            )
        ]

    entries.sort(key=lambda e: (not e.is_dir(follow_symlinks=False), e.name.lower()))
    lines: list[str] = []
    for idx, entry in enumerate(entries):
        is_last = idx == len(entries) - 1
        connector = "└── " if is_last else "├── "
        child_prefix = prefix + ("    " if is_last else "│   ")
        if entry.is_dir(follow_symlinks=False):
            stats["dirs"] += 1
            lines.append(f"{prefix}{connector}{entry.name}/")
            if max_depth is None or depth < max_depth:
                lines.extend(
                    build_tree(
                        Path(entry.path),
                        ignore_dirs,
                        ignore_files,
                        max_depth,
                        child_prefix,
                        depth + 1,
                        stats,
                    )
                )
        else:
            stats["files"] += 1
            lines.append(f"{prefix}{connector}{entry.name}")
    return lines


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="tree-md", description="Generate a Markdown directory tree."
    )
    parser.add_argument("-p", "--preview", action="store_true", help="Print tree without writing")
    parser.add_argument("-d", "--depth", type=int, default=None, metavar="N", help="Max depth")
    parser.add_argument(
        "-o", "--out", type=str, default=DEFAULT_OUTPUT_FILE, metavar="FILE", help="Output file"
    )
    parser.add_argument(
        "-i", "--ignore", nargs="+", default=[], metavar="NAME", help="Extra names to ignore"
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    ui = UI()
    args = parse_args(argv)
    start = time.perf_counter()
    root_dir = Path.cwd().resolve()

    if is_unsafe_root(root_dir):
        print(ui.red(f"\n  [SAFETY STOP] Refusing to scan '{root_dir}'.\n"))
        return

    extra = {item.strip().rstrip("/") for item in args.ignore}
    ignore_dirs = BASE_IGNORE_DIRS | load_ignore_patterns(root_dir, (".treeignore",)) | extra
    ignore_files = IGNORE_FILES | extra

    stats = {"dirs": 0, "files": 0}
    tree_lines = [
        f"{root_dir.name}/",
        *build_tree(root_dir, ignore_dirs, ignore_files, args.depth, "", 1, stats),
    ]
    tree_text = "\n".join(tree_lines)

    if args.preview:
        print(tree_text)
        return

    content = (
        "<!-- AUTO-GENERATED FILE. Run 'tree-md' to update. -->\n\n"
        "# Project Structure\n\n"
        f"> **Summary:** {stats['dirs']} folders &bull; {stats['files']} files\n\n"
        "```text\n"
        f"{tree_text}\n"
        "```\n"
    )
    (root_dir / args.out).write_text(content, encoding="utf-8")
    elapsed_ms = (time.perf_counter() - start) * 1000
    print(
        ui.green(
            f"Wrote {args.out} ({stats['dirs']} dirs, "
            f"{stats['files']} files in {elapsed_ms:.1f} ms)"
        )
    )


if __name__ == "__main__":
    main()
