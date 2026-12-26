#!/usr/bin/env python3
"""Render a polished, single-page editorial PDF for Morning Briefs or Sunday Weekly Team Reviews.

Stdlib Python 3 + headless Google Chrome + pdfinfo (+ optional pdftoppm preview).
Escapes all untrusted text and allows only http(s) links.
Automatically tightens density tiers until pdfinfo confirms exactly 1 page.

Usage:
  python3 render_brief_pdf.py input.json output.pdf [--preview preview.png] [--keep-html]

JSON schema:
{
  "kicker": "Morning Brief",                   # e.g. "Morning Brief" or "Weekly Team Review"
  "title": "Thursday, December 24, 2026",
  "subtitle": "San Francisco, CA · 7:00 AM PST",
  "badge": {"text": "68° / 44° · Clear", "tone": "neutral"},  # neutral | good | warn | alert
  "summary_label": "Today at a glance",        # optional
  "summary": "Markdown-lite string (supports **bold**, *italic*, [label](https://...))",
  "metrics": [                                 # optional 0-4 KPI cards
    {"label": "Cash", "value": "$4,210", "note": "Checking + Savings", "tone": "neutral"}
  ],
  "layout": [                                  # ordered rows of sections; each row has 1 (full) or 2 (two-col)
    [
      {
        "title": "Work",
        "tag": "Open",                         # optional small pill (tag_tone: neutral|good|warn|alert)
        "tag_tone": "neutral",
        "weight": 1,                           # optional flex weight in 2-col row
        "items": [                             # optional bullet list (each supports markdown-lite)
          {"lead": "08:00 AM", "text": "Example item with [link](https://example.com).", "tone": "warn"}
        ],
        "paragraphs": ["Optional short prose paragraph."],
        "table": {                             # optional compact table
          "headers": ["Item", "When", "Amount"],
          "rows": [["iCloud Plan", "Jan 15", "$9.99"]]
        },
        "link": {"label": "Open Work dashboard", "url": "https://..."}  # optional footer link on card
      }
    ]
  ],
  "footer_left": "Read-only snapshot · Generated Dec 24, 2026 7:00 AM PST",
  "footer_right": "Questions needing your answer are sent in chat"
}
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import subprocess
import sys
import tempfile
from urllib.parse import urlparse

CHROME_CANDIDATES = ("google-chrome", "chromium", "chromium-browser")

LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
BOLD_RE = re.compile(r"\*\*([^*]+)\*\*")
CODE_RE = re.compile(r"`([^`]+)`")
ITALIC_RE = re.compile(r"(?<!\*)\*([^*]+)\*(?!\*)")

TONE_SET = {"neutral", "good", "warn", "alert"}

DENSITY_TIERS = [
    {"pad_y": "0.34in", "pad_x": "0.38in", "base_pt": "8.6pt", "lh": "1.34", "gap": "10px", "card_p": "9px 11px", "title_pt": "20pt", "kpi_pt": "14pt", "item_mb": "4.5px"},
    {"pad_y": "0.28in", "pad_x": "0.34in", "base_pt": "8.0pt", "lh": "1.28", "gap": "8px",  "card_p": "7px 10px", "title_pt": "18.5pt", "kpi_pt": "12.5pt", "item_mb": "3.2px"},
    {"pad_y": "0.24in", "pad_x": "0.30in", "base_pt": "7.5pt", "lh": "1.24", "gap": "7px",  "card_p": "6px 9px",  "title_pt": "17pt", "kpi_pt": "11.5pt", "item_mb": "2.4px"},
    {"pad_y": "0.20in", "pad_x": "0.26in", "base_pt": "7.0pt", "lh": "1.19", "gap": "5px",  "card_p": "5px 8px",  "title_pt": "15.5pt", "kpi_pt": "10.5pt", "item_mb": "1.8px"},
]


def safe_url(url: str) -> str | None:
    if not isinstance(url, str):
        return None
    u = url.strip()
    try:
        parsed = urlparse(u)
    except Exception:
        return None
    if parsed.scheme in ("http", "https") and parsed.netloc:
        return u
    return None


def safe_tone(tone: str | None) -> str:
    return tone if tone in TONE_SET else "neutral"


def render_inline(text: str) -> str:
    """Safely render markdown-lite inline formatting onto escaped text."""
    if not isinstance(text, str):
        return ""
    tokens: list[str] = []

    def stash(html_fragment: str) -> str:
        idx = len(tokens)
        tokens.append(html_fragment)
        return f"\x00T{idx}\x00"

    def repl_link(m: re.Match[str]) -> str:
        label = html.escape(m.group(1), quote=True)
        url = safe_url(m.group(2))
        if not url:
            return label
        return stash(f'<a href="{html.escape(url, quote=True)}">{label}</a>')

    def repl_code(m: re.Match[str]) -> str:
        return stash(f'<code>{html.escape(m.group(1), quote=True)}</code>')

    # Extract links and inline code before escaping the rest
    s = LINK_RE.sub(repl_link, text)
    s = CODE_RE.sub(repl_code, s)
    s = html.escape(s, quote=True)
    s = BOLD_RE.sub(r"<strong>\1</strong>", s)
    s = ITALIC_RE.sub(r"<em>\1</em>", s)

    for idx, frag in enumerate(tokens):
        s = s.replace(f"\x00T{idx}\x00", frag)
    return s


def render_section(sec: dict) -> str:
    title = html.escape(str(sec.get("title", "")), quote=True)
    tag = sec.get("tag")
    tag_html = ""
    if tag:
        tt = safe_tone(sec.get("tag_tone"))
        tag_html = f'<span class="pill tone-{tt}">{html.escape(str(tag), quote=True)}</span>'

    weight = sec.get("weight", 1)
    try:
        w = max(0.5, float(weight))
    except Exception:
        w = 1.0

    parts = [f'<section class="card" style="flex:{w} 1 0;">']
    parts.append(f'<div class="card-head"><h2>{title}</h2>{tag_html}</div>')

    for para in sec.get("paragraphs") or []:
        parts.append(f'<p class="para">{render_inline(str(para))}</p>')

    items = sec.get("items") or []
    if items:
        parts.append('<ul class="items">')
        for item in items:
            if isinstance(item, str):
                parts.append(f'<li class="item"><span class="dot tone-neutral"></span><div>{render_inline(item)}</div></li>')
            elif isinstance(item, dict):
                tone = safe_tone(item.get("tone"))
                lead = item.get("lead")
                text = str(item.get("text", ""))
                lead_html = f'<span class="lead">{html.escape(str(lead), quote=True)}</span> ' if lead else ""
                parts.append(f'<li class="item"><span class="dot tone-{tone}"></span><div>{lead_html}{render_inline(text)}</div></li>')
        parts.append("</ul>")

    table = sec.get("table")
    if isinstance(table, dict) and table.get("rows"):
        headers = table.get("headers") or []
        parts.append('<table class="tbl">')
        if headers:
            parts.append("<thead><tr>" + "".join(f"<th>{html.escape(str(h), quote=True)}</th>" for h in headers) + "</tr></thead>")
        parts.append("<tbody>")
        for row in table["rows"]:
            if not isinstance(row, list):
                continue
            tds = []
            for ci, cell in enumerate(row):
                cls = ' class="num"' if isinstance(cell, dict) and cell.get("align") == "right" else ""
                val = cell.get("text", "") if isinstance(cell, dict) else cell
                tds.append(f"<td{cls}>{render_inline(str(val))}</td>")
            parts.append("<tr>" + "".join(tds) + "</tr>")
        parts.append("</tbody></table>")

    link = sec.get("link")
    if isinstance(link, dict) and link.get("label"):
        u = safe_url(str(link.get("url", "")))
        if u:
            parts.append(f'<div class="card-foot"><a href="{html.escape(u, quote=True)}">{html.escape(str(link["label"]), quote=True)} &rarr;</a></div>')

    parts.append("</section>")
    return "\n".join(parts)


def build_html(data: dict, tier: dict) -> str:
    kicker = html.escape(str(data.get("kicker", "Daily Brief")), quote=True)
    title = html.escape(str(data.get("title", "")), quote=True)
    subtitle = html.escape(str(data.get("subtitle", "")), quote=True)

    badge_html = ""
    badge = data.get("badge")
    if isinstance(badge, dict) and badge.get("text"):
        bt = safe_tone(badge.get("tone"))
        badge_html = f'<div class="hero-badge tone-{bt}">{html.escape(str(badge["text"]), quote=True)}</div>'

    summary_html = ""
    if data.get("summary"):
        sl = html.escape(str(data.get("summary_label", "At a glance")), quote=True)
        summary_html = f'<div class="summary"><span class="summary-kicker">{sl}</span><div class="summary-body">{render_inline(str(data["summary"]))}</div></div>'

    metrics_html = ""
    metrics = data.get("metrics") or []
    if metrics:
        cards = []
        for m in metrics[:4]:
            if not isinstance(m, dict):
                continue
            tone = safe_tone(m.get("tone"))
            lbl = html.escape(str(m.get("label", "")), quote=True)
            val = html.escape(str(m.get("value", "")), quote=True)
            note = html.escape(str(m.get("note", "")), quote=True) if m.get("note") else ""
            note_html = f'<div class="kpi-note">{note}</div>' if note else ""
            cards.append(f'<div class="kpi tone-border-{tone}"><div class="kpi-label">{lbl}</div><div class="kpi-value">{val}</div>{note_html}</div>')
        metrics_html = '<div class="kpis">' + "".join(cards) + "</div>"

    rows_html = []
    for row in data.get("layout") or []:
        if not isinstance(row, list) or not row:
            continue
        sec_blocks = [render_section(s) for s in row if isinstance(s, dict)]
        if sec_blocks:
            rows_html.append('<div class="row">' + "\n".join(sec_blocks) + "</div>")

    fl = html.escape(str(data.get("footer_left", "")), quote=True)
    fr = html.escape(str(data.get("footer_right", "")), quote=True)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>{title or kicker}</title>
<style>
  @page {{
    size: letter portrait;
    margin: {tier['pad_y']} {tier['pad_x']};
  }}
  * {{
    box-sizing: border-box;
  }}
  html, body {{
    margin: 0;
    padding: 0;
    background: #ffffff;
    color: #111827;
    font-family: "Inter", "IBM Plex Sans", "Liberation Sans", sans-serif;
    font-size: {tier['base_pt']};
    line-height: {tier['lh']};
    -webkit-print-color-adjust: exact;
    print-color-adjust: exact;
  }}
  a {{
    color: #1d4ed8;
    text-decoration: none;
    border-bottom: 0.75px solid #bfdbfe;
  }}
  code {{
    font-family: "Geist Mono", "IBM Plex Mono", monospace;
    font-size: 0.9em;
    background: #f3f4f6;
    padding: 0.5px 3px;
    border-radius: 3px;
  }}
  .page {{
    display: flex;
    flex-direction: column;
    gap: {tier['gap']};
  }}
  .hero {{
    border-top: 3px solid #1e3a5f;
    padding-top: 8px;
    display: flex;
    flex-direction: column;
    gap: 6px;
  }}
  .hero-top {{
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 12px;
  }}
  .kicker {{
    font-size: 7pt;
    font-weight: 700;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    color: #1e3a5f;
    margin-bottom: 2px;
  }}
  h1 {{
    font-family: "Source Serif Pro", "Newsreader", "Lora", Georgia, serif;
    font-size: {tier['title_pt']};
    font-weight: 600;
    line-height: 1.08;
    letter-spacing: -0.015em;
    margin: 0;
    color: #0f172a;
  }}
  .subtitle {{
    font-size: 8pt;
    color: #4b5563;
    margin-top: 2px;
  }}
  .hero-badge {{
    padding: 5px 10px;
    border-radius: 6px;
    font-size: 8pt;
    font-weight: 600;
    white-space: nowrap;
    border: 1px solid #e5e7eb;
    background: #f8fafc;
    color: #1e293b;
  }}
  .summary {{
    background: #f4f6f9;
    border-left: 3px solid #1e3a5f;
    border-radius: 0 6px 6px 0;
    padding: 7px 11px;
  }}
  .summary-kicker {{
    display: block;
    font-size: 6.5pt;
    font-weight: 700;
    letter-spacing: 0.11em;
    text-transform: uppercase;
    color: #1e3a5f;
    margin-bottom: 2px;
  }}
  .summary-body {{
    color: #1f2937;
    font-size: 1.02em;
    line-height: 1.32;
  }}
  .kpis {{
    display: flex;
    gap: {tier['gap']};
  }}
  .kpi {{
    flex: 1 1 0;
    background: #ffffff;
    border: 1px solid #e5e7eb;
    border-radius: 6px;
    padding: 7px 9px 6px 9px;
    box-shadow: inset 0 2.5px 0 #cbd5e1;
  }}
  .tone-border-good {{ box-shadow: inset 0 2.5px 0 #15803d; }}
  .tone-border-warn {{ box-shadow: inset 0 2.5px 0 #b45309; }}
  .tone-border-alert {{ box-shadow: inset 0 2.5px 0 #b91c1c; }}
  .kpi-label {{
    font-size: 6.4pt;
    font-weight: 600;
    letter-spacing: 0.09em;
    text-transform: uppercase;
    color: #6b7280;
  }}
  .kpi-value {{
    font-family: "Source Serif Pro", "Newsreader", Georgia, serif;
    font-size: {tier['kpi_pt']};
    font-weight: 600;
    color: #0f172a;
    line-height: 1.18;
    margin-top: 1px;
  }}
  .kpi-note {{
    font-size: 6.8pt;
    color: #6b7280;
    margin-top: 1px;
  }}
  .row {{
    display: flex;
    gap: {tier['gap']};
    align-items: stretch;
  }}
  .card {{
    background: #ffffff;
    border: 1px solid #e5e7eb;
    border-radius: 6px;
    padding: {tier['card_p']};
    display: flex;
    flex-direction: column;
    min-width: 0;
  }}
  .card-head {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
    border-bottom: 1px solid #f1f5f9;
    padding-bottom: 4px;
    margin-bottom: 5px;
  }}
  h2 {{
    font-size: 7.4pt;
    font-weight: 700;
    letter-spacing: 0.1em;
    text-transform: uppercase;
    color: #1e3a5f;
    margin: 0;
  }}
  .pill {{
    font-size: 6.2pt;
    font-weight: 700;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    padding: 1.5px 6px;
    border-radius: 999px;
    border: 1px solid transparent;
    white-space: nowrap;
  }}
  .tone-neutral {{ background: #f1f5f9; color: #334155; border-color: #e2e8f0; }}
  .tone-good    {{ background: #ecfdf5; color: #166534; border-color: #bbf7d0; }}
  .tone-warn    {{ background: #fffbeb; color: #92400e; border-color: #fde68a; }}
  .tone-alert   {{ background: #fef2f2; color: #991b1b; border-color: #fecaca; }}
  .para {{
    margin: 0 0 4px 0;
    color: #1f2937;
  }}
  .items {{
    list-style: none;
    margin: 0;
    padding: 0;
  }}
  .item {{
    display: flex;
    align-items: flex-start;
    gap: 6px;
    margin-bottom: {tier['item_mb']};
    color: #1f2937;
  }}
  .item:last-child {{
    margin-bottom: 0;
  }}
  .dot {{
    flex: 0 0 5px;
    width: 5px;
    height: 5px;
    border-radius: 50%;
    margin-top: 0.50em;
    background: #94a3b8;
    border: none;
  }}
  .dot.tone-good  {{ background: #16a34a; }}
  .dot.tone-warn  {{ background: #d97706; }}
  .dot.tone-alert {{ background: #dc2626; }}
  .lead {{
    font-weight: 700;
    color: #0f172a;
  }}
  .tbl {{
    width: 100%;
    border-collapse: collapse;
    margin-top: 4px;
    font-size: 0.92em;
  }}
  .tbl th {{
    text-align: left;
    font-size: 6.4pt;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: #6b7280;
    border-bottom: 1px solid #e5e7eb;
    padding: 3px 4px 3px 0;
  }}
  .tbl td {{
    padding: 3px 4px 3px 0;
    border-bottom: 1px solid #f3f4f6;
    color: #1f2937;
    vertical-align: top;
  }}
  .tbl tr:last-child td {{
    border-bottom: none;
  }}
  .tbl td.num {{
    text-align: right;
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
  }}
  .card-foot {{
    margin-top: auto;
    padding-top: 5px;
    font-size: 7pt;
    font-weight: 600;
  }}
  .footer {{
    border-top: 1px solid #e5e7eb;
    padding-top: 5px;
    display: flex;
    justify-content: space-between;
    gap: 12px;
    font-size: 6.6pt;
    color: #6b7280;
  }}
</style>
</head>
<body>
  <div class="page">
    <header class="hero">
      <div class="hero-top">
        <div>
          <div class="kicker">{kicker}</div>
          <h1>{title}</h1>
          {f'<div class="subtitle">{subtitle}</div>' if subtitle else ''}
        </div>
        {badge_html}
      </div>
      {summary_html}
    </header>
    {metrics_html}
    {''.join(rows_html)}
    <footer class="footer">
      <span>{fl}</span>
      <span>{fr}</span>
    </footer>
  </div>
</body>
</html>
"""


