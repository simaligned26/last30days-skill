"""HTML rendering for shareable last30days reports."""

from __future__ import annotations

import html
import re
import secrets
from collections import OrderedDict
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit

from . import env, registers, render, schema
from .library import LibraryEntry, public_markdown


PROSE_LABELS = [
    ("What I learned:", "What I learned"),
    ("KEY PATTERNS from the research:", "Key patterns from the research"),
]

INVITATION_PATTERN = re.compile(
    r"^(?:---\nI'm now an expert|I've compared [^\n]*\. Some things you could ask:)"
    r".*?(?:Just ask\.$|\Z)",
    re.MULTILINE | re.DOTALL,
)
EVIDENCE_BLOCK_PATTERN = re.compile(r"<!-- EVIDENCE FOR SYNTHESIS.*?<!-- END EVIDENCE FOR SYNTHESIS -->", re.DOTALL)
PASS_THROUGH_FOOTER_PATTERN = re.compile(
    r"^<!-- PASS-THROUGH FOOTER[^\n]*-->[ \t]*\n(.*?)^<!-- END PASS-THROUGH FOOTER -->[ \t]*$",
    re.MULTILINE | re.DOTALL,
)
_PASS_THROUGH_FOOTER_START = re.compile(r"^<!-- PASS-THROUGH FOOTER[^\n]*-->[ \t]*$")
_PASS_THROUGH_FOOTER_END = re.compile(r"^<!-- END PASS-THROUGH FOOTER -->[ \t]*$")
_FOOTER_ROWS = r"(?:(?!```)[^\n]*\n)*?"
FENCED_ENGINE_FOOTER_PATTERN = re.compile(
    r"^```text\n(---\n"
    + _FOOTER_ROWS
    + r"[^\n]*All agents reported back![^\n]*\n"
    + _FOOTER_ROWS
    + r"---)\n```$",
    re.MULTILINE,
)
CANONICAL_BOUNDARY_PATTERN = re.compile(r"\n?---\n# END OF last30days CANONICAL OUTPUT.*$", re.DOTALL)
META_MARKER_PATTERN = re.compile(r"<!--\s*META:((?:(?!-->).)*?)-->")
_STANDALONE_META_RAW_PATTERN = re.compile(r"<!--\s*META:((?:(?!-->).)*?)-->")
_STANDALONE_META_PROMOTE_PATTERNS = (
    re.compile(r"<p>\s*&lt;!--\s*META:((?:(?!--&gt;).)*?)--&gt;\s*</p>"),
    re.compile(r"&lt;!--\s*META:((?:(?!--&gt;).)*?)--&gt;"),
    re.compile(r"<p>\s*<!--\s*META:((?:(?!-->).)*?)-->\s*</p>"),
    re.compile(r"<!--\s*META:((?:(?!-->).)*?)-->"),
)
_OPEN_PRE_RE = re.compile(r"<pre(?:\s[^>]*)?>", re.IGNORECASE)
_CLOSE_PRE_RE = re.compile(r"</pre\s*>", re.IGNORECASE)
_OPEN_CODE_RE = re.compile(r"<code(?:\s[^>]*)?>", re.IGNORECASE)
_CLOSE_CODE_RE = re.compile(r"</code\s*>", re.IGNORECASE)
_TEMPLATE_PLACEHOLDER_PATTERN = re.compile(r"__(?:TITLE|CSS|BODY|COLOPHON)__")

