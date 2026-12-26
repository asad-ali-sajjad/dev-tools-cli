from __future__ import annotations

import argparse
import os
import shutil
import stat
import time
from dataclasses import dataclass
from pathlib import Path

from dev_tools._core.formatting import format_bytes
from dev_tools._core.safety import is_unsafe_root
from dev_tools._core.ui import UI

CATEGORY_TARGETS: dict[str, set[str]] = {
    "Dependencies": {
        "node_modules",
        ".venv",
        "venv",
        "env",
        "vendor",
        ".pnpm-store",
    },
    "Build Outputs": {
        ".next",
        ".nuxt",
        ".svelte-kit",
        "dist",
        "build",
        "out",
        ".turbo",
        ".parcel-cache",
        ".vercel",
        ".netlify",
    },
    "Caches & Coverage": {
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".cache",
        "coverage",
        ".nyc_output",
        ".eslintcache",
    },
}
JUNK_FILES = {"Thumbs.db", ".DS_Store", "npm-debug.log", "yarn-debug.log", "yarn-error.log"}
JUNK_EXTS = {".tsbuildinfo", ".pyc", ".pyo"}
SKIP_SCAN_DIRS = {".git", ".hg", ".svn"}
VENV_NAMES = {".venv", "venv", "env"}


@dataclass
class CleanTarget:
    path: Path
    category: str
    is_dir: bool
    size_bytes: int
    file_count: int


def measure_dir(dir_path: Path) -> tuple[int, int]:
    total_size = 0
    total_files = 0
    stack = [dir_path]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as it:
                for entry in it:
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                        else:
                            total_files += 1
                            total_size += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except OSError:
            continue
    return total_size, total_files


def _handle_remove_readonly(func, path, exc_info) -> None:
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        pass


def scan_targets(
    root_dir: Path,
    recursive: bool,
    keep_venv: bool,
    cache_only: bool,
    extra_names: set[str],
) -> list[CleanTarget]:
    lookup: dict[str, str] = {}
    for cat, names in CATEGORY_TARGETS.items():
        if cache_only and cat == "Dependencies":
            continue
        for name in names:
            if keep_venv and name in VENV_NAMES:
                continue
            lookup[name] = cat
    for name in extra_names:
        lookup[name] = "Custom Targets"

    targets: list[CleanTarget] = []
    for dirpath, dirs, files in os.walk(root_dir):
        current = Path(dirpath)
        rel_depth = len(current.relative_to(root_dir).parts)
        kept_dirs: list[str] = []
        for d in sorted(dirs):
            if d in SKIP_SCAN_DIRS:
                continue
            if d in lookup:
                full_dir = current / d
                sz, cnt = measure_dir(full_dir)
                targets.append(CleanTarget(full_dir, lookup[d], True, sz, cnt))
            elif recursive or rel_depth == 0:
                kept_dirs.append(d)
        dirs[:] = kept_dirs

        for f in sorted(files):
            if f in JUNK_FILES or os.path.splitext(f)[1].lower() in JUNK_EXTS or f in extra_names:
                full_file = current / f
                try:
                    sz = full_file.stat().st_size
                except OSError:
                    sz = 0
                targets.append(CleanTarget(full_file, "Junk & Cache Files", False, sz, 1))
    return sorted(targets, key=lambda t: t.size_bytes, reverse=True)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="clean-repo",
        description="Reclaim disk space from build artifacts and caches.",
    )
    parser.add_argument("-y", "--yes", action="store_true", help="Delete without confirmation")
    parser.add_argument("-d", "--dry-run", action="store_true", help="Audit only without deleting")
    parser.add_argument("-r", "--recursive", action="store_true", help="Scan nested folders")
    parser.add_argument("--keep-venv", action="store_true", help="Keep Python virtualenvs")
    parser.add_argument("--cache-only", action="store_true", help="Only remove builds/caches")
    parser.add_argument(
        "-x", "--extra", nargs="+", default=[], metavar="NAME", help="Extra targets to remove"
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

    extra = {item.strip().rstrip("/") for item in args.extra}
    targets = scan_targets(root_dir, args.recursive, args.keep_venv, args.cache_only, extra)
    scan_ms = (time.perf_counter() - start) * 1000

    if not targets:
        print(ui.green(f"Already clean: {root_dir.name}/ ({scan_ms:.0f} ms)"))
        return

    total_bytes = sum(t.size_bytes for t in targets)
    print(
        ui.teal(
            f"Found {len(targets)} targets ({format_bytes(total_bytes)}) in {scan_ms:.0f} ms"
        )
    )

    if args.dry_run:
        return

    if not args.yes:
        prompt = (
            f"Delete {len(targets)} items and free {format_bytes(total_bytes)}? [y/N]: "
        )
        confirm = input(prompt).strip().lower()
        if confirm not in {"y", "yes"}:
            print(ui.yellow("Cancelled."))
            return

    removed = 0
    freed = 0
    for t in targets:
        try:
            if t.is_dir:
                shutil.rmtree(t.path, onerror=_handle_remove_readonly)
            else:
                os.chmod(t.path, stat.S_IWRITE)
                t.path.unlink()
            removed += 1
            freed += t.size_bytes
        except OSError:
            continue
    print(ui.green(f"Removed {removed}/{len(targets)} items, freed {format_bytes(freed)}."))


if __name__ == "__main__":
    main()
