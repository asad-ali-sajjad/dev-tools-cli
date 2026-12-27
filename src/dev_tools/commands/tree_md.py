from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

# ==============================================================================
#  CONFIGURATION (Edit defaults anytime)
# ==============================================================================
DEFAULT_OUTPUT_FILE: str = "STRUCTURE.md"
DEFAULT_MAX_DEPTH: int | None = None  # e.g. 4 to limit depth, or None for full tree
HISTORY_DIR_NAME: str = ".tree-history"
ARCHIVE_BY_DEFAULT: bool = True  # Archive existing .md/.html as v1, v2, ...
MAX_DIFF_ITEMS_IN_MD: int = 40
SHOW_STATS: bool = True
INCLUDE_CLI_CHEATSHEET: bool = True
DEFAULT_GENERATE_HTML: bool = True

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
    HISTORY_DIR_NAME,
}

IGNORE_FILES: set[str] = {
    ".DS_Store",
    "Thumbs.db",
    "desktop.ini",
    "backup_version.py",
    "generate_tree.py",
}

IGNORE_EXTENSIONS: set[str] = {
    ".tsbuildinfo",
    ".pyc",
    ".pyo",
    ".log",
    ".zip",
}

CLI_COMMANDS: list[tuple[str, str, str]] = [
    ("tree-md", "—", "Update STRUCTURE.md & archive previous version as vN"),
    ("tree-md --preview", "tree-md -p", "Print tree in terminal without writing files"),
    ("tree-md --depth 2", "tree-md -d 2", "Limit directory tree to 2 levels deep"),
    ("tree-md --out TREE.md", "tree-md -o TREE.md", "Save output to a custom Markdown filename"),
    ("tree-md --html", "—", "Generate & archive the interactive Tree/Code HTML viewer"),
    ("tree-md --no-html", "—", "Generate Markdown only without HTML viewer"),
    ("tree-md --no-archive", "—", "Overwrite without saving vN backup in .tree-history/"),
    ("tree-md --archive", "—", "Force archiving existing output into .tree-history/"),
    ("tree-md --ignore logs tmp", "tree-md -i logs tmp", "Skip extra folders or files for one run"),
    ("tree-md --help", "tree-md -h", "Display all CLI options"),
]
# ==============================================================================


@dataclass
class TreeNode:
    name: str
    is_dir: bool
    children: list[TreeNode]


class UI:
    def __init__(self) -> None:
        self.enabled = sys.stdout.isatty() and os.getenv("NO_COLOR") is None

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


def load_local_ignores(root_dir: Path) -> set[str]:
    ignore_file = root_dir / ".treeignore"
    if not ignore_file.is_file():
        return set()
    return {
        line.strip().rstrip("/")
        for line in ignore_file.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    }


def scan_tree(
    dir_path: Path,
    ignore_dirs: set[str],
    ignore_files: set[str],
    ignore_exts: set[str],
    skipped_dirs: set[str],
    stats: dict[str, int],
    rel_files: list[str],
    rel_prefix: str = "",
    max_depth: int | None = None,
    depth: int = 1,
) -> list[TreeNode]:
    entries: list[tuple[str, bool, Path]] = []

    try:
        with os.scandir(dir_path) as it:
            for entry in it:
                name = entry.name
                try:
                    is_dir = entry.is_dir(follow_symlinks=False)
                except OSError:
                    continue

                if is_dir:
                    if name in ignore_dirs:
                        skipped_dirs.add(name)
                        continue
                else:
                    if name in ignore_files:
                        continue
                    if Path(name).suffix.lower() in ignore_exts:
                        continue

                entries.append((name, is_dir, Path(entry.path)))
    except OSError:
        return []

    entries.sort(key=lambda item: (not item[1], item[0].lower()))

    nodes: list[TreeNode] = []
    for name, is_dir, entry_path in entries:
        rel_path = f"{rel_prefix}/{name}" if rel_prefix else name
        if is_dir:
            stats["dirs"] += 1
            children = (
                scan_tree(
                    entry_path,
                    ignore_dirs=ignore_dirs,
                    ignore_files=ignore_files,
                    ignore_exts=ignore_exts,
                    skipped_dirs=skipped_dirs,
                    stats=stats,
                    rel_files=rel_files,
                    rel_prefix=rel_path,
                    max_depth=max_depth,
                    depth=depth + 1,
                )
                if max_depth is None or depth < max_depth
                else []
            )
            nodes.append(TreeNode(name=name, is_dir=True, children=children))
        else:
            stats["files"] += 1
            rel_files.append(rel_path)
            nodes.append(TreeNode(name=name, is_dir=False, children=[]))

    return nodes


def render_ascii_tree(root_name: str, nodes: list[TreeNode]) -> str:
    lines = [f"{root_name}/"]

    def walk(current_nodes: list[TreeNode], prefix: str) -> None:
        total = len(current_nodes)
        for idx, node in enumerate(current_nodes):
            is_last = idx == total - 1
            connector = "└── " if is_last else "├── "
            suffix = "/" if node.is_dir else ""
            lines.append(f"{prefix}{connector}{node.name}{suffix}")
            if node.is_dir and node.children:
                child_prefix = prefix + ("    " if is_last else "│   ")
                walk(node.children, child_prefix)

    walk(nodes, "")
    return "\n".join(lines)


