from __future__ import annotations

import argparse
import os
import subprocess
import time
from pathlib import Path

from dev_tools._core.formatting import copy_to_windows_clipboard, format_bytes
from dev_tools._core.ignores import (
    BASE_IGNORE_DIRS,
    BINARY_EXTENSIONS,
    GENERATED_DOCS,
    LOCKFILES,
    is_secret_env_file,
    load_ignore_patterns,
)
from dev_tools._core.safety import is_unsafe_root, is_within_root
from dev_tools._core.ui import UI

MAX_FILE_KB = 250
LANG_MAP = {
    ".py": "python", ".ts": "typescript", ".tsx": "tsx",
    ".js": "javascript", ".jsx": "jsx", ".json": "json", ".md": "markdown",
    ".html": "html", ".css": "css", ".sql": "sql", ".yml": "yaml", ".yaml": "yaml",
    ".toml": "toml", ".sh": "bash", ".ps1": "powershell", ".bat": "bat",
}


def should_skip_file(
    file_path: Path,
    ignore_files: set[str],
    allowed_exts: set[str] | None,
    max_bytes: int,
) -> bool:
    name = file_path.name
    if name in ignore_files or is_secret_env_file(name):
        return True
    ext = file_path.suffix.lower()
    if ext in BINARY_EXTENSIONS or name.endswith((".min.js", ".min.css")):
        return True
    if allowed_exts is not None and ext not in allowed_exts:
        return True
    try:
        size = file_path.stat().st_size
        if size == 0 or size > max_bytes:
            return True
        with file_path.open("rb") as f:
            if b"\x00" in f.read(2048):
                return True
    except OSError:
        return True
    return False


def get_git_files(root_dir: Path, staged_only: bool = False) -> list[Path] | None:
    try:
        cmd = (
            ["git", "diff", "--name-only", "--cached"]
            if staged_only
            else ["git", "status", "--porcelain"]
        )
        res = subprocess.run(cmd, cwd=root_dir, capture_output=True, text=True, check=True)
        paths: list[Path] = []
        for line in res.stdout.splitlines():
            if not line.strip():
                continue
            rel = line.strip() if staged_only else line[3:].strip()
            if " -> " in rel:
                rel = rel.split(" -> ")[-1].strip()
            candidate = (root_dir / rel.strip('"')).resolve()
            if candidate.is_file() and is_within_root(candidate, root_dir):
                paths.append(candidate)
        return sorted(set(paths), key=lambda p: p.relative_to(root_dir).as_posix().lower())
    except (subprocess.SubprocessError, FileNotFoundError, OSError):
        return None


def collect_files(
    root_dir: Path,
    targets: list[str],
    ignore_dirs: set[str],
    ignore_files: set[str],
    allowed_exts: set[str] | None,
    max_bytes: int,
) -> list[Path]:
    found: set[Path] = set()
    search_roots = [(root_dir / t).resolve() for t in targets] if targets else [root_dir]
    for base in search_roots:
        if not base.exists() or not is_within_root(base, root_dir):
            continue
        if base.is_file():
            if not should_skip_file(base, ignore_files, allowed_exts, max_bytes):
                found.add(base)
            continue
        for dirpath, dirs, files in os.walk(base):
            dirs[:] = sorted(d for d in dirs if d not in ignore_dirs)
            for fname in sorted(files):
                fpath = Path(dirpath) / fname
                if not should_skip_file(fpath, ignore_files, allowed_exts, max_bytes):
                    found.add(fpath.resolve())
    return sorted(found, key=lambda p: p.relative_to(root_dir).as_posix().lower())


