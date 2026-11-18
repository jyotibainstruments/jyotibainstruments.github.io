from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

try:
    import pymupdf as fitz
except Exception:  # pragma: no cover
    try:
        import fitz  # legacy name
    except Exception:
        print("PyMuPDF (pymupdf) is required. Install in tools/catalogues/.venv.", file=sys.stderr)
        raise

from common import (
    BUILD_DIR,
    REPORTS_DIR,
    ensure_safe_output,
    filter_by_brand_arg,
    format_bytes,
    list_catalogue_pdfs,
    load_brand_config,
    map_catalogue,
    parse_whatsapp_number,
    safe_mkdir,
    safe_write_csv,
    safe_write_json,
    safe_write_text,
)
from extract import Product, extract, make_uri

PILL_WIDTH = 76.0
PILL_HEIGHT = 20.0
PILL_FILL = (0x74 / 255, 0x09 / 255, 0x2B / 255)
PILL_EDGE = (0xB9 / 255, 0x7F / 255, 0x0F / 255)
PILL_TEXT = "Enquire now"
PILL_FONT = "hebo"
PILL_FONTSIZE = 9.0
MAX_LINKS_PER_PAGE = 250
WARN_SIZE = 90_000_000


def page_content_boxes(page: fitz.Page) -> list[fitz.Rect]:
    boxes: list[fitz.Rect] = []
    for word in page.get_text("words"):
        boxes.append(fitz.Rect(word[0], word[1], word[2], word[3]))
    try:
        for image in page.get_image_info():
            boxes.append(fitz.Rect(image["bbox"]))
    except Exception:
        pass
    try:
        page_area = page.rect.width * page.rect.height
        for drawing in page.get_drawings():
            rect = fitz.Rect(drawing["rect"])
            if rect.is_empty or rect.width < 2 or rect.height < 2:
                continue
            # Ignore page-sized backgrounds; they would make every candidate fail.
            if rect.width * rect.height > page_area * 0.5:
                continue
            boxes.append(rect)
    except Exception:
        pass
    return [fitz.Rect(box.x0 - 0.6, box.y0 - 0.6, box.x1 + 0.6, box.y1 + 0.6) for box in boxes]


def find_pill_rect(
    page: fitz.Page,
    code_rect: fitz.Rect,
    occupied: list[fitz.Rect],
    link_rects: list[fitz.Rect],
) -> fitz.Rect | None:
    candidates: list[fitz.Rect] = []
    # Try progressively further away, right first, then left, below and above.
    for offset in (3, 10, 18, 26, 34):
        candidates.extend(
            [
                fitz.Rect(code_rect.x1 + offset, code_rect.y0 - 4, code_rect.x1 + offset + PILL_WIDTH, code_rect.y0 - 4 + PILL_HEIGHT),
                fitz.Rect(code_rect.x0 - offset - PILL_WIDTH, code_rect.y0 - 4, code_rect.x0 - offset, code_rect.y0 - 4 + PILL_HEIGHT),
                fitz.Rect(code_rect.x0, code_rect.y1 + offset, code_rect.x0 + PILL_WIDTH, code_rect.y1 + offset + PILL_HEIGHT),
                fitz.Rect(code_rect.x0, code_rect.y0 - offset - PILL_HEIGHT, code_rect.x0 + PILL_WIDTH, code_rect.y0 - offset),
            ]
        )
    margin = 4.0
    for candidate in candidates:
        if candidate.x0 < margin or candidate.y0 < margin:
            continue
        if candidate.x1 > page.rect.width - margin or candidate.y1 > page.rect.height - margin:
            continue
        if any(candidate.intersects(box) for box in occupied):
            continue
        if any(candidate.intersects(box) for box in link_rects):
            continue
        return candidate
    return None


def draw_pill(page: fitz.Page, rect: fitz.Rect) -> None:
    page.draw_rect(rect, color=PILL_EDGE, fill=PILL_FILL, width=0.8, overlay=True)
    width = fitz.get_text_length(PILL_TEXT, fontname=PILL_FONT, fontsize=PILL_FONTSIZE)
    x = rect.x0 + (rect.width - width) / 2
    y = rect.y0 + 14
    page.insert_text(
        (x, y),
        PILL_TEXT,
        fontname=PILL_FONT,
        fontsize=PILL_FONTSIZE,
        color=(1, 1, 1),
        overlay=True,
    )


def link_rect(code_rect: tuple[float, float, float, float], existing: list[fitz.Rect]) -> fitz.Rect:
    # Tight tables have word boxes that overlap vertically by about 1pt. Trim
    # the vertical edges so adjacent link rectangles never overlap. The link
    # still lies over the code text and the pill remains the visible target.
    base = fitz.Rect(*code_rect)
    pad = min(2.0, max(0.3, base.height * 0.22))
    return fitz.Rect(base.x0, base.y0 + pad, base.x1, base.y1 - pad)


