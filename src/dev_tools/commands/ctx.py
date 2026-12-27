from __future__ import annotations

import argparse
import os
import re
import subprocess
import time
from collections.abc import Sequence
from pathlib import Path

# ==============================================================================
#  CONFIGURATION (Edit defaults anytime)
# ==============================================================================
DEFAULT_OUT_MD: str = "CONTEXT.md"
DEFAULT_OUT_TXT: str = "CONTEXT.txt"
MAX_FILE_KB: int = 250  # Skip single files larger than 250 KB
INCLUDE_TREE_HEADER: bool = True  # Prepend directory tree of packed files
EXCLUDE_SECRET_ENV: bool = True  # Skip .env / .env.local (keeps .env.example)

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
    "CONTEXT.md",
    "CONTEXT.txt",
    "SHARED_CONTEXT.md",
    "SHARED_CONTEXT.txt",
    "STRUCTURE.md",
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
    ".tiff",
    ".mp4",
    ".mp3",
    ".wav",
    ".mov",
    ".avi",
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

LANG_MAP: dict[str, str] = {
    ".py": "python",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".js": "javascript",
    ".jsx": "jsx",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".json": "json",
    ".md": "markdown",
    ".mdx": "mdx",
    ".html": "html",
    ".css": "css",
    ".scss": "scss",
    ".sass": "sass",
    ".sql": "sql",
    ".prisma": "prisma",
    ".graphql": "graphql",
    ".gql": "graphql",
    ".yml": "yaml",
    ".yaml": "yaml",
    ".toml": "toml",
    ".xml": "xml",
    ".sh": "bash",
    ".bash": "bash",
    ".ps1": "powershell",
    ".bat": "bat",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
    ".kt": "kotlin",
    ".c": "c",
    ".cpp": "cpp",
    ".h": "c",
    ".cs": "csharp",
    ".php": "php",
    ".rb": "ruby",
}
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


def is_unsafe_root(target: Path) -> bool:
    home = Path.home().resolve()
    desktop = (home / "Desktop").resolve()
    drive_root = Path(target.anchor).resolve()
    return target in {home, desktop, drive_root}


def load_local_ignores(root_dir: Path) -> set[str]:
    ignores: set[str] = set()
    for fname in (".ctxignore", ".treeignore"):
        p = root_dir / fname
        if p.is_file():
            ignores.update(
                line.strip().rstrip("/")
                for line in p.read_text(encoding="utf-8-sig", errors="ignore").splitlines()
                if line.strip() and not line.strip().startswith("#")
            )
    return ignores


def is_binary_bytes(sample: bytes) -> bool:
    return b"\x00" in sample


def should_skip_file(
    file_path: Path,
    ignore_files: set[str],
    allowed_exts: set[str] | None,
    max_bytes: int,
    skipped_reasons: dict[str, int],
) -> bool:
    name = file_path.name
    if name in ignore_files:
        skipped_reasons["ignored/lockfiles"] += 1
        return True

    if (
        EXCLUDE_SECRET_ENV
        and name.startswith(".env")
        and name
        not in {
            ".env.example",
            ".env.template",
            ".env.sample",
        }
    ):
        skipped_reasons["secret .env"] += 1
        return True

    lower = name.lower()
    if lower in {".npmrc", ".pypirc", "id_rsa", "id_ed25519"} or lower.endswith(
        (".pem", ".key", ".pfx", ".p12", ".env")
    ):
        skipped_reasons["secret .env"] += 1
        return True

    ext = file_path.suffix.lower()
    if ext in IGNORE_EXTENSIONS or name.endswith(".min.js") or name.endswith(".min.css"):
        skipped_reasons["assets/binaries"] += 1
        return True

    if allowed_exts is not None and ext not in allowed_exts:
        skipped_reasons["ext filter"] += 1
        return True

    try:
        size = file_path.stat().st_size
        if size == 0:
            skipped_reasons["empty files"] += 1
            return True
        if size > max_bytes:
            skipped_reasons[f">{max_bytes // 1024}KB"] += 1
            return True
        with file_path.open("rb") as f:
            if is_binary_bytes(f.read(2048)):
                skipped_reasons["assets/binaries"] += 1
                return True
    except OSError:
        skipped_reasons["unreadable"] += 1
        return True

    return False


