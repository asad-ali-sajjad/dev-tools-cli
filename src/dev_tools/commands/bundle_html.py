#!/usr/bin/env python3
"""
bundle_html.py — Standalone Multi-File HTML, CSS & JS Bundler (Single-File Packer)
Zero third-party dependencies (Python 3.9+ standard library only).

Combines modular HTML, CSS, JavaScript (classic, ES modules, JSX/Babel), JSON
data, HTML partials ([data-include]), and optional local images into a single,
self-contained portable HTML file while preserving exact cascade & load order.
"""

from __future__ import annotations

import base64
import hashlib
import mimetypes
import os
import re
import sys
import time
from collections import Counter
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlparse

# ==============================================================================
#  USER CONFIGURATION (Edit these defaults anytime; press Enter to accept them)
# ==============================================================================
DEFAULT_MODE: str = "standard"  # "standard", "compact", or "portable"
INLINE_LOCAL_CSS: bool = True  # Inlines <link rel="stylesheet" href="...">
INLINE_LOCAL_JS: bool = True  # Inlines <script src="..."> blocks
INLINE_HTML_PARTIALS: bool = True  # Hydrates [data-include] & [data-template-src]
INLINE_CSS_IMPORTS: bool = True  # Resolves local @import "..." inside CSS
INLINE_LOCAL_IMAGES: bool = False  # Encodes local <img>/CSS url() as Data URIs
MAX_INLINE_ASSET_KB: int = 512  # Max file size (KB) for base64 image inlining
ESCAPE_CLOSING_TAGS: bool = True  # Escapes </script> & </style> inside code
ADD_SOURCE_BANNERS: bool = True  # Adds /* === file.css === */ origin headers
# ==============================================================================


class UI:
    """ANSI terminal styling with automatic Windows 10/11 console support."""

    def __init__(self) -> None:
        os.system("")  # Enable VT100 escape sequences on Windows terminals
        self.enabled = (
            os.getenv("NO_COLOR") is None and getattr(sys.stdout, "isatty", lambda: False)()
        )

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

    def magenta(self, text: str) -> str:
        return self._wrap("95", text)


ui = UI()


# ==============================================================================
#  DATA MODELS
# ==============================================================================
@dataclass
class BundledAsset:
    category: str  # "css", "js", "es-module", "partial", "template", "image", "external", "missing"
    style_label: str  # "stylesheet", "classic-js", "es-module", "html-partial", "data-uri", etc.
    rel_path: str  # Path relative to entry HTML directory
    line_count: int
    byte_size: int
    status: str  # "inlined", "kept-cdn", "skipped", "missing"
    note: str = ""


@dataclass
class TagSpan:
    tag: str  # "link", "script", "div", "template", "img", etc.
    attrs: dict[str, str | None]
    attr_list: list[tuple[str, str | None]]
    start_idx: int
    end_idx: int
    line_no: int


