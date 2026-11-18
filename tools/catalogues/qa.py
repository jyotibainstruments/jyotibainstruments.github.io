from __future__ import annotations

import argparse
import base64
import html
import json
import random
import re
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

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
    ROOT,
    filter_by_brand_arg,
    is_page_skipped,
    list_catalogue_pdfs,
    load_brand_config,
    map_catalogue,
    parse_whatsapp_number,
    safe_mkdir,
    safe_write_text,
)

MESSAGE_RE = re.compile(
    r"Hello JIE, I am interested in (?P<brand>.+?) (?P<code>\S+) \((?P<name>.+)\), "
    r"page (?P<page>\d+) of the (?P<brand2>.+?) catalogue\. "
    r"Please share price and availability\."
)
ENQUIRE_RE = re.compile(r"\bEnquire(?:\s+now)?\b")


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A002 - stdlib signature
        return


def normalized_text(text: str) -> str:
    return re.sub(r"\s+", " ", ENQUIRE_RE.sub("", text or "")).strip()


def page_content_boxes(page: fitz.Page) -> list[fitz.Rect]:
    boxes = [fitz.Rect(word[0], word[1], word[2], word[3]) for word in page.get_text("words")]
    try:
        boxes.extend(fitz.Rect(item["bbox"]) for item in page.get_image_info())
    except Exception:
        pass
    try:
        area = page.rect.width * page.rect.height
        for drawing in page.get_drawings():
            rect = fitz.Rect(drawing["rect"])
            if rect.is_empty or rect.width < 2 or rect.height < 2:
                continue
            if rect.width * rect.height > area * 0.5:
                continue
            boxes.append(rect)
    except Exception:
        pass
    return [fitz.Rect(box.x0 - 0.6, box.y0 - 0.6, box.x1 + 0.6, box.y1 + 0.6) for box in boxes]


def rect_key(rect: fitz.Rect) -> tuple[float, ...]:
    return tuple(round(value, 1) for value in (rect.x0, rect.y0, rect.x1, rect.y1))


def check_pdfjs(out_pdf: Path, sample_page: int) -> tuple[str, str]:
    """Open the vendored PDF.js viewer in Chromium and look for a wa.me link."""
    try:
        from playwright.sync_api import sync_playwright
    except Exception:
        return "SKIP", "Playwright is not installed in tools/catalogues/.venv"

    chrome = Path(
        __import__("os").environ.get(
            "CHROME_PATH",
            "C:/Users/Vighnesh Nilajakar/AppData/Local/Chromium/Application/chrome.exe",
        )
    )
    if not chrome.exists():
        return "SKIP", f"Chromium not found at {chrome}"

    server = ThreadingHTTPServer(
        ("127.0.0.1", 0),
        lambda *args, **kwargs: QuietHandler(*args, directory=str(ROOT), **kwargs),
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    encoded = quote(f"/{out_pdf.relative_to(ROOT).as_posix()}", safe="")
    url = f"http://127.0.0.1:{port}/public/pdfjs/web/viewer.html?file={encoded}#page={sample_page}"

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                executable_path=str(chrome),
                headless=True,
                args=["--no-sandbox", "--disable-dev-shm-usage"],
            )
            page = browser.new_page(viewport={"width": 1200, "height": 900})
            page.goto(url, wait_until="domcontentloaded", timeout=60_000)
            page.wait_for_selector(
                '.annotationLayer a[href*="wa.me"]',
                timeout=60_000,
            )
            href = page.locator('.annotationLayer a[href*="wa.me"]').first.get_attribute("href")
            browser.close()
        if not href:
            return "FAIL", "annotation link had no href"
        return "PASS", f"found wa.me annotation in PDF.js viewer on page {sample_page}"
    except Exception as error:
        return "FAIL", f"viewer check error: {type(error).__name__}: {error}"
    finally:
        server.shutdown()
        server.server_close()


