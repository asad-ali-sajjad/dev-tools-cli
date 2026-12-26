# dev-tools-cli

Zero-dependency Python CLI developer toolkit for snapshots, directory trees, LLM context packing, repo cleanup, and TODO audits—built around `Path.cwd()` and Windows launchers.

## Commands

| Command | Module | Purpose |
| :--- | :--- | :--- |
| `snap` | `dev_tools.commands.snap` | Creates clean source-code `.zip` snapshots (skips secret `.env` and heavy build dirs). |
| `tree-md` | `dev_tools.commands.tree_md` | Generates a sorted Markdown directory tree (`STRUCTURE.md`) or previews in terminal. |
| `ctx` | `dev_tools.commands.ctx` | Packs source files into Markdown or XML-tagged text for LLMs + Windows clipboard copy. |
| `clean-repo` | `dev_tools.commands.clean_repo` | Audits and removes regenerable dependencies, builds, and caches with dry-run support. |
| `todo` | `dev_tools.commands.todo` | Scans code for `TODO`, `FIXME`, `HACK`, `BUG`, `OPTIMIZE`, and `NOTE` comments. |
| `dev-tools` | `dev_tools.cli` | Unified entry point (`dev-tools <command> [args]`). |

## Quick Start (Windows)

```powershell
git clone https://github.com/asad-ali-sajjad/dev-tools-cli.git
cd dev-tools-cli
.\scripts\install.ps1
```

Or run without editable install by adding `dev-tools-cli\bin` to your User `PATH`.

## Development

```bash
pip install -e ".[dev]"
ruff check .
pytest
```
