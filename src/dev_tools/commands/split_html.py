#!/usr/bin/env python3
"""
modularize_html.py — Standalone Monolithic HTML Splitter & Module Extractor
Zero third-party dependencies (Python 3.9+ standard library only).

Automatically breaks large single-file HTML documents into clean, organized
CSS, JavaScript (classic, ES modules, JSX/Babel, templates), JSON data, and
optional HTML layout partials while preserving exact execution & cascade order.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import textwrap
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

# ==============================================================================
#  USER CONFIGURATION (Edit these defaults anytime; press Enter to accept them)
# ==============================================================================
DEFAULT_MODE: str = "standard"  # "standard", "deep", or "assets"
BACKUP_ORIGINAL_HTML: bool = True  # Saves <file>.html.bak before writing
SPLIT_LARGE_BLOCKS_BY_BANNERS: bool = False  # Splits big JS/CSS via comment headers
MIN_SUBMODULE_LINES: int = 25  # Min lines for comment-banner sub-splitting
MIN_HTML_PARTIAL_LINES: int = 30  # Min lines for Deep Mode HTML section split
PRETTY_FORMAT_JSON: bool = True  # Formats extracted .json data files cleanly
GENERATE_MANIFEST_MD: bool = True  # Writes MODULES.md map in output folder
DEDENT_EXTRACTED_CODE: bool = True  # Strips outer HTML indentation cleanly

# Subfolder names inside the modular output directory:
DIR_CSS: str = "css"
DIR_JS: str = "js"
DIR_JS_MODULES: str = "js/modules"
DIR_DATA: str = "data"
DIR_TEMPLATES: str = "templates"
DIR_PARTIALS: str = "partials"
# ==============================================================================


class UI:
    """ANSI terminal styling with automatic Windows 10/11 console support."""

    def __init__(self) -> None:
        os.system("")  # Enable VT100 escape sequences on Windows terminals
        self.enabled = os.getenv("NO_COLOR") is None and sys.stdout.isatty()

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
class ParsedBlock:
    tag: str  # "style", "script", "template"
    attrs: dict[str, str | None]
    attr_list: list[tuple[str, str | None]]
    start_idx: int  # Character index of '<' in start tag
    inner_start_idx: int  # Character index right after '>' of start tag
    inner_end_idx: int  # Character index of '<' in end tag
    end_idx: int  # Character index right after '>' of end tag
    start_line: int  # 1-based line number
    end_line: int  # 1-based line number
    in_head: bool  # Whether block appeared inside <head>
    raw_inner: str  # Exact inner source text


@dataclass
class ExtractedArtifact:
    category: str  # "css", "js", "es-module", "data", "template", "partial", "inline-kept"
    style_label: str  # Human badge: "classic", "es-module", "importmap", "json-ld", etc.
    rel_path: str  # POSIX relative path inside output_dir (or "(inline)")
    source_lines: tuple[int, int]  # (start_line, end_line)
    line_count: int
    byte_size: int
    location: str  # "head" or "body"
    note: str = ""


@dataclass
class SectionChunk:
    title: str
    slug: str
    content: str
    line_offset: int


# ==============================================================================
#  HELPER UTILITIES
# ==============================================================================
def format_bytes(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"


def slugify(text: str, fallback: str = "module", max_len: int = 36) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", text.strip().lower()).strip("-")
    if not cleaned:
        return fallback
    return cleaned[:max_len].strip("-") or fallback


def build_line_offsets(source: str) -> list[int]:
    offsets = [0]
    for line in source.splitlines(keepends=True):
        offsets.append(offsets[-1] + len(line))
    return offsets


def clean_extracted_code(raw_code: str) -> str:
    """Strips outer blank lines and common leading HTML indentation safely."""
    lines = raw_code.splitlines()
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    if not lines:
        return ""
    joined = "\n".join(lines)
    if DEDENT_EXTRACTED_CODE:
        joined = textwrap.dedent(joined)
    return joined.rstrip() + "\n"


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


def detect_indentation(source: str, tag_start_idx: int) -> str:
    line_start = source.rfind("\n", 0, tag_start_idx) + 1
    prefix = source[line_start:tag_start_idx]
    return prefix if prefix.isspace() else ""


def resolve_unique_relpath(used_paths: set[str], desired_rel: str) -> str:
    if desired_rel not in used_paths:
        used_paths.add(desired_rel)
        return desired_rel
    p = Path(desired_rel)
    stem, suffix, parent = p.stem, p.suffix, p.parent.as_posix()
    counter = 2
    while True:
        candidate_name = f"{stem}-{counter}{suffix}"
        candidate = f"{parent}/{candidate_name}" if parent != "." else candidate_name
        if candidate not in used_paths:
            used_paths.add(candidate)
            return candidate
        counter += 1


# ==============================================================================
#  PASS 1 HTML PARSER (EXACT SLICE OFFSETS FOR STYLES, SCRIPTS & TEMPLATES)
# ==============================================================================
class AssetBlockParser(HTMLParser):
    """Locates exact character spans of <style>, <script>, and <template> blocks."""

    def __init__(self, source: str) -> None:
        super().__init__(convert_charrefs=False)
        self.source = source
        self.line_offsets = build_line_offsets(source)
        self.blocks: list[ParsedBlock] = []
        self.in_head = False
        self.inline_event_count = 0
        self.inline_style_attr_count = 0
        self.external_scripts = 0
        self.external_stylesheets = 0
        self._stack: list[
            tuple[str, dict[str, str | None], list[tuple[str, str | None]], int, int, int, bool]
        ] = []
        self._template_depth = 0

    def _char_index(self) -> int:
        line, col = self.getpos()
        if line - 1 < len(self.line_offsets):
            return self.line_offsets[line - 1] + col
        return len(self.source)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_dict = {k.lower(): v for k, v in attrs}

        for k, _ in attrs:
            kl = k.lower()
            if kl.startswith("on") and len(kl) > 2:
                self.inline_event_count += 1
            elif kl == "style":
                self.inline_style_attr_count += 1

        if t == "head":
            self.in_head = True
        elif (
            t == "link"
            and (attr_dict.get("rel") or "").lower() == "stylesheet"
            and attr_dict.get("href")
        ):
            self.external_stylesheets += 1
        elif t == "script" and attr_dict.get("src"):
            self.external_scripts += 1

        if t == "template":
            if self._template_depth == 0:
                start_idx = self._char_index()
                inner_start = start_idx + len(self.get_starttag_text())
                line, _ = self.getpos()
                self._stack.append(
                    (t, attr_dict, attrs, start_idx, inner_start, line, self.in_head)
                )
            self._template_depth += 1
            return

        # Ignore <script>/<style> nested inside an outer <template>
        if self._template_depth > 0:
            return

        if t in {"style", "script"}:
            start_idx = self._char_index()
            inner_start = start_idx + len(self.get_starttag_text())
            line, _ = self.getpos()
            self._stack.append((t, attr_dict, attrs, start_idx, inner_start, line, self.in_head))

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "head":
            self.in_head = False

        if t == "template" and self._template_depth > 0:
            self._template_depth -= 1
            if self._template_depth > 0:
                return

        if self._stack and self._stack[-1][0] == t:
            tag_name, attr_dict, attr_list, start_idx, inner_start, start_line, was_in_head = (
                self._stack.pop()
            )
            inner_end = self._char_index()
            end_gt = self.source.find(">", inner_end)
            end_idx = (end_gt + 1) if end_gt != -1 else inner_end
            end_line, _ = self.getpos()

            self.blocks.append(
                ParsedBlock(
                    tag=tag_name,
                    attrs=attr_dict,
                    attr_list=attr_list,
                    start_idx=start_idx,
                    inner_start_idx=inner_start,
                    inner_end_idx=inner_end,
                    end_idx=end_idx,
                    start_line=start_line,
                    end_line=end_line,
                    in_head=was_in_head,
                    raw_inner=self.source[inner_start:inner_end],
                )
            )


# ==============================================================================
#  PASS 2 HTML PARSER (DEEP MODE SEMANTIC LAYOUT PARTIALS)
# ==============================================================================
SEMANTIC_PARTIAL_TAGS = {"header", "nav", "main", "section", "aside", "footer"}


class SemanticPartialParser(HTMLParser):
    """Finds top-level semantic layout containers for Deep Mode HTML splitting."""

    def __init__(self, source: str, min_lines: int) -> None:
        super().__init__(convert_charrefs=False)
        self.source = source
        self.min_lines = min_lines
        self.line_offsets = build_line_offsets(source)
        self.partials: list[ParsedBlock] = []
        self._in_body = False
        self._active: (
            tuple[str, dict[str, str | None], list[tuple[str, str | None]], int, int, int] | None
        ) = None
        self._depth = 0

    def _char_index(self) -> int:
        line, col = self.getpos()
        if line - 1 < len(self.line_offsets):
            return self.line_offsets[line - 1] + col
        return len(self.source)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t == "body":
            self._in_body = True
            return
        if not self._in_body:
            return

        if self._active is not None:
            if t == self._active[0]:
                self._depth += 1
            return

        if t in SEMANTIC_PARTIAL_TAGS:
            attr_dict = {k.lower(): v for k, v in attrs}
            start_idx = self._char_index()
            inner_start = self.source.find(">", start_idx) + 1
            line, _ = self.getpos()
            self._active = (t, attr_dict, attrs, start_idx, inner_start, line)
            self._depth = 1

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "body":
            self._in_body = False
            return

        if self._active is not None and t == self._active[0]:
            self._depth -= 1
            if self._depth == 0:
                tag_name, attr_dict, attr_list, start_idx, inner_start, start_line = self._active
                self._active = None
                inner_end = self._char_index()
                end_gt = self.source.find(">", inner_end)
                end_idx = (end_gt + 1) if end_gt != -1 else inner_end
                end_line, _ = self.getpos()

                if (end_line - start_line + 1) >= self.min_lines:
                    # Skip partial extraction if inline <script> still resides inside
                    snippet = self.source[start_idx:end_idx]
                    if "<script" not in snippet.lower():
                        self.partials.append(
                            ParsedBlock(
                                tag=tag_name,
                                attrs=attr_dict,
                                attr_list=attr_list,
                                start_idx=start_idx,
                                inner_start_idx=inner_start,
                                inner_end_idx=inner_end,
                                end_idx=end_idx,
                                start_line=start_line,
                                end_line=end_line,
                                in_head=False,
                                raw_inner=snippet,
                            )
                        )


# ==============================================================================
#  INTELLIGENT CODE SECTION SPLITTER & NAMING ENGINE
# ==============================================================================
BANNER_REGEX = re.compile(
    r"^(?:"
    r"//\s*[=\-*#]{3,}\s*(?P<t1>[A-Za-z0-9 _./:&()-]{3,50})\s*[=\-*#]*\s*$"
    r"|//\s*#region\s+(?P<t2>[A-Za-z0-9 _./:&()-]{2,50})\s*$"
    r"|/\*\s*[=\-*#]{3,}\s*(?P<t3>[A-Za-z0-9 _./:&()-]{3,50})\s*[=\-*#]*\s*\*/\s*$"
    r")"
)

PRIMARY_SYMBOL_REGEX = re.compile(
    r"^\s*(?:export\s+(?:default\s+)?)?(?:async\s+)?"
    r"(?:function|class|const|let|var)\s+([A-Za-z_$][A-Za-z0-9_$]{2,})",
    re.MULTILINE,
)


def infer_code_name(code: str, fallback: str) -> str:
    """Derives a clean module name from top banner comments or primary symbol."""
    for line in code.splitlines()[:15]:
        m = BANNER_REGEX.match(line.strip())
        if m:
            title = m.group("t1") or m.group("t2") or m.group("t3") or ""
            if title.strip():
                return slugify(title, fallback=fallback)
        simple = re.match(r"^(?://|/\*)\s*([A-Z][A-Za-z0-9 _&-]{3,35})(?:\*/)?$", line.strip())
        if simple:
            return slugify(simple.group(1), fallback=fallback)

    sym = PRIMARY_SYMBOL_REGEX.search(code[:1200])
    if sym:
        raw_sym = sym.group(1)
        kebab = re.sub(r"([a-z0-9])([A-Z])", r"\1-\2", raw_sym).lower()
        return slugify(kebab, fallback=fallback)

    return fallback


def split_by_comment_banners(code: str, min_lines: int) -> list[SectionChunk]:
    """Splits a large JS or CSS file along explicit section banner comments."""
    lines = code.splitlines()
    if len(lines) < min_lines * 2:
        return []

    markers: list[tuple[int, str]] = []
    for idx, line in enumerate(lines):
        m = BANNER_REGEX.match(line.strip())
        if m:
            title = (m.group("t1") or m.group("t2") or m.group("t3") or "").strip()
            if title:
                markers.append((idx, title))

    if len(markers) < 2:
        return []

    if markers[0][0] < min_lines:
        markers[0] = (0, markers[0][1])

    chunks: list[SectionChunk] = []
    if markers[0][0] >= min_lines:
        pre_text = "\n".join(lines[: markers[0][0]]).strip() + "\n"
        chunks.append(SectionChunk("Core Setup", "core-setup", pre_text, 0))

    for i, (start_idx, title) in enumerate(markers):
        end_idx = markers[i + 1][0] if i + 1 < len(markers) else len(lines)
        chunk_lines = lines[start_idx:end_idx]
        if len(chunk_lines) < min_lines and chunks:
            prev = chunks[-1]
            merged = prev.content.rstrip() + "\n\n" + "\n".join(chunk_lines).strip() + "\n"
            chunks[-1] = SectionChunk(prev.title, prev.slug, merged, prev.line_offset)
        else:
            chunk_text = "\n".join(chunk_lines).strip() + "\n"
            chunks.append(
                SectionChunk(title, slugify(title, fallback=f"part-{i + 1}"), chunk_text, start_idx)
            )

    return chunks if len(chunks) >= 2 else []


# ==============================================================================
#  SCRIPT CLASSIFICATION ENGINE (HANDLES MULTIPLE SCRIPT STYLES)
# ==============================================================================
def classify_script_block(block: ParsedBlock) -> tuple[str, str, str]:
    """
    Returns (category, style_label, extension) for any <script> block:
      - category: "js" | "es-module" | "data" | "template" | "inline-kept"
    """
    raw_type = (block.attrs.get("type") or "").strip().lower()
    mime = raw_type.split(";")[0].strip()

    if mime in {"importmap", "speculationrules"}:
        # Browsers forbid external src= for importmap and speculationrules
        return ("inline-kept", mime, ".json")

    if mime == "module":
        return ("es-module", "es-module", ".js")

    if mime in {
        "application/json",
        "application/ld+json",
        "application/vnd.geo+json",
        "application/manifest+json",
    } or mime.endswith("+json"):
        label = "json-ld" if "ld+json" in mime else "json-data"
        return ("data", label, ".json")

    if mime in {
        "text/template",
        "text/x-template",
        "text/x-handlebars-template",
        "text/x-mustache",
        "text/ng-template",
        "text/html",
    }:
        return ("template", mime.replace("text/", ""), ".html")

    if mime in {"text/babel", "text/jsx"}:
        return ("js", "babel-jsx", ".jsx")

    if mime in {"text/typescript", "text/tsx"}:
        return ("js", "typescript", ".tsx")

    if mime not in {"", "text/javascript", "application/javascript"}:
        return ("inline-kept", mime, ".txt")

    # Standard classic JS: empty type, text/javascript, application/javascript, etc.
    return ("js", "classic", ".js")


# ==============================================================================
#  CORE MODULARIZATION PIPELINE
# ==============================================================================
def modularize_html_file(
    source_path: Path,
    output_dir: Path,
    mode: str = "standard",
    dry_run: bool = False,
) -> dict[str, object]:
    t0 = time.perf_counter()
    raw_html = source_path.read_text(encoding="utf-8")
    orig_lines = len(raw_html.splitlines())
    orig_bytes = len(raw_html.encode("utf-8"))

    parser = AssetBlockParser(raw_html)
    parser.feed(raw_html)
    parser.close()

    used_rel_paths: set[str] = {"index.html"}
    files_to_write: dict[str, str] = {}
    artifacts: list[ExtractedArtifact] = []
    replacements: list[tuple[int, int, str]] = []

    css_counter = 0
    js_counter = 0
    esm_counter = 0
    data_counter = 0
    tpl_counter = 0

    enable_banner_split = SPLIT_LARGE_BLOCKS_BY_BANNERS and mode in {"standard", "deep"}

    for block in parser.blocks:
        # Skip external <script src="..."> tags (keep intact in exact order)
        if block.tag == "script" and block.attrs.get("src"):
            continue

        indent = detect_indentation(raw_html, block.start_idx)
        loc_zone = "head" if block.in_head else "body"
        cleaned_inner = clean_extracted_code(block.raw_inner)

        # Skip empty blocks
        if not cleaned_inner.strip():
            continue

        # ------------------------------------------------------------------
        # 1. <style> BLOCKS -> css/*.css
        # ------------------------------------------------------------------
        if block.tag == "style":
            css_counter += 1
            base_id = slugify(block.attrs.get("id") or "", fallback="")
            base_name = base_id or infer_code_name(
                cleaned_inner, fallback=f"styles-{css_counter:02d}"
            )
            extra_attrs = format_attrs(block.attr_list, skip={"id", "type"})

            chunks = (
                split_by_comment_banners(cleaned_inner, MIN_SUBMODULE_LINES)
                if (enable_banner_split and mode == "deep")
                else []
            )

            if chunks:
                link_tags: list[str] = []
                for idx, chunk in enumerate(chunks, start=1):
                    rel_path = resolve_unique_relpath(
                        used_rel_paths, f"{DIR_CSS}/{idx:02d}-{chunk.slug}.css"
                    )
                    files_to_write[rel_path] = chunk.content
                    c_lines = len(chunk.content.splitlines())
                    artifacts.append(
                        ExtractedArtifact(
                            category="css",
                            style_label="css-section",
                            rel_path=rel_path,
                            source_lines=(
                                block.start_line + chunk.line_offset,
                                block.start_line + chunk.line_offset + c_lines,
                            ),
                            line_count=c_lines,
                            byte_size=len(chunk.content.encode("utf-8")),
                            location=loc_zone,
                            note=chunk.title,
                        )
                    )
                    link_tags.append(
                        f'{indent}<link rel="stylesheet" href="{rel_path}"{extra_attrs}>'
                    )
                replacements.append((block.start_idx, block.end_idx, "\n".join(link_tags)))
            else:
                rel_path = resolve_unique_relpath(
                    used_rel_paths, f"{DIR_CSS}/{css_counter:02d}-{base_name}.css"
                )
                files_to_write[rel_path] = cleaned_inner
                c_lines = len(cleaned_inner.splitlines())
                artifacts.append(
                    ExtractedArtifact(
                        category="css",
                        style_label="css",
                        rel_path=rel_path,
                        source_lines=(block.start_line, block.end_line),
                        line_count=c_lines,
                        byte_size=len(cleaned_inner.encode("utf-8")),
                        location=loc_zone,
                    )
                )
                replacement_tag = f'{indent}<link rel="stylesheet" href="{rel_path}"{extra_attrs}>'
                replacements.append((block.start_idx, block.end_idx, replacement_tag))

        # ------------------------------------------------------------------
        # 2. <template> TAGS -> templates/*.html
        # ------------------------------------------------------------------
        elif block.tag == "template":
            tpl_counter += 1
            tpl_id = slugify(block.attrs.get("id") or "", fallback=f"template-{tpl_counter:02d}")
            rel_path = resolve_unique_relpath(used_rel_paths, f"{DIR_TEMPLATES}/{tpl_id}.html")
            files_to_write[rel_path] = cleaned_inner
            c_lines = len(cleaned_inner.splitlines())

            if mode == "deep":
                id_attr = f' id="{block.attrs["id"]}"' if block.attrs.get("id") else ""
                replacements.append(
                    (
                        block.start_idx,
                        block.end_idx,
                        f'{indent}<template{id_attr} data-template-src="{rel_path}"></template>',
                    )
                )
                note = "Extracted & auto-hydrated"
            else:
                note = "Exported copy (kept in DOM)"

            artifacts.append(
                ExtractedArtifact(
                    category="template",
                    style_label="html-template",
                    rel_path=rel_path,
                    source_lines=(block.start_line, block.end_line),
                    line_count=c_lines,
                    byte_size=len(cleaned_inner.encode("utf-8")),
                    location=loc_zone,
                    note=note,
                )
            )

        # ------------------------------------------------------------------
        # 3. <script> BLOCKS (ALL STYLES)
        # ------------------------------------------------------------------
        elif block.tag == "script":
            category, style_label, ext = classify_script_block(block)

            # 3A. importmap / speculationrules MUST stay inline per browser spec
            if category == "inline-kept":
                c_lines = len(cleaned_inner.splitlines())
                artifacts.append(
                    ExtractedArtifact(
                        category="inline-kept",
                        style_label=style_label,
                        rel_path="(kept inline)",
                        source_lines=(block.start_line, block.end_line),
                        line_count=c_lines,
                        byte_size=len(cleaned_inner.encode("utf-8")),
                        location=loc_zone,
                        note="Browser spec requires inline",
                    )
                )
                continue

            # 3B. JSON / JSON-LD Data Blocks -> data/*.json
            if category == "data":
                data_counter += 1
                data_id = slugify(
                    block.attrs.get("id") or "", fallback=f"{style_label}-{data_counter:02d}"
                )
                rel_path = resolve_unique_relpath(used_rel_paths, f"{DIR_DATA}/{data_id}.json")
                formatted_json = cleaned_inner
                if PRETTY_FORMAT_JSON:
                    try:
                        parsed_obj = json.loads(cleaned_inner)
                        formatted_json = json.dumps(parsed_obj, indent=2, ensure_ascii=False) + "\n"
                    except json.JSONDecodeError:
                        pass
                files_to_write[rel_path] = formatted_json
                c_lines = len(formatted_json.splitlines())

                note = "Copy exported (original stays inline)"

                artifacts.append(
                    ExtractedArtifact(
                        category="data",
                        style_label=style_label,
                        rel_path=rel_path,
                        source_lines=(block.start_line, block.end_line),
                        line_count=c_lines,
                        byte_size=len(formatted_json.encode("utf-8")),
                        location=loc_zone,
                        note=note,
                    )
                )
                continue

            # 3C. Template Scripts (<script type="text/template">) -> templates/*.html
            if category == "template":
                tpl_counter += 1
                tpl_id = slugify(
                    block.attrs.get("id") or "", fallback=f"script-tpl-{tpl_counter:02d}"
                )
                rel_path = resolve_unique_relpath(used_rel_paths, f"{DIR_TEMPLATES}/{tpl_id}.html")
                files_to_write[rel_path] = cleaned_inner
                c_lines = len(cleaned_inner.splitlines())
                artifacts.append(
                    ExtractedArtifact(
                        category="template",
                        style_label=style_label,
                        rel_path=rel_path,
                        source_lines=(block.start_line, block.end_line),
                        line_count=c_lines,
                        byte_size=len(cleaned_inner.encode("utf-8")),
                        location=loc_zone,
                        note="Exported template copy",
                    )
                )
                continue

            # 3D. ES Module Scripts (<script type="module">) -> js/modules/*.js
            if category == "es-module":
                esm_counter += 1
                mod_id = slugify(block.attrs.get("id") or "", fallback="")
                mod_name = mod_id or infer_code_name(
                    cleaned_inner, fallback=f"module-{esm_counter:02d}"
                )
                rel_path = resolve_unique_relpath(
                    used_rel_paths, f"{DIR_JS_MODULES}/{esm_counter:02d}-{mod_name}.js"
                )
                files_to_write[rel_path] = cleaned_inner
                c_lines = len(cleaned_inner.splitlines())
                extra_attrs = format_attrs(block.attr_list, skip={"src", "type"})
                replacements.append(
                    (
                        block.start_idx,
                        block.end_idx,
                        f'{indent}<script type="module" src="{rel_path}"{extra_attrs}></script>',
                    )
                )
                artifacts.append(
                    ExtractedArtifact(
                        category="es-module",
                        style_label="es-module",
                        rel_path=rel_path,
                        source_lines=(block.start_line, block.end_line),
                        line_count=c_lines,
                        byte_size=len(cleaned_inner.encode("utf-8")),
                        location=loc_zone,
                    )
                )
                continue

            # 3E. Classic / Babel / TypeScript Scripts -> js/*.js
            js_counter += 1
            prefix = "head" if block.in_head else "app"
            script_id = slugify(block.attrs.get("id") or "", fallback="")
            script_name = script_id or infer_code_name(
                cleaned_inner, fallback=f"{prefix}-{js_counter:02d}"
            )
            extra_attrs = format_attrs(block.attr_list, skip={"src", "defer", "async"})

            chunks = (
                split_by_comment_banners(cleaned_inner, MIN_SUBMODULE_LINES)
                if (enable_banner_split and style_label == "classic")
                else []
            )

            if chunks:
                script_tags: list[str] = []
                for idx, chunk in enumerate(chunks, start=1):
                    rel_path = resolve_unique_relpath(
                        used_rel_paths, f"{DIR_JS}/{js_counter:02d}-{idx:02d}-{chunk.slug}{ext}"
                    )
                    files_to_write[rel_path] = chunk.content
                    c_lines = len(chunk.content.splitlines())
                    artifacts.append(
                        ExtractedArtifact(
                            category="js",
                            style_label="classic-split",
                            rel_path=rel_path,
                            source_lines=(
                                block.start_line + chunk.line_offset,
                                block.start_line + chunk.line_offset + c_lines,
                            ),
                            line_count=c_lines,
                            byte_size=len(chunk.content.encode("utf-8")),
                            location=loc_zone,
                            note=chunk.title,
                        )
                    )
                    script_tags.append(f'{indent}<script src="{rel_path}"{extra_attrs}></script>')
                replacements.append((block.start_idx, block.end_idx, "\n".join(script_tags)))
            else:
                rel_path = resolve_unique_relpath(
                    used_rel_paths, f"{DIR_JS}/{js_counter:02d}-{script_name}{ext}"
                )
                files_to_write[rel_path] = cleaned_inner
                c_lines = len(cleaned_inner.splitlines())
                replacements.append(
                    (
                        block.start_idx,
                        block.end_idx,
                        f'{indent}<script src="{rel_path}"{extra_attrs}></script>',
                    )
                )
                artifacts.append(
                    ExtractedArtifact(
                        category="js",
                        style_label=style_label,
                        rel_path=rel_path,
                        source_lines=(block.start_line, block.end_line),
                        line_count=c_lines,
                        byte_size=len(cleaned_inner.encode("utf-8")),
                        location=loc_zone,
                    )
                )

    # Apply Pass 1 slice replacements in reverse offset order
    updated_html = raw_html
    for start_idx, end_idx, repl in sorted(replacements, key=lambda r: r[0], reverse=True):
        updated_html = updated_html[:start_idx] + repl + updated_html[end_idx:]

    # ------------------------------------------------------------------
    # PASS 2 (DEEP MODE): EXTRACT SEMANTIC HTML LAYOUT PARTIALS
    # ------------------------------------------------------------------
    if mode == "deep":
        sec_parser = SemanticPartialParser(updated_html, min_lines=MIN_HTML_PARTIAL_LINES)
        sec_parser.feed(updated_html)
        sec_parser.close()

        partial_replacements: list[tuple[int, int, str]] = []
        for idx, pblock in enumerate(sec_parser.partials, start=1):
            sec_id = slugify(
                pblock.attrs.get("id") or pblock.attrs.get("aria-label") or "", fallback=pblock.tag
            )
            rel_path = resolve_unique_relpath(
                used_rel_paths, f"{DIR_PARTIALS}/{idx:02d}-{sec_id}.html"
            )
            cleaned_partial = clean_extracted_code(pblock.raw_inner)
            files_to_write[rel_path] = cleaned_partial
            c_lines = len(cleaned_partial.splitlines())

            indent = detect_indentation(updated_html, pblock.start_idx)
            id_attr = f' id="{pblock.attrs["id"]}"' if pblock.attrs.get("id") else ""
            placeholder = f'{indent}<div{id_attr} data-include="{rel_path}"></div>'
            partial_replacements.append((pblock.start_idx, pblock.end_idx, placeholder))

            artifacts.append(
                ExtractedArtifact(
                    category="partial",
                    style_label=f"<{pblock.tag}>",
                    rel_path=rel_path,
                    source_lines=(pblock.start_line, pblock.end_line),
                    line_count=c_lines,
                    byte_size=len(cleaned_partial.encode("utf-8")),
                    location="body",
                )
            )

        if partial_replacements:
            for start_idx, end_idx, repl in sorted(
                partial_replacements, key=lambda r: r[0], reverse=True
            ):
                updated_html = updated_html[:start_idx] + repl + updated_html[end_idx:]

            loader_rel = resolve_unique_relpath(used_rel_paths, f"{DIR_JS}/00-partials-loader.js")
            loader_code = (
                "// Auto-generated HTML partial & template hydrator (requires HTTP server)\n"
                "(async function hydrateModules() {\n"
                "  const partialNodes = document.querySelectorAll('[data-include]');\n"
                "  await Promise.all(Array.from(partialNodes).map(async (node) => {\n"
                "    const url = node.getAttribute('data-include');\n"
                "    const res = await fetch(url);\n"
                "    if (res.ok) node.outerHTML = await res.text();\n"
                "  }));\n"
                "  const tplNodes = document.querySelectorAll('template[data-template-src]');\n"
                "  await Promise.all(Array.from(tplNodes).map(async (tpl) => {\n"
                "    const url = tpl.getAttribute('data-template-src');\n"
                "    const res = await fetch(url);\n"
                "    if (res.ok) tpl.innerHTML = await res.text();\n"
                "  }));\n"
                "})();\n"
            )
            files_to_write[loader_rel] = loader_code
            artifacts.insert(
                0,
                ExtractedArtifact(
                    category="js",
                    style_label="partial-loader",
                    rel_path=loader_rel,
                    source_lines=(0, 0),
                    line_count=len(loader_code.splitlines()),
                    byte_size=len(loader_code.encode("utf-8")),
                    location="body",
                    note="Hydrates [data-include] partials",
                ),
            )
            body_close = updated_html.lower().rfind("</body>")
            loader_tag = f'  <script src="{loader_rel}"></script>\n'
            if body_close != -1:
                updated_html = updated_html[:body_close] + loader_tag + updated_html[body_close:]
            else:
                updated_html += "\n" + loader_tag

    for rel, css in files_to_write.items():
        if rel.startswith(f"{DIR_CSS}/"):
            files_to_write[rel] = re.sub(
                r"""url\(\s*(['"]?)(?![\s'"]|[a-z][a-z0-9+.-]*:|/|#)""",
                r"url(\1../",
                css,
                flags=re.IGNORECASE,
            )

    files_to_write["index.html"] = updated_html

    # Build MODULES.md architecture reference
    if GENERATE_MANIFEST_MD:
        files_to_write["MODULES.md"] = build_manifest_markdown(
            source_path.name, mode, orig_lines, len(updated_html.splitlines()), artifacts
        )

    # Write files to disk (unless --dry-run)
    backup_path: Path | None = None
    if not dry_run:
        if BACKUP_ORIGINAL_HTML and source_path.exists():
            backup_path = source_path.with_name(source_path.name + ".bak")
            if not backup_path.exists():
                shutil.copy2(source_path, backup_path)

        output_dir.mkdir(parents=True, exist_ok=True)
        for rel_path, content in files_to_write.items():
            dest = output_dir / Path(rel_path)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf-8")

    elapsed_ms = (time.perf_counter() - t0) * 1000
    new_html_lines = len(updated_html.splitlines())
    new_html_bytes = len(updated_html.encode("utf-8"))
    manifest_digest = hashlib.sha256(
        "".join(sorted(files_to_write.keys())).encode("utf-8")
    ).hexdigest()[:12]

    return {
        "source_name": source_path.name,
        "output_dir": output_dir,
        "mode": mode,
        "dry_run": dry_run,
        "backup_path": backup_path,
        "orig_lines": orig_lines,
        "orig_bytes": orig_bytes,
        "new_html_lines": new_html_lines,
        "new_html_bytes": new_html_bytes,
        "artifacts": artifacts,
        "files_written": sorted(files_to_write.keys()),
        "inline_events": parser.inline_event_count,
        "inline_styles": parser.inline_style_attr_count,
        "external_scripts": parser.external_scripts,
        "external_stylesheets": parser.external_stylesheets,
        "elapsed_ms": elapsed_ms,
        "sha256_short": manifest_digest,
    }


def build_manifest_markdown(
    source_name: str,
    mode: str,
    orig_lines: int,
    new_lines: int,
    artifacts: list[ExtractedArtifact],
) -> str:
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    rows = [
        "| Module Path | Type | Zone | Orig Lines | Lines | Size | Notes |",
        "| :--- | :--- | :--- | :--- | ---: | ---: | :--- |",
    ]
    for a in artifacts:
        line_span = (
            f"L{a.source_lines[0]}–L{a.source_lines[1]}" if a.source_lines[0] > 0 else "Generated"
        )
        rows.append(
            f"| `{a.rel_path}` | `{a.style_label}` | {a.location} | "
            f"{line_span} | {a.line_count} | {format_bytes(a.byte_size)} | "
            f"{a.note or '—'} |"
        )
    table = "\n".join(rows)
    return (
        f"# Modular Architecture Map: `{source_name}`\n\n"
        f"- **Generated:** {ts}\n"
        f"- **Split Mode:** `{mode}`\n"
        f"- **Entry HTML Reduction:** `{orig_lines:,}` lines -> `{new_lines:,}` lines\n"
        f"- **Total Modules Tracked:** `{len(artifacts)}`\n\n"
        f"## Extracted Module Registry\n\n"
        f"{table}\n"
    )


# ==============================================================================
#  TERMINAL TREE & INTERACTIVE DISPLAY RENDERERS
# ==============================================================================
def render_ascii_tree(rel_paths: list[str]) -> list[str]:
    """Builds a clean box-drawing directory tree from POSIX relative paths."""
    tree: dict = {}
    for p in rel_paths:
        parts = p.split("/")
        node = tree
        for part in parts:
            node = node.setdefault(part, {})

    lines: list[str] = []

    def walk(node: dict, prefix: str = "") -> None:
        items = sorted(node.items(), key=lambda kv: (len(kv[1]) == 0, kv[0]))
        for idx, (name, children) in enumerate(items):
            is_last = idx == len(items) - 1
            branch = "└── " if is_last else "├── "
            if children:
                lines.append(f"  {prefix}{ui.dim(branch)}{ui.teal(name + '/')}")
                walk(children, prefix + ("    " if is_last else "│   "))
            else:
                color_name = (
                    ui.green(name)
                    if name == "index.html"
                    else ui.yellow(name)
                    if name.endswith(".js") or name.endswith(".jsx") or name.endswith(".tsx")
                    else ui.magenta(name)
                    if name.endswith(".css")
                    else name
                )
                lines.append(f"  {prefix}{ui.dim(branch)}{color_name}")

    walk(tree)
    return lines


def discover_html_candidates(cwd: Path) -> list[tuple[Path, int, int, int]]:
    """Finds .html/.htm files in cwd with (path, bytes, line_count, block_count)."""
    candidates: list[tuple[Path, int, int, int]] = []
    for entry in sorted(cwd.iterdir()):
        if entry.is_file() and entry.suffix.lower() in {".html", ".htm"}:
            try:
                text = entry.read_text(encoding="utf-8", errors="ignore")
                lines = len(text.splitlines())
                blocks = len(re.findall(r"<(?:style|script)\b", text, flags=re.IGNORECASE))
                candidates.append((entry, entry.stat().st_size, lines, blocks))
            except OSError:
                continue
    candidates.sort(key=lambda item: item[1], reverse=True)
    return candidates


def parse_cli_args(args: list[str]) -> tuple[str | None, str | None, str, bool, bool]:
    target_file: str | None = None
    out_dir: str | None = None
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
        elif arg == "--deep":
            mode = "deep"
        elif arg == "--assets-only":
            mode = "assets"
        elif arg == "--standard":
            mode = "standard"
        elif arg in {"-o", "--out"} and i + 1 < len(args):
            out_dir = args[i + 1]
            i += 1
        elif not arg.startswith("-") and target_file is None:
            target_file = arg
        i += 1

    return target_file, out_dir, mode, auto_yes, dry_run


def run_cli() -> None:
    known = {"-y", "--yes", "--dry-run", "--deep", "--assets-only", "--standard", "-o", "--out"}
    if any(a.startswith("-") and a not in known for a in sys.argv[1:]):
        print("Usage: split [FILE] [--deep|--assets-only] [-o DIR] [-y] [--dry-run]")
        return

    cwd = Path.cwd().resolve()
    target_arg, out_arg, cli_mode, auto_yes, dry_run = parse_cli_args(sys.argv[1:])

    width = 74
    border = "=" * width
    divider = "-" * width

    print()
    print(ui.teal(border))
    print(ui.bold("  UNIVERSAL HTML MONOLITH MODULARIZER & CODE SPLITTER"))
    print(ui.teal(border))
    print(f"  {ui.dim('Working Dir    :')} {cwd}")

    # 1. Resolve Target HTML File
    source_path: Path | None = None
    if target_arg:
        candidate = Path(target_arg).expanduser()
        source_path = (
            candidate.resolve() if candidate.is_absolute() else (cwd / candidate).resolve()
        )
    else:
        candidates = discover_html_candidates(cwd)
        if not candidates:
            print(ui.red("\n  [ERROR] No .html files found in the current directory."))
            print("  Usage: python modularize_html.py <path/to/file.html>\n")
            return

        print(f"  {ui.dim('HTML Files     :')} Found {len(candidates)} file(s) in current folder")
        print(ui.dim(divider))
        for idx, (path, size, lines, blocks) in enumerate(candidates, start=1):
            tag = ui.green(" [default]") if idx == 1 else ""
            meta = f"({format_bytes(size)}, {lines:,} lines, {blocks} style/script blocks)"
            print(f"  {ui.teal(f'[{idx}]')} {ui.bold(path.name)}{tag} {ui.dim(meta)}")
        print(ui.dim(divider))

        if auto_yes:
            source_path = candidates[0][0]
        else:
            raw_choice = (
                input(f"  Select HTML file {ui.dim('[Enter = 1, or type filename]')}: ")
                .strip()
                .strip('"')
                .strip("'")
            )
            if not raw_choice:
                source_path = candidates[0][0]
            elif raw_choice.isdigit() and 1 <= int(raw_choice) <= len(candidates):
                source_path = candidates[int(raw_choice) - 1][0]
            else:
                p = Path(raw_choice).expanduser()
                source_path = p.resolve() if p.is_absolute() else (cwd / p).resolve()

    if not source_path or not source_path.exists() or not source_path.is_file():
        print(ui.red(f"\n  [ERROR] Target HTML file not found: {source_path}\n"))
        return

    default_out = source_path.parent / f"{slugify(source_path.stem, fallback='app')}-modular"
    mode = cli_mode

    if not auto_yes and not out_arg:
        print(
            f"  {ui.dim('Split Modes    :')} {ui.teal('[1]')} Standard (CSS + all JS + Data)  "
            f"{ui.teal('[2]')} Deep (+ HTML Partials)  "
            f"{ui.teal('[3]')} Assets Only"
        )
        raw_mode = input(f"  Choose mode      {ui.dim('[Enter = 1]')}: ").strip()
        if raw_mode == "2":
            mode = "deep"
        elif raw_mode == "3":
            mode = "assets"
        elif raw_mode == "1":
            mode = "standard"

        default_out_hint = f"[Enter = {default_out.name}/]"
        raw_out = (
            input(f"  Output folder    {ui.dim(default_out_hint)}: ").strip().strip('"').strip("'")
        )
        output_dir = (
            (
                Path(raw_out).expanduser().resolve()
                if Path(raw_out).is_absolute()
                else (cwd / raw_out).resolve()
            )
            if raw_out
            else default_out
        )
    else:
        output_dir = (
            (
                Path(out_arg).expanduser().resolve()
                if Path(out_arg).is_absolute()
                else (cwd / out_arg).resolve()
            )
            if out_arg
            else default_out
        )

    # Safety check: prevent writing directly over the source folder if destructive
    if output_dir == source_path.parent and not dry_run:
        output_dir = default_out

    if not dry_run and not auto_yes and (output_dir / "index.html").exists():
        if input(f"  Overwrite files in {output_dir.name}/? [y/N]: ").strip().lower() != "y":
            print(ui.yellow("  Cancelled. Nothing was written."))
            return

    print(ui.dim(f"\n  Analyzing DOM, script styles, and stylesheets in {source_path.name}..."))
    result = modularize_html_file(source_path, output_dir, mode=mode, dry_run=dry_run)

    artifacts: list[ExtractedArtifact] = result["artifacts"]
    line_delta = result["orig_lines"] - result["new_html_lines"]
    pct_smaller = (
        (1 - (result["new_html_bytes"] / result["orig_bytes"])) * 100
        if result["orig_bytes"] > 0
        else 0.0
    )

    type_counts = Counter(a.style_label for a in artifacts)
    type_summary = ", ".join(f"{k} ({v})" for k, v in type_counts.items()) or "None"

    print()
    print(ui.green(border))
    status_title = (
        "  DRY-RUN PREVIEW COMPLETED (NO FILES WRITTEN)"
        if dry_run
        else "  HTML MODULARIZATION COMPLETED SUCCESSFULLY"
    )
    print(ui.bold(ui.green(status_title)))
    print(ui.green(border))
    print(
        f"  {ui.bold('Source File    :')} {result['source_name']} "
        f"({format_bytes(result['orig_bytes'])}, {result['orig_lines']:,} lines)"
    )
    print(f"  {ui.bold('Output Folder  :')} {result['output_dir']}")
    print(f"  {ui.bold('Split Mode     :')} {ui.teal(result['mode'].upper())}")

    new_lines_label = f"{result['new_html_lines']:,} lines"
    print(
        f"  {ui.bold('Entry HTML     :')} {result['orig_lines']:,} lines -> "
        f"{ui.green(new_lines_label)} "
        f"(-{line_delta:,} lines / {pct_smaller:.1f}% slimmer)"
    )
    print(f"  {ui.bold('Modules Found  :')} {len(artifacts)} blocks -> {ui.teal(type_summary)}")
    print(
        f"  {ui.bold('Manifest Hash  :')} sha256:{result['sha256_short']}  "
        f"({result['elapsed_ms']:.1f} ms)"
    )
    if result["backup_path"]:
        print(f"  {ui.bold('Safety Backup  :')} {result['backup_path'].name}")

    # Detailed Module Table in Terminal
    if artifacts:
        print(ui.dim(divider))
        print(f"  {ui.bold('EXTRACTED MODULES & LOAD ORDER:')}")
        for a in artifacts:
            badge_color = (
                ui.magenta
                if a.category == "css"
                else ui.yellow
                if a.category in {"js", "es-module"}
                else ui.teal
                if a.category in {"data", "template", "partial"}
                else ui.dim
            )
            badge = badge_color(f"[{a.style_label:<13}]")
            span = (
                f"L{a.source_lines[0]}-L{a.source_lines[1]}"
                if a.source_lines[0] > 0
                else "auto-gen"
            )
            note_str = ui.dim(f"  # {a.note}") if a.note else ""
            path_col = f"{a.rel_path:<34}"
            metrics_col = f"{span:<11} {a.line_count:>4}L  {format_bytes(a.byte_size):>8}"
            print(f"    {badge} {ui.bold(path_col)} {ui.dim(metrics_col)}{note_str}")

    # Visual Directory Tree
    print(ui.dim(divider))
    print(f"  {ui.bold('GENERATED PROJECT STRUCTURE:')}")
    print(f"  {ui.teal(output_dir.name + '/')}")
    for tree_line in render_ascii_tree(result["files_written"]):
        print(tree_line)

    # Diagnostics & Local Preview Hint
    print(ui.dim(divider))
    print(
        f"  {ui.bold('DOM Audit      :')} "
        f"{result['external_stylesheets']} external CSS, "
        f"{result['external_scripts']} external JS, "
        f"{result['inline_events']} inline on* handlers, "
        f'{result["inline_styles"]} inline style=""'
    )
    if not dry_run:
        rel_out = os.path.relpath(output_dir, cwd)
        preview_cmd = f'python -m http.server 8080 -d "{rel_out}"'
        print(f"  {ui.bold('Local Preview  :')} {ui.teal(preview_cmd)}")
    print(ui.green(border))
    print()


def main(argv: list[str] | None = None) -> int:
    run_cli()
    return 0