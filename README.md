<div align="center">

# dev-tools-cli

**Everyday project chores, one command each.**

Zero runtime dependencies. Built for Windows (Python 3.10+). Runs in whatever folder your terminal is in.

[![CI](https://github.com/asad-ali-sajjad/dev-tools-cli/actions/workflows/ci.yml/badge.svg)](https://github.com/asad-ali-sajjad/dev-tools-cli/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

</div>

## Documentation

Guides and interactive command builders for every command: https://dev-tools-cli.vercel.app/

## Commands

| Command | What it does | Example |
| :--- | :--- | :--- |
| `snap` | Clean `.zip` snapshot of your source (skips heavy builds and `.env`) | `snap -y` |
| `tree-md` | Maps folders into Markdown with optional history and HTML viewer | `tree-md -p` |
| `ctx` | Packs source files for an LLM and copies to the clipboard | `ctx -g` |
| `clean-repo` | Reclaims disk space from dependencies, builds, and caches | `clean-repo -d` |
| `todo` | Collects `TODO`, `FIXME`, `BUG`, and related action comments | `todo -t fixme bug` |
| `grab` | Interactive picker to bundle a focused set of files | `grab --txt` |
| `bundle` | Combines HTML, CSS, JS, partials, and optional assets into one file | `bundle --compact` |
| `split` | Splits a monolithic HTML file into CSS, JS, data, and partials | `split --deep --dry-run` |

Every command is also available via the router: `dev-tools <command>`.

## Install

Requires Windows, Python 3.10+, and Git.

```powershell
git clone [https://github.com/asad-ali-sajjad/dev-tools-cli.git](https://github.com/asad-ali-sajjad/dev-tools-cli.git)
cd dev-tools-cli
powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1
```

Or install directly with [pipx](https://pipx.pypa.io/):

```powershell
pipx install git+[https://github.com/asad-ali-sajjad/dev-tools-cli.git](https://github.com/asad-ali-sajjad/dev-tools-cli.git)
```

## Safety

- **Guarded folders:** `snap`, `tree-md`, `ctx`, `clean-repo`, `todo`, and `grab` refuse to run on your home folder, Desktop, or drive roots. `bundle` and `split` target the HTML file you specify and do not enforce those folder guards.
- **Dry runs first:** Use `clean-repo -d`, `bundle --dry-run`, or `split --dry-run` to preview changes before writing or deleting.
- **Secrets:** `.env` files are excluded from `snap` and `ctx`, but secrets can still exist elsewhere—review output before sharing.

## Development

```powershell
pip install -e ".[dev]"
ruff check .
ruff format --check .
pytest
```

## Adding a command

1. Create `src/dev_tools/commands/<tool>.py` with a `main()` entry point.
2. Register it in `src/dev_tools/cli.py` and `[project.scripts]` in `pyproject.toml`.
3. Add a smoke/regression test, a `CHANGELOG.md` entry, and a docs page under `site/docs/`.

See [CONTRIBUTING.md](CONTRIBUTING.md) and [docs/architecture.md](docs/architecture.md).

## License

[MIT](LICENSE)