def get_git_files(root_dir: Path, staged_only: bool = False) -> list[Path] | None:
    commands = [["diff", "--name-only", "--relative", "--cached", "-z"]]
    if not staged_only:
        commands += [
            ["diff", "--name-only", "--relative", "-z"],
            ["ls-files", "--others", "--exclude-standard", "-z"],
        ]
    names: set[str] = set()
    try:
        for args in commands:
            res = subprocess.run(["git", *args], cwd=root_dir, capture_output=True, check=True)
            names.update(n for n in res.stdout.decode("utf-8", "replace").split("\0") if n)
    except (subprocess.SubprocessError, OSError):
        return None
    files = (root_dir / n for n in names if (root_dir / n).is_file())
    return sorted(files, key=lambda p: p.as_posix().lower())


def collect_candidate_files(
    root_dir: Path,
    targets: list[str],
    ignore_dirs: set[str],
    ignore_files: set[str],
    allowed_exts: set[str] | None,
    max_bytes: int,
    skipped_reasons: dict[str, int],
) -> list[Path]:
    found: set[Path] = set()
    search_roots: list[Path] = []

    if targets:
        for t in targets:
            p = (root_dir / t).resolve()
            if not p.exists():
                print(ui.yellow(f"  [WARN] Target not found, skipping: {t}"))
                continue
            if p != root_dir and root_dir not in p.parents:
                print(ui.yellow(f"  [WARN] Outside project root, skipping: {t}"))
                continue
            if p.is_file():
                if not should_skip_file(p, ignore_files, allowed_exts, max_bytes, skipped_reasons):
                    found.add(p)
            elif p.is_dir():
                search_roots.append(p)
    else:
        search_roots.append(root_dir)

    for base in search_roots:
        for dirpath, dirs, files in os.walk(base):
            dirs[:] = sorted(d for d in dirs if d not in ignore_dirs)
            for fname in sorted(files):
                fpath = Path(dirpath) / fname
                if not should_skip_file(
                    fpath, ignore_files, allowed_exts, max_bytes, skipped_reasons
                ):
                    found.add(fpath.resolve())

    return sorted(found, key=lambda p: p.relative_to(root_dir).as_posix().lower())


def parse_selection(raw: str, max_idx: int) -> list[int]:
    chosen: set[int] = set()
    for part in raw.replace(" ", ",").split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            bounds = part.split("-", 1)
            if bounds[0].isdigit() and bounds[1].isdigit():
                start, end = int(bounds[0]), int(bounds[1])
                for i in range(min(start, end), max(start, end) + 1):
                    if 1 <= i <= max_idx:
                        chosen.add(i - 1)
        elif part.isdigit():
            idx = int(part)
            if 1 <= idx <= max_idx:
                chosen.add(idx - 1)
    return sorted(chosen)


def interactive_pick(root_dir: Path, files: list[Path]) -> list[Path]:
    if not files:
        return []
    print()
    print(ui.teal("=" * 66))
    print(ui.bold(f"  INTERACTIVE CONTEXT PICKER ({len(files)} eligible files)"))
    print(ui.teal("=" * 66))
    for idx, f in enumerate(files, start=1):
        rel = f.relative_to(root_dir).as_posix()
        kb = f.stat().st_size / 1024
        print(f"  {ui.teal(f'[{idx:>2}]')} {rel} {ui.dim(f'({kb:.1f} KB)')}")
    print(ui.dim("-" * 66))
    raw = input("  Select files (e.g. 1,3-5,8 | 'all' | Enter = cancel): ").strip().lower()
    if not raw:
        return []
    if raw == "all":
        return files
    indices = parse_selection(raw, len(files))
    return [files[i] for i in indices]


def build_compact_tree(root_dir: Path, rel_paths: list[str]) -> str:
    tree_dict: dict = {}
    for rel in rel_paths:
        node = tree_dict
        for part in rel.split("/"):
            node = node.setdefault(part, {})

    lines = [f"{root_dir.name}/"]

    def walk_dict(d: dict, prefix: str = "") -> None:
        items = sorted(d.items(), key=lambda kv: (len(kv[1]) == 0, kv[0].lower()))
        for idx, (name, children) in enumerate(items):
            is_last = idx == len(items) - 1
            connector = "└── " if is_last else "├── "
            suffix = "/" if children else ""
            lines.append(f"{prefix}{connector}{name}{suffix}")
            if children:
                walk_dict(children, prefix + ("    " if is_last else "│   "))

    walk_dict(tree_dict)
    return "\n".join(lines)


