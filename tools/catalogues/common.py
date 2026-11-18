from __future__ import annotations

import csv
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parents[2]
INBOX_DIR = ROOT / "inbox" / "Catalogues"
REPORTS_DIR = ROOT / "reports" / "catalogues"
BUILD_DIR = ROOT / "build" / "catalogues"
COMPANIES_JSON = ROOT / "src" / "data" / "companies.json"
SITE_TS = ROOT / "src" / "config" / "site.ts"
BRANDS_DIR = Path(__file__).resolve().parent / "brands"
FORBIDDEN_PREFIXES = [
    (ROOT / "public").resolve(),
    (ROOT / "src").resolve(),
    (ROOT / "docs").resolve(),
]

# Known filename hints -> company slug/name.
FILENAME_HINTS = {
    "marvel": ("marvel", "Marvel"),
    "mitutoyo": ("mitutoyo", "Mitutoyo"),
    "d-book": ("mitutoyo", "Mitutoyo"),
    "insize": ("insize", "Insize"),
    "108b": ("insize", "Insize"),
    "mahr": ("mahr", "Mahr"),
    "baker": ("baker", "Baker"),
    "wika": ("wika", "WIKA"),
}

BRAND_NAMES = {
    "insize": "Insize",
    "mitutoyo": "Mitutoyo",
    "mahr": "Mahr",
    "baker": "Baker",
    "wika": "WIKA",
    "marvel": "Marvel",
}


@dataclass
class BrandMapping:
    slug: str
    name: str
    pdf_path: Path
    source: str  # filename|text|ambiguous
    note: str = ""


def ensure_safe_output(path: Path) -> Path:
    resolved = path.resolve()
    for prefix in FORBIDDEN_PREFIXES:
        try:
            resolved.relative_to(prefix)
        except ValueError:
            continue
        raise SystemExit(
            f"Refusing to write under forbidden path: {resolved} (under {prefix})"
        )
    return resolved


def safe_mkdir(path: Path) -> Path:
    ensure_safe_output(path)
    path.mkdir(parents=True, exist_ok=True)
    return path


def safe_write_text(path: Path, text: str, encoding: str = "utf-8") -> None:
    ensure_safe_output(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding=encoding, newline="\n")


def safe_write_json(path: Path, value: object) -> None:
    safe_write_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def safe_write_csv(path: Path, rows: Iterable[dict], fieldnames: list[str]) -> None:
    ensure_safe_output(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def load_companies() -> list[dict]:
    if not COMPANIES_JSON.exists():
        return []
    return json.loads(COMPANIES_JSON.read_text(encoding="utf-8"))


def company_for_slug(slug: str) -> dict | None:
    for company in load_companies():
        if company.get("slug") == slug:
            return company
    return None


def company_name_for_slug(slug: str) -> str | None:
    company = company_for_slug(slug)
    return company.get("name") if company else None


def normalize_slug(value: str) -> str:
    value = value.lower().strip()
    value = re.sub(r"[^a-z0-9]+", "-", value)
    value = re.sub(r"-+", "-", value).strip("-")
    return value


def detect_brand_from_text(text: str) -> tuple[str, str] | None:
    """Return the brand mentioned most often in the sampled text.

    Catalogue covers often carry only a catalogue number, so callers should
    pass the text of the first 20-30 pages rather than page 1 alone.
    """
    t = text.lower()
    checks = [
        ("mitutoyo", "Mitutoyo"),
        ("insize", "Insize"),
        ("mahr", "Mahr"),
        ("baker", "Baker"),
        ("wika", "WIKA"),
        ("marvel", "Marvel"),
    ]
    counts = [(t.count(needle), slug, name) for slug, name in checks if t.count(needle)]
    if not counts:
        return None
    counts.sort(reverse=True)
    best_count, slug, name = counts[0]
    # A single passing mention is not enough to map a 500-page catalogue.
    if best_count < 2:
        return None
    return slug, name


def map_catalogue(pdf_path: Path, sample_text: str = "") -> BrandMapping:
    name_lower = pdf_path.stem.lower()
    for hint, (slug, name) in FILENAME_HINTS.items():
        if hint in name_lower:
            return BrandMapping(slug=slug, name=name, pdf_path=pdf_path, source="filename")

    detected = detect_brand_from_text(sample_text)
    if detected:
        slug, name = detected
        return BrandMapping(slug=slug, name=name, pdf_path=pdf_path, source="text")

    return BrandMapping(
        slug=normalize_slug(pdf_path.stem),
        name=pdf_path.stem,
        pdf_path=pdf_path,
        source="ambiguous",
        note="Could not confidently map brand from filename or sampled page text.",
    )


def list_catalogue_pdfs() -> list[Path]:
    if not INBOX_DIR.exists():
        return []
    return sorted([p for p in INBOX_DIR.iterdir() if p.suffix.lower() == ".pdf"])


def filter_by_brand_arg(mappings: list[BrandMapping], brand_arg: str | None) -> list[BrandMapping]:
    if not brand_arg:
        return mappings
    needle = brand_arg.lower().strip()
    filtered = [m for m in mappings if m.slug == needle or needle in m.name.lower()]
    return filtered


def load_brand_config(slug: str) -> dict | None:
    path = BRANDS_DIR / f"{slug}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def parse_whatsapp_number() -> str:
    """Read the WhatsApp number from site.ts; never duplicate it in the tools."""
    text = SITE_TS.read_text(encoding="utf-8")
    match = re.search(r"whatsapp\s*:\s*['\"]([0-9]+)['\"]", text)
    if not match:
        raise SystemExit(f"Could not read site.whatsapp from {SITE_TS}")
    return match.group(1)


def is_page_skipped(page_number: int, skip_ranges: list[list[int]]) -> bool:
    for start, end in skip_ranges:
        if int(start) <= page_number <= int(end):
            return True
    return False


def format_bytes(size: int) -> str:
    return f"{size:,} bytes ({size / 1_000_000:.2f} MB)"
