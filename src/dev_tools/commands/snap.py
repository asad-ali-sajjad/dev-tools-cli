from __future__ import annotations

import os
import re
import time
import zipfile
from collections import Counter
from datetime import datetime
from pathlib import Path

from dev_tools._core.formatting import format_bytes
from dev_tools._core.ignores import BASE_IGNORE_DIRS, is_secret_env_file
from dev_tools._core.safety import is_unsafe_root
from dev_tools._core.ui import UI

CUSTOM_OUTPUT_DIR: str | None = None
DEFAULT_VERSION_TAG: str = "v1"
INCLUDE_DATE_IN_NAME: bool = True
EXCLUDE_SECRET_ENV: bool = True
COMPRESSION_LEVEL: int = 6

BASE_IGNORE_EXTENSIONS: set[str] = {
    ".tsbuildinfo", ".pyc", ".pyo", ".pyd", ".log", ".zip", ".tar", ".gz",
}
IGNORE_FILES: set[str] = {".DS_Store", "Thumbs.db", "desktop.ini"}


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
    stem, suffix, counter = candidate.stem, candidate.suffix, 2
    while True:
        next_candidate = directory / f"{stem} ({counter}){suffix}"
        if not next_candidate.exists():
            return next_candidate
        counter += 1


def should_skip_file(filename: str) -> bool:
    if filename in IGNORE_FILES:
        return True
    if EXCLUDE_SECRET_ENV and is_secret_env_file(filename):
        return True
    return os.path.splitext(filename)[1].lower() in BASE_IGNORE_EXTENSIONS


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


def main() -> None:
    ui = UI()
    project_root = Path.cwd().resolve()

    if is_unsafe_root(project_root):
        print(ui.red(f"\n  [SAFETY STOP] Refusing to archive '{project_root}'."))
        print("  Navigate into a specific project folder first.\n")
        return

    project_name = sanitize_label(project_root.name.lower(), fallback="project")
    default_out_dir = get_default_output_dir(project_root)

    print()
    print(ui.teal("=" * 66))
    print(ui.bold("  GLOBAL SOURCE CODE SNAPSHOT & VERSION ARCHIVER"))
    print(ui.teal("=" * 66))
    print(f"  {ui.dim('Target Project :')} {project_root}")
    print(f"  {ui.dim('Default Dest   :')} {default_out_dir}")

    raw_tag = input(f"  Version tag {ui.dim(f'[Enter = {DEFAULT_VERSION_TAG}]')}: ")
    version = sanitize_label(raw_tag, fallback=DEFAULT_VERSION_TAG)

    raw_dest = (
        input(f"  Output path {ui.dim('[Enter = Default Dest]')}: ").strip().strip('"').strip("'")
    )
    output_dir = Path(raw_dest).expanduser().resolve() if raw_dest else default_out_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    date_part = f"-{datetime.now().strftime('%Y-%m-%d')}" if INCLUDE_DATE_IN_NAME else ""
    base_zip_name = f"{project_name}-{version}{date_part}.zip"
    output_path = resolve_unique_filepath(output_dir, base_zip_name)

    start_time = time.perf_counter()
    file_count = 0
    raw_bytes = 0
    ext_counter: Counter[str] = Counter()

    with zipfile.ZipFile(
        output_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=COMPRESSION_LEVEL
    ) as zf:
        for root, dirs, files in os.walk(project_root):
            dirs[:] = [d for d in dirs if d not in BASE_IGNORE_DIRS]
            for file in files:
                if should_skip_file(file):
                    continue
                full_path = Path(root) / file
                if full_path.resolve() == output_path.resolve():
                    continue
                rel_path = full_path.relative_to(project_root)
                zf.write(full_path, f"{project_name}-{version}/{rel_path.as_posix()}")
                file_count += 1
                raw_bytes += full_path.stat().st_size
                ext_counter[full_path.suffix.lower() or "[no-ext]"] += 1

    elapsed_ms = (time.perf_counter() - start_time) * 1000
    zip_bytes = output_path.stat().st_size
    ratio = (1 - (zip_bytes / raw_bytes)) * 100 if raw_bytes > 0 else 0.0

    print(ui.green("=" * 66))
    print(f"  Archive File : {output_path.name}")
    print(
        f"  Files        : {file_count:,} "
        f"({format_bytes(raw_bytes)} -> {format_bytes(zip_bytes)}, {ratio:.1f}% smaller)"
    )
    print(f"  Elapsed      : {elapsed_ms:.0f} ms")
    for cmd in detect_restore_commands(project_root):
        print(f"  Restore hint : {cmd}")
    print(ui.green("=" * 66))


if __name__ == "__main__":
    main()