def format_bundle(
    root_dir: Path,
    files: list[Path],
    fmt: str,
    include_tree: bool,
    include_line_nums: bool,
) -> tuple[str, int]:
    rel_paths = [f.relative_to(root_dir).as_posix() for f in files]
    tree_str = build_compact_tree(root_dir, rel_paths) if include_tree else ""
    total_lines = 0
    sections: list[str] = []

    if fmt == "md":
        sections.append(f"# Project Context: `{root_dir.name}`\n")
        sections.append(f"> **Files Included:** {len(files)}\n")
        if include_tree:
            sections.append("## Included File Tree\n\n```text\n" + tree_str + "\n```\n")
        sections.append("## Source Files\n")

        for f, rel in zip(files, rel_paths, strict=False):
            raw_text = f.read_text(encoding="utf-8", errors="replace").rstrip("\n")
            lines = raw_text.splitlines()
            total_lines += len(lines)
            if include_line_nums:
                pad = len(str(len(lines)))
                raw_text = "\n".join(f"{i:>{pad}} | {ln}" for i, ln in enumerate(lines, 1))
            lang = LANG_MAP.get(f.suffix.lower(), "")
            longest = max((len(m) for m in re.findall(r"`{3,}", raw_text)), default=2)
            fence = "`" * (longest + 1)
            sections.append(f"### `{rel}`\n\n{fence}{lang}\n{raw_text}\n{fence}\n")
    else:
        sections.append(f"PROJECT CONTEXT: {root_dir.name} ({len(files)} files)")
        sections.append("=" * 72 + "\n")
        if include_tree:
            sections.append("INCLUDED FILE TREE:\n" + tree_str + "\n" + "=" * 72 + "\n")

        for f, rel in zip(files, rel_paths, strict=False):
            raw_text = f.read_text(encoding="utf-8", errors="replace").rstrip("\n")
            lines = raw_text.splitlines()
            total_lines += len(lines)
            if include_line_nums:
                pad = len(str(len(lines)))
                raw_text = "\n".join(f"{i:>{pad}} | {ln}" for i, ln in enumerate(lines, 1))
            sections.append(f'<file path="{rel}">\n{raw_text}\n</file>\n')

    return "\n".join(sections), total_lines


def copy_to_windows_clipboard(text: str) -> bool:
    try:
        subprocess.run(
            ["clip.exe"],
            input=text.encode("utf-16le"),
            check=True,
        )
        return True
    except (subprocess.SubprocessError, FileNotFoundError):
        return False


def format_bytes(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="ctx",
        description="Bundle project source files into clean Markdown or TXT context for LLMs.",
    )
    parser.add_argument(
        "paths",
        nargs="*",
        help="Optional specific files or folders to pack (default: whole project)",
    )
    parser.add_argument(
        "-e", "--ext", nargs="+", metavar="EXT", help="Only include extensions (e.g. -e py tsx)"
    )
    parser.add_argument(
        "-x",
        "--exclude",
        nargs="+",
        default=[],
        metavar="NAME",
        help="Extra folders/files to ignore",
    )
    parser.add_argument(
        "-i",
        "--interactive",
        action="store_true",
        help="Interactively pick files from a numbered list",
    )
    parser.add_argument(
        "-g", "--git", action="store_true", help="Only pack uncommitted Git modified/new files"
    )
    parser.add_argument("--staged", action="store_true", help="Only pack Git staged files")
    parser.add_argument(
        "--txt",
        action="store_true",
        help="Format as plain text XML-delimited blocks instead of Markdown",
    )
    parser.add_argument(
        "-o",
        "--out",
        nargs="?",
        const="AUTO",
        default=None,
        metavar="FILE",
        help="Save to file (default: CONTEXT.md or CONTEXT.txt)",
    )
    parser.add_argument(
        "--no-clip", action="store_true", help="Do not copy output to Windows clipboard"
    )
    parser.add_argument(
        "-n", "--lines", action="store_true", help="Include line numbers in code blocks"
    )
    parser.add_argument("--no-tree", action="store_true", help="Omit the file tree header")
    parser.add_argument(
        "--max-kb",
        type=int,
        default=MAX_FILE_KB,
        metavar="KB",
        help=f"Max single file size in KB (default: {MAX_FILE_KB})",
    )
    return parser.parse_args(argv)