def qa_brand(mapping, config: dict, number: str) -> tuple[bool, Path]:
    slug = config["slug"]
    out_pdf = BUILD_DIR / slug / f"{slug}-enquire.pdf"
    report_dir = safe_mkdir(REPORTS_DIR / slug)
    qa_path = report_dir / "qa.md"

    result: dict[str, tuple[str, str]] = {}
    notes: list[str] = []

    if not out_pdf.exists():
        safe_write_text(
            qa_path,
            f"# QA report: {config['name']} ({slug})\n\n"
            f"- FAIL: built PDF not found at `{out_pdf.as_posix()}`\n",
        )
        return False, qa_path

    source = fitz.open(mapping.pdf_path)
    output = fitz.open(out_pdf)
    products_path = BUILD_DIR / slug / "products.json"
    products = json.loads(products_path.read_text(encoding="utf-8")) if products_path.exists() else []
    products_by_page: dict[int, list[dict]] = {}
    for product in products:
        products_by_page.setdefault(int(product["page"]), []).append(product)

    # 1. Page count.
    if source.page_count == output.page_count:
        result["page_count"] = ("PASS", f"{output.page_count} pages in source and output")
    else:
        result["page_count"] = ("FAIL", f"source {source.page_count}, output {output.page_count}")

    # 2/3. Text, images, original annotations, output links.
    text_diffs: list[int] = []
    image_diffs: list[int] = []
    lost_annotations: list[int] = []
    link_errors: list[str] = []
    duplicate_links: list[int] = []
    overlapping_links: list[int] = []
    over_cap_pages: list[int] = []
    wa_links = 0
    linked_products: set[tuple[int, str]] = set()
    links_by_page: dict[int, list[dict]] = {}

    for index in range(min(source.page_count, output.page_count)):
        page_no = index + 1
        src_page = source.load_page(index)
        out_page = output.load_page(index)

        if normalized_text(src_page.get_text("text")) != normalized_text(out_page.get_text("text")):
            text_diffs.append(page_no)
        if len(src_page.get_images(full=True)) != len(out_page.get_images(full=True)):
            image_diffs.append(page_no)

        src_links = src_page.get_links()
        out_links = out_page.get_links()
        src_keys = {rect_key(fitz.Rect(link["from"])) for link in src_links}
        out_keys = {rect_key(fitz.Rect(link["from"])) for link in out_links}
        if not src_keys.issubset(out_keys):
            lost_annotations.append(page_no)

        page_wa: list[dict] = []
        seen_rects: dict[tuple[float, ...], dict] = {}
        for link in out_links:
            uri = link.get("uri", "")
            if not uri.startswith("https://wa.me/"):
                continue
            page_wa.append(link)
            wa_links += 1
            rect = fitz.Rect(link["from"])
            key = rect_key(rect)
            if key in seen_rects:
                duplicate_links.append(page_no)
            seen_rects[key] = link
            if any(rect.intersects(fitz.Rect(other["from"])) for other in page_wa[:-1]):
                overlapping_links.append(page_no)

            parsed = urlsplit(uri)
            message = parse_qs(parsed.query).get("text", [""])[0]
            if parsed.netloc != "wa.me" or parsed.path != f"/{number}":
                link_errors.append(f"page {page_no}: wrong WhatsApp number")
                continue
            if quote(message, safe="") != parsed.query.removeprefix("text="):
                link_errors.append(f"page {page_no}: message is not safely percent-encoded")
            # Codes may contain spaces (Marvel: "4500 MK III"), so parse using
            # the known brand rather than a single-token regex.
            prefix = f"Hello JIE, I am interested in {config['name']} "
            if not message.startswith(prefix) or " (" not in message:
                link_errors.append(f"page {page_no}: unexpected message text")
                continue
            code, remainder = message[len(prefix) :].split(" (", 1)
            if "), page " not in remainder:
                link_errors.append(f"page {page_no}: unexpected message text")
                continue
            _, tail = remainder.split("), page ", 1)
            page_text = tail.split(" ", 1)[0]
            expected_suffix = f" of the {config['name']} catalogue. Please share price and availability."
            if not tail.endswith(expected_suffix):
                link_errors.append(f"page {page_no}: message has wrong brand or ending")
            linked_products.add((page_no, code))
            if not page_text.isdigit() or int(page_text) != page_no:
                link_errors.append(f"page {page_no}: message says page {page_text}")
            expected = [p for p in products_by_page.get(page_no, []) if p["code"] == code]
            if not expected:
                link_errors.append(f"page {page_no}: link code {code} is not a recorded product")
        links_by_page[page_no] = page_wa
        if len(page_wa) > 250:
            over_cap_pages.append(page_no)

    result["text"] = ("PASS", "all page text identical after removing added Enquire labels") if not text_diffs else ("FAIL", f"text differs on pages {text_diffs[:20]}")
    result["images"] = ("PASS", "image counts unchanged on every page") if not image_diffs else ("FAIL", f"image counts differ on pages {image_diffs[:20]}")
    result["annotations"] = ("PASS", "all original annotations preserved") if not lost_annotations else ("FAIL", f"original annotations lost on pages {lost_annotations[:20]}")

    link_ok = not (link_errors or duplicate_links or overlapping_links or over_cap_pages)
    link_detail = f"{wa_links} WhatsApp links decoded; {len(over_cap_pages)} pages over cap"
    if link_errors:
        link_detail += "; " + "; ".join(link_errors[:8])
    if duplicate_links:
        link_detail += f"; duplicate rectangles on {duplicate_links[:10]}"
    if overlapping_links:
        link_detail += f"; overlapping rectangles on {overlapping_links[:10]}"
    result["links"] = ("PASS" if link_ok else "FAIL", link_detail)

    if config.get("linkMode") == "card":
        card_issues: list[str] = []
        expected_card_rects: set[tuple[float, ...]] = set()
        for product in products:
            card = product.get("card")
            if not card:
                card_issues.append(f"page {product['page']}: {product['code']} has no card rectangle")
                continue
            rect = fitz.Rect(card)
            code_rect = fitz.Rect(product["bbox"])
            if not rect.contains(code_rect):
                card_issues.append(f"page {product['page']}: {product['code']} code is outside its card")
            expected_card_rects.add(rect_key(rect))
            page_no = int(product["page"])
            if page_no <= output.page_count:
                actual = {
                    rect_key(fitz.Rect(link["from"]))
                    for link in output.load_page(page_no - 1).get_links()
                }
                if rect_key(rect) not in actual:
                    card_issues.append(f"page {page_no}: card link for {product['code']} is missing")
        result["card_links"] = (
            "PASS" if not card_issues else "FAIL",
            f"{len(products)} transparent card links, each containing its code"
            if not card_issues
            else "; ".join(card_issues[:8]),
        )

    # 4. Coverage of recorded code cells (button links are a separate tap target).
    product_keys = {(int(product["page"]), product["code"]) for product in products}
    linked_keys = linked_products & product_keys
    coverage = (len(linked_keys) / len(product_keys) * 100) if product_keys else 0.0
    result["coverage"] = (
        "PASS" if coverage >= 98.0 else "FAIL",
        f"{len(linked_keys)} of {len(product_keys)} recorded code cells linked = {coverage:.2f}% "
        f"({wa_links} total links including visible buttons)",
    )

    # Pages that look orderable but got no links.
    zero_link_pages: list[int] = []
    code_re = re.compile(config.get("codeRegex", r"."))
    for index in range(source.page_count):
        page_no = index + 1
        if is_page_skipped(page_no, config.get("skipPages", [])):
            continue
        text = source.load_page(index).get_text("text")
        looks_orderable = bool(re.search(r"\bcode\b", text, re.IGNORECASE)) and code_re.search(text)
        if looks_orderable and not links_by_page.get(page_no):
            zero_link_pages.append(page_no)
    result["zero_link_pages"] = (
        "PASS" if not zero_link_pages else "WARN",
        "no orderable-looking pages without links"
        if not zero_link_pages
        else f"{len(zero_link_pages)} pages with Code headers but no links: {zero_link_pages[:20]}",
    )

    # 5. Pill overlap.
    pill_overlaps: list[int] = []
    for product in products:
        if not product.get("pill"):
            continue
        page_no = int(product["page"])
        if page_no > source.page_count:
            continue
        pill = fitz.Rect(product["pill"])
        boxes = page_content_boxes(source.load_page(page_no - 1))
        if any(pill.intersects(box) for box in boxes):
            pill_overlaps.append(page_no)
    pill_count = sum(1 for product in products if product.get("pill"))
    result["pills"] = (
        "PASS" if not pill_overlaps else "FAIL",
        f"{pill_count} pills placed; overlaps on {sorted(set(pill_overlaps))[:20]}"
        if pill_overlaps
        else f"{pill_count} pills placed with no content overlap",
    )

    # 6. Precision sample and review contact sheet.
    sample = random.Random(20261118).sample(products, min(40, len(products)))
    precision_errors: list[str] = []
    cards: list[str] = []
    for product in sample:
        page_no = int(product["page"])
        code = product["code"]
        name = product["name"]
        if not code_re.fullmatch(code) or not name:
            precision_errors.append(f"page {page_no}: {code}")
        page = source.load_page(page_no - 1)
        words = page.get_text("words")
        code_words = [item for item in words if item[4].strip(".,;:()[]") == code]
        in_context = False
        if config.get("mode") == "heading":
            zones = [tuple(pair) for pair in config.get("codeXZones", [])]
            in_context = bool(name) and any(
                z0 <= float(product["bbox"][0]) < z1 for z0, z1 in zones
            )
        elif code_words:
            code_word = code_words[0]
            near_code_label = any(
                re.search(r"\bcode\b", item[4], re.IGNORECASE)
                and abs(item[1] - code_word[1]) < 60
                for item in words
            )
            column = sum(1 for item in words if abs(item[0] - code_word[0]) < 4 and re.fullmatch(config.get("codeRegex", r"."), item[4].strip(".,;:()[]") or ""))
            in_context = near_code_label or column >= 2
        if not in_context:
            precision_errors.append(f"page {page_no}: {code} lacks header/column context")

        x0, y0, x1, y1 = product["bbox"]
        clip = fitz.Rect(x0 - 80, y0 - 26, x1 + 90, y1 + 26) & page.rect
        pixmap = output.load_page(page_no - 1).get_pixmap(clip=clip, matrix=fitz.Matrix(1.6, 1.6), alpha=False)
        image = base64.b64encode(pixmap.tobytes("png")).decode("ascii")
        left = (x0 - clip.x0) / clip.width * 100
        top = (y0 - clip.y0) / clip.height * 100
        width = (x1 - x0) / clip.width * 100
        height = (y1 - y0) / clip.height * 100
        cards.append(
            f"""<article class="card">
  <div class="crop"><img src="data:image/png;base64,{image}" alt="Catalogue page {page_no} crop">
    <span class="box" style="left:{left:.2f}%;top:{top:.2f}%;width:{width:.2f}%;height:{height:.2f}%"></span>
  </div>
  <h3>{html.escape(code)}</h3>
  <p class="name">{html.escape(name)}</p>
  <p class="meta">Page {page_no} · {html.escape(product.get('confidence', ''))}</p>
  <a href="{html.escape(product['wa_message'])}">Enquiry message</a>
</article>"""
        )
    result["precision"] = (
        "PASS" if not precision_errors else "WARN",
        f"{len(sample)} links sampled; {len(precision_errors)} rule failures"
        + (f": {precision_errors[:8]}" if precision_errors else ""),
    )
    review_html = (
        "<!doctype html><html lang=\"en\"><meta charset=\"utf-8\">"
        "<title>Review links — " + html.escape(config["name"]) + "</title>"
        "<style>body{font:15px system-ui;margin:24px;background:#eef5f8;color:#111}"
        "h1{color:#74092b}.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:16px}"
        ".card{background:#fff;border:1px solid #b9c8d1;border-radius:10px;padding:12px}"
        ".crop{position:relative;overflow:hidden;border:1px solid #d5e0e6}.crop img{display:block;width:100%}"
        ".box{position:absolute;border:2px solid #e5a524;background:rgba(229,165,36,.18);pointer-events:none}"
        "h3{margin:8px 0 2px;font-size:16px}.name{margin:0 0 4px;color:#4a4f57}.meta{margin:0;color:#5e646c;font-size:12px}"
        "a{color:#74092b;word-break:break-all}</style>"
        f"<h1>{html.escape(config['name'])} — {len(sample)} link sample</h1>"
        "<p>Red/gold boxes mark the link rectangle. Check that the code and name make sense, then approve the brand.</p>"
        "<div class='grid'>" + "".join(cards) + "</div></html>"
    )
    (report_dir / "review.html").write_text(review_html, encoding="utf-8")

    # 7. Render page 1 and a middle page before and after.
    middle = source.page_count // 2
    for label, index in (("page-1", 0), ("middle", middle)):
        if index >= source.page_count:
            continue
        for kind, document in (("before", source), ("after", output)):
            pixmap = document.load_page(index).get_pixmap(matrix=fitz.Matrix(0.9, 0.9), alpha=False)
            pixmap.save(report_dir / f"{kind}-{label}.png")
    result["renders"] = ("PASS", "page 1 and middle rendered before and after into the report folder")

    # 8. PDF.js viewer with Playwright.
    sample_page = int(sample[0]["page"]) if sample else 1
    pdfjs_status, pdfjs_detail = check_pdfjs(out_pdf, sample_page)
    result["pdfjs"] = (pdfjs_status, pdfjs_detail)

    source.close()
    output.close()

    lines = [
        f"# QA report: {config['name']} ({slug})",
        "",
        f"- Source: `{mapping.pdf_path.as_posix()}`",
        f"- Output: `{out_pdf.as_posix()}`",
        "",
    ]
    for key, (status, detail) in result.items():
        lines.append(f"- **{status}** — {key.replace('_', ' ')}: {detail}")
    lines.extend(["", "## Notes", ""] + [f"- {note}" for note in notes] if notes else ["", "## Notes", "", "- None."])

    hard_failures = [key for key, (status, _) in result.items() if status == "FAIL"]
    lines.extend(
        [
            "",
            f"**Overall: {'FAIL' if hard_failures else 'PASS'}**"
            + (f" (failed checks: {', '.join(hard_failures)})" if hard_failures else ""),
            "",
            "Review the contact sheet in `review.html` before approving this brand. "
            "Automated checks cannot replace the owner's visual review.",
        ]
    )
    safe_write_text(qa_path, "\n".join(lines) + "\n")
    return not hard_failures, qa_path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="QA built catalogue PDFs.")
    ap.add_argument("brand", nargs="?", help="Optional brand slug/name filter")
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
    failed: list[str] = []
    for mapping in mappings:
        config = load_brand_config(mapping.slug)
        if config is None:
            print(f"SKIP {mapping.pdf_path.name}: no brand config")
            continue
        if config.get("skipBuild"):
            print(f"SKIP QA {mapping.pdf_path.name}: {config.get('skipReason', 'skipBuild')}")
            continue
        ok, qa_path = qa_brand(mapping, config, number)
        print(f"{'PASS' if ok else 'FAIL'} {mapping.slug}: {qa_path.as_posix()}")
        if not ok:
            failed.append(mapping.slug)

    if failed:
        print(f"\nQA failed for: {', '.join(failed)}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
