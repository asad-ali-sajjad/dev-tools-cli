# Architecture & Design Rules

## 1. `Path.cwd()` vs `__file__`
Global CLI tools must operate on the caller's active directory (`Path.cwd().resolve()`), never on the script installation directory (`__file__`). Windows `.bat` wrappers in `bin/` set `PYTHONPATH` to `<repo>/src` and invoke Python without changing the working directory.

## 2. Safety Guardrails
Every command checks `is_unsafe_root(target)` before scanning, archiving, or deleting. Execution is blocked on filesystem roots, user home, Desktop, and drive roots.

## 3. Shared `_core` Layer
- `ui.py`: ANSI styling respecting `NO_COLOR`.
- `safety.py`: Unsafe root checks and path containment helpers.
- `ignores.py`: Default ignore sets, secret `.env` filtering, and `.ctxignore` / `.treeignore` parsing.
- `formatting.py`: Byte formatting and Windows clipboard integration.