def run_context_packer(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    start = time.perf_counter()

    root_dir = Path.cwd().resolve()
    if is_unsafe_root(root_dir):
        print(ui.red(f"\n  [SAFETY STOP] Refusing to scan '{root_dir}'."))
        print("  Navigate into a specific project folder first.\n")
        return 0

    extra_excludes = {item.strip().rstrip("/") for item in args.exclude}
    local_ignores = load_local_ignores(root_dir) | extra_excludes
    ignore_dirs = IGNORE_DIRS | local_ignores
    ignore_files = IGNORE_FILES | local_ignores

    allowed_exts: set[str] | None = None
    if args.ext:
        allowed_exts = {e.lower() if e.startswith(".") else f".{e.lower()}" for e in args.ext}

    skipped_reasons: dict[str, int] = {
        "ignored/lockfiles": 0,
        "secret .env": 0,
        "assets/binaries": 0,
        "ext filter": 0,
        "empty files": 0,
        f">{args.max_kb}KB": 0,
        "unreadable": 0,
    }

    if args.paths and (args.git or args.staged):
        print(ui.red("Use paths or Git options, not both."))
        return 2

    if args.git or args.staged:
        git_candidates = get_git_files(root_dir, staged_only=args.staged)
        if git_candidates is None:
            print(ui.red("\n  [ERROR] Not a Git repository or git is unavailable.\n"))
            return 1
        files = [
            f
            for f in git_candidates
            if not any(part in ignore_dirs for part in f.relative_to(root_dir).parts[:-1])
            and not should_skip_file(
                f, ignore_files, allowed_exts, args.max_kb * 1024, skipped_reasons
            )
        ]
    else:
        files = collect_candidate_files(
            root_dir,
            args.paths,
            ignore_dirs,
            ignore_files,
            allowed_exts,
            args.max_kb * 1024,
            skipped_reasons,
        )

    if args.out and args.out != "AUTO":
        out_file = (root_dir / args.out).resolve()
        files = [f for f in files if f.resolve() != out_file]

    if args.interactive:
        files = interactive_pick(root_dir, files)

    if not files:
        print(ui.yellow("\n  [INFO] No matching source files selected to pack.\n"))
        return 0

    fmt = "txt" if args.txt else "md"
    bundle_text, total_lines = format_bundle(
        root_dir=root_dir,
        files=files,
        fmt=fmt,
        include_tree=(INCLUDE_TREE_HEADER and not args.no_tree),
        include_line_nums=args.lines,
    )

    saved_path: Path | None = None
    if args.out is not None:
        out_name = (
            (DEFAULT_OUT_TXT if fmt == "txt" else DEFAULT_OUT_MD)
            if args.out == "AUTO"
            else args.out
        )
        saved_path = (root_dir / out_name).resolve()
        saved_path.write_text(bundle_text, encoding="utf-8")

    copied_clip = False
    if not args.no_clip:
        copied_clip = copy_to_windows_clipboard(bundle_text)

    elapsed_ms = (time.perf_counter() - start) * 1000
    raw_bytes = len(bundle_text.encode("utf-8"))
    est_tokens = len(bundle_text) // 4

    # Top 4 largest files included so you know what eats tokens
    by_size = sorted(files, key=lambda f: f.stat().st_size, reverse=True)
    heaviest = ", ".join(
        f"{f.relative_to(root_dir).as_posix()} ({format_bytes(f.stat().st_size)})"
        for f in by_size[:3]
    )

    skipped_summary = ", ".join(f"{k}: {v}" for k, v in skipped_reasons.items() if v > 0) or "None"

    dest_parts: list[str] = []
    if copied_clip:
        dest_parts.append("Windows Clipboard (Ctrl+V ready)")
    if saved_path:
        dest_parts.append(saved_path.name)
    if not dest_parts:
        dest_parts.append("None (nothing copied or saved)")

    width = 68
    border = "=" * width
    divider = "-" * width

    print()
    print(ui.green(border))
    print(ui.bold(ui.green("  LLM CONTEXT BUNDLE READY")))
    print(ui.green(border))
    print(f"  {ui.bold('Project Root   :')} {root_dir.name}/")
    print(
        f"  {ui.bold('Format         :')} "
        + ("Plain Text (<file> tags)" if fmt == "txt" else "Markdown (``` fenced blocks)")
    )
    print(f"  {ui.bold('Destination    :')} {ui.teal(' + '.join(dest_parts))}")
    print(f"  {ui.bold('Files Packed   :')} {len(files)} files ({total_lines:,} lines)")
    print(
        f"  {ui.bold('Payload Size   :')} {format_bytes(raw_bytes)}  |  "
        f"{ui.bold('Est. Tokens :')} ~{est_tokens:,}"
    )
    print(f"  {ui.bold('Elapsed Time   :')} {elapsed_ms:.0f} ms")
    print(ui.dim(divider))
    print(f"  {ui.bold('Largest Files  :')} {heaviest}")
    print(f"  {ui.bold('Auto-Skipped   :')} {ui.yellow(skipped_summary)}")
    print(ui.green(border))
    print()
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    return run_context_packer(argv)


if __name__ == "__main__":
    raise SystemExit(main())