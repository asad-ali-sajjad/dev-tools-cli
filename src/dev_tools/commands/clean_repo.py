from __future__ import annotations

import argparse
import os
import shutil
import stat
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

# ==============================================================================
#  CONFIGURATION (Edit defaults anytime)
# ==============================================================================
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
        ".stylelintcache",
    },
}

JUNK_FILE_NAMES: set[str] = {
    "Thumbs.db",
    ".DS_Store",
    "npm-debug.log",
    "yarn-debug.log",
    "yarn-error.log",
}

JUNK_FILE_EXTENSIONS: set[str] = {
    ".tsbuildinfo",
    ".pyc",
    ".pyo",
}

# Never descend into these folders when scanning
SKIP_SCAN_DIRS: set[str] = {
    ".git",
    ".hg",
    ".svn",
}

VENV_NAMES: set[str] = {".venv", "venv", "env"}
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


ui = UI()


@dataclass
class CleanTarget:
    path: Path
    category: str
    is_dir: bool
    size_bytes: int
    file_count: int


def is_unsafe_root(target: Path) -> bool:
    home = Path.home().resolve()
    desktop = (home / "Desktop").resolve()
    drive_root = Path(target.anchor).resolve()
    # Allow subfolders of Desktop/Home, block the root folders themselves
    return target in {home, desktop, drive_root}


def format_bytes(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    if num_bytes < 1024 * 1024 * 1024:
        return f"{num_bytes / (1024 * 1024):.2f} MB"
    return f"{num_bytes / (1024 * 1024 * 1024):.2f} GB"


def has_tracked_files(path: Path) -> bool:
    try:
        res = subprocess.run(
            ["git", "ls-files", "--", path.name], cwd=path.parent, capture_output=True
        )
    except OSError:
        return False
    return res.returncode == 0 and bool(res.stdout.strip())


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


def handle_remove_readonly(func, path, exc_info) -> None:
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        pass


def delete_target(target: CleanTarget) -> bool:
    try:
        if target.is_dir:
            shutil.rmtree(target.path, onerror=handle_remove_readonly)
        else:
            os.chmod(target.path, stat.S_IWRITE)
            target.path.unlink()
        return not os.path.lexists(target.path)
    except OSError:
        return False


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
            if d in lookup and (d != "env" or (current / d / "pyvenv.cfg").is_file()):
                full_dir = current / d
                size_bytes, file_count = measure_dir(full_dir)
                targets.append(
                    CleanTarget(
                        path=full_dir,
                        category=lookup[d],
                        is_dir=True,
                        size_bytes=size_bytes,
                        file_count=file_count,
                    )
                )
            elif recursive or rel_depth == 0:
                kept_dirs.append(d)

        # Avoid descending into project subfolders when non-recursive
        if not recursive:
            # Still allow finding __pycache__ inside src/ subfolders of the current project
            dirs[:] = kept_dirs
        else:
            dirs[:] = kept_dirs

        for f in sorted(files):
            if (
                f in JUNK_FILE_NAMES
                or os.path.splitext(f)[1].lower() in JUNK_FILE_EXTENSIONS
                or f in extra_names
            ):
                full_file = current / f
                try:
                    sz = full_file.stat().st_size
                except OSError:
                    sz = 0
                targets.append(
                    CleanTarget(
                        path=full_file,
                        category="Junk & Cache Files",
                        is_dir=False,
                        size_bytes=sz,
                        file_count=1,
                    )
                )

    return sorted(targets, key=lambda t: t.size_bytes, reverse=True)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="clean-repo",
        description=(
            "Safely reclaim disk space by removing regenerable dependencies, builds, and caches."
        ),
    )
    parser.add_argument(
        "-y", "--yes", action="store_true", help="Skip confirmation prompt and delete immediately"
    )
    parser.add_argument(
        "-d",
        "--dry-run",
        action="store_true",
        help="Scan and report sizes without deleting anything",
    )
    parser.add_argument(
        "-r",
        "--recursive",
        action="store_true",
        help="Scan across multiple project folders inside current directory",
    )
    parser.add_argument(
        "--keep-venv",
        action="store_true",
        help="Preserve Python virtual environments (.venv, venv, env)",
    )
    parser.add_argument(
        "--cache-only",
        action="store_true",
        help="Only clean builds and caches; keep node_modules and .venv",
    )
    parser.add_argument(
        "-x",
        "--extra",
        nargs="+",
        default=[],
        metavar="NAME",
        help="Additional folder/file names to remove",
    )
    return parser.parse_args()