def add_links_and_pills(
    doc: fitz.Document, products: list[Product], number: str, card_mode: bool = False
) -> tuple[int, int, int, list[int]]:
    by_page: dict[int, list[Product]] = {}
    for product in products:
        by_page.setdefault(product.page, []).append(product)

    code_links = 0
    pill_links = 0
    pages_without_space: list[int] = []

    for page_number, page_products in sorted(by_page.items()):
        page = doc.load_page(page_number - 1)
        occupied = page_content_boxes(page)
        link_rects = [fitz.Rect(link["from"]) for link in page.get_links()]
        space_found = False

        for product in page_products:
            if len(link_rects) >= MAX_LINKS_PER_PAGE:
                # Leave room for the 250-link hard cap, including any original
                # annotations already on the page.
                continue
            if card_mode and product.card:
                # Transparent button: the whole product card is the tap target.
                rect = fitz.Rect(*product.card)
            else:
                rect = link_rect(product.bbox, link_rects)
            uri = make_uri(number, product.wa_message)
            page.insert_link({"kind": fitz.LINK_URI, "from": rect, "uri": uri})
            link_rects.append(rect)
            code_links += 1
            if card_mode:
                continue

            if len(link_rects) >= MAX_LINKS_PER_PAGE:
                continue
            pill = find_pill_rect(page, fitz.Rect(*product.bbox), occupied, link_rects)
            if pill is not None:
                draw_pill(page, pill)
                # The visible button must be tappable, so give it the same URI.
                page.insert_link({"kind": fitz.LINK_URI, "from": pill, "uri": uri})
                link_rects.append(pill)
                product.pill = (pill.x0, pill.y0, pill.x1, pill.y1)
                occupied.append(fitz.Rect(pill.x0 - 0.6, pill.y0 - 0.6, pill.x1 + 0.6, pill.y1 + 0.6))
                pill_links += 1
                space_found = True

        if not space_found:
            pages_without_space.append(page_number)

    return code_links, pill_links, code_links + pill_links, pages_without_space


