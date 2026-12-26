# one-page-brief-pdf

Turn a structured JSON file into a polished, phone-readable **single-page PDF** briefing.

![One-page brief PDF preview](assets/preview.png)

`render_brief_pdf.py` lays out a daily brief, weekly review, or status snapshot as an editorial one-page PDF: a header with an optional badge, a summary callout, up to four KPI cards, and rows of section cards that can hold bullet lists, short paragraphs, compact tables, and footer links. It uses only the Python standard library, headless Chrome/Chromium, and `pdfinfo`.

It escapes all input text and turns only `http`/`https` links into clickable links.

## Requirements

- **Python 3.10+** (standard library only; no `pip install`)
- **Google Chrome or Chromium** on `PATH` as `google-chrome`, `chromium`, or `chromium-browser`
- **`pdfinfo`** from [poppler-utils](https://poppler.freedesktop.org/) (used to verify the page count)
- Optional: **`pdftoppm`** (also from poppler-utils) if you want a PNG preview

On Debian/Ubuntu:

```bash
sudo apt-get install poppler-utils
# plus Google Chrome or Chromium
```

On macOS (Homebrew):

```bash
brew install poppler
# plus Google Chrome or Chromium on PATH
```

## Quick start

```bash
git clone https://github.com/1amASK/one-page-brief-pdf.git
cd one-page-brief-pdf
python3 render_brief_pdf.py examples/sample-brief.json sample-brief.pdf
pdfinfo sample-brief.pdf | grep Pages
```

The script prints a JSON result with the output path, page count, density tier used (0 = roomiest), and file size. It exits `0` when the PDF is exactly one page, and `2` if the content still spills past one page at the tightest density (trim the content and re-run).

Optional flags:

```bash
python3 render_brief_pdf.py examples/sample-brief.json sample-brief.pdf --preview preview.png
python3 render_brief_pdf.py examples/sample-brief.json sample-brief.pdf --keep-html
```

- `--preview preview.png` writes a 144-dpi PNG of the page (requires `pdftoppm`).
- `--keep-html` saves the rendered HTML next to the PDF for debugging.

## Automatic one-page fit

The renderer tries **four density tiers**, from roomiest to tightest. After each attempt it asks `pdfinfo` how many pages the PDF has, and stops at the first tier that produces exactly **1 page**. Each tighter tier reduces page margins, base font size, line height, gaps between cards, card padding, title and KPI sizes, and spacing between list items.

| Tier | Margins (top/bottom × sides) | Base text | Title |
| --- | --- | --- | --- |
| 0 | 0.34in × 0.38in | 8.6pt | 20pt |
| 1 | 0.28in × 0.34in | 8.0pt | 18.5pt |
| 2 | 0.24in × 0.30in | 7.5pt | 17pt |
| 3 | 0.20in × 0.26in | 7.0pt | 15.5pt |

If even tier 3 is longer than one page, the PDF is still written, but the script reports an error and exits with code `2` so an automated pipeline can notice.

The page size is US Letter, portrait.

## JSON schema

All fields are optional except that you need enough content to make a useful page. Unknown tones fall back to `neutral`.

| Field | Type | Description |
| --- | --- | --- |
| `kicker` | string | Small uppercase label above the title. Defaults to `Daily Brief`. |
| `title` | string | Main headline. |
| `subtitle` | string | Line under the title, such as a place and time. |
| `badge` | object | `{"text": "...", "tone": "neutral"}` shown at the top right. |
| `summary_label` | string | Label for the summary callout. Defaults to `At a glance`. |
| `summary` | string | Summary text with markdown-lite formatting. |
| `metrics` | array | Up to 4 KPI cards: `{"label", "value", "note", "tone"}`. |
| `layout` | array of rows | Each row is an array of 1 section (full width) or 2 sections (two columns). |
| `footer_left` / `footer_right` | string | Footer text. |

A **section** object can include:

| Field | Description |
| --- | --- |
| `title` | Card heading. |
| `tag`, `tag_tone` | Optional small pill on the card header. |
| `weight` | Optional relative width in a two-column row (default `1`, minimum `0.5`). |
| `items` | Bullet list. Each item is a string, or `{"lead", "text", "tone"}` where `lead` is a bold prefix such as a time. |
| `paragraphs` | Array of short prose strings. |
| `table` | `{"headers": [...], "rows": [[...], ...]}`. A cell may be a string or `{"text": "...", "align": "right"}`. |
| `link` | `{"label": "...", "url": "https://..."}` footer link on the card. Non-http(s) URLs are dropped. |

**Tones:** `neutral`, `good`, `warn`, `alert`.

**Markdown-lite** (in `summary`, items, paragraphs, and table cells): `**bold**`, `*italic*`, `\`code\``, and `[label](https://example.com)`.

Minimal example:

```json
{
  "kicker": "Morning Brief",
  "title": "Monday, March 2, 2026",
  "subtitle": "San Francisco, CA · 7:00 AM PST",
  "summary": "A **light calendar** today.",
  "layout": [
    [
      {
        "title": "Schedule",
        "items": [{ "lead": "10:30 AM", "text": "Client check-in call." }]
      }
    ]
  ]
}
```

See [`examples/sample-brief.json`](examples/sample-brief.json) for a complete sample.

## License

[MIT](LICENSE) © 2026 1amASK
