from __future__ import annotations

import hashlib
import os
import re
import sys
import time
import zipfile
from collections import Counter
from datetime import datetime
from pathlib import Path

# ==============================================================================
#  USER CONFIGURATION (Edit these defaults anytime; press Enter to accept them)
# ==============================================================================
CUSTOM_OUTPUT_DIR: str | None = None  # e.g. r"D:\Project-Backups" (None = Desktop)
DEFAULT_VERSION_TAG: str = "v1"  # Used if you press Enter at version prompt
INCLUDE_DATE_IN_NAME: bool = True  # True -> mediai-care-v1-2026-12-04.zip
EXCLUDE_SECRET_ENV: bool = True  # Skips .env / .env.local; keeps .env.example
AUTO_SYNC_ENV_EXAMPLE: bool = True  # Syncs .env.example from .env before zipping
SCAN_FOR_SECRETS: bool = True  # Warns if hardcoded API keys/secrets are found
INCLUDE_RESTORE_MANIFEST: bool = True  # Adds RESTORE.md inside the zip (not repo)
VERIFY_ZIP_INTEGRITY: bool = True  # Runs CRC check + SHA-256 fingerprint
COMPRESSION_LEVEL: int = 6  # 1 (fastest) to 9 (smallest file)

# Add any project-specific folders or file extensions you also want skipped:
EXTRA_IGNORE_DIRS: set[str] = set()
EXTRA_IGNORE_EXTENSIONS: set[str] = set()
# ==============================================================================

BASE_IGNORE_DIRS: set[str] = {
    # JavaScript / TypeScript / Next.js / Vite / Nuxt / Svelte
    "node_modules",
    ".next",
    ".nuxt",
    ".svelte-kit",
    ".vercel",
    ".netlify",
    ".turbo",
    ".parcel-cache",
    "dist",
    "build",
    "out",
    # Python / FastAPI / Django / Flask
    ".venv",
    "venv",
    "env",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    # PHP / Mobile / General Build Caches
    "vendor",
    "coverage",
    ".cache",
    ".git",
    ".hg",
    ".svn",
}

BASE_IGNORE_EXTENSIONS: set[str] = {
    ".tsbuildinfo",
    ".pyc",
    ".pyo",
    ".pyd",
    ".log",
    ".zip",
    ".tar",
    ".gz",
}

IGNORE_FILES: set[str] = {
    ".DS_Store",
    "Thumbs.db",
    "desktop.ini",
    "backup_version.py",
    "generate_tree.py",
}

SECRET_SCAN_SKIP_FILES: set[str] = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "bun.lockb",
    ".env.example",
    ".env.template",
    ".env.sample",
}

SECRET_SCAN_EXTENSIONS: set[str] = {
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".py",
    ".json",
    ".yml",
    ".yaml",
    ".toml",
    ".sh",
    ".ps1",
    ".sql",
    ".md",
}

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("API Secret Token", re.compile(r"\bsk-(?:proj-|live-|test-|ant-)?[A-Za-z0-9_-]{20,}\b")),
    ("GitHub Token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b")),
    ("AWS Access Key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Private Key Block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    (
        "Database URI w/ Password",
        re.compile(
            r"(?:postgres|postgresql|mysql|mongodb(?:\+srv)?):\/\/[^:\s\"']+?:[^@\s\"']{8,}@(?!localhost|127\.0\.0\.1)"
        ),
    ),
]

ENV_KEY = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$")


class UI:
    """ANSI terminal styling with automatic Windows console support."""

    def __init__(self) -> None:
        os.system("")  # Enables ANSI escape sequences on Windows 10/11 terminals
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


def sanitize_label(label: str, fallback: str = "v1") -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "-", label.strip()).strip("-")
    return cleaned or fallback


def get_default_output_dir(project_root: Path) -> Path:
    if CUSTOM_OUTPUT_DIR:
        return Path(CUSTOM_OUTPUT_DIR).expanduser().resolve()
    desktop = Path.home() / "Desktop"
    if desktop.exists() and desktop.is_dir():
        return desktop.resolve()
    return project_root.parent.resolve()


def resolve_unique_filepath(directory: Path, filename: str) -> Path:
    candidate = directory / filename
    if not candidate.exists():
        return candidate
    stem = candidate.stem
    suffix = candidate.suffix
    counter = 2
    while True:
        next_candidate = directory / f"{stem} ({counter}){suffix}"
        if not next_candidate.exists():
            return next_candidate
        counter += 1


