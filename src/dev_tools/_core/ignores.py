from __future__ import annotations

from pathlib import Path

BASE_IGNORE_DIRS: set[str] = {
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
    ".venv",
    "venv",
    "env",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "vendor",
    "coverage",
    ".cache",
    ".git",
    ".hg",
    ".svn",
    ".idea",
    ".vscode",
}

LOCKFILES: set[str] = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "bun.lockb",
    "poetry.lock",
    "Pipfile.lock",
    "uv.lock",
    "Cargo.lock",
    "composer.lock",
}

GENERATED_DOCS: set[str] = {
    "CONTEXT.md",
    "CONTEXT.txt",
    "STRUCTURE.md",
    "TODOS.md",
}

SECRET_ENV_ALLOWLIST: set[str] = {
    ".env.example",
    ".env.template",
    ".env.sample",
}

BINARY_EXTENSIONS: set[str] = {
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


def is_secret_env_file(filename: str) -> bool:
    return filename.startswith(".env") and filename not in SECRET_ENV_ALLOWLIST


def load_ignore_patterns(
    root_dir: Path,
    filenames: tuple[str, ...] = (".ctxignore", ".treeignore"),
) -> set[str]:
    patterns: set[str] = set()
    for fname in filenames:
        path = root_dir / fname
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            cleaned = line.strip().rstrip("/")
            if cleaned and not cleaned.startswith("#"):
                patterns.add(cleaned)
    return patterns
