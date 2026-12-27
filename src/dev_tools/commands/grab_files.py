from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

# Ensure box-drawing characters and checkmarks render cleanly on Windows terminals
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# ==============================================================================
#  CONFIGURATION
# ==============================================================================
DEFAULT_MD_NAME: str = "SHARED_CONTEXT.md"
DEFAULT_TXT_NAME: str = "SHARED_CONTEXT.txt"
MAX_FILE_KB: int = 300
EXCLUDE_SECRET_ENV: bool = True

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
    DEFAULT_MD_NAME,
    DEFAULT_TXT_NAME,
    "CONTEXT.md",
    "CONTEXT.txt",
    "STRUCTURE.md",
    "TODOS.md",
    "grab_files.py",
    "backup_version.py",
    "generate_tree.py",
    "clean_repo.py",
    "scan_todos.py",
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
    ".sql": "sql",
    ".prisma": "prisma",
    ".graphql": "graphql",
    ".yml": "yaml",
    ".yaml": "yaml",
    ".toml": "toml",
    ".xml": "xml",
    ".sh": "bash",
    ".ps1": "powershell",
    ".bat": "bat",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
    ".cpp": "cpp",
    ".c": "c",
    ".cs": "csharp",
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

    def cyan(self, text: str) -> str:
        return self._wrap("96", text)

    def blue(self, text: str) -> str:
        return self._wrap("94", text)

    def green(self, text: str) -> str:
        return self._wrap("92", text)

    def yellow(self, text: str) -> str:
        return self._wrap("93", text)

    def red(self, text: str) -> str:
        return self._wrap("91", text)

    def clear(self) -> None:
        if self.enabled:
            sys.stdout.write("\033[2J\033[H")
            sys.stdout.flush()


ui = UI()


def is_unsafe_root(target: Path) -> bool:
    home = Path.home().resolve()
    desktop = (home / "Desktop").resolve()
    drive_root = Path(target.anchor).resolve()
    return target in {home, desktop, drive_root}


def is_valid_text_file(file_path: Path, max_bytes: int) -> bool:
    name = file_path.name
    if name in IGNORE_FILES:
        return False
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
        return False
    lower = name.lower()
    if file_path.is_symlink() or lower in {".npmrc", ".pypirc", "id_rsa", "id_ed25519"}:
        return False
    if lower.endswith((".pem", ".key", ".pfx", ".p12", ".env")):
        return False
    ext = file_path.suffix.lower()
    if ext in IGNORE_EXTENSIONS or name.endswith(".min.js") or name.endswith(".min.css"):
        return False
    try:
        size = file_path.stat().st_size
        if size == 0 or size > max_bytes:
            return False
        with file_path.open("rb") as f:
            if b"\x00" in f.read(2048):
                return False
    except OSError:
        return False
    return True


def scan_project_files(root_dir: Path, subfolders: list[str], max_bytes: int) -> list[Path]:
    found: set[Path] = set()
    roots: list[Path] = []

    if subfolders:
        for sub in subfolders:
            candidate = (root_dir / sub).resolve()
            if candidate != root_dir and root_dir not in candidate.parents:
                print(ui.yellow(f"  [WARN] Outside project, skipped: {sub}"))
                continue
            if candidate.is_file() and is_valid_text_file(candidate, max_bytes):
                found.add(candidate)
            elif candidate.is_dir():
                roots.append(candidate)
            else:
                print(ui.yellow(f"  [WARN] Skipped invalid path: {sub}"))
    else:
        roots.append(root_dir)

    for base in roots:
        for dirpath, dirs, files in os.walk(base):
            dirs[:] = sorted(d for d in dirs if d not in IGNORE_DIRS)
            for fname in sorted(files):
                fpath = Path(dirpath) / fname
                if is_valid_text_file(fpath, max_bytes):
                    found.add(fpath.resolve())

    return sorted(found, key=lambda p: p.relative_to(root_dir).as_posix().lower())


def format_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"


def format_styled_path(rel_path: str, max_width: int, is_selected: bool) -> str:
    """Renders directory dimmed and filename highlighted, truncating cleanly if needed."""
    if len(rel_path) > max_width:
        rel_path = "…" + rel_path[-(max_width - 1) :]
    pad = " " * max(0, max_width - len(rel_path))

    if "/" in rel_path:
        folder, fname = rel_path.rsplit("/", 1)
        styled_name = ui.green(ui.bold(fname)) if is_selected else ui.bold(fname)
        return f"{ui.dim(folder + '/')}{styled_name}{pad}"
    styled_name = ui.green(ui.bold(rel_path)) if is_selected else ui.bold(rel_path)
    return f"{styled_name}{pad}"