def should_skip_file(filename: str, ignore_exts: set[str]) -> bool:
    if filename in IGNORE_FILES:
        return True
    if (
        EXCLUDE_SECRET_ENV
        and filename.startswith(".env")
        and filename
        not in {
            ".env.example",
            ".env.template",
            ".env.sample",
        }
    ):
        return True
    ext = os.path.splitext(filename)[1].lower()
    return ext in ignore_exts


def format_bytes(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"


def get_git_info(project_root: Path) -> str:
    """Reads current branch and short commit hash directly from .git (zero subprocess)."""
    git_dir = project_root / ".git"
    head_file = git_dir / "HEAD"
    if not head_file.exists():
        return "No Git repository detected"
    try:
        head_content = head_file.read_text(encoding="utf-8").strip()
        if head_content.startswith("ref: "):
            ref_rel = head_content[5:].strip()
            branch = ref_rel.replace("refs/heads/", "")
            ref_file = git_dir / Path(ref_rel)
            if ref_file.exists():
                commit = ref_file.read_text(encoding="utf-8").strip()[:7]
                return f"{branch} @ {commit}"
            return branch
        return f"detached @ {head_content[:7]}"
    except OSError:
        return "Git metadata unreadable"


def read_env_keys(path: Path) -> list[str]:
    keys: list[str] = []
    quote = ""
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if quote:  # inside a multi-line value: never copy it
            if quote in line:
                quote = ""
            continue
        match = ENV_KEY.match(line)
        if not match:
            continue
        key, value = match.groups()
        keys.append(key)
        if value[:1] in ("'", '"') and value[0] not in value[1:]:
            quote = value[0]
    return keys


def sync_env_example(project_root: Path) -> str:
    """Add missing key names to .env.example. Values are never copied."""
    source = next(
        (project_root / n for n in (".env", ".env.local") if (project_root / n).is_file()), None
    )
    if source is None:
        return "Skipped (no .env file found)"
    example = project_root / ".env.example"
    text = example.read_text(encoding="utf-8-sig") if example.is_file() else ""
    have = set(read_env_keys(example)) if example.is_file() else set()
    missing = [k for k in dict.fromkeys(read_env_keys(source)) if k not in have]
    if not missing:
        return f"Up to date (checked {source.name})"
    if text and not text.endswith("\n"):
        text += "\n"
    example.write_text(text + "".join(f"{k}=\n" for k in missing), encoding="utf-8")
    return f"Added {len(missing)} key(s) from {source.name}"


def scan_file_for_secrets(full_path: Path, rel_posix: str) -> list[str]:
    """Scans small text/code files for accidental hardcoded secrets."""
    if full_path.name in SECRET_SCAN_SKIP_FILES:
        return []
    if full_path.suffix.lower() not in SECRET_SCAN_EXTENSIONS:
        return []
    try:
        if full_path.stat().st_size > 256 * 1024:  # Skip files > 256 KB
            return []
        text = full_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return []

    findings: list[str] = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        for label, pattern in SECRET_PATTERNS:
            if pattern.search(line):
                findings.append(f"{rel_posix}:{line_no} ({label})")
                break
    return findings


def detect_restore_commands(project_root: Path) -> list[str]:
    commands: list[str] = []
    if (project_root / ".env.example").exists():
        commands.append("cp .env.example .env   # Fill in your environment secrets")
    if (project_root / "package.json").exists():
        commands.append("npm install")
    if (project_root / "prisma" / "schema.prisma").exists():
        commands.append("npx prisma generate")
    if (project_root / "requirements.txt").exists():
        commands.append("pip install -r requirements.txt")
    elif (project_root / "ai-service" / "requirements.txt").exists():
        commands.append("pip install -r ai-service/requirements.txt")
    return commands


def build_restore_manifest(
    project_name: str,
    version: str,
    git_info: str,
    file_count: int,
    restore_cmds: list[str],
) -> str:
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cmd_block = (
        "\n".join(f"```bash\n{cmd}\n```" for cmd in restore_cmds)
        if restore_cmds
        else "_No automated dependency manifests detected._"
    )
    return (
        f"# Snapshot Restore Guide: `{project_name}` ({version})\n\n"
        f"- **Created:** {timestamp}\n"
        f"- **Git State:** `{git_info}`\n"
        f"- **Source Files:** {file_count:,}\n\n"
        f"## Quick Restore Steps\n\n"
        f"{cmd_block}\n"
    )


def compute_sha256_short(filepath: Path) -> str:
    h = hashlib.sha256()
    with filepath.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()[:12]


def run_secret_scan_only(project_root: Path, ignore_dirs: set[str], ignore_exts: set[str]) -> None:
    findings: list[str] = []
    scanned = 0
    for root, dirs, files in os.walk(project_root):
        dirs[:] = [d for d in dirs if d not in ignore_dirs]
        for file in files:
            if should_skip_file(file, ignore_exts):
                continue
            full_path = Path(root) / file
            rel_posix = full_path.relative_to(project_root).as_posix()
            scanned += 1
            findings.extend(scan_file_for_secrets(full_path, rel_posix))

    print()
    if findings:
        print(
            ui.red(f"  [WARNING] Found {len(findings)} potential secret(s) across {scanned} files:")
        )
        for item in findings[:10]:
            print(f"    {ui.yellow('!')} {item}")
    else:
        print(ui.green(f"  [CLEAN] No leaked secrets detected across {scanned} source files."))
    print()


def run_backup() -> None:
    known = {"-y", "--yes", "--env-only", "--scan-only"}
    if any(a.startswith("-") and a not in known for a in sys.argv[1:]):
        print("Usage: snap [TAG] [-y] [--scan-only | --env-only]")
        return

    # Targets whichever project directory your terminal is currently inside
    project_root = Path.cwd().resolve()

    if is_unsafe_root(project_root):
        print(ui.red(f"\n  [SAFETY STOP] Refusing to run inside '{project_root}'."))
        print("  Navigate into a specific project folder first (e.g., cd Desktop\\mediai-care).\n")
        return

    args = sys.argv[1:]
    ignore_dirs = BASE_IGNORE_DIRS | EXTRA_IGNORE_DIRS
    ignore_exts = BASE_IGNORE_EXTENSIONS | {
        ext.lower() if ext.startswith(".") else f".{ext.lower()}" for ext in EXTRA_IGNORE_EXTENSIONS
    }

    # Quick utility mode 1: `snap --env-only`
    if "--env-only" in args:
        status = sync_env_example(project_root)
        print(f"\n  {ui.green('[OK]')} .env.example -> {status}\n")
        return

    # Quick utility mode 2: `snap --scan-only`
    if "--scan-only" in args:
        run_secret_scan_only(project_root, ignore_dirs, ignore_exts)
        return

    # Optional positional version tag & non-interactive flag (e.g. `snap v2 -y`)
    auto_accept = "-y" in args or "--yes" in args
    positional_tags = [a for a in args if not a.startswith("-")]
    suggested_tag = (
        sanitize_label(positional_tags[0], fallback=DEFAULT_VERSION_TAG)
        if positional_tags
        else DEFAULT_VERSION_TAG
    )

    project_name = sanitize_label(project_root.name.lower(), fallback="project")
    default_out_dir = get_default_output_dir(project_root)
    git_info = get_git_info(project_root)

    width = 68
    border = "=" * width
    divider = "-" * width

    print()
    print(ui.teal(border))
    print(ui.bold("  UNIVERSAL SOURCE CODE SNAPSHOT & VERSION ARCHIVER"))
    print(ui.teal(border))
    print(f"  {ui.dim('Target Project :')} {project_root}")
    print(f"  {ui.dim('Git Revision   :')} {git_info}")
    print(f"  {ui.dim('Default Dest   :')} {default_out_dir}")
    print(ui.dim(divider))

    if auto_accept:
        version = suggested_tag
        output_dir = default_out_dir
    else:
        # 1. Version Tag Prompt
        raw_tag = input(f"  Version tag {ui.dim(f'[Enter = {suggested_tag}]')}: ")
        version = sanitize_label(raw_tag, fallback=suggested_tag)

        # 2. Output Folder Prompt
        raw_dest = (
            input(f"  Output path {ui.dim('[Enter = Default Dest]')}: ")
            .strip()
            .strip('"')
            .strip("'")
        )

        output_dir = Path(raw_dest).expanduser().resolve() if raw_dest else default_out_dir

    try:
        output_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        print(ui.red(f"\n  [ERROR] Could not create output directory: {exc}\n"))
        return

    # Sync .env.example BEFORE zipping so the updated template is included
    env_sync_status = (
        sync_env_example(project_root) if AUTO_SYNC_ENV_EXAMPLE else "Disabled in config"
    )

    date_part = f"-{datetime.now().strftime('%Y-%m-%d')}" if INCLUDE_DATE_IN_NAME else ""
    base_zip_name = f"{project_name}-{version}{date_part}.zip"
    output_path = resolve_unique_filepath(output_dir, base_zip_name)

    print(ui.dim(f"\n  Scanning source tree and compressing {output_path.name}..."))

    start_time = time.perf_counter()
    file_count = 0
    raw_bytes = 0
    skipped_heavy_dirs: list[str] = []
    secret_findings: list[str] = []
    ext_counter: Counter[str] = Counter()
    restore_cmds = detect_restore_commands(project_root)

    with zipfile.ZipFile(
        output_path,
        "w",
        compression=zipfile.ZIP_DEFLATED,
        compresslevel=COMPRESSION_LEVEL,
    ) as zf:
        for root, dirs, files in os.walk(project_root):
            rel_root = Path(root).relative_to(project_root)

            # Record heavy directories skipped at this level, then prune them
            kept_dirs: list[str] = []
            for d in dirs:
                if d in ignore_dirs:
                    skipped_path = (rel_root / d).as_posix()
                    skipped_heavy_dirs.append(skipped_path)
                else:
                    kept_dirs.append(d)
            dirs[:] = kept_dirs

            for file in files:
                if should_skip_file(file, ignore_exts):
                    continue

                full_path = Path(root) / file
                rel_path = full_path.relative_to(project_root)

                # Prevent archiving the output zip if user chose a folder inside project_root
                if full_path.resolve() == output_path.resolve():
                    continue

                rel_posix = rel_path.as_posix()
                if SCAN_FOR_SECRETS:
                    secret_findings.extend(scan_file_for_secrets(full_path, rel_posix))

                arcname = f"{project_name}-{version}/{rel_posix}"
                zf.write(full_path, arcname)

                file_count += 1
                raw_bytes += full_path.stat().st_size
                ext = full_path.suffix.lower() or "[no-ext]"
                ext_counter[ext] += 1

        # Embed RESTORE.md inside the archive root without touching the working repo
        if INCLUDE_RESTORE_MANIFEST:
            manifest = build_restore_manifest(
                project_name, version, git_info, file_count, restore_cmds
            )
            zf.writestr(f"{project_name}-{version}/RESTORE.md", manifest)

    integrity_status = "Skipped"
    if VERIFY_ZIP_INTEGRITY:
        with zipfile.ZipFile(output_path) as check:
            bad = check.testzip()
        integrity_status = (
            f"Corrupt entry: {bad}"
            if bad
            else f"Verified OK (sha256:{compute_sha256_short(output_path)})"
        )

    elapsed_ms = (time.perf_counter() - start_time) * 1000
    zip_bytes = output_path.stat().st_size
    ratio = (1 - (zip_bytes / raw_bytes)) * 100 if raw_bytes > 0 else 0.0

    top_types = ", ".join(f"{ext} ({count})" for ext, count in ext_counter.most_common(5)) or "None"
    skipped_summary = (
        ", ".join(skipped_heavy_dirs[:6])
        + (f" (+{len(skipped_heavy_dirs) - 6} more)" if len(skipped_heavy_dirs) > 6 else "")
        if skipped_heavy_dirs
        else "None detected"
    )
    secret_status = (
        ui.red(f"{len(secret_findings)} potential leak(s) -> {secret_findings[0]}")
        if secret_findings
        else ui.green("Clean (0 leaks found)")
    )

    print()
    print(ui.green(border))
    print(ui.bold(ui.green("  BACKUP SNAPSHOT COMPLETED SUCCESSFULLY")))
    print(ui.green(border))
    print(f"  {ui.bold('Archive File   :')} {output_path.name}")
    print(f"  {ui.bold('Saved Location :')} {output_path.parent}")
    print(
        f"  {ui.bold('Files Archived :')} {file_count:,} source files"
        + (" + RESTORE.md" if INCLUDE_RESTORE_MANIFEST else "")
    )
    print(
        f"  {ui.bold('Raw -> Zipped  :')} {format_bytes(raw_bytes)} -> "
        f"{ui.green(format_bytes(zip_bytes))} ({ratio:.1f}% smaller)"
    )
    print(f"  {ui.bold('Integrity      :')} {integrity_status}")
    print(f"  {ui.bold('Env Template   :')} {ui.teal(env_sync_status)}")
    print(f"  {ui.bold('Secret Check   :')} {secret_status}")
    print(f"  {ui.bold('Elapsed Time   :')} {elapsed_ms:.0f} ms")
    print(ui.dim(divider))
    print(f"  {ui.bold('Top File Types :')} {top_types}")
    print(f"  {ui.bold('Heavy Skipped  :')} {ui.yellow(skipped_summary)}")

    if restore_cmds:
        print(ui.dim(divider))
        print(f"  {ui.bold('Quick Restore Commands (After Unzipping):')}")
        for cmd in restore_cmds:
            print(f"    {ui.teal('$')} {cmd}")

    print(ui.green(border))
    print()


if __name__ == "__main__":
    run_backup()


def main() -> None:
    run_backup()