CSS = """
:root {
  --bg: #0e0e10;
  --bg-elev: #18181b;
  --fg: #fafafa;
  --fg-muted: #a1a1aa;
  --fg-subtle: #71717a;
  --accent: #a855f7;
  --accent-soft: #c4b5fd;
  --border: #27272a;
  --code-bg: #1a1a1d;
  --max-w: 720px;
}

@media (prefers-color-scheme: light) {
  :root {
    --bg: #ffffff;
    --bg-elev: #fafafa;
    --fg: #18181b;
    --fg-muted: #52525b;
    --fg-subtle: #71717a;
    --accent: #7c3aed;
    --accent-soft: #6d28d9;
    --border: #e4e4e7;
    --code-bg: #f4f4f5;
  }
}

* { box-sizing: border-box; }

html, body {
  margin: 0;
  padding: 0;
  background: var(--bg);
  color: var(--fg);
  font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, system-ui, sans-serif;
  font-size: 17px;
  line-height: 1.65;
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
  text-rendering: optimizeLegibility;
}

body {
  max-width: var(--max-w);
  margin: 0 auto;
  padding: 4rem 1.5rem 6rem;
}

.badge {
  display: inline-block;
  padding: 0.4rem 0.85rem;
  margin-bottom: 2.5rem;
  background: var(--bg-elev);
  border: 1px solid var(--border);
  border-radius: 999px;
  font-family: 'JetBrains Mono', ui-monospace, 'SF Mono', 'Cascadia Code', Menlo, Consolas, monospace;
  font-size: 13px;
  font-weight: 500;
  color: var(--fg-muted);
  letter-spacing: 0;
}

.badge .accent { color: var(--accent); }

.meta {
  margin: -1.5rem 0 2.5rem;
  color: var(--fg-subtle);
  font-family: 'JetBrains Mono', ui-monospace, 'SF Mono', 'Cascadia Code', Menlo, Consolas, monospace;
  font-size: 13px;
  letter-spacing: 0.01em;
}

h1 {
  margin: 0 0 1.5rem;
  color: var(--fg);
  font-size: 30px;
  font-weight: 700;
  line-height: 1.2;
  letter-spacing: 0;
}

h2,
.prose-label {
  margin: 2.75rem 0 1.25rem;
  color: var(--fg);
  font-size: 20px;
  font-weight: 600;
  line-height: 1.35;
  letter-spacing: 0;
}

.badge + h2,
.badge + .prose-label { margin-top: 0.5rem; }

h3 {
  margin: 2rem 0 0.85rem;
  color: var(--fg);
  font-size: 17px;
  font-weight: 600;
  line-height: 1.4;
  letter-spacing: 0;
}

p {
  margin: 0 0 1.4rem;
  color: var(--fg-muted);
}

p strong,
li strong,
td strong {
  color: var(--fg);
  font-weight: 600;
}

a {
  color: var(--accent);
  text-decoration: none;
  border-bottom: 1px solid transparent;
  transition: border-color 0.15s ease;
}

a:hover { border-bottom-color: var(--accent); }

ul,
ol {
  margin: 0 0 1.6rem;
  padding-left: 1.5rem;
  color: var(--fg-muted);
}

li {
  margin: 0.6rem 0;
  padding-left: 0.4rem;
}

li::marker {
  color: var(--accent);
  font-weight: 600;
}

blockquote {
  margin: 1.5rem 0;
  padding-left: 1rem;
  border-left: 3px solid var(--accent);
  color: var(--fg-muted);
}

hr {
  margin: 2.5rem 0;
  border: 0;
  border-top: 1px solid var(--border);
}

code {
  font-family: 'JetBrains Mono', ui-monospace, 'SF Mono', 'Cascadia Code', Menlo, Consolas, monospace;
  font-size: 0.92em;
  background: var(--code-bg);
  padding: 0.15rem 0.4rem;
  border-radius: 4px;
  color: var(--accent-soft);
}

pre {
  margin: 1.4rem 0;
  background: var(--code-bg);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 1rem 1.25rem;
  overflow-x: auto;
  font-size: 14px;
  line-height: 1.6;
}

pre code {
  background: none;
  padding: 0;
  color: var(--fg);
}

table {
  width: 100%;
  border-collapse: collapse;
  margin: 1.5rem 0;
  font-size: 15px;
}

th,
td {
  text-align: left;
  padding: 0.75rem 1rem;
  border-bottom: 1px solid var(--border);
  vertical-align: top;
}

th {
  color: var(--fg-muted);
  font-weight: 600;
  font-size: 13px;
  letter-spacing: 0;
  text-transform: uppercase;
}

td { color: var(--fg-muted); }
td:first-child { color: var(--fg); font-weight: 500; }

.engine-footer {
  margin: 3rem 0 2.5rem;
  padding: 1.25rem 1.5rem;
  background: var(--bg-elev);
  border: 1px solid var(--border);
  border-radius: 8px;
  color: var(--fg-muted);
}

.engine-footer pre {
  margin: 0;
  padding: 0;
  background: transparent;
  border: 0;
  border-radius: 0;
  font-family: 'JetBrains Mono', ui-monospace, 'SF Mono', 'Cascadia Code', Menlo, Consolas, monospace;
  font-size: 13.5px;
  font-weight: 400;
  line-height: 1.75;
  color: inherit;
  white-space: pre-wrap;
  word-break: break-word;
}

.colophon {
  margin-top: 4rem;
  padding-top: 2rem;
  border-top: 1px solid var(--border);
  color: var(--fg-subtle);
  font-size: 13px;
  font-family: 'JetBrains Mono', ui-monospace, 'SF Mono', 'Cascadia Code', Menlo, Consolas, monospace;
  line-height: 1.7;
}

.colophon .rerun {
  display: inline-block;
  padding: 0.15rem 0.5rem;
  margin-left: 0.25rem;
  background: var(--code-bg);
  border-radius: 4px;
  color: var(--accent-soft);
  font-size: 0.95em;
}

.library-hero {
  padding: 1.5rem 0 2.5rem;
  border-bottom: 1px solid var(--border);
}

.library-hero h1 { margin-bottom: 0.65rem; }
.library-hero p { max-width: 42rem; color: var(--fg-muted); }
.library-hero .subscribe { font-weight: 700; }

.library-topic { margin-top: 3rem; }

.library-topic-heading {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 1rem;
  border-bottom: 1px solid var(--border);
}

.library-topic-heading h2 { margin-bottom: 0.65rem; }
.library-topic-heading a { font-size: 0.85rem; }

.library-entry {
  display: grid;
  grid-template-columns: 7rem minmax(0, 1fr);
  column-gap: 1.25rem;
  padding: 1.35rem 0;
  border-bottom: 1px solid var(--border);
}

.library-entry time {
  grid-row: 1 / span 2;
  color: var(--fg-subtle);
  font-family: 'JetBrains Mono', ui-monospace, 'SF Mono', Menlo, monospace;
  font-size: 0.8rem;
}

.library-entry h3 { margin: 0 0 0.35rem; font-size: 1.1rem; }
.library-entry p { margin: 0; color: var(--fg-muted); }
.library-empty { padding: 3rem 0; }

@media print {
  :root {
    --bg: #ffffff;
    --bg-elev: #f5f5f5;
    --fg: #000000;
    --fg-muted: #1f2937;
    --fg-subtle: #4b5563;
    --accent: #6d28d9;
    --accent-soft: #6d28d9;
    --border: #d4d4d8;
    --code-bg: #f4f4f5;
  }

  @page { size: A4; margin: 1.5cm 2cm; }

  body {
    max-width: none;
    padding: 0;
    font-size: 11pt;
  }

  a {
    color: inherit;
    border-bottom: 0;
    text-decoration: underline;
  }

  a[href]::after {
    content: " (" attr(href) ")";
    font-size: 0.85em;
    color: var(--fg-subtle);
  }

  .engine-footer { page-break-inside: avoid; }
}

@media (max-width: 600px) {
  body {
    padding: 2.5rem 1.25rem 4rem;
    font-size: 16px;
  }

  h1 { font-size: 25px; }
  .badge { font-size: 12px; }
  th, td { padding: 0.65rem 0.5rem; }
  .library-entry { grid-template-columns: 1fr; }
  .library-entry time { grid-row: auto; margin-bottom: 0.5rem; }
}
""".strip()

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>last30days · __TITLE__</title>
<style>
__CSS__
</style>
</head>
<body>
__BODY__
__COLOPHON__
</body>
</html>
"""


def render_html(
    report: schema.Report,
    *,
    fun_level: str = "medium",
    save_path: str | None = None,
    synthesis_md: str | None = None,
    register: str = "default",
) -> str:
    prepared_synthesis, synthesis_bounds = _wrap_untrusted_synthesis(synthesis_md)
    md = render.render_for_html(
        report,
        synthesis_md=prepared_synthesis,
        save_path=save_path,
        fun_level=fun_level,
        register=register,
    )
    md = _strip_evidence_block(md)
    md = _strip_canonical_boundary(md)
    md = _promote_prose_labels(md)
    body = _markdown_to_html(md, untrusted_bounds=synthesis_bounds)
    body = _promote_meta_marker(body)
    colophon = _build_colophon(report)
    return _wrap_in_template(body, colophon, report.topic)


def render_html_comparison(
    entity_reports: list[tuple[str, schema.Report]],
    *,
    fun_level: str = "medium",
    save_path: str | None = None,
    synthesis_md: str | None = None,
) -> str:
    _ = fun_level
    prepared_synthesis, synthesis_bounds = _wrap_untrusted_synthesis(synthesis_md)
    md = render.render_for_html_comparison(
        entity_reports,
        synthesis_md=prepared_synthesis,
        save_path=save_path,
    )
    md = _strip_evidence_block(md)
    md = _strip_canonical_boundary(md)
    md = _promote_prose_labels(md)
    body = _markdown_to_html(md, untrusted_bounds=synthesis_bounds)
    body = _promote_meta_marker(body)
    topic = " vs ".join(label for label, _ in entity_reports)
    colophon = _build_colophon(entity_reports[0][1], topic=topic)
    return _wrap_in_template(body, colophon, topic)


LIBRARY_BRIEF_MARKER = "<!-- generated by last30days library feed -->"


def render_library_brief(entry: LibraryEntry, *, include_private: bool = True) -> str:
    """Render a scanned Markdown or JSON briefing as a safe standalone page."""
    md = entry.content if include_private else public_markdown(entry.content)
    md = _strip_invitation(md)
    md = _strip_canonical_boundary(md)
    if entry.source_format == "finished-brief":
        md = _promote_prose_labels(md)
    body = _markdown_to_html(md)
    colophon = (
        '<footer class="colophon">'
        f"Saved research · {html.escape(entry.published_date.isoformat())} · "
        f"{html.escape(entry.topic)}"
        "</footer>"
    )
    rendered = scrub_publishable_digit_runs(
        _wrap_in_template(body, colophon, entry.headline)
    )
    head, sep, tail = rendered.rpartition("</body>")
    if sep:
        return f"{head}{LIBRARY_BRIEF_MARKER}\n{sep}{tail}"
    return rendered


def render_library_index(
    entries: Sequence[LibraryEntry],
    *,
    entry_urls: Mapping[str, str] | None = None,
    feed_url: str | None = "feed.xml",
) -> str:
    """Render the reverse-chronological, topic-grouped research index."""
    urls = entry_urls or {}
    grouped: OrderedDict[str, list[LibraryEntry]] = OrderedDict()
    for entry in entries:
        grouped.setdefault(entry.topic, []).append(entry)

    parts = [
        '<header class="library-hero">',
        '<span class="badge">RESEARCH LIBRARY</span>',
        '<h1>What the community is learning</h1>',
    ]
    safe_feed_url = _safe_library_href(feed_url) if feed_url is not None else None
    if safe_feed_url is None:
        parts.append('<p>Saved last30days briefs, newest first.</p>')
    else:
        parts.extend([
            '<p>Saved last30days briefs, newest first. Follow the Atom feed to keep up.</p>',
            f'<p><a class="subscribe" href="{safe_feed_url}">Subscribe via Atom</a></p>',
        ])
    parts.append('</header>')
    if not entries:
        parts.append('<section class="library-empty"><h2>No saved briefs yet</h2><p>Run last30days research and this library will fill itself.</p></section>')
    for topic, topic_entries in grouped.items():
        latest = topic_entries[0]
        latest_url = urls.get(latest.entry_id, f"briefs/{latest.output_name}")
        safe_latest_url = _safe_library_href(latest_url)
        parts.extend([
            '<section class="library-topic">',
            '<div class="library-topic-heading">',
            f'<h2>{html.escape(topic)}</h2>',
        ])
        if safe_latest_url is not None:
            parts.append(f'<a href="{safe_latest_url}">Latest</a>')
        parts.append('</div>')
        for entry in topic_entries:
            url = urls.get(entry.entry_id, f"briefs/{entry.output_name}")
            safe_url = _safe_library_href(url)
            headline_html = html.escape(entry.headline)
            if safe_url is not None:
                title_html = f'<h3><a href="{safe_url}">{headline_html}</a></h3>'
            else:
                title_html = f'<h3>{headline_html}</h3>'
            parts.extend([
                '<article class="library-entry">',
                f'<time datetime="{entry.published_date.isoformat()}">{entry.published_date.isoformat()}</time>',
                title_html,
                f'<p>{html.escape(entry.summary)}</p>',
                '</article>',
            ])
        parts.append('</section>')
    colophon = '<footer class="colophon">Generated locally by <strong>last30days</strong>.</footer>'
    rendered = _wrap_in_template("\n".join(parts), colophon, "Research library")
    return scrub_publishable_digit_runs(rendered)


_HREF_PATTERN = re.compile(r'(?P<prefix>\bhref\s*=\s*)(?P<quote>["\'])(?P<url>.*?)(?P=quote)', re.IGNORECASE)
_LONG_DIGIT_RUN = re.compile(r"\d{13,19}")


def scrub_publishable_digit_runs(html_content: str) -> str:
    """Defuse payment-card-shaped digit runs before hosted publishing.

    ht-ml.app rejects pages containing 13-19 digit runs during its safety scan.
    Social post IDs commonly have that shape. Link targets are percent-encoded
    so they still resolve; visible occurrences are shortened for readability.
    """
    def scrub_href(match: re.Match[str]) -> str:
        url = _LONG_DIGIT_RUN.sub(
            lambda digits: "".join(f"%{ord(char):02X}" for char in digits.group(0)),
            match.group("url"),
        )
        return f'{match.group("prefix")}{match.group("quote")}{url}{match.group("quote")}'

    with_safe_hrefs = _HREF_PATTERN.sub(scrub_href, html_content)
    return _LONG_DIGIT_RUN.sub(
        lambda digits: f"{digits.group(0)[:6]}…{digits.group(0)[-4:]}",
        with_safe_hrefs,
    )


def _strip_evidence_block(md: str) -> str:
    return EVIDENCE_BLOCK_PATTERN.sub("", md)


def _strip_invitation(md: str) -> str:
    return INVITATION_PATTERN.sub("", md)


def _strip_synthesis_invitation(synthesis_md: str | None) -> str | None:
    """Strip the invitation before the engine footer is appended after it."""
    if synthesis_md is None:
        return None
    return _strip_invitation(synthesis_md)


def _prepare_synthesis_md(synthesis_md: str | None) -> str | None:
    cleaned = _strip_synthesis_invitation(synthesis_md)
    if cleaned is None:
        return None
    return _strip_canonical_boundary(cleaned)


def _wrap_untrusted_synthesis(
    synthesis_md: str | None,
) -> tuple[str | None, tuple[str, str] | None]:
    cleaned = _prepare_synthesis_md(synthesis_md)
    if cleaned is None or not cleaned.strip():
        return cleaned, None
    nonce = secrets.token_hex(16)
    start_marker = f"__LAST30DAYS_SYNTHESIS_START_{nonce}__"
    end_marker = f"__LAST30DAYS_SYNTHESIS_END_{nonce}__"
    return f"{start_marker}\n{cleaned.strip()}\n{end_marker}", (start_marker, end_marker)


def _strip_canonical_boundary(md: str) -> str:
    return CANONICAL_BOUNDARY_PATTERN.sub("", md)


def _promote_prose_labels(md: str) -> str:
    for source, normalized in PROSE_LABELS:
        md = re.sub(
            rf"^{re.escape(source)}[ \t]*\\?[ \t]*$",
            f"## {normalized}",
            md,
            flags=re.MULTILINE,
        )
    return md


def _strip_non_meta_comments(text: str) -> str:
    """Strip HTML comments except ``META:`` markers in strict O(N) time."""
    out: list[str] = []
    pos = 0
    while True:
        start = text.find("<!--", pos)
        if start == -1:
            out.append(text[pos:])
            break
        end = text.find("-->", start + 4)
        if end == -1:
            out.append(text[pos:])
            break
        inner = text[start + 4 : end]
        if inner.lstrip().startswith("META:"):
            out.append(text[pos : end + 3])
        else:
            out.append(text[pos:start])
        pos = end + 3
    return "".join(out)


_FENCE_PATTERN = re.compile(r"(`{3,}|~{3,})(.*)")


def _opening_fence(line: str) -> str | None:
    match = _FENCE_PATTERN.fullmatch(line.strip())
    if match is None:
        return None
    marker, info = match.groups()
    if marker[0] == "`" and "`" in info:
        return None
    return marker


def _closes_fence(line: str, marker: str) -> bool:
    stripped = line.strip()
    return stripped.startswith(marker) and not stripped.strip(marker[0])


def _strip_html_comments_outside_code(md: str) -> str:
    lines = md.splitlines(keepends=True)
    out: list[str] = []
    prose_chunk: list[str] = []
    fence = None

    def flush_prose() -> None:
        if prose_chunk:
            out.append(_strip_non_meta_comments("".join(prose_chunk)))
            prose_chunk.clear()

    for line in lines:
        if fence is not None:
            out.append(line)
            if _closes_fence(line, fence):
                fence = None
            continue
        fence = _opening_fence(line)
        if fence is not None:
            flush_prose()
            out.append(line)
        else:
            prose_chunk.append(line)
    flush_prose()
    return "".join(out)


def _markdown_to_html(
    md: str,
    *,
    untrusted_bounds: tuple[str, str] | None = None,
    allow_engine_footers: bool = True,
) -> str:
    if allow_engine_footers:
        md, footers = _protect_engine_footers(md, untrusted_bounds=untrusted_bounds)
    else:
        footers = {}
    md = _strip_html_comments_outside_code(md)
    lines = md.splitlines()
    out: list[str] = []
    paragraph: list[str] = []
    list_type: str | None = None
    fence = None
    code_lines: list[str] = []
    index = 0

    def flush_paragraph() -> None:
        nonlocal paragraph
        if paragraph:
            text = " ".join(part.strip() for part in paragraph).strip()
            if text:
                out.append(f"<p>{_inline_markdown(text)}</p>")
            paragraph = []

    def close_list() -> None:
        nonlocal list_type
        if list_type:
            out.append(f"</{list_type}>")
            list_type = None

    while index < len(lines):
        line = lines[index]
        stripped = line.strip()

        if fence is not None:
            if _closes_fence(line, fence):
                out.append(f"<pre><code>{html.escape(chr(10).join(code_lines))}</code></pre>")
                code_lines = []
                fence = None
            else:
                code_lines.append(line)
            index += 1
            continue

        if stripped.endswith("\\") and not stripped.endswith("\\\\"):
            stripped = stripped[:-1].rstrip()
            line = stripped

        fence = _opening_fence(line)
        if fence is not None:
            flush_paragraph()
            close_list()
            code_lines = []
            index += 1
            continue

        if stripped in footers:
            flush_paragraph()
            close_list()
            footer = html.escape(footers[stripped], quote=False)
            out.append(f'<div class="engine-footer"><pre>{footer}</pre></div>')
            index += 1
            continue

        meta_match = _STANDALONE_META_RAW_PATTERN.fullmatch(stripped)
        if meta_match:
            flush_paragraph()
            close_list()
            meta_text = html.escape(html.unescape(meta_match.group(1).strip()))
            out.append(f'<div class="meta">{meta_text}</div>')
            index += 1
            continue

        if not stripped:
            flush_paragraph()
            close_list()
            index += 1
            continue

        if stripped == "---":
            flush_paragraph()
            close_list()
            out.append("<hr>")
            index += 1
            continue

        if index + 1 < len(lines) and _is_table_row(stripped) and _is_table_separator(lines[index + 1].strip()):
            flush_paragraph()
            close_list()
            table_lines = [stripped]
            index += 2
            while index < len(lines) and _is_table_row(lines[index].strip()):
                table_lines.append(lines[index].strip())
                index += 1
            out.append(_render_table(table_lines))
            continue

        heading = re.match(r"^(#{1,4})\s+(.+)$", stripped)
        if heading:
            flush_paragraph()
            close_list()
            level = min(len(heading.group(1)), 3)
            out.append(f"<h{level}>{_inline_markdown(heading.group(2))}</h{level}>")
            index += 1
            continue

        if stripped.startswith(">"):
            flush_paragraph()
            close_list()
            quote_lines = []
            while index < len(lines) and lines[index].strip().startswith(">"):
                quote_lines.append(lines[index].strip().lstrip(">").strip())
                index += 1
            out.append(f"<blockquote>{_inline_markdown(' '.join(quote_lines))}</blockquote>")
            continue

        unordered = re.match(r"^[-*•]\s+(.+)$", stripped)
        ordered = re.match(r"^(\d+)(?:[.)]|\\\.)\s+(.+)$", stripped)
        if unordered or ordered:
            flush_paragraph()
            next_type = "ul" if unordered else "ol"
            if list_type != next_type:
                close_list()
                start = int(ordered.group(1)) if ordered and len(ordered.group(1)) <= 9 else 1
                out.append(f'<ol start="{start}">' if start != 1 else f"<{next_type}>")
                list_type = next_type
            item = unordered.group(1) if unordered else ordered.group(2)
            out.append(f"<li>{_inline_markdown(item)}</li>")
            index += 1
            continue

        if stripped.startswith("🌐 last30days"):
            flush_paragraph()
            close_list()
            badge_text = _inline_markdown(stripped.removeprefix("🌐").strip())
            out.append(f'<div class="badge"><span class="accent">🌐</span> {badge_text}</div>')
            index += 1
            continue

        close_list()
        paragraph.append(line)
        index += 1

    if fence is not None:
        out.append(f"<pre><code>{html.escape(chr(10).join(code_lines))}</code></pre>")
    flush_paragraph()
    close_list()
    return "\n".join(out).strip()


def _protect_engine_footers(
    md: str,
    *,
    untrusted_bounds: tuple[str, str] | None = None,
) -> tuple[str, dict[str, str]]:
    footers: dict[str, str] = {}
    nonce = secrets.token_hex(16)
    lines = md.splitlines()
    out: list[str] = []
    index = 0
    fence = None
    in_untrusted = False
    start_marker, end_marker = untrusted_bounds if untrusted_bounds is not None else (None, None)

    def next_token(content: str) -> str:
        token = f"__LAST30DAYS_ENGINE_FOOTER_{nonce}_{len(footers)}__"
        footers[token] = content.strip("\n")
        return token

    while index < len(lines):
        line = lines[index]
        stripped = line.strip()

        if start_marker is not None and stripped == start_marker:
            in_untrusted = True
            index += 1
            continue
        if end_marker is not None and stripped == end_marker:
            in_untrusted = False
            if fence is not None:
                out.append(fence)
                fence = None
            index += 1
            continue

        if fence is not None:
            out.append(line)
            if _closes_fence(line, fence):
                fence = None
            index += 1
            continue

        if not in_untrusted and stripped == "```text":
            end_index = index + 1
            while end_index < len(lines) and not _closes_fence(lines[end_index], "```"):
                end_index += 1
            if end_index < len(lines) and lines[end_index].strip() == "```":
                block = "\n".join(lines[index : end_index + 1])
                match = FENCED_ENGINE_FOOTER_PATTERN.fullmatch(block)
                if match:
                    out.append("")
                    out.append(next_token(match.group(1)))
                    out.append("")
                    index = end_index + 1
                    continue
        fence = _opening_fence(line)
        if fence is not None:
            out.append(line)
            index += 1
            continue

        if not in_untrusted and _PASS_THROUGH_FOOTER_START.fullmatch(line):
            end_index = index + 1
            while end_index < len(lines) and not _PASS_THROUGH_FOOTER_END.fullmatch(lines[end_index]):
                end_index += 1
            if end_index < len(lines):
                body_text = "\n".join(lines[index + 1 : end_index])
                if "All agents reported back!" in body_text:
                    out.append("")
                    out.append(next_token(body_text))
                    out.append("")
                    index = end_index + 1
                    continue

        out.append(line)
        index += 1

    return "\n".join(out), footers


def _update_pre_code_depth(line: str, pre_depth: int, code_depth: int) -> tuple[int, int]:
    pre_depth = max(0, pre_depth + len(_OPEN_PRE_RE.findall(line)) - len(_CLOSE_PRE_RE.findall(line)))
    code_depth = max(0, code_depth + len(_OPEN_CODE_RE.findall(line)) - len(_CLOSE_CODE_RE.findall(line)))
    return pre_depth, code_depth


def _promote_meta_marker(body: str) -> str:
    """Promote standalone ``<!-- META: ... -->`` markers into ``<div class="meta">``.

    Only standalone block-level lines outside ``<pre>``/``<code>`` elements are
    promoted so markers inside attributes (such as ``href="..."``), inline
    text, or code blocks can never break out of their HTML context.
    """
    out: list[str] = []
    pre_depth = 0
    code_depth = 0
    for line in body.splitlines():
        if pre_depth == 0 and code_depth == 0:
            stripped = line.strip()
            promoted: str | None = None
            for pattern in _STANDALONE_META_PROMOTE_PATTERNS:
                match = pattern.fullmatch(stripped)
                if match:
                    text = html.escape(html.unescape(match.group(1).strip()))
                    promoted = f'<div class="meta">{text}</div>'
                    break
            if promoted is not None:
                out.append(promoted)
                continue
        out.append(line)
        pre_depth, code_depth = _update_pre_code_depth(line, pre_depth, code_depth)
    return "\n".join(out)

_SAFE_LINK_SCHEMES = frozenset({"http", "https", "mailto"})
_SAFE_LIBRARY_LINK_SCHEMES = frozenset({"http", "https"})
_INVALID_HOSTNAME_CHARS = frozenset(' "\'<>\\&;')


def _is_safe_url_candidate(
    url: str,
    allowed_schemes: frozenset[str],
) -> bool:
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in url):
        return False
    stripped = url.strip()
    if not stripped:
        return False
    if stripped.startswith(("//", "\\", "/\\")):
        return False
    colon = stripped.find(":")
    if colon == -1:
        return True
    slash = stripped.find("/")
    question = stripped.find("?")
    hash_ = stripped.find("#")
    earlier = [pos for pos in (slash, question, hash_) if 0 <= pos < colon]
    if earlier:
        return True
    scheme = stripped[:colon].lower()
    if scheme not in allowed_schemes:
        return False
    if scheme in {"http", "https"}:
        if stripped[colon : colon + 3] != "://":
            return False
        try:
            parsed = urlsplit(stripped)
            hostname = parsed.hostname
            _ = parsed.port
        except ValueError:
            return False
        if not hostname or any(ch in _INVALID_HOSTNAME_CHARS for ch in hostname):
            return False
    return True


def _is_safe_link_url(
    url: str,
    *,
    allowed_schemes: frozenset[str] = _SAFE_LINK_SCHEMES,
) -> bool:
    """Return True if a link URL is safe to render as an ``<a href>``.

    A URL is safe if it either:
    - has no scheme (relative URL, fragment, or path-only, excluding
      protocol-relative ``//`` and backslash-led paths), or
    - uses a scheme in ``allowed_schemes`` (default: http, https, mailto).

    The scheme check is case-insensitive and tolerant of surrounding ASCII
    spaces while rejecting all control characters.

    Precondition: ``url`` must already have been through ``html.escape`` (as it
    is in ``_inline_markdown`` and ``_safe_library_href``). Checks the escaped
    string as well as up to two rounds of ``html.unescape`` so entity-encoded
    schemes like ``javascript&#58;alert(1)`` or ``&#106;avascript:alert(1)``
    are also rejected even if a downstream consumer decodes entities.
    """
    if not isinstance(url, str):
        return False
    candidate = url
    for _ in range(3):
        if not _is_safe_url_candidate(candidate, allowed_schemes):
            return False
        decoded = html.unescape(candidate)
        if decoded == candidate:
            break
        candidate = decoded
    return True


def _safe_library_href(url: str) -> str | None:
    """Validate and HTML-escape a library index URL, or return None if unsafe."""
    if not isinstance(url, str):
        return None
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in url):
        return None
    stripped = url.strip()
    if not stripped:
        return None
    escaped = html.escape(stripped, quote=True)
    if not _is_safe_link_url(escaped, allowed_schemes=_SAFE_LIBRARY_LINK_SCHEMES):
        return None
    return escaped


def _render_inline_links(escaped: str, code_prefix: str) -> str:
    if "](" not in escaped:
        return escaped

    closing_parens: dict[int, int] = {}
    open_parens: list[int] = []
    for delimiter in re.finditer(r"[()]|\s+", escaped):
        if delimiter[0] == "(":
            open_parens.append(delimiter.start())
        elif delimiter[0] == ")":
            if open_parens:
                closing_parens[open_parens.pop()] = delimiter.start()
        else:
            open_parens.clear()

    link_start = re.compile(r"\[([^\]]+)\]\(")
    parts: list[str] = []
    copied_until = search_from = 0
    while match := link_start.search(escaped, search_from):
        start = match.end()
        search_from = start
        end = closing_parens.get(start - 1)
        if end is None or end == start:
            continue
        search_from = end + 1
        url = escaped[start:end]
        if code_prefix in url or not _is_safe_link_url(url):
            continue
        parts.append(escaped[copied_until:match.start()])
        parts.append(f'<a href="{url}" rel="noopener noreferrer">{match[1]}</a>')
        copied_until = search_from
    parts.append(escaped[copied_until:])
    return "".join(parts)


def _inline_markdown(text: str) -> str:
    escaped = html.escape(text, quote=True)
    nonce = secrets.token_hex(12)
    code_prefix = f"__CODE_{nonce}_"
    code_tokens: dict[str, str] = {}

    def code_replace(match: re.Match[str]) -> str:
        token = f"{code_prefix}{len(code_tokens)}__"
        code_tokens[token] = f"<code>{match.group(1)}</code>"
        return token

    escaped = re.sub(r"`([^`]+)`", code_replace, escaped)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    escaped = _render_inline_links(escaped, code_prefix)
    if code_tokens:
        token_re = re.compile(rf"{re.escape(code_prefix)}\d+__")
        escaped = token_re.sub(
            lambda match: code_tokens.get(match.group(0), match.group(0)),
            escaped,
        )
    return escaped


def _is_table_row(line: str) -> bool:
    return "|" in line and len(_split_table_cells(line)) >= 2


def _is_table_separator(line: str) -> bool:
    cells = _split_table_cells(line)
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", cell.strip()) for cell in cells)


def _split_table_cells(line: str) -> list[str]:
    """Split a Markdown table row on unescaped ``|`` and unescape ``\\|`` and ``\\\\``."""
    stripped = line.strip()
    if not stripped:
        return []
    if stripped.startswith("|"):
        stripped = stripped[1:]
    cells: list[str] = []
    buf: list[str] = []
    i = 0
    n = len(stripped)
    ended_with_delimiter = False
    while i < n:
        ch = stripped[i]
        if ch == "\\" and i + 1 < n and stripped[i + 1] in ("|", "\\"):
            buf.append(stripped[i + 1])
            i += 2
            ended_with_delimiter = False
        elif ch == "|":
            cells.append("".join(buf).strip())
            buf = []
            i += 1
            ended_with_delimiter = True
        else:
            buf.append(ch)
            i += 1
            ended_with_delimiter = False
    if not ended_with_delimiter:
        cells.append("".join(buf).strip())
    return cells


def _render_table(rows: list[str]) -> str:
    header = _split_table_cells(rows[0])
    body_rows = [_split_table_cells(row) for row in rows[1:]]
    out = ["<table>", "<thead>", "<tr>"]
    out.extend(f"<th>{_inline_markdown(cell)}</th>" for cell in header)
    out.extend(["</tr>", "</thead>", "<tbody>"])
    for row in body_rows:
        out.append("<tr>")
        out.extend(f"<td>{_inline_markdown(cell)}</td>" for cell in row)
        out.append("</tr>")
    out.extend(["</tbody>", "</table>"])
    return "\n".join(out)


def _build_colophon(report: schema.Report, *, topic: str | None = None) -> str:
    display_topic = topic or report.topic
    generated = html.escape(_generated_date(report))
    version = render._skill_version()
    escaped_topic = html.escape(display_topic)
    rerun = html.escape(f"/last30days {display_topic}")
    return (
        '<div class="colophon">\n'
        f"  Generated {generated} by /last30days v{html.escape(version)} · topic: {escaped_topic}<br>\n"
        f'  Re-run for fresh data: <span class="rerun">{rerun}</span>\n'
        "</div>"
    )


def _generated_date(report: schema.Report) -> str:
    if report.generated_at:
        return report.generated_at[:10]
    return date.today().strftime("%Y-%m-%d")


def _wrap_in_template(body: str, colophon: str, title: str) -> str:
    replacements = {
        "__TITLE__": html.escape(title),
        "__CSS__": CSS,
        "__BODY__": body,
        "__COLOPHON__": colophon,
    }
    return _TEMPLATE_PLACEHOLDER_PATTERN.sub(
        lambda match: replacements[match.group(0)],
        HTML_TEMPLATE,
    )


# --- local presentation page (latest.html) ---------------------------------
#
# Every research run rewrites one file (``latest.html`` in the config
# directory by default), so the newest search replaces the last. After the
# model writes its synthesis, ``--cached-report --presentation
# --synthesis-file`` rewrites the same file with the synthesis on top. The
# page is built from the structured report: story cards from the clusters the
# report shows, a quote wall from the compact output's quote pool, Polymarket
# odds, and a source breakdown. Local corpus evidence never appears in it.

PRESENTATION_FILE_ENV = "LAST30DAYS_PRESENTATION_FILE"
PRESENTATION_DEFAULT_FILENAME = "latest.html"
_PRES_DISABLED_VALUES = frozenset({"", "0", "off", "false", "no", "none"})

PRESENTATION_STORY_LIMIT = 8
PRESENTATION_ITEMS_PER_STORY = 3
PRESENTATION_QUOTE_LIMIT = 12
PRESENTATION_MARKET_LIMIT = 5

_PRES_QUOTE_HEAD = re.compile(r'^"(?P<quote>.*)"\s+(?P<attribution>.*)$')
_PRES_QUOTE_KINDS = ("top comment", "#2 comment", "post", "said")


def presentation_path(config: dict[str, object] | None = None) -> Path | None:
    """Where the presentation lives, or None when it is turned off.

    ``LAST30DAYS_PRESENTATION_FILE`` (process env first, then the config
    file) names the file; ``off`` or an empty value disables it. Without a
    setting it is ``latest.html`` beside ``last-report.json``.
    """
    import os

    raw = os.environ.get(PRESENTATION_FILE_ENV)
    if raw is None and config is not None:
        configured = config.get(PRESENTATION_FILE_ENV)
        raw = None if configured is None else str(configured)
    if raw is not None:
        if raw.strip().lower() in _PRES_DISABLED_VALUES:
            return None
        return Path(raw.strip()).expanduser()
    if env.CONFIG_DIR is None:
        return None
    return env.CONFIG_DIR / PRESENTATION_DEFAULT_FILENAME


def render_presentation(
    report: schema.Report,
    entity_reports: Sequence[tuple[str, schema.Report]] | None = None,
    *,
    synthesis_md: str | None = None,
) -> str:
    """The whole presentation document for a single or comparison run."""
    entities = list(entity_reports or [])
    reports = [
        (label, schema.without_sources(entity, {"corpus"})) for label, entity in entities
    ] or [(report.topic, schema.without_sources(report, {"corpus"}))]
    topic = " vs ".join(label for label, _ in entities) if entities else report.topic
    primary = reports[0][1]

    stories_by_entity = [(label, _pres_stories(entity)) for label, entity in reports]
    quotes = [quote for _, entity in reports for quote in _pres_quotes(entity)][:PRESENTATION_QUOTE_LIMIT]
    markets = [market for _, entity in reports for market in _pres_markets(entity)][:PRESENTATION_MARKET_LIMIT]
    source_counts = _pres_source_counts([entity for _, entity in reports])

    sections = [
        _pres_hero(topic, primary, source_counts, stories_by_entity, quotes),
        _pres_synthesis_section(synthesis_md),
    ]
    comparison = len(reports) > 1
    for label, stories in stories_by_entity:
        sections.append(_pres_stories_section(stories, label if comparison else None))
    sections.append(_pres_quotes_section(quotes))
    sections.append(_pres_markets_section(markets))
    sections.append(_pres_sources_section(source_counts))
    sections.append(_pres_colophon(topic, primary))
    body = "\n".join(section for section in sections if section)
    return _PRES_TEMPLATE.format(
        title=html.escape(topic),
        css=_PRES_CSS,
        body=body,
    )


def write_presentation(
    path: Path,
    report: schema.Report,
    entity_reports: Sequence[tuple[str, schema.Report]] | None = None,
    *,
    synthesis_md: str | None = None,
) -> Path:
    """Render and replace the presentation file atomically."""
    import os
    import tempfile

    rendered = render_presentation(report, entity_reports, synthesis_md=synthesis_md)
    target = path.expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, staging = tempfile.mkstemp(dir=target.parent, prefix=".presentation-", suffix=".html")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(rendered)
        os.chmod(staging, 0o600)
        os.replace(staging, target)
    except BaseException:
        try:
            os.unlink(staging)
        except OSError:
            pass
        raise
    return target


# --- data ------------------------------------------------------------------


def _pres_stories(report: schema.Report) -> list[dict]:
    by_id = {candidate.candidate_id: candidate for candidate in report.ranked_candidates}
    clusters = render._clusters_clearing_relevance_floor(report, report.clusters)
    stories: list[dict] = []
    for cluster in clusters[:PRESENTATION_STORY_LIMIT]:
        rep_ids = render._qualifying_representative_ids(cluster, by_id, limit=PRESENTATION_ITEMS_PER_STORY)
        items = [_pres_story_item(by_id[cid]) for cid in rep_ids if cid in by_id]
        stories.append({
            "title": render._safe_title(cluster.title),
            "sources": [render._source_label(source) for source in cluster.sources],
            "count": len(cluster.candidate_ids),
            "score": cluster.score,
            "uncertainty": cluster.uncertainty,
            "items": items,
        })
    return stories


def _pres_story_item(candidate: schema.Candidate) -> dict:
    primary = schema.candidate_primary_item(candidate)
    source = primary.source if primary else candidate.source
    return {
        "title": render._safe_title(candidate.title),
        "url": candidate.url or "",
        "source": source,
        "source_label": render._source_label(source),
        "actor": render._format_actor(primary) or "",
        "date": (primary.published_at or "")[:10] if primary else "",
        "engagement": _pres_tidy_engagement(render._format_engagement(primary) or ""),
    }


def _pres_tidy_engagement(text: str) -> str:
    """``[8,446ratings]`` reads as ``8,446 ratings`` on the page."""
    text = text.strip().removeprefix("[").removesuffix("]")
    return re.sub(r"(\d)([A-Za-z])", r"\1 \2", text)


def _pres_quotes(report: schema.Report) -> list[dict]:
    clusters = render._clusters_clearing_relevance_floor(report, report.clusters)
    if report.clusters and not clusters:
        return []
    candidates = render._candidates_for_auxiliary_sections(report, report.clusters, clusters)
    lines = render._render_top_comments(report, candidates=candidates, clusters=clusters)
    quotes: list[dict] = []
    for line in lines:
        if not line.startswith("- "):
            continue
        parts = line[2:].split(" — ")
        head = _PRES_QUOTE_HEAD.match(parts[0])
        if not head:
            continue
        url = next((part for part in parts[1:] if part.startswith(("http://", "https://"))), "")
        tail = parts[-1] if len(parts) > 1 else ""
        quotes.append({
            "quote": head.group("quote"),
            "attribution": head.group("attribution"),
            "url": url,
            "kind": next((kind for kind in _PRES_QUOTE_KINDS if tail.startswith(kind)), ""),
            "funny": tail.endswith("funny"),
        })
    return quotes


def _pres_markets(report: schema.Report) -> list[dict]:
    markets: list[dict] = []
    for line in render._render_polymarket_markets(report, limit=PRESENTATION_MARKET_LIMIT):
        if not line.startswith("- "):
            continue
        parts = line[2:].split(" — ")
        url = next((part for part in parts[1:] if part.startswith(("http://", "https://"))), "")
        extra = [part for part in parts[1:] if part != url]
        markets.append({"odds": parts[0], "url": url, "extra": " · ".join(extra)})
    return markets


def _pres_source_counts(reports: Sequence[schema.Report]) -> list[tuple[str, int]]:
    totals: dict[str, int] = {}
    for report in reports:
        for source, items in report.items_by_source.items():
            if source == "corpus" or not items:
                continue
            totals[source] = totals.get(source, 0) + len(items)
    return sorted(totals.items(), key=lambda pair: (-pair[1], pair[0]))


# --- markup ------------------------------------------------------------------


def _pres_esc(value: object) -> str:
    return html.escape(str(value or ""))


def _pres_href(url: str) -> str | None:
    escaped = html.escape(url or "", quote=True)
    if not escaped or not escaped.lower().startswith(("http://", "https://")):
        return None
    return escaped if _is_safe_link_url(escaped) else None


def _pres_link(url: str, text: str, css_class: str = "") -> str:
    href = _pres_href(url)
    class_attr = f' class="{css_class}"' if css_class else ""
    if not href:
        return f"<span{class_attr}>{text}</span>"
    return f'<a{class_attr} href="{href}" target="_blank" rel="noopener noreferrer">{text}</a>'


def _pres_source_class(source: str) -> str:
    return "src-" + re.sub(r"[^a-z0-9]+", "-", (source or "other").lower()).strip("-")


def _pres_hero(
    topic: str,
    report: schema.Report,
    source_counts: list[tuple[str, int]],
    stories_by_entity: list[tuple[str, list[dict]]],
    quotes: list[dict],
) -> str:
    from . import dates

    total = sum(count for _, count in source_counts)
    story_total = sum(len(stories) for _, stories in stories_by_entity)
    window = dates.format_window(report.range_from, report.range_to) or ""
    tiles = [
        (total, "items found"),
        (len(source_counts), "sources with results"),
        (story_total, "stories"),
        (len(quotes), "community voices"),
    ]
    tile_html = "".join(
        f'<div class="tile"><div class="tile-num">{value:,}</div>'
        f'<div class="tile-label">{_pres_esc(label)}</div></div>'
        for value, label in tiles
    )
    return (
        '<header class="hero">\n'
        '  <div class="eyebrow"><span class="dot"></span>last30days · research brief</div>\n'
        f"  <h1>{_pres_esc(topic)}</h1>\n"
        f'  <div class="window">{_pres_esc(window)}</div>\n'
        f'  <div class="tiles">{tile_html}</div>\n'
        "</header>"
    )


def _pres_synthesis_section(synthesis_md: str | None) -> str:
    wrapped, bounds = _wrap_untrusted_synthesis(synthesis_md)
    if not wrapped or not wrapped.strip() or bounds is None:
        return (
            '<section class="card pending">\n'
            "  <h2>Synthesis</h2>\n"
            "  <p>The written report is not on this page yet. It appears here once the "
            "synthesis is finished; until then the evidence below is the raw picture.</p>\n"
            "</section>"
        )
    md = _promote_prose_labels(wrapped)
    body = _markdown_to_html(md, untrusted_bounds=bounds)
    return f'<section class="card synthesis">\n{body}\n</section>'


def _pres_stories_section(stories: list[dict], entity: str | None) -> str:
    heading = f"Stories · {_pres_esc(entity)}" if entity else "Top stories"
    if not stories:
        return (
            f'<section><h2 class="section-title">{heading}</h2>'
            '<p class="empty">Nothing cleared the relevance floor this window.</p></section>'
        )
    cards = []
    for index, story in enumerate(stories, start=1):
        pills = "".join(f'<span class="pill">{_pres_esc(source)}</span>' for source in story["sources"])
        flag = (
            f'<span class="pill warn">{_pres_esc(story["uncertainty"])}</span>'
            if story["uncertainty"] else ""
        )
        items = []
        for item in story["items"]:
            same_title = item["title"] == story["title"] and len(story["items"]) == 1
            label = f'Open on {_pres_esc(item["source_label"])} ↗' if same_title else _pres_esc(item["title"])
            meta = " · ".join(
                _pres_esc(part) for part in (item["actor"], item["date"], item["engagement"]) if part
            )
            items.append(
                f'<li class="{_pres_source_class(item["source"])}">'
                f'<span class="src">{_pres_esc(item["source_label"])}</span>'
                f'{_pres_link(item["url"], label, "item-title")}'
                + (f'<div class="item-meta">{meta}</div>' if meta else "")
                + "</li>"
            )
        count = story["count"]
        cards.append(
            '<article class="story">\n'
            f'  <div class="story-head"><span class="rank">{index:02d}</span>'
            f'<h3>{_pres_esc(story["title"])}</h3></div>\n'
            f'  <div class="pills">{pills}{flag}'
            f'<span class="count">{count} item{"s" if count != 1 else ""}</span></div>\n'
            f'  <ul class="items">{"".join(items)}</ul>\n'
            "</article>"
        )
    return (
        f'<section><h2 class="section-title">{heading}</h2>\n'
        f'<div class="stories">\n{chr(10).join(cards)}\n</div></section>'
    )


def _pres_quotes_section(quotes: list[dict]) -> str:
    if not quotes:
        return ""
    cards = []
    for quote in quotes:
        tags = []
        if quote["kind"]:
            tags.append(f'<span class="tag">{_pres_esc(quote["kind"])}</span>')
        if quote["funny"]:
            tags.append('<span class="tag fun">funny</span>')
        cards.append(
            '<figure class="quote">\n'
            f'  <blockquote>{_pres_esc(quote["quote"])}</blockquote>\n'
            f'  <figcaption>{_pres_link(quote["url"], _pres_esc(quote["attribution"]))}'
            f'{"".join(tags)}</figcaption>\n'
            "</figure>"
        )
    return (
        '<section><h2 class="section-title">What people are saying</h2>\n'
        f'<div class="quotes">\n{chr(10).join(cards)}\n</div></section>'
    )


def _pres_markets_section(markets: list[dict]) -> str:
    if not markets:
        return ""
    rows = "".join(
        f'<li>{_pres_link(market["url"], _pres_esc(market["odds"]))}'
        + (f'<span class="item-meta">{_pres_esc(market["extra"])}</span>' if market["extra"] else "")
        + "</li>"
        for market in markets
    )
    return (
        '<section><h2 class="section-title">Prediction markets</h2>\n'
        f'<ul class="card markets">{rows}</ul></section>'
    )


def _pres_sources_section(source_counts: list[tuple[str, int]]) -> str:
    if not source_counts:
        return ""
    peak = max(count for _, count in source_counts)
    rows = "".join(
        f'<div class="bar-row {_pres_source_class(source)}">'
        f'<span class="bar-label">{_pres_esc(render._source_label(source))}</span>'
        f'<span class="bar-track"><span class="bar" style="width:{max(4, round(100 * count / peak))}%"></span></span>'
        f'<span class="bar-num">{count:,}</span></div>'
        for source, count in source_counts
    )
    return (
        '<section><h2 class="section-title">Where the evidence came from</h2>\n'
        f'<div class="card bars">{rows}</div></section>'
    )


def _pres_colophon(topic: str, report: schema.Report) -> str:
    generated = report.generated_at[:16].replace("T", " ") if report.generated_at else (
        datetime.now().strftime("%Y-%m-%d %H:%M")
    )
    return (
        '<footer class="colophon">'
        f"Generated {_pres_esc(generated)} by /last30days v{_pres_esc(render._skill_version())} · "
        "this page is replaced by your next search · "
        f're-run: <code>/last30days {_pres_esc(topic)}</code></footer>'
    )


_PRES_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>last30days · {title}</title>
<style>
{css}
</style>
</head>
<body>
<main>
{body}
</main>
</body>
</html>
"""

_PRES_CSS = """
:root {
  --bg: #0b0b0f; --bg-2: #13131a; --card: #17171f; --border: #262631;
  --fg: #f4f4f6; --muted: #a3a3b2; --subtle: #6e6e7e;
  --accent: #a78bfa; --accent-2: #22d3ee; --warn: #f59e0b;
  --mono: 'JetBrains Mono', ui-monospace, 'SF Mono', Menlo, Consolas, monospace;
}
@media (prefers-color-scheme: light) {
  :root {
    --bg: #f7f7fb; --bg-2: #ffffff; --card: #ffffff; --border: #e4e4ec;
    --fg: #16161d; --muted: #4b4b5a; --subtle: #80808f;
    --accent: #7c3aed; --accent-2: #0891b2; --warn: #b45309;
  }
}
* { box-sizing: border-box; }
html, body { margin: 0; background: var(--bg); color: var(--fg); }
body {
  font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, system-ui, sans-serif;
  font-size: 16px; line-height: 1.6; -webkit-font-smoothing: antialiased;
}
main { max-width: 1080px; margin: 0 auto; padding: 3rem 1.5rem 5rem; }
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
section { margin-top: 3rem; }
.hero {
  padding: 2.5rem 2rem; border: 1px solid var(--border); border-radius: 20px;
  background:
    radial-gradient(1200px 300px at 0% 0%, color-mix(in srgb, var(--accent) 22%, transparent), transparent),
    radial-gradient(800px 260px at 100% 100%, color-mix(in srgb, var(--accent-2) 16%, transparent), transparent),
    var(--bg-2);
}
.eyebrow { font-family: var(--mono); font-size: 12px; letter-spacing: .08em; text-transform: uppercase; color: var(--muted); display: flex; align-items: center; gap: .5rem; }
.eyebrow .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--accent-2); box-shadow: 0 0 12px var(--accent-2); }
.hero h1 { font-size: clamp(30px, 5vw, 48px); line-height: 1.1; margin: .75rem 0 .5rem; letter-spacing: -0.02em; }
.window { color: var(--muted); font-family: var(--mono); font-size: 13px; }
.tiles { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: .75rem; margin-top: 1.75rem; }
.tile { background: color-mix(in srgb, var(--card) 85%, transparent); border: 1px solid var(--border); border-radius: 14px; padding: 1rem 1.1rem; }
.tile-num { font-size: 28px; font-weight: 700; letter-spacing: -0.02em; }
.tile-label { color: var(--subtle); font-size: 13px; }
.card { background: var(--card); border: 1px solid var(--border); border-radius: 16px; padding: 1.5rem 1.75rem; }
.synthesis h2 { font-size: 20px; margin: 1.75rem 0 .75rem; }
.synthesis h2:first-child { margin-top: 0; }
.synthesis p, .synthesis li { color: var(--muted); }
.synthesis strong { color: var(--fg); }
.synthesis blockquote { margin: 1rem 0; padding: .25rem 0 .25rem 1rem; border-left: 3px solid var(--accent); color: var(--fg); }
.synthesis pre { background: var(--bg); border: 1px solid var(--border); border-radius: 10px; padding: 1rem; overflow-x: auto; font-size: 13px; }
.synthesis table { width: 100%; border-collapse: collapse; font-size: 14px; }
.synthesis th, .synthesis td { text-align: left; padding: .6rem .75rem; border-bottom: 1px solid var(--border); vertical-align: top; }
.pending { border-style: dashed; color: var(--muted); }
.pending h2 { margin: 0 0 .5rem; font-size: 18px; color: var(--fg); }
.pending p { margin: 0; }
.section-title { font-size: 13px; font-family: var(--mono); text-transform: uppercase; letter-spacing: .1em; color: var(--subtle); margin: 0 0 1rem; font-weight: 600; }
.empty { color: var(--muted); }
.stories { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 1rem; }
.story { background: var(--card); border: 1px solid var(--border); border-radius: 16px; padding: 1.25rem 1.35rem; transition: border-color .15s, transform .15s; }
.story:hover { border-color: color-mix(in srgb, var(--accent) 55%, var(--border)); transform: translateY(-2px); }
.story-head { display: flex; gap: .75rem; align-items: baseline; }
.rank { font-family: var(--mono); color: var(--accent); font-weight: 700; font-size: 14px; }
.story h3 { margin: 0; font-size: 17px; line-height: 1.35; }
.pills { display: flex; flex-wrap: wrap; gap: .35rem; margin: .75rem 0 .5rem; align-items: center; }
.pill { font-size: 12px; padding: .15rem .55rem; border-radius: 999px; background: color-mix(in srgb, var(--accent) 14%, transparent); color: var(--accent); }
.pill.warn { background: color-mix(in srgb, var(--warn) 16%, transparent); color: var(--warn); }
.count { font-size: 12px; color: var(--subtle); margin-left: auto; }
.items { list-style: none; margin: 0; padding: 0; }
.items li { padding: .6rem 0 .6rem .8rem; border-top: 1px solid var(--border); border-left: 3px solid var(--src, var(--border)); margin-left: -.1rem; }
.src { display: inline-block; font-family: var(--mono); font-size: 11px; text-transform: uppercase; letter-spacing: .06em; color: var(--subtle); margin-right: .5rem; }
.item-title { color: var(--fg); font-weight: 500; }
.item-meta { color: var(--subtle); font-size: 13px; margin-top: .15rem; }
.quotes { columns: 3 280px; column-gap: 1rem; }
.quote { break-inside: avoid; margin: 0 0 1rem; background: var(--card); border: 1px solid var(--border); border-radius: 16px; padding: 1.1rem 1.25rem; }
.quote blockquote { margin: 0 0 .75rem; font-size: 15.5px; line-height: 1.55; }
.quote blockquote::before { content: "\\201C"; color: var(--accent); font-size: 28px; line-height: 0; vertical-align: -0.35em; margin-right: .15rem; }
.quote figcaption { font-size: 13px; color: var(--muted); display: flex; flex-wrap: wrap; gap: .4rem; align-items: center; }
.quote figcaption a { color: var(--muted); }
.tag { font-family: var(--mono); font-size: 11px; padding: .05rem .45rem; border-radius: 6px; border: 1px solid var(--border); color: var(--subtle); }
.tag.fun { color: var(--warn); border-color: color-mix(in srgb, var(--warn) 40%, var(--border)); }
.markets { list-style: none; margin: 0; }
.markets li { padding: .6rem 0; border-bottom: 1px solid var(--border); display: flex; flex-direction: column; }
.markets li:last-child { border-bottom: 0; }
.bars { display: grid; gap: .55rem; }
.bar-row { display: grid; grid-template-columns: 9rem 1fr 3.5rem; gap: .75rem; align-items: center; font-size: 14px; }
.bar-label { color: var(--muted); }
.bar-track { height: 10px; background: var(--bg); border-radius: 999px; overflow: hidden; }
.bar { display: block; height: 100%; border-radius: 999px; background: var(--src, var(--accent)); }
.bar-num { text-align: right; font-family: var(--mono); color: var(--subtle); }
.src-reddit { --src: #ff5700; } .src-x { --src: #1d9bf0; } .src-youtube { --src: #ff0033; }
.src-tiktok { --src: #25f4ee; } .src-instagram { --src: #e1306c; } .src-hackernews { --src: #ff6600; }
.src-github { --src: #8b949e; } .src-polymarket { --src: #2e5cff; } .src-bluesky { --src: #0085ff; }
.src-podcasts { --src: #9b5de5; } .src-grounding { --src: #10b981; } .src-threads { --src: #a3a3a3; }
.src-linkedin { --src: #0a66c2; } .src-digg { --src: #facc15; }
.colophon { margin-top: 3.5rem; padding-top: 1.5rem; border-top: 1px solid var(--border); color: var(--subtle); font-size: 13px; }
.colophon code { font-family: var(--mono); background: var(--card); padding: .1rem .4rem; border-radius: 6px; color: var(--accent); }
@media (max-width: 760px) {
  .tiles { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .stories { grid-template-columns: 1fr; }
  .bar-row { grid-template-columns: 6.5rem 1fr 3rem; }
  .hero { padding: 1.75rem 1.25rem; }
}
@media print {
  .story:hover { transform: none; }
  .hero { background: none; }
}
""".strip()