def parse_number_tokens(raw: str, max_num: int) -> tuple[list[int], list[int]] | None:
    """
    Parses expressions like '1, 4, 7-10' (add) and '-2, -5-6' (remove) into 0-based indices.
    Returns None if the input contains non-numeric filter keywords.
    """
    tokens = [t.strip() for t in raw.replace(",", " ").split() if t.strip()]
    if not tokens:
        return None

    add_idx: list[int] = []
    rem_idx: list[int] = []

    for tok in tokens:
        is_remove = tok.startswith("-") and len(tok) > 1
        body = tok[1:] if is_remove else tok

        if "-" in body:
            parts = body.split("-", 1)
            if parts[0].isdigit() and parts[1].isdigit():
                start, end = int(parts[0]), int(parts[1])
                for n in range(min(start, end), max(start, end) + 1):
                    if 1 <= n <= max_num:
                        target = rem_idx if is_remove else add_idx
                        if (n - 1) not in target:
                            target.append(n - 1)
            else:
                return None
        elif body.isdigit():
            n = int(body)
            if 1 <= n <= max_num:
                target = rem_idx if is_remove else add_idx
                if (n - 1) not in target:
                    target.append(n - 1)
        else:
            return None

    return add_idx, rem_idx


def filter_files(root_dir: Path, all_files: list[Path], query: str) -> list[Path]:
    q = query.strip().lower()
    if not q:
        return all_files
    # Supports '|' for OR groups and spaces for AND terms (e.g. "dashboard | route")
    or_groups = [grp.strip().split() for grp in q.split("|") if grp.strip()]
    matched: list[Path] = []
    for f in all_files:
        rel = f.relative_to(root_dir).as_posix().lower()
        if any(all(term in rel for term in terms) for terms in or_groups):
            matched.append(f)
    return matched