def run_cleaner() -> None:
    args = parse_args()
    start = time.perf_counter()

    root_dir = Path.cwd().resolve()
    if is_unsafe_root(root_dir):
        print(ui.red(f"\n  [SAFETY STOP] Refusing to scan '{root_dir}'."))
        print("  Navigate into a specific project or workspace folder first.\n")
        return

    extra_names = {item.strip().rstrip("/") for item in args.extra}
    print(ui.dim(f"\n  Scanning {root_dir.name}/ for regenerable caches and build artifacts..."))

    targets = scan_targets(
        root_dir=root_dir,
        recursive=args.recursive,
        keep_venv=args.keep_venv,
        cache_only=args.cache_only,
        extra_names=extra_names,
    )
    targets = [t for t in targets if not has_tracked_files(t.path)]

    scan_ms = (time.perf_counter() - start) * 1000
    width = 70
    border = "=" * width
    divider = "-" * width

    if not targets:
        print()
        print(ui.green(border))
        print(ui.bold(ui.green(f"  ALREADY CLEAN ({root_dir.name}/)")))
        print(ui.green(border))
        print(f"  No node_modules, build artifacts, or cache folders found ({scan_ms:.0f} ms).")
        print(ui.green(border))
        print()
        return

    total_bytes = sum(t.size_bytes for t in targets)
    total_files = sum(t.file_count for t in targets)

    by_category: dict[str, int] = {}
    for t in targets:
        by_category[t.category] = by_category.get(t.category, 0) + t.size_bytes

    print()
    print(ui.teal(border))
    print(ui.bold(f"  REPOSITORY CLEANUP AUDIT ({root_dir.name}/)"))
    print(ui.teal(border))
    print(f"  {ui.bold('Targets Found  :')} {len(targets)} items ({total_files:,} files)")
    print(f"  {ui.bold('Reclaimable    :')} {ui.yellow(ui.bold(format_bytes(total_bytes)))}")
    print(f"  {ui.bold('Scan Time      :')} {scan_ms:.0f} ms")
    print(ui.dim(divider))

    for cat, sz in sorted(by_category.items(), key=lambda kv: kv[1], reverse=True):
        print(f"  {cat:<20} : {ui.teal(format_bytes(sz))}")

    print(ui.dim(divider))
    print(ui.bold("  Largest Targets:"))
    for t in targets[:10]:
        rel = t.path.relative_to(root_dir).as_posix() + ("/" if t.is_dir else "")
        print(f"    {ui.yellow(format_bytes(t.size_bytes)):>18}   {rel}")
    if len(targets) > 10:
        print(ui.dim(f"    ... and {len(targets) - 10} smaller items"))
    print(ui.teal(border))

    if args.dry_run:
        print(ui.dim("  [DRY RUN] No files were deleted. Run without -d to clean.\n"))
        return

    if not args.yes:
        confirm = (
            input(
                f"\n  Delete all {len(targets)} items and free {format_bytes(total_bytes)}? [y/N]: "
            )
            .strip()
            .lower()
        )
        if confirm not in {"y", "yes"}:
            print(ui.yellow("  Cleanup cancelled. Nothing was deleted.\n"))
            return

    del_start = time.perf_counter()
    deleted_count = 0
    freed_bytes = 0
    failed_items: list[str] = []

    for t in targets:
        if delete_target(t):
            deleted_count += 1
            freed_bytes += t.size_bytes
        else:
            failed_items.append(t.path.relative_to(root_dir).as_posix())

    del_ms = (time.perf_counter() - del_start) * 1000

    print()
    print(ui.green(border))
    print(ui.bold(ui.green("  CLEANUP COMPLETED")))
    print(ui.green(border))
    print(f"  {ui.bold('Items Removed  :')} {deleted_count} / {len(targets)}")
    print(f"  {ui.bold('Space Freed    :')} {ui.green(ui.bold(format_bytes(freed_bytes)))}")
    print(f"  {ui.bold('Elapsed Time   :')} {del_ms:.0f} ms")
    if failed_items:
        print(ui.dim(divider))
        print(
            f"  {ui.red('Locked/Skipped :')} {', '.join(failed_items[:5])} "
            "(close dev servers/editors and retry)"
        )
    print(ui.green(border))
    print()


def main() -> None:
    run_cleaner()