# ==============================================================================
#  HELPER UTILITIES
# ==============================================================================
def format_bytes(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"


def slugify(text: str, fallback: str = "bundle", max_len: int = 40) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", text.strip().lower()).strip("-")
    if not cleaned:
        return fallback
    return cleaned[:max_len].strip("-") or fallback


def build_line_offsets(source: str) -> list[int]:
    offsets = [0]
    for line in source.splitlines(keepends=True):
        offsets.append(offsets[-1] + len(line))
    return offsets


def detect_indentation(source: str, tag_start_idx: int) -> str:
    line_start = source.rfind("\n", 0, tag_start_idx) + 1
    prefix = source[line_start:tag_start_idx]
    return prefix if prefix.isspace() else ""


def is_remote_or_special_url(url: str) -> bool:
    u = url.strip().lower()
    return not u or u.startswith(
        ("http://", "https://", "//", "data:", "blob:", "mailto:", "tel:", "javascript:", "#")
    )


def resolve_local_file(base_dir: Path, ref_url: str) -> Path | None:
    """Safely resolves a relative URL (stripping ?query and #hash) to a local Path."""
    if is_remote_or_special_url(ref_url):
        return None
    parsed = urlparse(ref_url.strip())
    clean_rel = unquote(parsed.path).lstrip("/")
    if not clean_rel:
        return None
    return (base_dir / clean_rel).resolve()


def format_attrs(attr_list: list[tuple[str, str | None]], skip: set[str] | None = None) -> str:
    skip_lower = {s.lower() for s in (skip or set())}
    parts: list[str] = []
    for key, val in attr_list:
        if key.lower() in skip_lower:
            continue
        if val is None:
            parts.append(key)
        else:
            escaped = val.replace('"', "&quot;")
            parts.append(f'{key}="{escaped}"')
    return (" " + " ".join(parts)) if parts else ""


def escape_inline_code(code: str, tag_name: str) -> str:
    """Prevents literal </script> or </style> strings inside code from breaking HTML."""
    if not ESCAPE_CLOSING_TAGS:
        return code
    if tag_name == "script":
        return re.sub(r"</(script)", r"<\/\1", code, flags=re.IGNORECASE)
    if tag_name == "style":
        return re.sub(r"</(style)", r"<\/\1", code, flags=re.IGNORECASE)
    return code


def file_to_data_uri(asset_path: Path) -> str | None:
    try:
        if not asset_path.exists() or not asset_path.is_file():
            return None
        if asset_path.stat().st_size > MAX_INLINE_ASSET_KB * 1024:
            return None
        mime, _ = mimetypes.guess_type(str(asset_path))
        if not mime:
            mime = (
                "image/svg+xml"
                if asset_path.suffix.lower() == ".svg"
                else "application/octet-stream"
            )
        raw = asset_path.read_bytes()
        b64 = base64.b64encode(raw).decode("ascii")
        return f"data:{mime};base64,{b64}"
    except OSError:
        return None


# ==============================================================================
#  CSS PROCESSOR (REBASES RELATIVE URLS, INLINES @IMPORT & OPTIONAL IMAGES)
# ==============================================================================
CSS_IMPORT_RE = re.compile(
    r"""@import\s+(?:url\(\s*['"]?([^'")]+)['"]?\s*\)|['"]([^'"]+)['"])\s*([^;]*);""",
    re.IGNORECASE,
)
CSS_URL_RE = re.compile(r"""url\(\s*(['"]?)([^'")]+)\1\s*\)""", re.IGNORECASE)


def process_css_file(
    css_path: Path,
    entry_dir: Path,
    assets_log: list[BundledAsset],
    inline_images: bool,
    visited: set[Path] | None = None,
) -> str:
    visited = visited or set()
    resolved = css_path.resolve()
    if resolved in visited:
        return f"/* [Skipped circular @import: {css_path.name}] */\n"
    visited.add(resolved)

    raw_css = resolved.read_text(encoding="utf-8", errors="replace")
    css_dir = resolved.parent

    # 1. Resolve local @import rules recursively
    def replace_import(match: re.Match[str]) -> str:
        imp_url = match.group(1) or match.group(2) or ""
        media_query = (match.group(3) or "").strip()
        if not INLINE_CSS_IMPORTS or is_remote_or_special_url(imp_url):
            return match.group(0)
        target = resolve_local_file(css_dir, imp_url)
        if not target or not target.exists():
            return match.group(0)
        rel_disp = os.path.relpath(target, entry_dir).replace("\\", "/")
        nested_css = process_css_file(target, entry_dir, assets_log, inline_images, visited)
        assets_log.append(
            BundledAsset(
                category="css",
                style_label="css-@import",
                rel_path=rel_disp,
                line_count=len(nested_css.splitlines()),
                byte_size=len(nested_css.encode("utf-8")),
                status="inlined",
            )
        )
        if media_query:
            return f"@media {media_query} {{\n{nested_css}\n}}"
        return nested_css

    processed = CSS_IMPORT_RE.sub(replace_import, raw_css)

    # 2. Rebase relative url(...) paths from css/ subfolder to entry HTML root (or Data URI)
    def replace_url(match: re.Match[str]) -> str:
        quote_char = match.group(1) or ""
        ref = match.group(2).strip()
        if is_remote_or_special_url(ref):
            return match.group(0)
        target = resolve_local_file(css_dir, ref)
        if not target or not target.exists():
            return match.group(0)

        rel_from_root = os.path.relpath(target, entry_dir).replace("\\", "/")
        if inline_images:
            data_uri = file_to_data_uri(target)
            if data_uri:
                assets_log.append(
                    BundledAsset(
                        category="image",
                        style_label="css-data-uri",
                        rel_path=rel_from_root,
                        line_count=1,
                        byte_size=target.stat().st_size,
                        status="inlined",
                    )
                )
                return f'url("{data_uri}")'

        return f"url({quote_char}{rel_from_root}{quote_char})"

    processed = CSS_URL_RE.sub(replace_url, processed)
    return processed


# ==============================================================================
#  HTML SCANNER FOR PARTIALS, STYLESHEETS, SCRIPTS & IMAGES
# ==============================================================================
class BundleTagScanner(HTMLParser):
    """Locates exact spans for [data-include], <template>, <link>, <script>, and <img>."""

    def __init__(self, source: str, mode: str) -> None:
        super().__init__(convert_charrefs=False)
        self.source = source
        self.mode = mode
        self.line_offsets = build_line_offsets(source)
        self.spans: list[TagSpan] = []
        self._stack: list[
            tuple[
                str,
                dict[str, str | None] | None,
                list[tuple[str, str | None]] | None,
                int,
                int,
            ]
        ] = []

    def _char_index(self) -> int:
        line, col = self.getpos()
        if line - 1 < len(self.line_offsets):
            return self.line_offsets[line - 1] + col
        return len(self.source)

    def _find_tag_end(self, start_idx: int) -> int:
        gt = self.source.find(">", start_idx)
        return (gt + 1) if gt != -1 else start_idx

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_dict = {k.lower(): v for k, v in attrs}
        start_idx = self._char_index()
        line_no, _ = self.getpos()

        # Void tags: <link rel="stylesheet" href="..."> and <img src="...">
        if t == "link":
            rel = (attr_dict.get("rel") or "").lower()
            if "stylesheet" in rel.split() and attr_dict.get("href"):
                end_idx = start_idx + len(self.get_starttag_text())
                self.spans.append(TagSpan(t, attr_dict, attrs, start_idx, end_idx, line_no))
            return

        if t == "img" and attr_dict.get("src"):
            end_idx = start_idx + len(self.get_starttag_text())
            self.spans.append(TagSpan(t, attr_dict, attrs, start_idx, end_idx, line_no))
            return

        # Paired tags: <script src="...">, <template data-template-src>, <div data-include>
        if t == "script" and attr_dict.get("src"):
            self._stack.append((t, attr_dict, attrs, start_idx, line_no))
        elif t == "template" and (
            attr_dict.get("data-template-src") or attr_dict.get("data-include")
        ):
            self._stack.append((t, attr_dict, attrs, start_idx, line_no))
        elif attr_dict.get("data-include"):
            self._stack.append((t, attr_dict, attrs, start_idx, line_no))
        elif any(entry[0] == t for entry in self._stack):
            self._stack.append((t, None, None, 0, 0))

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if self._stack and self._stack[-1][0] == t:
            tag_name, attr_dict, attr_list, start_idx, line_no = self._stack.pop()
            if attr_dict is None:
                return
            end_idx = self._find_tag_end(self._char_index())
            self.spans.append(
                TagSpan(tag_name, attr_dict, attr_list or [], start_idx, end_idx, line_no)
            )


# ==============================================================================
#  COMPACT / MINIFY HELPER (SAFE WHITESPACE TRIMMING)
# ==============================================================================
def compact_html_output(html: str) -> str:
    """Removes redundant blank lines while keeping <script> and <style> syntax safe."""
    lines = [line.rstrip() for line in html.splitlines()]
    compacted: list[str] = []
    prev_blank = False
    for line in lines:
        if not line.strip():
            if not prev_blank:
                compacted.append("")
            prev_blank = True
        else:
            compacted.append(line)
            prev_blank = False
    return "\n".join(compacted).strip() + "\n"


# ==============================================================================
#  CORE BUNDLING PIPELINE
# ==============================================================================
def bundle_html_project(
    entry_path: Path,
    output_file: Path,
    mode: str = "standard",
    dry_run: bool = False,
) -> dict[str, object]:
    t0 = time.perf_counter()
    entry_dir = entry_path.parent.resolve()
    raw_html = entry_path.read_text(encoding="utf-8")
    orig_lines = len(raw_html.splitlines())
    orig_bytes = len(raw_html.encode("utf-8"))

    assets_log: list[BundledAsset] = []
    warnings: list[str] = []
    inline_images = INLINE_LOCAL_IMAGES or (mode == "portable")

    # ------------------------------------------------------------------
    # PASS 1: HYDRATE HTML PARTIALS ([data-include] & [data-template-src])
    # ------------------------------------------------------------------
    working_html = raw_html
    partials_hydrated = 0

    if INLINE_HTML_PARTIALS:
        for _pass in range(4):  # Supports up to 4 levels of nested partials
            scanner = BundleTagScanner(working_html, mode)
            scanner.feed(working_html)
            scanner.close()

            partial_spans = [
                s
                for s in scanner.spans
                if s.attrs.get("data-include") or s.attrs.get("data-template-src")
            ]
            if not partial_spans:
                break

            replacements: list[tuple[int, int, str]] = []
            for span in partial_spans:
                tpl_src = span.attrs.get("data-template-src")
                inc_src = span.attrs.get("data-include")
                ref = tpl_src or inc_src or ""
                target = resolve_local_file(entry_dir, ref)
                indent = detect_indentation(working_html, span.start_idx)

                if not target or not target.exists():
                    assets_log.append(
                        BundledAsset(
                            category="missing",
                            style_label="missing-partial",
                            rel_path=ref,
                            line_count=0,
                            byte_size=0,
                            status="missing",
                            note="File not found on disk",
                        )
                    )
                    warnings.append(f"Missing HTML partial: {ref}")
                    continue

                partial_code = target.read_text(encoding="utf-8", errors="replace").strip()
                rel_disp = os.path.relpath(target, entry_dir).replace("\\", "/")
                partials_hydrated += 1

                if tpl_src:
                    extra = format_attrs(span.attr_list, skip={"data-template-src"})
                    replacement = f"{indent}<template{extra}>\n{partial_code}\n{indent}</template>"
                    label = "template-src"
                else:
                    banner = f"{indent}<!-- === {rel_disp} === -->\n" if ADD_SOURCE_BANNERS else ""
                    replacement = f"{banner}{partial_code}"
                    label = "html-partial"

                replacements.append((span.start_idx, span.end_idx, replacement))
                assets_log.append(
                    BundledAsset(
                        category="partial",
                        style_label=label,
                        rel_path=rel_disp,
                        line_count=len(partial_code.splitlines()),
                        byte_size=len(partial_code.encode("utf-8")),
                        status="inlined",
                    )
                )

            if not replacements:
                break
            for start_idx, end_idx, repl in sorted(replacements, key=lambda r: r[0], reverse=True):
                working_html = working_html[:start_idx] + repl + working_html[end_idx:]

    # ------------------------------------------------------------------
    # PASS 2: INLINE CSS, JS, JSON DATA & OPTIONAL LOCAL IMAGES
    # ------------------------------------------------------------------
    scanner2 = BundleTagScanner(working_html, mode)
    scanner2.feed(working_html)
    scanner2.close()

    replacements2: list[tuple[int, int, str]] = []
    deferred: list[str] = []
    total_source_bytes = orig_bytes

    for span in scanner2.spans:
        indent = detect_indentation(working_html, span.start_idx)

        # A. <link rel="stylesheet" href="...">
        if span.tag == "link" and INLINE_LOCAL_CSS:
            href = span.attrs.get("href") or ""
            if is_remote_or_special_url(href):
                assets_log.append(
                    BundledAsset(
                        "external",
                        "cdn-css",
                        href,
                        0,
                        0,
                        "kept-cdn",
                        "External stylesheet preserved",
                    )
                )
                continue

            css_path = resolve_local_file(entry_dir, href)
            if not css_path or not css_path.exists():
                assets_log.append(
                    BundledAsset(
                        "missing", "missing-css", href, 0, 0, "missing", "Stylesheet not found"
                    )
                )
                warnings.append(f"Missing stylesheet: {href}")
                continue

            rel_disp = os.path.relpath(css_path, entry_dir).replace("\\", "/")
            css_body = process_css_file(css_path, entry_dir, assets_log, inline_images).strip()
            css_body = escape_inline_code(css_body, "style")
            total_source_bytes += css_path.stat().st_size

            extra_attrs = format_attrs(span.attr_list, skip={"rel", "href", "as", "crossorigin"})
            banner = f"/* === {rel_disp} === */\n" if ADD_SOURCE_BANNERS else ""
            style_block = f"{indent}<style{extra_attrs}>\n{banner}{css_body}\n{indent}</style>"
            replacements2.append((span.start_idx, span.end_idx, style_block))

            assets_log.append(
                BundledAsset(
                    category="css",
                    style_label="stylesheet",
                    rel_path=rel_disp,
                    line_count=len(css_body.splitlines()),
                    byte_size=len(css_body.encode("utf-8")),
                    status="inlined",
                )
            )

        # B. <script src="...">
        elif span.tag == "script" and INLINE_LOCAL_JS:
            src = span.attrs.get("src") or ""
            if is_remote_or_special_url(src):
                assets_log.append(
                    BundledAsset(
                        "external", "cdn-js", src, 0, 0, "kept-cdn", "External script preserved"
                    )
                )
                continue

            js_path = resolve_local_file(entry_dir, src)
            if not js_path or not js_path.exists():
                assets_log.append(
                    BundledAsset("missing", "missing-js", src, 0, 0, "missing", "Script not found")
                )
                warnings.append(f"Missing script: {src}")
                continue

            rel_disp = os.path.relpath(js_path, entry_dir).replace("\\", "/")

            # Strip auto-generated Deep Mode partial loader if partials were already inlined
            if partials_hydrated > 0 and js_path.name == "00-partials-loader.js":
                replacements2.append((span.start_idx, span.end_idx, ""))
                assets_log.append(
                    BundledAsset(
                        category="js",
                        style_label="partial-loader",
                        rel_path=rel_disp,
                        line_count=0,
                        byte_size=0,
                        status="skipped",
                        note="Removed (partials already hydrated)",
                    )
                )
                continue

            js_body = js_path.read_text(encoding="utf-8", errors="replace").strip()
            js_body = escape_inline_code(js_body, "script")
            total_source_bytes += js_path.stat().st_size

            raw_type = (span.attrs.get("type") or "").strip().lower()
            is_module = raw_type == "module"
            is_json = "json" in raw_type

            if is_module and re.search(
                r"""^\s*import\s+.*['"]\.\.?/""", js_body, flags=re.MULTILINE
            ):
                warnings.append(
                    f"ES module '{rel_disp}' contains relative import "
                    "'./...' statements; verify module paths."
                )

            extra_attrs = format_attrs(span.attr_list, skip={"src", "defer", "async"})
            banner = "" if (is_json or not ADD_SOURCE_BANNERS) else f"// === {rel_disp} ===\n"
            script_block = f"{indent}<script{extra_attrs}>\n{banner}{js_body}\n{indent}</script>"
            if "defer" in span.attrs and not is_module and not is_json:
                deferred.append(script_block)
                replacements2.append((span.start_idx, span.end_idx, ""))
            else:
                replacements2.append((span.start_idx, span.end_idx, script_block))

            cat = "es-module" if is_module else ("data" if is_json else "js")
            lbl = "es-module" if is_module else ("json-data" if is_json else "classic-js")
            assets_log.append(
                BundledAsset(
                    category=cat,
                    style_label=lbl,
                    rel_path=rel_disp,
                    line_count=len(js_body.splitlines()),
                    byte_size=len(js_body.encode("utf-8")),
                    status="inlined",
                )
            )

        # C. <img src="..."> (when --portable / INLINE_LOCAL_IMAGES is active)
        elif span.tag == "img" and inline_images:
            src = span.attrs.get("src") or ""
            if is_remote_or_special_url(src):
                continue
            img_path = resolve_local_file(entry_dir, src)
            if not img_path or not img_path.exists():
                continue
            data_uri = file_to_data_uri(img_path)
            if data_uri:
                rel_disp = os.path.relpath(img_path, entry_dir).replace("\\", "/")
                extra_attrs = format_attrs(span.attr_list, skip={"src"})
                img_tag = f'<img src="{data_uri}"{extra_attrs}>'
                replacements2.append((span.start_idx, span.end_idx, img_tag))
                assets_log.append(
                    BundledAsset(
                        category="image",
                        style_label="img-data-uri",
                        rel_path=rel_disp,
                        line_count=1,
                        byte_size=img_path.stat().st_size,
                        status="inlined",
                    )
                )

    for start_idx, end_idx, repl in sorted(replacements2, key=lambda r: r[0], reverse=True):
        working_html = working_html[:start_idx] + repl + working_html[end_idx:]

    if deferred:
        ends = list(re.finditer(r"</body\s*>", working_html, re.IGNORECASE))
        pos = ends[-1].start() if ends else len(working_html)
        working_html = working_html[:pos] + "\n".join(deferred) + "\n" + working_html[pos:]

    if mode == "compact":
        working_html = compact_html_output(working_html)

    if not dry_run:
        output_file.parent.mkdir(parents=True, exist_ok=True)
        output_file.write_text(working_html, encoding="utf-8")

    elapsed_ms = (time.perf_counter() - t0) * 1000
    final_bytes = len(working_html.encode("utf-8"))
    final_lines = len(working_html.splitlines())
    digest = hashlib.sha256(working_html.encode("utf-8")).hexdigest()[:12]

    return {
        "entry_name": entry_path.name,
        "output_file": output_file,
        "mode": mode,
        "dry_run": dry_run,
        "orig_lines": orig_lines,
        "orig_bytes": orig_bytes,
        "total_source_bytes": total_source_bytes,
        "final_lines": final_lines,
        "final_bytes": final_bytes,
        "assets": assets_log,
        "warnings": warnings,
        "elapsed_ms": elapsed_ms,
        "sha256_short": digest,
    }


# ==============================================================================
#  CLI DISCOVERY & ARGUMENT PARSING
# ==============================================================================
def discover_entry_candidates(cwd: Path) -> list[tuple[Path, int, int, int]]:
    """Finds .html/.htm files in cwd, prioritizing index.html first."""
    candidates: list[tuple[Path, int, int, int]] = []
    for entry in sorted(cwd.iterdir()):
        if entry.is_file() and entry.suffix.lower() in {".html", ".htm"}:
            if entry.stem.endswith("-bundled"):
                continue
            try:
                text = entry.read_text(encoding="utf-8", errors="ignore")
                lines = len(text.splitlines())
                refs = len(
                    re.findall(
                        r"""<(?:link|script)\b[^>]*(?:href|src)=""", text, flags=re.IGNORECASE
                    )
                )
                candidates.append((entry, entry.stat().st_size, lines, refs))
            except OSError:
                continue

    candidates.sort(key=lambda item: (item[0].name.lower() != "index.html", -item[1]))
    return candidates


def parse_cli_args(args: list[str]) -> tuple[str | None, str | None, str, bool, bool]:
    target_file: str | None = None
    out_path: str | None = None
    mode: str = DEFAULT_MODE
    auto_yes = False
    dry_run = False

    i = 0
    while i < len(args):
        arg = args[i]
        if arg in {"-y", "--yes"}:
            auto_yes = True
        elif arg == "--dry-run":
            dry_run = True
        elif arg == "--standard":
            mode = "standard"
        elif arg == "--compact":
            mode = "compact"
        elif arg in {"--portable", "--inline-assets"}:
            mode = "portable"
        elif arg in {"-o", "--out"} and i + 1 < len(args):
            out_path = args[i + 1]
            i += 1
        elif not arg.startswith("-") and target_file is None:
            target_file = arg
        i += 1

    return target_file, out_path, mode, auto_yes, dry_run


def run_cli() -> None:
    known = {
        "-y",
        "--yes",
        "--dry-run",
        "--standard",
        "--compact",
        "--portable",
        "--inline-assets",
        "-o",
        "--out",
    }
    if any(a.startswith("-") and a not in known for a in sys.argv[1:]):
        print("Usage: bundle [FILE] [--compact|--portable] [-o OUT] [-y] [--dry-run]")
        return

    cwd = Path.cwd().resolve()
    target_arg, out_arg, cli_mode, auto_yes, dry_run = parse_cli_args(sys.argv[1:])

    width = 74
    border = "=" * width
    divider = "-" * width

    print()
    print(ui.teal(border))
    print(ui.bold("  UNIVERSAL HTML, CSS & JS BUNDLER (SINGLE-FILE PACKER)"))
    print(ui.teal(border))
    print(f"  {ui.dim('Working Dir    :')} {cwd}")

    # 1. Resolve Entry HTML File
    entry_path: Path | None = None
    if target_arg:
        candidate = Path(target_arg).expanduser()
        entry_path = candidate.resolve() if candidate.is_absolute() else (cwd / candidate).resolve()
    else:
        candidates = discover_entry_candidates(cwd)
        if not candidates:
            print(ui.red("\n  [ERROR] No entry .html files found in the current directory."))
            print("  Usage: python bundle_html.py <index.html>\n")
            return

        print(
            f"  {ui.dim('Entry HTMLs    :')} Found {len(candidates)} candidate(s) in current folder"
        )
        print(ui.dim(divider))
        for idx, (path, size, lines, refs) in enumerate(candidates, start=1):
            tag = ui.green(" [default]") if idx == 1 else ""
            meta = f"({format_bytes(size)}, {lines:,} lines, {refs} linked CSS/JS refs)"
            print(f"  {ui.teal(f'[{idx}]')} {ui.bold(path.name)}{tag} {ui.dim(meta)}")
        print(ui.dim(divider))

        if auto_yes:
            entry_path = candidates[0][0]
        else:
            raw_choice = (
                input(f"  Select entry HTML {ui.dim('[Enter = 1, or type filename]')}: ")
                .strip()
                .strip('"')
                .strip("'")
            )
            if not raw_choice:
                entry_path = candidates[0][0]
            elif raw_choice.isdigit() and 1 <= int(raw_choice) <= len(candidates):
                entry_path = candidates[int(raw_choice) - 1][0]
            else:
                p = Path(raw_choice).expanduser()
                entry_path = p.resolve() if p.is_absolute() else (cwd / p).resolve()

    if not entry_path or not entry_path.exists() or not entry_path.is_file():
        print(ui.red(f"\n  [ERROR] Entry HTML file not found: {entry_path}\n"))
        return

    default_out_file = (
        entry_path.parent / f"{slugify(entry_path.stem, fallback='app')}-bundled.html"
    )
    mode = cli_mode

    if not auto_yes and not out_arg:
        print(
            f"  {ui.dim('Bundle Modes   :')} {ui.teal('[1]')} Standard (HTML+CSS+JS)  "
            f"{ui.teal('[2]')} Compact (Trimmed)  "
            f"{ui.teal('[3]')} Portable (+ Base64 Images)"
        )
        raw_mode = input(f"  Choose mode       {ui.dim('[Enter = 1]')}: ").strip()
        if raw_mode == "2":
            mode = "compact"
        elif raw_mode == "3":
            mode = "portable"
        elif raw_mode == "1":
            mode = "standard"

        out_hint = f"[Enter = {default_out_file.name}]"
        raw_out = input(f"  Output HTML       {ui.dim(out_hint)}: ").strip().strip('"').strip("'")
        if raw_out:
            p_out = Path(raw_out).expanduser()
            resolved_out = p_out.resolve() if p_out.is_absolute() else (cwd / p_out).resolve()
            output_file = (
                (resolved_out / default_out_file.name) if resolved_out.is_dir() else resolved_out
            )
        else:
            output_file = default_out_file
    else:
        if out_arg:
            p_out = Path(out_arg).expanduser()
            resolved_out = p_out.resolve() if p_out.is_absolute() else (cwd / p_out).resolve()
            output_file = (
                (resolved_out / default_out_file.name) if resolved_out.is_dir() else resolved_out
            )
        else:
            output_file = default_out_file

    # Prevent overwriting the entry HTML file directly unless explicitly named
    if output_file.resolve() == entry_path.resolve() and not dry_run:
        output_file = default_out_file

    if not dry_run and not auto_yes and output_file != default_out_file and output_file.exists():
        if input(f"  Overwrite {output_file.name}? [y/N]: ").strip().lower() != "y":
            print(ui.yellow("  Cancelled. Nothing was written."))
            return

    print(
        ui.dim(f"\n  Resolving linked stylesheets, scripts, and partials from {entry_path.name}...")
    )
    result = bundle_html_project(entry_path, output_file, mode=mode, dry_run=dry_run)

    assets: list[BundledAsset] = result["assets"]  # type: ignore[assignment]
    inlined_assets = [a for a in assets if a.status == "inlined"]
    type_counts = Counter(a.style_label for a in inlined_assets)
    type_summary = ", ".join(f"{k} ({v})" for k, v in type_counts.items()) or "None"

    print()
    print(ui.green(border))
    status_title = (
        "  DRY-RUN BUNDLE PREVIEW COMPLETED (NO FILE WRITTEN)"
        if dry_run
        else "  SINGLE-FILE HTML BUNDLE COMPLETED SUCCESSFULLY"
    )
    print(ui.bold(ui.green(status_title)))
    print(ui.green(border))
    print(
        f"  {ui.bold('Entry HTML     :')} {result['entry_name']} "
        f"({format_bytes(result['orig_bytes'])}, {result['orig_lines']:,} lines)"
    )
    print(f"  {ui.bold('Output File    :')} {result['output_file']}")
    print(f"  {ui.bold('Bundle Mode    :')} {ui.teal(result['mode'].upper())}")

    final_metrics = f"{format_bytes(result['final_bytes'])} ({result['final_lines']:,} lines)"
    print(f"  {ui.bold('Bundled Size   :')} {ui.green(final_metrics)}")
    print(
        f"  {ui.bold('Assets Merged  :')} {len(inlined_assets)} file(s) -> {ui.teal(type_summary)}"
    )
    print(
        f"  {ui.bold('SHA-256 Hash   :')} sha256:{result['sha256_short']}  "
        f"({result['elapsed_ms']:.1f} ms)"
    )

    if assets:
        print(ui.dim(divider))
        print(f"  {ui.bold('ASSET RESOLUTION & INLINING LOG:')}")
        for a in assets:
            badge_color = (
                ui.magenta
                if a.category == "css"
                else ui.yellow
                if a.category in {"js", "es-module"}
                else ui.teal
                if a.category in {"partial", "image"}
                else ui.red
                if a.status == "missing"
                else ui.dim
            )
            badge = badge_color(f"[{a.style_label:<14}]")
            status_tag = (
                ui.green("INLINED ")
                if a.status == "inlined"
                else ui.red("MISSING ")
                if a.status == "missing"
                else ui.dim("KEPT-CDN")
            )
            path_col = f"{a.rel_path:<34}"
            size_col = (
                f"{a.line_count:>4}L  {format_bytes(a.byte_size):>8}"
                if a.byte_size > 0
                else "       —"
            )
            note_str = ui.dim(f"  # {a.note}") if a.note else ""
            print(f"    {badge} {status_tag} {ui.bold(path_col)} {ui.dim(size_col)}{note_str}")

    if result["warnings"]:
        print(ui.dim(divider))
        print(f"  {ui.yellow(ui.bold('WARNINGS:'))}")
        warnings_list: list[str] = result["warnings"]  # type: ignore[assignment]
        for w in warnings_list:
            print(f"    {ui.yellow('!')} {w}")

    print(ui.green(border))
    print()


def main(argv: list[str] | None = None) -> int:
    run_cli()
    return 0