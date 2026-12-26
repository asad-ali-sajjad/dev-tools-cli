from __future__ import annotations

from pathlib import Path


def is_unsafe_root(target: Path) -> bool:
    """Return True if target is home, Desktop, or a filesystem/drive root."""
    resolved = target.resolve()
    home = Path.home().resolve()
    desktop = (home / "Desktop").resolve()
    drive_root = Path(resolved.anchor).resolve()
    return resolved in {home, desktop, drive_root}


def is_within_root(candidate: Path, root: Path) -> bool:
    """Return True if candidate is equal to or strictly inside root."""
    resolved_candidate = candidate.resolve()
    resolved_root = root.resolve()
    return resolved_candidate == resolved_root or resolved_root in resolved_candidate.parents