def nodes_to_dict(node: TreeNode) -> dict[str, object]:
    return {
        "name": node.name,
        "is_dir": node.is_dir,
        "children": [nodes_to_dict(child) for child in node.children],
    }


def next_archive_version(history_dir: Path, stem: str) -> int:
    pattern = re.compile(rf"^{re.escape(stem)}_v(\d+)_")
    max_v = 0
    if history_dir.is_dir():
        for p in history_dir.iterdir():
            m = pattern.match(p.name)
            if m:
                max_v = max(max_v, int(m.group(1)))
    return max_v + 1


def archive_existing_files(
    history_dir: Path,
    targets: list[Path],
    stamp: str,
) -> list[str]:
    existing = [p for p in targets if p.is_file()]
    if not existing:
        return []

    history_dir.mkdir(parents=True, exist_ok=True)
    version = next_archive_version(history_dir, targets[0].stem)
    archived_names: list[str] = []

    for src in existing:
        dest = history_dir / f"{src.stem}_v{version}_{stamp}{src.suffix}"
        shutil.copy2(src, dest)
        archived_names.append(dest.name)

    return archived_names


def load_previous_manifest(manifest_path: Path) -> dict[str, object] | None:
    if not manifest_path.is_file():
        return None
    try:
        return json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def compute_diff(
    prev_manifest: dict[str, object] | None,
    current_files: list[str],
    output_names: set[str],
) -> dict[str, object]:
    curr_set = set(current_files) - output_names
    if not prev_manifest:
        return {
            "has_previous": False,
            "prev_files": len(curr_set),
            "curr_files": len(curr_set),
            "delta": 0,
            "added": [],
            "removed": [],
        }

    prev_list = prev_manifest.get("files", [])
    prev_set = {str(x) for x in prev_list if isinstance(x, str)} - output_names
    added = sorted(curr_set - prev_set)
    removed = sorted(prev_set - curr_set)
    return {
        "has_previous": True,
        "prev_files": len(prev_set),
        "curr_files": len(curr_set),
        "delta": len(curr_set) - len(prev_set),
        "added": added,
        "removed": removed,
    }


def build_md_changes_section(diff: dict[str, object]) -> str:
    if not diff["has_previous"]:
        return "> **Changes:** Initial baseline recorded (no previous snapshot).\n\n"

    prev_c = int(diff["prev_files"])
    curr_c = int(diff["curr_files"])
    delta = int(diff["delta"])
    added = list(diff["added"])  # type: ignore[arg-type]
    removed = list(diff["removed"])  # type: ignore[arg-type]
    sign = "+" if delta > 0 else ""

    summary = (
        f"> **Changes vs previous:** `{prev_c} -> {curr_c}` (`{sign}{delta}` net) · "
        f"`+{len(added)}` added · `-{len(removed)}` removed\n\n"
    )

    if not added and not removed:
        return summary

    parts = [summary, "<details>\n<summary><strong>Recent File Changes</strong></summary>\n\n"]
    if added:
        parts.append("**Added**\n")
        for item in added[:MAX_DIFF_ITEMS_IN_MD]:
            parts.append(f"- `+` `{item}`\n")
        if len(added) > MAX_DIFF_ITEMS_IN_MD:
            parts.append(f"- *...and {len(added) - MAX_DIFF_ITEMS_IN_MD} more added*\n")
        parts.append("\n")
    if removed:
        parts.append("**Removed**\n")
        for item in removed[:MAX_DIFF_ITEMS_IN_MD]:
            parts.append(f"- `-` `{item}`\n")
        if len(removed) > MAX_DIFF_ITEMS_IN_MD:
            parts.append(f"- *...and {len(removed) - MAX_DIFF_ITEMS_IN_MD} more removed*\n")
        parts.append("\n")
    parts.append("</details>\n\n")
    return "".join(parts)


