<div align="center">

# dev-tools-cli

**Everyday project chores, one command each.**

Zero runtime dependencies. Built for Windows. Runs in whatever folder you're in.

[![CI](https://github.com/asad-ali-sajjad/dev-tools-cli/actions/workflows/ci.yml/badge.svg)](https://github.com/asad-ali-sajjad/dev-tools-cli/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

</div>

## Documentation

Guides for every command: https://dev-tools-cli.vercel.app/

## Commands

| Command | What it does | Try |
| :--- | :--- | :--- |
| `snap` | Clean `.zip` snapshot of your source | `snap` |
| `tree-md` | Markdown directory tree with history | `tree-md -p` |
| `ctx` | Packs code for an LLM and copies it | `ctx -g` |
| `clean-repo` | Removes dependencies, builds and caches | `clean-repo -d` |
| `todo` | Finds TODO, FIXME, BUG and more | `todo -t fixme bug` |
| `grab` | Collects selected files | `grab --help` |
| `bundle` | Bundles HTML and assets into one file | `bundle --help` |
| `split` | Splits bundled HTML back into parts | `split --help` |

Every command is also available as `dev-tools <command>`.

## Install

Requires Windows, Python 3.10+ and Git.

```powershell
git clone https://github.com/asad-ali-sajjad/dev-tools-cli.git
cd dev-tools-cli
powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1
```

Or, with [pipx](https://pipx.pypa.io/), without cloning:

```powershell
pipx install git+https://github.com/asad-ali-sajjad/dev-tools-cli.git
```

## Safety

- Commands refuse to run on your home folder, Desktop or a drive root.
- Preview with `clean-repo -d` before deleting anything.
- `.env` secrets are left out of `snap` and `ctx`. Still review output before sharing it.

## Development

```powershell
pip install -e ".[dev]"
ruff check .
ruff format --check .
pytest
```

## Adding a command

1. Create `src/dev_tools/commands/<tool>.py` with a `main()` function.
2. Register it in `src/dev_tools/cli.py` and `[project.scripts]` in `pyproject.toml`.
3. Add a smoke test and a `CHANGELOG.md` entry.

See [CONTRIBUTING.md](CONTRIBUTING.md) and [docs/architecture.md](docs/architecture.md).

## License

[MIT](LICENSE)