def split_output(path: Path, slug: str, pages_per_part: int) -> list[Path]:
    source = fitz.open(path)
    outputs: list[Path] = []
    index = 1
    start = 0
    while start < source.page_count:
        end = min(start + pages_per_part, source.page_count) - 1
        part = fitz.open()
        part.insert_pdf(source, from_page=start, to_page=end)
        out = ensure_safe_output(path.parent / f"{slug}-enquire-part-{index}.pdf")
        part.save(out.as_posix(), garbage=1, deflate=False)
        part.close()
        outputs.append(out)
        start = end + 1
        index += 1
    source.close()
    return outputs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build WhatsApp-enabled catalogue copies (annotated PDFs).")
    ap.add_argument("brand", nargs="?", help="Optional brand slug/name filter")
    ap.add_argument(
        "--split",
        type=int,
        metavar="PAGES",
        help="Also write parts of PAGES pages each (for very large Drive previews).",
    )
    args = ap.parse_args(argv)

    pdfs = list_catalogue_pdfs()
    if not pdfs:
        print("No PDFs found in inbox/Catalogues")
        return 1

    mappings = []
    for pdf in pdfs:
        sample_parts: list[str] = []
        try:
            doc = fitz.open(pdf)
            for index in range(min(30, doc.page_count)):
                sample_parts.append(doc.load_page(index).get_text("text"))
            doc.close()
        except Exception:
            pass
        mappings.append(map_catalogue(pdf, "\n".join(sample_parts)))
    mappings = filter_by_brand_arg(mappings, args.brand)

    if not mappings:
        print(f"No catalogues matched: {args.brand!r}")
        return 1

    number = parse_whatsapp_number()
    failures = 0

    for mapping in mappings:
        print(f"\n== {mapping.pdf_path.name} -> {mapping.name} ({mapping.slug}), mapping={mapping.source}")
        config = load_brand_config(mapping.slug)
        if config is None:
            print(f"SKIP {mapping.pdf_path.name}: no tools/catalogues/brands/{mapping.slug}.json")
            continue
        if config.get("skipBuild"):
            print(f"SKIP {mapping.pdf_path.name}: {config.get('skipReason', 'skipBuild is true')}")
            report_dir = safe_mkdir(REPORTS_DIR / mapping.slug)
            safe_write_text(
                report_dir / "build.md",
                f"# Build report: {mapping.name} ({mapping.slug})\n\n"
                f"- Source: `{mapping.pdf_path.as_posix()}`\n"
                f"- SKIPPED: {config.get('skipReason', 'skipBuild is true')}\n",
            )
            continue

        source_size = mapping.pdf_path.stat().st_size
        out_dir = safe_mkdir(BUILD_DIR / mapping.slug)
        report_dir = safe_mkdir(REPORTS_DIR / mapping.slug)
        out_pdf = ensure_safe_output(out_dir / f"{mapping.slug}-enquire.pdf")

        doc = fitz.open(mapping.pdf_path)
        page_count = doc.page_count
        products, stats = extract(doc, config, number)
        doc.close()

        if not products:
            print(f"FAIL {mapping.pdf_path.name}: no product codes found with the configured rules")
            safe_write_text(
                report_dir / "build.md",
                f"# Build report: {mapping.name} ({mapping.slug})\n\n"
                f"- Source: `{mapping.pdf_path.as_posix()}`\n"
                f"- FAIL: no product codes found. Check the brand config and skip pages.\n",
            )
            failures += 1
            continue

        shutil.copyfile(mapping.pdf_path, out_pdf)
        doc = fitz.open(out_pdf)
        card_mode = config.get("linkMode") == "card"
        code_links, pill_links, links_added, pages_without_space = add_links_and_pills(
            doc, products, number, card_mode=card_mode
        )
        # PyMuPDF requires the exact path string used to open the file for an
        # incremental save, not an equivalent absolute path.
        doc.save(doc.name, incremental=True, encryption=fitz.PDF_ENCRYPT_KEEP, deflate_images=False)
        doc.close()

        output_size = out_pdf.stat().st_size
        pages_with_products = len({product.page for product in products})
        products_json = [product.to_dict() for product in products]
        safe_write_json(out_dir / "products.json", products_json)
        safe_write_csv(
            out_dir / "products.csv",
            products_json,
            ["brand", "code", "name", "page", "bbox", "confidence", "wa_message", "card", "pill"],
        )
        # A copy in the report folder makes owner review easy without exposing it.
        safe_write_csv(
            report_dir / "products.csv",
            products_json,
            ["brand", "code", "name", "page", "bbox", "confidence", "wa_message", "card", "pill"],
        )

        warning = (
            f"\n**WARNING: output is {format_bytes(output_size)} — above 90 MB. "
            "Drive preview may fail; re-run with `--split 250` (or another page count) "
            "and upload the parts, or upload the full file and test the embed.**\n"
            if output_size > WARN_SIZE
            else ""
        )

        build_note = (
            f"# Build report: {mapping.name} ({mapping.slug})\n\n"
            f"- Mapping: {mapping.source}\n"
            f"- Source: `{mapping.pdf_path.as_posix()}` ({format_bytes(source_size)}, {page_count} pages)\n"
            f"- Output: `{out_pdf.as_posix()}` ({format_bytes(output_size)}, {page_count} pages)\n"
            f"- Products found: {len(products)} on {pages_with_products} pages\n"
            f"- Products with a printed model number: {sum(1 for product in products if product.code)}\n"
            f"- Products linked by card title only: {sum(1 for product in products if not product.code)}\n"
            f"- Model cells withheld as mismatched: {stats.get('withheld_codes', 0)}\n"
            f"- Links added: {links_added} total ({code_links} over "
            + ("transparent product cards" if card_mode else "code cells")
            + f", {pill_links} over visible Enquire now buttons)\n"
            + (
                "- Visible Enquire now buttons: 0 (each product card is one transparent tap target)\n"
                if card_mode
                else f"- Enquire now buttons placed: {pill_links} (code links kept where no free space)\n"
            )
            + f"- Pages with no free pill space: {len(pages_without_space)}\n"
            f"- Rows skipped (no name): {stats.get('no_name', 0)}\n"
            f"- Rows over the 250-link cap: {stats.get('over_cap', 0)}\n"
            f"- Pages skipped by config: {stats.get('skipped_pages', 0)}\n"
            + (
                "".join(f"- Withheld: {item}\n" for item in stats.get("withheld", []))
                if stats.get("withheld")
                else ""
            )
            + f"{warning}\n"
            "No catalogue content was re-typed, recoloured, cropped, redacted, recompressed or removed. "
            + (
                "The only additions are transparent URI link annotations covering each complete product card "
                "(name, description and image), so every product is tappable. "
                if card_mode
                else "The only additions are URI link annotations over product codes and larger crimson "
                "'Enquire now' buttons (gold edge, white bold base-14 text, ~76×20 pt) with their own tappable "
                "links where free space existed. "
            )
            + "The PDF was saved incrementally so original objects stay untouched.\n"
        )
        safe_write_text(report_dir / "build.md", build_note)

        print(f"  products: {len(products)} on {pages_with_products} pages")
        print(f"  links: {links_added} (code {code_links}, buttons {pill_links}); no-name skipped: {stats.get('no_name', 0)}")
        print(f"  output: {out_pdf.as_posix()} ({format_bytes(output_size)})")
        if output_size > WARN_SIZE:
            print("  WARN: above 90 MB; use --split <pages> for Drive previews")
        if args.split:
            parts = split_output(out_pdf, mapping.slug, args.split)
            for part in parts:
                print(f"  part: {part.as_posix()} ({format_bytes(part.stat().st_size)})")

    if failures:
        print(f"\n{failures} build failure(s).")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