def build_html_viewer(
    root_name: str,
    root_node: TreeNode,
    ascii_tree: str,
    generated_at: str,
    stats: dict[str, int],
    depth_label: str,
    ignored_dirs: list[str],
    diff: dict[str, object],
    archived_files: list[str],
) -> str:
    tree_json = json.dumps(nodes_to_dict(root_node)).replace("</", "<\\/")
    commands_json = json.dumps(
        [{"cmd": c, "alias": a, "desc": d} for c, a, d in CLI_COMMANDS]
    ).replace("</", "<\\/")
    ignored_json = json.dumps(ignored_dirs).replace("</", "<\\/")
    diff_json = json.dumps(diff).replace("</", "<\\/")
    archived_json = json.dumps(archived_files).replace("</", "<\\/")
    safe_ascii = html.escape(ascii_tree)
    safe_title = html.escape(f"Directory Tree — {root_name}")

    return f"""<!doctype html>
<html lang="en" data-theme="light">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{safe_title}</title>
  <style>
    :root {{
      --bg: #f4f6fa; --surface: #ffffff; --surface-2: #eef2f7; --ink: #0f172a;
      --muted: #5b677a; --border: #dbe2ec; --accent: #2563eb; --accent-soft: rgba(37,99,235,.10);
      --ok: #059669; --warn: #d97706; --bad: #dc2626; --guide: #dde4ee;
      --code-bg: #0b1020; --code-ink: #e2e8f0; --shadow: 0 12px 32px -18px rgba(15,23,42,.18);
      --font-sans: "Inter", ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
      --font-mono: "JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    }}
    html[data-theme="dark"] {{
      --bg: #090d16; --surface: #111827; --surface-2: #1a2335; --ink: #f1f5f9;
      --muted: #94a3b8; --border: #243047; --accent: #60a5fa; --accent-soft: rgba(96,165,250,.14);
      --ok: #34d399; --warn: #fbbf24; --bad: #f87171; --guide: #263248;
      --code-bg: #060913; --code-ink: #dbeafe; --shadow: 0 18px 42px -22px rgba(0,0,0,.7);
    }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; padding: 26px 18px 48px; font-family: var(--font-sans); background: var(--bg); color: var(--ink); line-height: 1.5; }}
    .shell {{ max-width: 1080px; margin: 0 auto; display: grid; gap: 16px; }}
    .card {{ background: var(--surface); border: 1px solid var(--border); border-radius: 16px; box-shadow: var(--shadow); overflow: hidden; }}
    header.topbar {{ position: sticky; top: 12px; z-index: 20; display: flex; flex-wrap: wrap; gap: 14px; align-items: center; justify-content: space-between; padding: 16px 20px; backdrop-filter: blur(10px); }}
    .title-row {{ display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }}
    h1 {{ margin: 0; font-size: 17px; font-weight: 700; letter-spacing: -0.015em; }}
    .root-pill {{ font-family: var(--font-mono); font-size: 12px; padding: 2px 9px; border-radius: 999px; background: var(--accent-soft); color: var(--accent); font-weight: 600; }}
    .chips {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 6px; font-size: 12px; color: var(--muted); }}
    .chip {{ background: var(--surface-2); border: 1px solid var(--border); padding: 2px 9px; border-radius: 999px; }}
    .chip.ok {{ color: var(--ok); background: rgba(5,150,105,.08); border-color: rgba(5,150,105,.25); }}
    .chip.bad {{ color: var(--bad); background: rgba(220,38,38,.08); border-color: rgba(220,38,38,.25); }}
    .actions {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }}
    .seg {{ display: inline-flex; background: var(--surface-2); border: 1px solid var(--border); border-radius: 999px; padding: 3px; }}
    .seg button, .btn {{ border: 0; background: transparent; color: var(--ink); font-size: 12.5px; font-weight: 500; padding: 6px 12px; border-radius: 999px; cursor: pointer; }}
    .seg button.active {{ background: var(--surface); color: var(--accent); font-weight: 600; box-shadow: 0 1px 3px rgba(0,0,0,.08); }}
    .btn {{ border: 1px solid var(--border); background: var(--surface); }}
    .btn:hover, .seg button:hover {{ background: var(--surface-2); }}
    .toolbar {{ display: flex; flex-direction: column; gap: 10px; padding: 12px 20px; border-bottom: 1px solid var(--border); }}
    .search-row {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }}
    .search-box {{ flex: 1 1 260px; }}
    .search-box input {{ width: 100%; padding: 9px 12px; border-radius: 10px; border: 1px solid var(--border); background: var(--surface-2); color: var(--ink); font-size: 13.5px; outline: none; }}
    .search-box input:focus {{ border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }}
    .filter-pills {{ display: flex; flex-wrap: wrap; gap: 6px; }}
    .pill {{ font-size: 11.5px; padding: 4px 10px; border-radius: 999px; border: 1px solid var(--border); background: var(--surface-2); color: var(--muted); cursor: pointer; font-weight: 500; }}
    .pill.active {{ background: var(--accent-soft); color: var(--accent); border-color: var(--accent); font-weight: 600; }}
    .match-count {{ font-size: 12px; color: var(--muted); white-space: nowrap; }}
    .panel {{ padding: 18px 20px; }}
    ul.tree {{ list-style: none; margin: 0; padding-left: 18px; border-left: 1px solid var(--guide); font-family: var(--font-mono); font-size: 13px; }}
    ul.tree.root {{ padding-left: 0; border-left: 0; }}
    li.node {{ margin: 1px 0; }}
    details > summary {{ list-style: none; cursor: pointer; display: flex; align-items: center; gap: 8px; padding: 5px 8px; border-radius: 8px; user-select: none; }}
    details > summary::-webkit-details-marker {{ display: none; }}
    details > summary::before {{ content: "▸"; color: var(--muted); font-size: 11px; width: 12px; }}
    details[open] > summary::before {{ transform: rotate(90deg); }}
    .row-file {{ display: flex; align-items: center; gap: 8px; padding: 4px 8px 4px 28px; border-radius: 8px; flex-wrap: wrap; }}
    details > summary:hover, .row-file:hover {{ background: var(--surface-2); }}
    .selected {{ background: var(--accent-soft) !important; outline: 1px solid var(--accent); }}
    .folder-icon {{ color: var(--warn); font-weight: 700; font-size: 10.5px; text-transform: uppercase; letter-spacing: 0.04em; background: rgba(217,119,6,.12); border: 1px solid rgba(217,119,6,.28); padding: 1px 6px; border-radius: 5px; }}
    .folder-name {{ font-weight: 600; }}
    .count-badge {{ margin-left: auto; font-family: var(--font-sans); font-size: 11px; color: var(--muted); background: var(--surface-2); border: 1px solid var(--border); padding: 1px 8px; border-radius: 999px; }}
    .ext-tag {{ font-family: var(--font-sans); font-size: 10.5px; font-weight: 600; padding: 1px 7px; border-radius: 6px; border: 1px solid var(--border); background: var(--surface-2); color: var(--muted); }}
    .ext-pdf {{ color: #0f766e; background: rgba(15,118,110,.10); border-color: rgba(15,118,110,.28); }}
    .ext-doc {{ color: #1d4ed8; background: rgba(29,78,216,.10); border-color: rgba(29,78,216,.28); }}
    .ext-web {{ color: #7c3aed; background: rgba(124,58,237,.10); border-color: rgba(124,58,237,.28); }}
    .ext-code {{ color: #0369a1; background: rgba(3,105,161,.10); border-color: rgba(3,105,161,.28); }}
    .ext-md {{ color: #047857; background: rgba(4,120,87,.10); border-color: rgba(4,120,87,.28); }}
    .ext-cfg {{ color: #b45309; background: rgba(180,83,9,.10); border-color: rgba(180,83,9,.28); }}
    .ext-img {{ color: #be185d; background: rgba(190,24,93,.10); border-color: rgba(190,24,93,.28); }}
    .ext-arc {{ color: #6d28d9; background: rgba(109,40,217,.10); border-color: rgba(109,40,217,.28); }}
    html[data-theme="dark"] .ext-pdf {{ color: #5eead4; }}
    html[data-theme="dark"] .ext-doc {{ color: #93c5fd; }}
    html[data-theme="dark"] .ext-web {{ color: #c4b5fd; }}
    html[data-theme="dark"] .ext-code {{ color: #7dd3fc; }}
    html[data-theme="dark"] .ext-md {{ color: #6ee7b7; }}
    html[data-theme="dark"] .ext-cfg {{ color: #fcd34d; }}
    html[data-theme="dark"] .ext-img {{ color: #f9a8d4; }}
    html[data-theme="dark"] .ext-arc {{ color: #ddd6fe; }}
    .ver-tag {{ font-family: var(--font-sans); font-size: 10px; font-weight: 600; padding: 1px 6px; border-radius: 999px; background: var(--surface-2); color: var(--muted); border: 1px dashed var(--border); }}
    pre.code {{ margin: 0; padding: 18px 20px; background: var(--code-bg); color: var(--code-ink); border-radius: 12px; overflow: auto; font-family: var(--font-mono); font-size: 12.8px; line-height: 1.55; }}
    .diff-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 16px; }}
    .diff-box h3 {{ margin: 0 0 8px; font-size: 13px; }}
    .diff-list {{ margin: 0; padding-left: 18px; font-family: var(--font-mono); font-size: 12.5px; }}
    .diff-add {{ color: var(--ok); }}
    .diff-rem {{ color: var(--bad); }}
    .section-head {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: baseline; justify-content: space-between; padding: 14px 20px; border-bottom: 1px solid var(--border); }}
    .section-head h2 {{ margin: 0; font-size: 15px; font-weight: 700; }}
    .section-head span {{ font-size: 12px; color: var(--muted); }}
    table.cmds {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
    table.cmds th, table.cmds td {{ text-align: left; padding: 10px 16px; border-bottom: 1px solid var(--border); }}
    table.cmds th {{ font-size: 11.5px; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); background: var(--surface-2); }}
    table.cmds code {{ font-family: var(--font-mono); font-size: 12.2px; background: var(--surface-2); padding: 2px 7px; border-radius: 6px; border: 1px solid var(--border); }}
    .copy-mini {{ font-size: 11.5px; padding: 4px 9px; border-radius: 7px; border: 1px solid var(--border); background: var(--surface); color: var(--ink); cursor: pointer; }}
    .footer-note {{ padding: 12px 20px; font-size: 12px; color: var(--muted); background: var(--surface-2); display: flex; flex-wrap: wrap; gap: 8px; justify-content: space-between; }}
    .hidden {{ display: none !important; }}
  </style>
</head>
<body>
  <div class="shell">
    <header class="card topbar">
      <div>
        <div class="title-row">
          <h1>Directory Tree</h1>
          <span class="root-pill">{html.escape(root_name)}/</span>
        </div>
        <div class="chips" id="meta-chips">
          <span class="chip">{stats["dirs"]} folders</span>
          <span class="chip">{stats["files"]} files</span>
          <span class="chip">{html.escape(depth_label)}</span>
          <span class="chip">Generated {html.escape(generated_at)}</span>
        </div>
      </div>
      <div class="actions">
        <div class="seg" role="tablist">
          <button id="tab-tree" class="active" type="button">Tree</button>
          <button id="tab-code" type="button">Code</button>
          <button id="tab-diff" type="button">Changes</button>
        </div>
        <button id="expand-btn" class="btn" type="button">Expand all</button>
        <button id="collapse-btn" class="btn" type="button">Collapse all</button>
        <button id="copy-btn" class="btn" type="button">Copy tree</button>
        <button id="theme-btn" class="btn" type="button">Dark mode</button>
      </div>
    </header>

    <section class="card">
      <div id="toolbar" class="toolbar">
        <div class="search-row">
          <div class="search-box">
            <input id="filter" type="search" placeholder="Filter files or folders... (press /)" autocomplete="off" />
          </div>
          <span id="match-count" class="match-count"></span>
        </div>
        <div class="filter-pills" id="type-pills">
          <button class="pill active" data-group="all" type="button">All</button>
          <button class="pill" data-group="pdf" type="button">PDF</button>
          <button class="pill" data-group="doc" type="button">DOC / DOCX</button>
          <button class="pill" data-group="web" type="button">HTML / CSS</button>
          <button class="pill" data-group="code" type="button">Code</button>
          <button class="pill" data-group="md" type="button">Markdown</button>
          <button class="pill" data-group="cfg" type="button">Config</button>
          <button class="pill" data-group="img" type="button">Images</button>
        </div>
      </div>
      <div id="view-tree" class="panel"></div>
      <div id="view-code" class="panel hidden"><pre class="code">{safe_ascii}</pre></div>
      <div id="view-diff" class="panel hidden"></div>
    </section>

    <section class="card">
      <div class="section-head">
        <h2>CLI Usage &amp; Commands</h2>
        <span>Archives previous versions into {html.escape(HISTORY_DIR_NAME)}/</span>
      </div>
      <div style="overflow-x:auto;">
        <table class="cmds">
          <thead>
            <tr>
              <th>Command</th>
              <th>Short Alias</th>
              <th>Description</th>
              <th style="width:88px;">Copy</th>
            </tr>
          </thead>
          <tbody id="cmd-rows"></tbody>
        </table>
      </div>
      <div class="footer-note">
        <span id="ignored-summary"></span>
        <span id="archive-summary"></span>
      </div>
    </section>
  </div>

  <script>
    const TREE_DATA = {tree_json};
    const COMMANDS = {commands_json};
    const IGNORED_DIRS = {ignored_json};
    const DIFF_DATA = {diff_json};
    const ARCHIVED_FILES = {archived_json};
    const ASCII_TREE = {json.dumps(ascii_tree)};

    const rootEl = document.documentElement;
    const themeBtn = document.getElementById("theme-btn");
    const savedTheme = localStorage.getItem("tree-viewer-theme");
    if (savedTheme === "dark" || (!savedTheme && window.matchMedia("(prefers-color-scheme: dark)").matches)) {{
      rootEl.setAttribute("data-theme", "dark");
      themeBtn.textContent = "Light mode";
    }}
    themeBtn.addEventListener("click", () => {{
      const next = rootEl.getAttribute("data-theme") === "dark" ? "light" : "dark";
      rootEl.setAttribute("data-theme", next);
      localStorage.setItem("tree-viewer-theme", next);
      themeBtn.textContent = next === "dark" ? "Light mode" : "Dark mode";
    }});

    if (DIFF_DATA.has_previous) {{
      const chips = document.getElementById("meta-chips");
      const sign = DIFF_DATA.delta > 0 ? "+" : "";
      const c1 = document.createElement("span");
      c1.className = "chip";
      c1.textContent = `${{DIFF_DATA.prev_files}} -> ${{DIFF_DATA.curr_files}} (${{sign}}${{DIFF_DATA.delta}})`;
      const c2 = document.createElement("span");
      c2.className = "chip ok";
      c2.textContent = `+${{DIFF_DATA.added.length}} added`;
      const c3 = document.createElement("span");
      c3.className = "chip bad";
      c3.textContent = `-${{DIFF_DATA.removed.length}} removed`;
      chips.append(c1, c2, c3);
    }}

    function classifyFile(name) {{
      const dot = name.lastIndexOf(".");
      const ext = dot === -1 ? "" : name.slice(dot + 1).toLowerCase();
      let group = "other", cls = "";
      if (ext === "pdf") {{ group = "pdf"; cls = "ext-pdf"; }}
      else if (["doc", "docx", "rtf", "odt"].includes(ext)) {{ group = "doc"; cls = "ext-doc"; }}
      else if (["html", "htm", "css", "scss", "svg"].includes(ext)) {{ group = "web"; cls = "ext-web"; }}
      else if (["py", "js", "ts", "jsx", "tsx", "go", "rs", "sh", "sql", "c", "cpp"].includes(ext)) {{ group = "code"; cls = "ext-code"; }}
      else if (["md", "markdown", "txt"].includes(ext)) {{ group = "md"; cls = "ext-md"; }}
      else if (["json", "yaml", "yml", "toml", "ini", "env"].includes(ext)) {{ group = "cfg"; cls = "ext-cfg"; }}
      else if (["png", "jpg", "jpeg", "webp", "gif", "bmp"].includes(ext)) {{ group = "img"; cls = "ext-img"; }}
      else if (["zip", "tar", "gz", "7z", "rar"].includes(ext)) {{ group = "arc"; cls = "ext-arc"; }}

      const verMatch = name.match(/(?:[-_])(v\\d+|draft|final|old)(?=\\.|_|-|$)/i);
      return {{ ext, group, cls, version: verMatch ? verMatch[1].toLowerCase() : "" }};
    }}

    const treeView = document.getElementById("view-tree");
    const codeView = document.getElementById("view-code");
    const diffView = document.getElementById("view-diff");
    const toolbar = document.getElementById("toolbar");
    const tabTree = document.getElementById("tab-tree");
    const tabCode = document.getElementById("tab-code");
    const tabDiff = document.getElementById("tab-diff");
    const filterInput = document.getElementById("filter");
    const matchCount = document.getElementById("match-count");
    let activeGroup = "all";

    function clearSelection() {{
      document.querySelectorAll(".selected").forEach(el => el.classList.remove("selected"));
    }}

    function buildNode(node, isRoot = false) {{
      const li = document.createElement("li");
      li.className = "node";
      li.dataset.name = node.name.toLowerCase();
      li.dataset.isDir = node.is_dir ? "1" : "0";

      if (!node.is_dir) {{
        const info = classifyFile(node.name);
        li.dataset.group = info.group;
        const row = document.createElement("div");
        row.className = "row-file";
        row.addEventListener("click", (e) => {{ e.stopPropagation(); clearSelection(); row.classList.add("selected"); }});

        const nameSpan = document.createElement("span");
        nameSpan.textContent = node.name;
        row.appendChild(nameSpan);

        if (info.ext) {{
          const tag = document.createElement("span");
          tag.className = `ext-tag ${{info.cls}}`;
          tag.textContent = info.ext;
          row.appendChild(tag);
        }}
        if (info.version) {{
          const vTag = document.createElement("span");
          vTag.className = "ver-tag";
          vTag.textContent = info.version;
          row.appendChild(vTag);
        }}
        li.appendChild(row);
        return li;
      }}

      li.dataset.group = "dir";
      const details = document.createElement("details");
      details.open = isRoot || node.children.length <= 20;
      const summary = document.createElement("summary");
      summary.addEventListener("click", () => {{ clearSelection(); summary.classList.add("selected"); }});

      const icon = document.createElement("span");
      icon.className = "folder-icon";
      icon.textContent = "dir";
      const label = document.createElement("span");
      label.className = "folder-name";
      label.textContent = node.name + "/";
      const badge = document.createElement("span");
      badge.className = "count-badge";
      badge.textContent = `${{node.children.length}}`;
      summary.append(icon, label, badge);
      details.appendChild(summary);

      const ul = document.createElement("ul");
      ul.className = "tree";
      for (const child of node.children || []) ul.appendChild(buildNode(child, false));
      details.appendChild(ul);
      li.appendChild(details);
      return li;
    }}

    const rootUl = document.createElement("ul");
    rootUl.className = "tree root";
    rootUl.appendChild(buildNode(TREE_DATA, true));
    treeView.appendChild(rootUl);

    function applyFilters() {{
      const q = filterInput.value.trim().toLowerCase();
      const allLis = Array.from(treeView.querySelectorAll("li.node"));
      if (!q && activeGroup === "all") {{
        allLis.forEach(li => li.classList.remove("hidden"));
        matchCount.textContent = "";
        return;
      }}
      let matches = 0;
      allLis.forEach(li => li.classList.add("hidden"));
      allLis.forEach(li => {{
        const isDir = li.dataset.isDir === "1";
        const nameOk = !q || (li.dataset.name || "").includes(q);
        const groupOk = activeGroup === "all" || (!isDir && li.dataset.group === activeGroup);
        if (!isDir && nameOk && groupOk) {{
          matches += 1;
          let cur = li;
          while (cur && cur !== treeView) {{
            if (cur.tagName === "LI") cur.classList.remove("hidden");
            if (cur.tagName === "DETAILS") cur.open = true;
            cur = cur.parentElement;
          }}
        }} else if (isDir && q && nameOk && activeGroup === "all") {{
          matches += 1;
          let cur = li;
          while (cur && cur !== treeView) {{
            if (cur.tagName === "LI") cur.classList.remove("hidden");
            if (cur.tagName === "DETAILS") cur.open = true;
            cur = cur.parentElement;
          }}
        }}
      }});
      matchCount.textContent = `${{matches}} match${{matches === 1 ? "" : "es"}}`;
    }}

    filterInput.addEventListener("input", applyFilters);
    document.querySelectorAll("#type-pills .pill").forEach(btn => {{
      btn.addEventListener("click", () => {{
        document.querySelectorAll("#type-pills .pill").forEach(b => b.classList.remove("active"));
        btn.classList.add("active");
        activeGroup = btn.dataset.group || "all";
        applyFilters();
      }});
    }});

    function renderDiff() {{
      if (!DIFF_DATA.has_previous) {{
        diffView.innerHTML = "<p style='margin:0;color:var(--muted)'>No previous snapshot yet. Run again after adding or removing files to see diffs.</p>";
        return;
      }}
      const addItems = DIFF_DATA.added.length
        ? DIFF_DATA.added.map(p => `<li class="diff-add">+ ${{p}}</li>`).join("")
        : "<li style='color:var(--muted)'>None</li>";
      const remItems = DIFF_DATA.removed.length
        ? DIFF_DATA.removed.map(p => `<li class="diff-rem">- ${{p}}</li>`).join("")
        : "<li style='color:var(--muted)'>None</li>";
      diffView.innerHTML = `
        <div class="diff-grid">
          <div class="diff-box"><h3>Added (${{DIFF_DATA.added.length}})</h3><ul class="diff-list">${{addItems}}</ul></div>
          <div class="diff-box"><h3>Removed (${{DIFF_DATA.removed.length}})</h3><ul class="diff-list">${{remItems}}</ul></div>
        </div>
      `;
    }}
    renderDiff();

    function setTab(which) {{
      tabTree.classList.toggle("active", which === "tree");
      tabCode.classList.toggle("active", which === "code");
      tabDiff.classList.toggle("active", which === "diff");
      treeView.classList.toggle("hidden", which !== "tree");
      toolbar.classList.toggle("hidden", which !== "tree");
      codeView.classList.toggle("hidden", which !== "code");
      diffView.classList.toggle("hidden", which !== "diff");
    }}
    tabTree.addEventListener("click", () => setTab("tree"));
    tabCode.addEventListener("click", () => setTab("code"));
    tabDiff.addEventListener("click", () => setTab("diff"));

    document.getElementById("expand-btn").addEventListener("click", () => treeView.querySelectorAll("details").forEach(d => d.open = true));
    document.getElementById("collapse-btn").addEventListener("click", () => treeView.querySelectorAll("details").forEach(d => d.open = false));

    window.addEventListener("keydown", (e) => {{
      if (e.key === "/" && document.activeElement !== filterInput) {{ e.preventDefault(); filterInput.focus(); }}
    }});

    const copyBtn = document.getElementById("copy-btn");
    copyBtn.addEventListener("click", async () => {{
      await navigator.clipboard.writeText(ASCII_TREE);
      const prev = copyBtn.textContent;
      copyBtn.textContent = "Copied";
      setTimeout(() => {{ copyBtn.textContent = prev; }}, 1200);
    }});

    const tbody = document.getElementById("cmd-rows");
    COMMANDS.forEach(item => {{
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td><code>${{item.cmd}}</code></td>
        <td>${{item.alias === "—" ? "—" : `<code>${{item.alias}}</code>`}}</td>
        <td>${{item.desc}}</td>
        <td><button class="copy-mini" type="button">Copy</button></td>
      `;
      const btn = tr.querySelector("button");
      btn.addEventListener("click", async () => {{
        await navigator.clipboard.writeText(item.cmd);
        btn.textContent = "Copied";
        setTimeout(() => {{ btn.textContent = "Copy"; }}, 1200);
      }});
      tbody.appendChild(tr);
    }});

    document.getElementById("ignored-summary").textContent =
      IGNORED_DIRS.length ? `Ignored folders: ${{IGNORED_DIRS.join(", ")}}` : "Ignored folders: None";
    document.getElementById("archive-summary").textContent =
      ARCHIVED_FILES.length ? `Archived previous: ${{ARCHIVED_FILES.join(", ")}}` : "No prior version archived";
  </script>
</body>
</html>
"""


