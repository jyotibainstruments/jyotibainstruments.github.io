from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

try:
    import pymupdf as fitz  # PyMuPDF 1.x/2.x
except Exception:  # pragma: no cover
    try:
        import fitz  # legacy name
    except Exception:
        print("PyMuPDF (pymupdf) is required. Install in tools/catalogues/.venv.", file=sys.stderr)
        raise

from common import (
    INBOX_DIR,
    REPORTS_DIR,
    filter_by_brand_arg,
    list_catalogue_pdfs,
    map_catalogue,
    safe_mkdir,
    safe_write_text,
)


def sample_indices(page_count: int, n: int = 15) -> list[int]:
    if page_count <= 0:
        return []
    if page_count <= n:
        return list(range(page_count))
    # Evenly spread, always include first and last
    idxs = sorted({round(i * (page_count - 1) / (n - 1)) for i in range(n)})
    return idxs


def page_fonts(page: fitz.Page) -> list[str]:
    fonts = set()
    try:
        for f in page.get_fonts(full=True) or []:
            # f: (xref, ext, type, basefont, name, encoding, ...)
            name = f[3] or f[4] or ""
            if name:
                fonts.add(str(name))
    except Exception:
        pass
    return sorted(fonts)


def profile_pdf(pdf_path: Path, brand_slug: str, brand_name: str, source: str, note: str) -> Path:
    doc = fitz.open(pdf_path)
    page_count = doc.page_count
    encrypted = bool(doc.is_encrypted)
    needs_pass = bool(doc.needs_pass)

    pages_with_text = 0
    scanned_pages: list[int] = []
    pages_with_links: list[int] = []
    all_fonts: Counter[str] = Counter()

    # First pass lightweight scan
    for i in range(page_count):
        page = doc.load_page(i)
        text = page.get_text("text") or ""
        words = page.get_text("words") or []
        has_text = len(text.strip()) > 0 or len(words) > 0
        if has_text:
            pages_with_text += 1
        else:
            scanned_pages.append(i + 1)
        links = page.get_links() or []
        if links:
            pages_with_links.append(i + 1)
        for f in page_fonts(page):
            all_fonts[f] += 1

    text_ratio = (pages_with_text / page_count) if page_count else 0.0
    samples = sample_indices(page_count, 15)

    lines: list[str] = []
    lines.append(f"# Catalogue profile: {brand_name} ({brand_slug})")
    lines.append("")
    lines.append(f"- **Source file:** `{pdf_path.as_posix()}`")
    lines.append(f"- **Mapped brand:** {brand_name} (`{brand_slug}`), mapping: {source}")
    if note:
        lines.append(f"- **Mapping note:** {note}")
    lines.append(f"- **File size:** {pdf_path.stat().st_size:,} bytes ({pdf_path.stat().st_size / (1024*1024):.2f} MB)")
    lines.append(f"- **Pages:** {page_count}")
    lines.append(f"- **Encrypted:** {encrypted} (needs_pass={needs_pass})")
    lines.append(f"- **Pages with extractable text:** {pages_with_text}/{page_count} ({text_ratio:.1%})")
    lines.append(f"- **Scanned/image-only pages (no extractable text):** {len(scanned_pages)}")
    if scanned_pages:
        preview = ", ".join(str(p) for p in scanned_pages[:40])
        suffix = " ..." if len(scanned_pages) > 40 else ""
        lines.append(f"  - Pages: {preview}{suffix}")
    lines.append(f"- **Pages with existing links/annotations:** {len(pages_with_links)}")
    if pages_with_links:
        preview = ", ".join(str(p) for p in pages_with_links[:40])
        suffix = " ..." if len(pages_with_links) > 40 else ""
        lines.append(f"  - Pages: {preview}{suffix}")
    lines.append(f"- **Fonts detected:** {len(all_fonts)}")
    if all_fonts:
        for fname, count in all_fonts.most_common(30):
            lines.append(f"  - `{fname}` (pages seen: {count})")
    else:
        lines.append("  - (none detected via page fonts)")
    lines.append("")
    lines.append("## Risks / notes")
    lines.append("")
    if encrypted or needs_pass:
        lines.append("- **Encrypted/password-protected PDF:** may block text extraction and annotation.")
    if text_ratio < 0.8:
        lines.append("- **Low text-layer coverage:** many pages may be scanned; code/name detection and link placement will be unreliable without OCR (OCR not added automatically).")
    if scanned_pages:
        lines.append("- **Scanned pages present:** listed above; treat as image-only for extraction/annotation.")
    if page_count > 500:
        lines.append("- **Large page count:** process page-by-page and stream outputs; avoid loading whole-document structures into memory.")
    if pdf_path.stat().st_size > 100 * 1024 * 1024:
        lines.append("- **Large file size:** annotation/build may be memory intensive; prefer PyMuPDF incremental saves where possible.")
    if pages_with_links:
        lines.append("- **Existing links present:** preserve them; add only enquiry annotations/pills.")
    if source == "ambiguous":
        lines.append("- **Brand mapping ambiguous:** do not guess; confirm brand/slug before building or publishing.")
    if not (encrypted or needs_pass or text_ratio < 0.8 or scanned_pages or page_count > 500 or pdf_path.stat().st_size > 100*1024*1024 or pages_with_links or source == "ambiguous"):
        lines.append("- No major structural risks detected by basic profiling.")
    lines.append("")
    lines.append("## Sample pages (15) — text with word positions")
    lines.append("")
    lines.append("Word format: `(x0, y0, x1, y1, \"text\", block, line, word_no)` from PyMuPDF `page.get_text('words')`.")
    lines.append("")

    for idx in samples:
        page = doc.load_page(idx)
        text = page.get_text("text") or ""
        words = page.get_text("words") or []
        links = page.get_links() or []
        lines.append(f"### Page {idx + 1}")
        lines.append("")
        lines.append(f"- Extracted text chars: {len(text)}")
        lines.append(f"- Word count: {len(words)}")
        lines.append(f"- Existing links: {len(links)}")
        if links:
            for li in links[:10]:
                uri = li.get("uri") or li.get("file") or li.get("page")
                lines.append(f"  - link: kind={li.get('kind')} uri={uri!r} from={li.get('from')}")
            if len(links) > 10:
                lines.append(f"  - ... ({len(links)-10} more)")
        lines.append("")
        lines.append("#### Text")
        lines.append("")
        # Keep sample manageable
        snippet = text.strip()
        if len(snippet) > 4000:
            snippet = snippet[:4000] + "\n... [truncated]"
        lines.append("```text")
        lines.append(snippet if snippet else "(no extractable text)")
        lines.append("```")
        lines.append("")
        lines.append("#### Word positions")
        lines.append("")
        lines.append("```json")
        # Limit words dumped per page to keep report readable
        dump_words = words[:200]
        serial = [
            [round(w[0], 2), round(w[1], 2), round(w[2], 2), round(w[3], 2), w[4], w[5], w[6], w[7]]
            for w in dump_words
        ]
        lines.append(json.dumps(serial, ensure_ascii=False))
        if len(words) > len(dump_words):
            lines.append(f"// ... truncated {len(words) - len(dump_words)} more words")
        lines.append("```")
        lines.append("")

    doc.close()

    out_dir = safe_mkdir(REPORTS_DIR / brand_slug)
    out_path = out_dir / "profile.md"
    safe_write_text(out_path, "\n".join(lines) + "\n")
    return out_path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Profile catalogue PDFs in inbox/Catalogues.")
    ap.add_argument("brand", nargs="?", help="Optional brand slug/name filter")
    args = ap.parse_args(argv)

    pdfs = list_catalogue_pdfs()
    if not pdfs:
        print(f"No PDFs found in {INBOX_DIR.as_posix()}")
        return 1

    mappings = []
    for pdf in pdfs:
        # Sample the first 30 pages: covers often carry only a catalogue number,
        # while the brand is named in the introduction or legal notice.
        sample_parts: list[str] = []
        try:
            d = fitz.open(pdf)
            for index in range(min(30, d.page_count)):
                sample_parts.append(d.load_page(index).get_text("text"))
            d.close()
        except Exception:
            pass
        mappings.append(map_catalogue(pdf, "\n".join(sample_parts)))

    mappings = filter_by_brand_arg(mappings, args.brand)
    if not mappings:
        print(f"No catalogues matched brand filter: {args.brand!r}")
        return 1

    ambiguous = [m for m in mappings if m.source == "ambiguous"]
    for m in mappings:
        out = profile_pdf(m.pdf_path, m.slug, m.name, m.source, m.note)
        print(f"Wrote {out.as_posix()}")

    if ambiguous:
        print("\nAmbiguous brand mappings (not guessed):")
        for m in ambiguous:
            print(f"- {m.pdf_path.name} -> slug '{m.slug}' ({m.note})")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
