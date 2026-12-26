# Contributing to dev-tools-cli

1. Keep runtime dependencies at **zero** (standard library only).
2. Always resolve the target directory with `Path.cwd().resolve()` and guard against unsafe roots via `dev_tools._core.safety.is_unsafe_root`.
3. Put reusable helpers in `src/dev_tools/_core/` rather than duplicating them across commands.
4. Add a matching Windows wrapper in `bin/` and register console scripts in `pyproject.toml` when adding a command.
5. Run `ruff check .` and `pytest` before opening a PR.