def render_screen(
    root_dir: Path,
    all_files: list[Path],
    displayed: list[Path],
    selected: list[Path],
    selected_set: set[Path],
    active_filter: str,
    page: int,
    page_size: int,
    out_filename: str,
    status_msg: tuple[str, str] | None,
    do_clear: bool,
) -> tuple[int, int]:
    if do_clear:
        ui.clear()

    term_cols = shutil.get_terminal_size((96, 30)).columns
    box_w = max(68, min(term_cols - 2, 92))
    inner_w = box_w - 2
    path_col_w = inner_w - 22

    total_shown = len(displayed)
    total_pages = max(1, (total_shown + page_size - 1) // page_size)
    page = max(0, min(page, total_pages - 1))
    start_idx = page * page_size
    end_idx = min(start_idx + page_size, total_shown)

    # Top Header Box
    print(ui.cyan("╭" + "─" * inner_w + "╮"))
    filter_tag = f"  •  Filter: /{active_filter}" if active_filter else ""
    page_tag = f"  •  Page {page + 1}/{total_pages}" if total_pages > 1 else ""
    header_text = (
        f"  GRAB  •  {root_dir.name}/  •  "
        f"{total_shown}/{len(all_files)} files{filter_tag}{page_tag}"
    )
    print(ui.cyan("│") + ui.bold(header_text.ljust(inner_w)[:inner_w]) + ui.cyan("│"))
    print(ui.cyan("├" + "─" * inner_w + "┤"))

    # File Rows
    if total_shown == 0:
        msg = f"  No files matched '/{active_filter}'. Type * to reset filter."
        print(ui.cyan("│") + ui.yellow(msg.ljust(inner_w)[:inner_w]) + ui.cyan("│"))
    else:
        for idx in range(start_idx, end_idx):
            fpath = displayed[idx]
            rel = fpath.relative_to(root_dir).as_posix()
            kb_str = f"{fpath.stat().st_size / 1024:>6.1f} KB"
            is_sel = fpath in selected_set

            check = ui.green("✓") if is_sel else ui.dim("·")
            num_badge = ui.green(f"[{idx + 1:>3}]") if is_sel else ui.cyan(f"[{idx + 1:>3}]")
            styled_rel = format_styled_path(rel, path_col_w, is_sel)

            row = f"  {check} {num_badge} {styled_rel} {ui.dim(kb_str)}  "
            print(ui.cyan("│") + row + ui.cyan("│"))

    print(ui.cyan("╰" + "─" * inner_w + "╯"))

    # Selected Cart Panel
    if selected:
        total_bytes = sum(f.stat().st_size for f in selected)
        est_tokens = total_bytes // 4
        print(ui.green("╭" + "─" * inner_w + "╮"))
        cart_hdr = (
            f"  CART: {len(selected)} file(s)  •  {format_size(total_bytes)} "
            f"(~{est_tokens:,} tokens)  •  Target: {out_filename}"
        )
        print(ui.green("│") + ui.bold(cart_hdr.ljust(inner_w)[:inner_w]) + ui.green("│"))

        preview_slice = selected[:5]
        for f in preview_slice:
            rel = f.relative_to(root_dir).as_posix()
            line = f"    • {rel}"
            print(ui.green("│") + ui.dim(line.ljust(inner_w)[:inner_w]) + ui.green("│"))
        if len(selected) > 5:
            more_line = f"    • ... and {len(selected) - 5} more file(s)"
            print(ui.green("│") + ui.dim(more_line.ljust(inner_w)[:inner_w]) + ui.green("│"))
        print(ui.green("╰" + "─" * inner_w + "╯"))
    else:
        print(
            ui.dim(
                f"  Cart is empty  •  Output target: {out_filename} (type 'fmt' to switch .md/.txt)"
            )
        )

    # Instant Status Feedback Toast
    if status_msg:
        kind, text = status_msg
        if kind == "ok":
            print(f"  {ui.green('✓')} {ui.green(text)}")
        elif kind == "warn":
            print(f"  {ui.yellow('!')} {ui.yellow(text)}")
        else:
            print(f"  {ui.cyan('•')} {text}")

    # Compact Command Legend
    nav_hint = " [n/p] page |" if total_pages > 1 else ""
    print(
        ui.dim(
            f"  Keys: [1,4,7-9] add | [-2] remove | [/text] search | "
            f"[*] reset | [all] add shown |{nav_hint} [fmt] .md/.txt | [Enter] build"
        )
    )
    return page, total_pages


def select_files_interactive(
    root_dir: Path,
    all_files: list[Path],
    as_txt: bool,
    custom_out: str | None,
    do_clear: bool,
) -> tuple[list[Path], bool]:
    selected: list[Path] = []
    selected_set: set[Path] = set()
    active_filter = ""
    displayed = all_files
    page = 0
    status_msg: tuple[str, str] | None = None

    while True:
        term_rows = shutil.get_terminal_size((96, 30)).lines
        reserved = 15 if selected else 10
        page_size = max(10, min(32, term_rows - reserved))

        out_name = custom_out if custom_out else (DEFAULT_TXT_NAME if as_txt else DEFAULT_MD_NAME)

        page, total_pages = render_screen(
            root_dir=root_dir,
            all_files=all_files,
            displayed=displayed,
            selected=selected,
            selected_set=selected_set,
            active_filter=active_filter,
            page=page,
            page_size=page_size,
            out_filename=out_name,
            status_msg=status_msg,
            do_clear=do_clear,
        )
        status_msg = None

        try:
            raw = input(f"  {ui.cyan('❯')} ").strip()
        except (EOFError, KeyboardInterrupt):
            return [], as_txt

        # Enter finishes if files are in cart, or nudges user if cart is empty
        if raw == "":
            if selected:
                return selected, as_txt
            status_msg = ("warn", "Cart is empty — type file numbers (e.g. 1, 3) or 'q' to quit.")
            continue

        low = raw.lower()
        if low in {"q", "quit", "exit"}:
            return [], as_txt

        if raw == "*":
            active_filter = ""
            displayed = all_files
            page = 0
            status_msg = ("info", f"Filter cleared — showing all {len(all_files)} files.")
            continue

        if low == "clear":
            selected.clear()
            selected_set.clear()
            status_msg = ("info", "Cart cleared.")
            continue

        if low == "fmt":
            as_txt = not as_txt
            next_fmt = "Plain Text (.txt)" if as_txt else "Markdown (.md)"
            status_msg = ("info", f"Switched output format to {next_fmt}.")
            continue

        if low in {"n", "next"} and total_pages > 1:
            page = (page + 1) % total_pages
            continue

        if low in {"p", "prev"} and total_pages > 1:
            page = (page - 1) % total_pages
            continue

        if low == "all":
            added = 0
            for f in displayed:
                if f not in selected_set:
                    selected.append(f)
                    selected_set.add(f)
                    added += 1
            status_msg = (
                "ok",
                f"Added all {added} visible file(s) to cart. Press Enter to generate.",
            )
            continue

        # Check for number selection / removal
        parsed = parse_number_tokens(raw, len(displayed))
        if parsed is not None:
            to_add, to_rem = parsed
            added_count = 0
            removed_count = 0

            for idx in to_add:
                fpath = displayed[idx]
                if fpath not in selected_set:
                    selected.append(fpath)
                    selected_set.add(fpath)
                    added_count += 1

            for idx in to_rem:
                fpath = displayed[idx]
                if fpath in selected_set:
                    selected.remove(fpath)
                    selected_set.remove(fpath)
                    removed_count += 1

            parts: list[str] = []
            if added_count:
                parts.append(f"Added {added_count}")
            if removed_count:
                parts.append(f"Removed {removed_count}")

            if parts:
                status_msg = (
                    "ok",
                    f"{' & '.join(parts)} file(s) — press Enter to generate or keep picking.",
                )
            else:
                status_msg = (
                    "warn",
                    "Those file numbers were already in that state (or out of range).",
                )
            continue

        # Otherwise treat as search filter
        keyword = raw.lstrip("/").strip()
        if keyword:
            matches = filter_files(root_dir, all_files, keyword)
            if matches:
                active_filter = keyword
                displayed = matches
                page = 0
                status_msg = ("info", f"Found {len(matches)} match(es) for '/{keyword}'.")
            else:
                status_msg = ("warn", f"No files matched '/{keyword}'.")


def build_mini_tree(root_dir: Path, rel_paths: list[str]) -> str:
    tree: dict = {}
    for rel in rel_paths:
        node = tree
        for part in rel.split("/"):
            node = node.setdefault(part, {})

    lines = [f"{root_dir.name}/"]

    def render(d: dict, prefix: str = "") -> None:
        items = sorted(d.items(), key=lambda kv: (len(kv[1]) == 0, kv[0].lower()))
        for idx, (name, children) in enumerate(items):
            is_last = idx == len(items) - 1
            branch = "└── " if is_last else "├── "
            lines.append(f"{prefix}{branch}{name}{'/' if children else ''}")
            if children:
                render(children, prefix + ("    " if is_last else "│   "))

    render(tree)
    return "\n".join(lines)


def create_bundle_content(
    root_dir: Path,
    files: list[Path],
    as_txt: bool,
    with_lines: bool,
) -> tuple[str, int]:
    rel_paths = [f.relative_to(root_dir).as_posix() for f in files]
    tree_block = build_mini_tree(root_dir, rel_paths)
    total_lines = 0
    out: list[str] = []

    if as_txt:
        out.append(f"PROJECT: {root_dir.name} | FILES: {len(files)}")
        out.append("=" * 72)
        out.append("SELECTED FILE STRUCTURE:")
        out.append(tree_block)
        out.append("=" * 72 + "\n")

        for f, rel in zip(files, rel_paths, strict=False):
            text = f.read_text(encoding="utf-8", errors="replace").rstrip("\n")
            lines = text.splitlines()
            total_lines += len(lines)
            if with_lines:
                pad = len(str(len(lines)))
                text = "\n".join(f"{i:>{pad}} | {line}" for i, line in enumerate(lines, 1))
            out.append(f"=== FILE: {rel} ===")
            out.append(text)
            out.append(f"=== END FILE: {rel} ===\n")
    else:
        out.append(f"# Shared Code Context — `{root_dir.name}`\n")
        out.append(f"> **Files Included:** {len(files)}\n")
        out.append("## Selected File Map\n")
        out.append(f"```text\n{tree_block}\n```\n")
        out.append("## File Contents\n")

        for f, rel in zip(files, rel_paths, strict=False):
            text = f.read_text(encoding="utf-8", errors="replace").rstrip("\n")
            lines = text.splitlines()
            total_lines += len(lines)
            if with_lines:
                pad = len(str(len(lines)))
                text = "\n".join(f"{i:>{pad}} | {line}" for i, line in enumerate(lines, 1))
            lang = LANG_MAP.get(f.suffix.lower(), "")
            out.append(f"### `{rel}`\n")
            longest = max((len(m) for m in re.findall(r"`{3,}", text)), default=2)
            fence = "`" * (longest + 1)
            out.append(f"{fence}{lang}\n{text}\n{fence}\n")

    return "\n".join(out), total_lines


def copy_to_clipboard(text: str) -> bool:
    try:
        subprocess.run(["clip.exe"], input=text.encode("utf-16le"), check=True)
        return True
    except (subprocess.SubprocessError, FileNotFoundError):
        return False


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="grab",
        description=(
            "Interactive numbered file picker that bundles chosen files "
            "into a single .md or .txt file for AI tools."
        ),
    )
    parser.add_argument(
        "folders", nargs="*", help="Optional specific folders to list (default: entire project)"
    )
    parser.add_argument(
        "--txt", action="store_true", help="Output plain text (.txt) instead of Markdown (.md)"
    )
    parser.add_argument(
        "-o",
        "--out",
        type=str,
        default=None,
        metavar="FILENAME",
        help="Custom output filename (e.g. bug.txt or auth.md)",
    )
    parser.add_argument(
        "-n", "--lines", action="store_true", help="Include line numbers in each file"
    )
    parser.add_argument("--no-clip", action="store_true", help="Skip copying output to clipboard")
    parser.add_argument(
        "--no-clear", action="store_true", help="Do not clear terminal screen between updates"
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    root_dir = Path.cwd().resolve()

    if is_unsafe_root(root_dir):
        print(ui.red(f"\n  [SAFETY STOP] Refusing to run inside '{root_dir}'."))
        print("  Navigate into a specific project folder first.\n")
        return

    all_files = scan_project_files(root_dir, args.folders, MAX_FILE_KB * 1024)
    if not all_files:
        print(ui.yellow("\n  No eligible text/source files found in this folder.\n"))
        return

    initial_txt = args.txt or (bool(args.out) and args.out.lower().endswith(".txt"))
    chosen_files, final_as_txt = select_files_interactive(
        root_dir=root_dir,
        all_files=all_files,
        as_txt=initial_txt,
        custom_out=args.out,
        do_clear=not args.no_clear,
    )

    if not chosen_files:
        print(ui.yellow("\n  Cancelled — no files generated.\n"))
        return

    start = time.perf_counter()

    if args.out:
        out_filename = args.out
        if final_as_txt and out_filename.lower().endswith(".md"):
            out_filename = out_filename[:-3] + ".txt"
        elif not final_as_txt and out_filename.lower().endswith(".txt"):
            out_filename = out_filename[:-4] + ".md"
    else:
        out_filename = DEFAULT_TXT_NAME if final_as_txt else DEFAULT_MD_NAME

    out_path = (root_dir / out_filename).resolve()
    if args.out and out_path.exists():
        if input(f"  Overwrite {out_path.name}? [y/N]: ").strip().lower() != "y":
            print(ui.yellow("  Cancelled. Nothing was written."))
            return

    content, total_lines = create_bundle_content(
        root_dir=root_dir,
        files=chosen_files,
        as_txt=final_as_txt,
        with_lines=args.lines,
    )

    out_path.write_text(content, encoding="utf-8")

    clipped = False if args.no_clip else copy_to_clipboard(content)
    elapsed_ms = (time.perf_counter() - start) * 1000
    byte_size = len(content.encode("utf-8"))
    est_tokens = len(content) // 4

    if not args.no_clear:
        ui.clear()

    w = 68
    print()
    print(ui.green("╭" + "─" * w + "╮"))
    print(ui.green("│") + ui.bold(ui.green("  READY TO SHARE WITH AI".ljust(w))) + ui.green("│"))
    print(ui.green("├" + "─" * w + "┤"))
    print(
        ui.green("│")
        + f"  Saved File   : {ui.cyan(out_path.name)} ({format_size(byte_size)})".ljust(w + 9)
        + ui.green("│")
    )
    print(
        ui.green("│")
        + f"  Clipboard    : {'Copied (Ctrl+V ready)' if clipped else 'Skipped'}".ljust(w)
        + ui.green("│")
    )
    print(
        ui.green("│")
        + (
            f"  Bundled      : {len(chosen_files)} file(s) • "
            f"{total_lines:,} lines • ~{est_tokens:,} tokens"
        ).ljust(w)
        + ui.green("│")
    )
    print(ui.green("│") + f"  Build Time   : {elapsed_ms:.0f} ms".ljust(w) + ui.green("│"))
    print(ui.green("╰" + "─" * w + "╯"))
    print()


def main_cli(argv: list[str] | None = None) -> int:
    _ = argv
    main()
    return 0