def build_cli_cheatsheet() -> str:
    rows = "\n".join(
        f"| `{cmd}` | {alias if alias == '—' else f'`{alias}`'} | {desc} |"
        for cmd, alias, desc in CLI_COMMANDS
    )
    return (
        "\n<details>\n"
        "<summary><strong>CLI Commands &amp; Short Aliases (<code>tree-md</code>)</strong></summary>\n\n"
        "| Command | Alias | Description |\n"
        "| :--- | :--- | :--- |\n"
        f"{rows}\n\n"
        "</details>\n"
    )


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="tree-md",
        description="Generate a clean Markdown directory tree with versioned history.",
    )
    parser.add_argument("-p", "--preview", action="store_true", help="Print tree without saving")
    parser.add_argument(
        "-d", "--depth", type=int, default=DEFAULT_MAX_DEPTH, metavar="N", help="Max folder depth"
    )
    parser.add_argument(
        "-o",
        "--out",
        type=str,
        default=DEFAULT_OUTPUT_FILE,
        metavar="FILE",
        help="Output Markdown file",
    )
    parser.add_argument(
        "-i",
        "--ignore",
        nargs="+",
        default=[],
        metavar="NAME",
        help="Extra folder/file names to skip",
    )

    html_group = parser.add_mutually_exclusive_group()
    html_group.add_argument(
        "--html", dest="html", action="store_true", help="Generate HTML viewer (default)"
    )
    html_group.add_argument(
        "--no-html",
        "--md-only",
        dest="html",
        action="store_false",
        help="Generate Markdown only",
    )
    parser.set_defaults(html=DEFAULT_GENERATE_HTML)

    archive_group = parser.add_mutually_exclusive_group()
    archive_group.add_argument(
        "--archive",
        dest="archive",
        action="store_true",
        help="Archive existing files into .tree-history/",
    )
    archive_group.add_argument(
        "--no-archive",
        dest="archive",
        action="store_false",
        help="Overwrite without archiving",
    )
    parser.set_defaults(archive=ARCHIVE_BY_DEFAULT)

    return parser.parse_args(argv)