def format_bundle(
    root_dir: Path, files: list[Path], fmt: str, include_lines: bool
) -> tuple[str, int]:
    header = (
        f"# Project Context: `{root_dir.name}`\n"
        if fmt == "md"
        else f"PROJECT CONTEXT: {root_dir.name}\n"
    )
    sections: list[str] = [header]
    total_lines = 0
    for f in files:
        rel = f.relative_to(root_dir).as_posix()
        raw_text = f.read_text(encoding="utf-8", errors="replace").rstrip("\n")
        lines = raw_text.splitlines()
        total_lines += len(lines)
        if include_lines:
            pad = len(str(len(lines)))
            raw_text = "\n".join(f"{i:>{pad}} | {ln}" for i, ln in enumerate(lines, 1))
        if fmt == "md":
            lang = LANG_MAP.get(f.suffix.lower(), "")
            sections.append(f"### `{rel}`\n\n```{lang}\n{raw_text}\n```\n")
        else:
            sections.append(f'<file path="{rel}">\n{raw_text}\n</file>\n')
    return "\n".join(sections), total_lines


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="ctx", description="Bundle project source files for LLMs."
    )
    parser.add_argument("paths", nargs="*", help="Optional files or folders to pack")
    parser.add_argument("-e", "--ext", nargs="+", metavar="EXT", help="Extension filter")
    parser.add_argument(
        "-x", "--exclude", nargs="+", default=[], metavar="NAME", help="Extra exclusions"
    )
    parser.add_argument("-g", "--git", action="store_true", help="Pack uncommitted Git files")
    parser.add_argument("--staged", action="store_true", help="Pack Git staged files")
    parser.add_argument("--txt", action="store_true", help="Use XML-tagged text format")
    parser.add_argument(
        "-o", "--out", nargs="?", const="AUTO", default=None, metavar="FILE", help="Save bundle"
    )
    parser.add_argument("--no-clip", action="store_true", help="Skip clipboard copy")
    parser.add_argument("-n", "--lines", action="store_true", help="Include line numbers")
    parser.add_argument(
        "--max-kb", type=int, default=MAX_FILE_KB, metavar="KB", help="Max single file size in KB"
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

    extra = {item.strip().rstrip("/") for item in args.exclude}
    ignore_dirs = BASE_IGNORE_DIRS | load_ignore_patterns(root_dir) | extra
    ignore_files = LOCKFILES | GENERATED_DOCS | extra
    allowed_exts = (
        {e.lower() if e.startswith(".") else f".{e.lower()}" for e in args.ext}
        if args.ext
        else None
    )

    if args.git or args.staged:
        git_files = get_git_files(root_dir, staged_only=args.staged)
        if git_files is None:
            print(ui.red("\n  [ERROR] Not a Git repository or git unavailable.\n"))
            return
        files = [
            f
            for f in git_files
            if not any(part in ignore_dirs for part in f.relative_to(root_dir).parts[:-1])
            and not should_skip_file(f, ignore_files, allowed_exts, args.max_kb * 1024)
        ]
    else:
        files = collect_files(
            root_dir, args.paths, ignore_dirs, ignore_files, allowed_exts, args.max_kb * 1024
        )

    if not files:
        print(ui.yellow("\n  [INFO] No matching files to pack.\n"))
        return

    fmt = "txt" if args.txt else "md"
    bundle, total_lines = format_bundle(root_dir, files, fmt, args.lines)

    saved: Path | None = None
    if args.out is not None:
        out_name = (
            ("CONTEXT.txt" if fmt == "txt" else "CONTEXT.md") if args.out == "AUTO" else args.out
        )
        saved = (root_dir / out_name).resolve()
        saved.write_text(bundle, encoding="utf-8")

    copied = False if args.no_clip else copy_to_windows_clipboard(bundle)
    elapsed_ms = (time.perf_counter() - start) * 1000
    est_tokens = len(bundle) // 4
    dest = (
        ", ".join(p for p in [("clipboard" if copied else ""), (saved.name if saved else "")] if p)
        or "none"
    )
    print(
        ui.green(
            f"Packed {len(files)} files ({total_lines:,} lines, "
            f"~{est_tokens:,} tokens, {format_bytes(len(bundle))}) -> {dest} in {elapsed_ms:.0f} ms"
        )
    )


if __name__ == "__main__":
    main()