def find_chrome() -> str:
    for name in CHROME_CANDIDATES:
        p = subprocess.run(["which", name], capture_output=True, text=True)
        if p.returncode == 0 and p.stdout.strip():
            return p.stdout.strip()
    raise RuntimeError("No Chromium/Chrome binary found on PATH")


def pdf_page_count(pdf_path: str) -> int:
    out = subprocess.check_output(["pdfinfo", pdf_path], text=True)
    m = re.search(r"^Pages:\s+(\d+)", out, re.MULTILINE)
    if not m:
        raise RuntimeError(f"Could not parse Pages from pdfinfo for {pdf_path}")
    return int(m.group(1))


def render_pdf(json_path: str, out_pdf: str, preview_png: str | None = None, keep_html: bool = False) -> dict:
    with open(json_path, encoding="utf-8") as f:
        data = json.load(f)
    chrome = find_chrome()
    os.makedirs(os.path.dirname(os.path.abspath(out_pdf)), exist_ok=True)

    chosen_tier = -1
    pages = 999
    with tempfile.TemporaryDirectory() as td:
        html_path = os.path.join(td, "brief.html")
        for idx, tier in enumerate(DENSITY_TIERS):
            html_doc = build_html(data, tier)
            with open(html_path, "w", encoding="utf-8") as hf:
                hf.write(html_doc)
            cmd = [
                chrome,
                "--headless=new",
                "--disable-gpu",
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--no-pdf-header-footer",
                f"--print-to-pdf={os.path.abspath(out_pdf)}",
                f"file://{html_path}",
            ]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            if res.returncode != 0 or not os.path.exists(out_pdf):
                raise RuntimeError(f"Chrome print-to-pdf failed (rc={res.returncode}): {res.stderr[:500]}")
            pages = pdf_page_count(out_pdf)
            chosen_tier = idx
            if pages == 1:
                break
        if keep_html:
            dst_html = os.path.splitext(out_pdf)[0] + ".html"
            with open(dst_html, "w", encoding="utf-8") as df:
                df.write(html_doc)

    if preview_png:
        os.makedirs(os.path.dirname(os.path.abspath(preview_png)), exist_ok=True)
        base = os.path.splitext(preview_png)[0]
        subprocess.run(
            ["pdftoppm", "-png", "-r", "144", "-singlefile", out_pdf, base],
            check=True,
            capture_output=True,
            text=True,
        )

    return {
        "pdf": os.path.abspath(out_pdf),
        "pages": pages,
        "density_tier": chosen_tier,
        "bytes": os.path.getsize(out_pdf),
        "preview": os.path.abspath(preview_png) if preview_png else None,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Render 1-page editorial briefing/review PDF")
    ap.add_argument("input_json")
    ap.add_argument("output_pdf")
    ap.add_argument("--preview", help="Optional output PNG path for visual check")
    ap.add_argument("--keep-html", action="store_true")
    args = ap.parse_args()

    info = render_pdf(args.input_json, args.output_pdf, args.preview, args.keep_html)
    print(json.dumps(info, indent=2))
    if info["pages"] != 1:
        print(f"ERROR: PDF rendered to {info['pages']} pages; trim content and re-run.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