def generate_structure_md(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    start = time.perf_counter()

    root_dir = Path.cwd().resolve()
    if is_unsafe_root(root_dir):
        print(ui.red(f"\n  [SAFETY STOP] Refusing to scan '{root_dir}'."))
        print("  Navigate into a specific project folder first.\n")
        return 1

    extra_ignores = {item.strip().rstrip("/") for item in args.ignore}
    local_ignores = load_local_ignores(root_dir) | extra_ignores
    ignore_dirs = IGNORE_DIRS | local_ignores
    ignore_files = IGNORE_FILES | local_ignores
    ignore_exts = {
        ext.lower() if ext.startswith(".") else f".{ext.lower()}" for ext in IGNORE_EXTENSIONS
    }
    skipped_dirs: set[str] = set()

    stats = {"dirs": 0, "files": 0}
    rel_files: list[str] = []
    nodes = scan_tree(
        root_dir,
        ignore_dirs=ignore_dirs,
        ignore_files=ignore_files,
        ignore_exts=ignore_exts,
        skipped_dirs=skipped_dirs,
        stats=stats,
        rel_files=rel_files,
        max_depth=args.depth,
    )
    root_node = TreeNode(name=root_dir.name, is_dir=True, children=nodes)
    tree_text = render_ascii_tree(root_dir.name, nodes)

    now = datetime.now().astimezone()
    generated_human = now.strftime("%Y-%m-%d %H:%M:%S %Z")
    generated_iso = now.isoformat(timespec="seconds")
    stamp = now.strftime("%Y-%m-%d_%H-%M-%S")
    elapsed_ms = (time.perf_counter() - start) * 1000
    depth_label = f"{args.depth} levels" if args.depth is not None else "Full depth"

    if args.preview:
        border = "=" * 64
        print()
        print(ui.teal(border))
        print(ui.bold(f"  DIRECTORY TREE PREVIEW ({root_dir.name})"))
        print(ui.teal(border))
        print(tree_text)
        print(ui.teal(border))
        print()
        return 0

    output_path = root_dir / args.out
    html_path = output_path.with_suffix(".html")

    if args.html and html_path == output_path:
        print(ui.red("Use a .md name with -o, or add --no-html."))
        return 2

    history_dir = root_dir / HISTORY_DIR_NAME
    manifest_path = history_dir / "manifest.json"

    output_names = {output_path.name, html_path.name}
    if args.html:
        output_names.add(html_path.name)

    current_settings = {
        "depth": args.depth,
        "ignore": sorted(extra_ignores),
        "out": args.out,
    }
    prev_manifest = load_previous_manifest(manifest_path)
    if prev_manifest is not None and prev_manifest.get("settings") != current_settings:
        prev_manifest = None

    diff = compute_diff(prev_manifest, rel_files, output_names)

    archived_files: list[str] = []
    if args.archive:
        targets = [output_path] + ([html_path] if args.html else [])
        archived_files = archive_existing_files(history_dir, targets, stamp)

    meta_parts: list[str] = []
    if SHOW_STATS:
        meta_parts.append(f"{stats['dirs']} folders")
        meta_parts.append(f"{stats['files']} source files")
        if args.depth is not None:
            meta_parts.append(f"Max depth: {args.depth}")
    meta_parts.append(f"Generated: {generated_human}")
    meta_block = f"> **Summary:** {' · '.join(meta_parts)}\n\n"
    changes_block = build_md_changes_section(diff)
    cheatsheet_block = build_cli_cheatsheet() if INCLUDE_CLI_CHEATSHEET else ""

    markdown_content = (
        f"<!-- AUTO-GENERATED FILE ({generated_iso}). DO NOT EDIT DIRECTLY. "
        "Run 'tree-md' to update. -->\n\n"
        "# Project Structure\n\n"
        f"{meta_block}"
        f"{changes_block}"
        "```text\n"
        f"{tree_text}\n"
        "```\n"
        f"{cheatsheet_block}"
    )
    output_path.write_text(markdown_content, encoding="utf-8")

    html_note = ""
    if args.html:
        html_path.write_text(
            build_html_viewer(
                root_name=root_dir.name,
                root_node=root_node,
                ascii_tree=tree_text,
                generated_at=generated_human,
                stats=stats,
                depth_label=depth_label,
                ignored_dirs=sorted(skipped_dirs),
                diff=diff,
                archived_files=archived_files,
            ),
            encoding="utf-8",
        )
        html_note = f" + {html_path.name}"

    history_dir.mkdir(parents=True, exist_ok=True)
    manifest_payload = {
        "generated_at": generated_iso,
        "settings": current_settings,
        "dirs": stats["dirs"],
        "files_count": len(set(rel_files) - output_names),
        "files": sorted(set(rel_files) - output_names),
    }
    manifest_path.write_text(json.dumps(manifest_payload, indent=2), encoding="utf-8")

    skipped_label = ", ".join(sorted(skipped_dirs)) if skipped_dirs else "None"
    archived_label = ", ".join(archived_files) if archived_files else "None"
    delta_label = (
        f"{diff['prev_files']} -> {diff['curr_files']} "
        f"({'+' if int(diff['delta']) > 0 else ''}{diff['delta']}, "
        f"+{len(diff['added'])}/-{len(diff['removed'])})"  # type: ignore[arg-type]
        if diff["has_previous"]
        else "Baseline"
    )

    border = "=" * 64
    divider = "-" * 64
    print()
    print(ui.green(border))
    print(ui.bold(ui.green("  PROJECT STRUCTURE TREE UPDATED")))
    print(ui.green(border))
    print(f"  {ui.bold('Project Folder :')} {root_dir.name}/")
    print(f"  {ui.bold('Output File    :')} {args.out}{html_note}")
    print(f"  {ui.bold('Generated At   :')} {generated_human}")
    print(
        f"  {ui.bold('Tree Metrics   :')} {stats['dirs']} folders, "
        f"{stats['files']} files ({depth_label})"
    )
    print(f"  {ui.bold('Diff vs Prev   :')} {delta_label}")
    print(f"  {ui.bold('Archived As    :')} {ui.yellow(archived_label)}")
    print(f"  {ui.bold('Elapsed Time   :')} {elapsed_ms:.1f} ms")
    print(ui.dim(divider))
    print(f"  {ui.bold('Ignored Dirs   :')} {ui.yellow(skipped_label)}")
    print(ui.green(border))
    print()
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    return generate_structure_md(argv)


if __name__ == "__main__":
    raise SystemExit(main())
