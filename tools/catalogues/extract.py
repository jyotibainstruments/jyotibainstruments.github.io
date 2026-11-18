from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable
from urllib.parse import quote

try:
    import pymupdf as fitz
except Exception:  # pragma: no cover
    import fitz  # legacy name


# Words that are labels, not part of a product name.
_NAME_STOPWORDS = {
    "CODE",
    "NO.",
    "NO",
    "PC",
    "PCS",
    "SET",
    "SETS",
    "MM",
    "KG",
    "N",
    "V",
    "W",
    "HZ",
    "A",
    "X",
    "*",
    "·",
}

_ROW_REJECT_STARTS = (
    "and ",
    "or ",
    "for ",
    "with ",
    "the ",
    "to ",
    "of ",
    "in ",
    "on ",
    "is ",
    "are ",
    "code ",
    "continued ",
)

_HEADING_REJECT = {
    "specification",
    "specifications",
    "contents",
    "product index",
    "code no. index",
    "continued from previous page",
    "standard delivery",
    "optional accessory",
    "optional accessories",
    "dimensions",
    "application",
}


@dataclass
class Product:
    brand: str
    code: str
    name: str
    page: int
    bbox: tuple[float, float, float, float]
    confidence: str
    wa_message: str
    pill: tuple[float, float, float, float] | None = None
    card: tuple[float, float, float, float] | None = None
    note: str = ""

    def to_dict(self) -> dict:
        return {
            "brand": self.brand,
            "code": self.code,
            "name": self.name,
            "page": self.page,
            "bbox": [round(value, 2) for value in self.bbox],
            "confidence": self.confidence,
            "wa_message": self.wa_message,
            "pill": [round(value, 2) for value in self.pill] if self.pill else None,
            "card": [round(value, 2) for value in self.card] if self.card else None,
            "note": self.note,
        }


@dataclass
class Line:
    y: float
    words: list[tuple] = field(default_factory=list)

    @property
    def text(self) -> str:
        return " ".join(word[4] for word in sorted(self.words, key=lambda item: item[0]))

    @property
    def x0(self) -> float:
        return min(word[0] for word in self.words)

    @property
    def x1(self) -> float:
        return max(word[2] for word in self.words)

    @property
    def y0(self) -> float:
        return min(word[1] for word in self.words)

    @property
    def y1(self) -> float:
        return max(word[3] for word in self.words)


def group_lines(words: Iterable[tuple], tolerance: float = 2.2) -> list[Line]:
    lines: list[Line] = []
    for word in sorted(words, key=lambda item: (item[1], item[0])):
        if not lines or abs(word[1] - lines[-1].y) > tolerance:
            lines.append(Line(y=word[1], words=[word]))
        else:
            lines[-1].words.append(word)
    return lines


def is_code_token(token: str, config: dict) -> bool:
    token = token.strip(".,;:()[]")
    if not token:
        return False
    if not re.fullmatch(config["codeRegex"], token):
        return False
    if not re.search(r"\d", token):
        return False
    if token in set(config.get("excludeTokens", [])):
        return False
    prefix = token.split("-")[0]
    if prefix in set(config.get("prefixBlocklist", [])):
        return False
    if re.fullmatch(r"20\d{2}-20\d{2}", token):
        return False
    # Numeric-only codes in the Insize catalogue use a four-digit prefix.
    # Three-digit pairs are page references, dimensions or year fragments.
    if re.fullmatch(r"\d{3}-\d{3}(?:-\d{2})?", token) and config["slug"] == "insize":
        return False
    return True


def _alpha_words(text: str) -> list[str]:
    return re.findall(r"[A-Za-z]{2,}", text)


def clean_name(text: str, max_length: int = 80) -> str:
    text = re.sub(r"\s+", " ", text).strip(" :|-–—,;")
    text = re.sub(r"\s+CODE\s+[A-Z0-9-]+.*$", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^CODE\s+[A-Z0-9-]+\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^\d+\s+", "", text)
    if len(text) > max_length:
        cut = text[:max_length].rsplit(" ", 1)[0].rstrip(" ,;:-")
        text = cut
    return text.strip()


def _span_heading_candidates(page: fitz.Page, max_y: float) -> list[tuple[float, str]]:
    candidates: list[tuple[float, str]] = []
    try:
        blocks = page.get_text("dict")["blocks"]
    except Exception:
        return candidates
    for block in blocks:
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                text = (span.get("text") or "").strip()
                if not text or span.get("size", 0) < 11.5:
                    continue
                if span["bbox"][1] >= max_y:
                    continue
                if len(_alpha_words(text)) < 2 and not text.startswith("("):
                    continue
                if re.fullmatch(r"[\d.\-–—/]+", text):
                    continue
                if text.lower().strip() in _HEADING_REJECT:
                    continue
                if re.search(r"mitutoyo reserves the right", text, re.IGNORECASE):
                    continue
                candidates.append((float(span["bbox"][1]), text))
    candidates.sort(key=lambda item: item[0])
    return candidates


def _subtitle_below(page: fitz.Page, title_y: float) -> str | None:
    """Return a small descriptive line just under a large product title."""
    try:
        blocks = page.get_text("dict")["blocks"]
    except Exception:
        return None
    options: list[tuple[float, str]] = []
    for block in blocks:
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                text = (span.get("text") or "").strip()
                size = span.get("size", 0)
                y = span["bbox"][1]
                if not text or size < 9.5 or size > 11.5:
                    continue
                if y < title_y + 8 or y > title_y + 30:
                    continue
                if len(_alpha_words(text)) < 2:
                    continue
                if text.lower() in _HEADING_REJECT or text.isupper():
                    continue
                options.append((y, text))
    if not options:
        return None
    options.sort()
    return options[0][1]


def page_heading(page: fitz.Page, config: dict, header_y: float | None = None) -> str | None:
    max_y = header_y if header_y is not None else page.rect.height
    candidates = _span_heading_candidates(page, max_y)
    if not candidates:
        return None

    if config.get("mode") == "table":
        # Mitutoyo: the top line is the section name ("Micrometer"), the next
        # size-12 line is the product family. Prefer the second when present.
        idx = 1 if len(candidates) >= 2 else 0
        text = candidates[idx][1]
        # Append a following SERIES line when it belongs to the same heading.
        for y, following in candidates[idx + 1 : idx + 2]:
            if y - candidates[idx][0] < 22 and following.upper().startswith("SERIES"):
                text = f"{text} {following}"
        if config.get("headingIncludeSubtitle"):
            subtitle = _subtitle_below(page, candidates[idx][0])
            if subtitle and subtitle.lower() not in text.lower():
                text = f"{text} {subtitle}"
        return clean_name(text)

    text = candidates[0][1]
    # Join a wrapped subtitle such as "(ADVANCED TYPE)" or a second uppercase line.
    for y, following in candidates[1:3]:
        if y - candidates[0][0] > 22:
            break
        if re.search(r"\bCODE\b", following, re.IGNORECASE):
            break
        if following.startswith("(") or (following.isupper() and len(following) < 60):
            text = f"{text} {following}"
            break
        break
    return clean_name(text)


def _row_name(word: tuple, line: Line, config: dict) -> str | None:
    cy = (word[1] + word[3]) / 2
    row_words = [
        item
        for item in line.words
        if item[2] <= word[0] - 1 and abs((item[1] + item[3]) / 2 - cy) < 5
    ]
    row_words.sort(key=lambda item: item[0])
    if not row_words:
        return None

    # Split into contiguous runs; use the run closest to the code.
    runs: list[list[tuple]] = []
    current: list[tuple] = []
    for item in row_words:
        if current and item[0] - current[-1][2] > 18:
            runs.append(current)
            current = []
        current.append(item)
    if current:
        runs.append(current)
    run = runs[-1]

    tokens: list[str] = []
    for item in run:
        token = item[4].strip(".,;:()[]*")
        if not token:
            continue
        if is_code_token(token, config):
            continue
        if token.upper() in _NAME_STOPWORDS:
            continue
        if not re.search(r"[A-Za-z]", token):
            continue
        if re.fullmatch(r"[\d.~\-–—±×%Øµ/]+[A-Za-z]{0,3}", token):
            continue
        tokens.append(token)

    text = clean_name(" ".join(tokens))
    words = _alpha_words(text)
    if len(words) < 2 or len(text) > 90:
        return None
    if text.lower().startswith(_ROW_REJECT_STARTS):
        return None
    if re.search(r"\b(specification|code)\b", text, re.IGNORECASE):
        return None
    if not text[0].isalnum():
        return None
    # Reject model-number columns such as "ID50 ID65" with no descriptive word.
    if not any(token.islower() for token in text.split()):
        return None
    return text


def _code_label_present(line: Line) -> bool:
    return bool(re.search(r"\bcode\b", line.text, re.IGNORECASE))


def _column_counts(words: list[tuple]) -> dict[int, int]:
    counts: dict[int, int] = {}
    for word in words:
        key = int(round(word[0] / 2.0))
        counts[key] = counts.get(key, 0) + 1
    return counts


def make_message(brand: str, code: str, name: str, page: int) -> str:
    return (
        f"Hello JIE, I am interested in {brand} {code} ({name}), "
        f"page {page} of the {brand} catalogue. Please share price and availability."
    )


def make_uri(number: str, message: str) -> str:
    return f"https://wa.me/{number}?text={quote(message, safe='')}"


def extract_insize(doc: fitz.Document, config: dict, number: str) -> tuple[list[Product], dict]:
    products: list[Product] = []
    stats = {"no_name": 0, "over_cap": 0, "candidates": 0, "skipped_pages": 0}
    previous_heading: str | None = None

    for page_index in range(doc.page_count):
        page_number = page_index + 1
        if page_number_skipped(page_number, config):
            stats["skipped_pages"] += 1
            continue
        page = doc.load_page(page_index)
        words = page.get_text("words")
        lines = group_lines(words)
        heading = page_heading(page, config)
        if heading:
            previous_heading = heading
        heading = previous_heading

        candidates: list[tuple[str, tuple, Line]] = []
        for line in lines:
            for word in line.words:
                token = word[4].strip(".,;:()[]")
                if is_code_token(token, config):
                    candidates.append((token, word, line))
        stats["candidates"] += len(candidates)
        if not candidates:
            continue

        column_counts = _column_counts([item[1] for item in candidates])
        line_code_counts: dict[int, int] = {}
        for _, _, line in candidates:
            key = id(line)
            line_code_counts[key] = line_code_counts.get(key, 0) + 1

        kept: list[tuple[str, tuple, Line, str]] = []
        seen_codes: set[str] = set()
        for token, word, line in candidates:
            if token in seen_codes:
                continue
            strong = _code_label_present(line)
            column = column_counts.get(int(round(word[0] / 2.0)), 0)
            row_count = line_code_counts.get(id(line), 0)
            if not (strong or column >= 2 or row_count >= 3):
                continue
            seen_codes.add(token)
            confidence = "high" if strong or column >= 3 else "medium"
            kept.append((token, word, line, confidence))

        if len(kept) > int(config.get("maxLinksPerPage", 250)):
            stats["over_cap"] += len(kept) - int(config.get("maxLinksPerPage", 250))
            kept = kept[: int(config.get("maxLinksPerPage", 250))]

        for token, word, line, confidence in kept:
            name = _row_name(word, line, config) or heading
            if not name:
                stats["no_name"] += 1
                continue
            product = Product(
                brand=config["name"],
                code=token,
                name=name,
                page=page_number,
                bbox=(word[0], word[1], word[2], word[3]),
                confidence=confidence,
                wa_message=make_message(config["name"], token, name, page_number),
            )
            products.append(product)

    return products, stats


def page_number_skipped(page_number: int, config: dict) -> bool:
    for start, end in config.get("skipPages", []):
        if int(start) <= page_number <= int(end):
            return True
    return False


def _table_headers(line: Line, config: dict) -> list[dict]:
    """Find each 'Code No.' / 'Order no.' label on a line."""
    words = sorted(line.words, key=lambda item: item[0])
    prefix = "order" if "order" in config.get("headerPattern", "").lower() else "code"
    headers: list[dict] = []
    index = 0
    while index < len(words):
        token = words[index][4].strip(".,;:()[]").lower()
        if not token.startswith(prefix):
            index += 1
            continue
        x0 = words[index][0]
        x1 = words[index][2]
        # The next short token is usually "No.", "no." or "no.*1".
        if index + 1 < len(words):
            next_token = words[index + 1][4].strip(".,;:()[]").lower()
            if next_token.startswith("no"):
                x1 = words[index + 1][2]
                index += 1
        headers.append({"y": line.y, "x0": x0, "x1": x1})
        index += 1
    return headers


def extract_mitutoyo(doc: fitz.Document, config: dict, number: str) -> tuple[list[Product], dict]:
    products: list[Product] = []
    stats = {"no_name": 0, "over_cap": 0, "candidates": 0, "skipped_pages": 0, "no_heading": 0}
    code_re = re.compile(config["codeRegex"])
    header_re = re.compile(config.get("headerPattern", r"Code\s+No\."), re.IGNORECASE)
    previous_heading: str | None = None

    for page_index in range(doc.page_count):
        page_number = page_index + 1
        if page_number_skipped(page_number, config):
            stats["skipped_pages"] += 1
            continue
        page = doc.load_page(page_index)
        words = page.get_text("words")
        lines = group_lines(words)

        header_groups: list[dict] = []
        for line in lines:
            if header_re.search(line.text):
                header_groups.extend(_table_headers(line, config))
        if not header_groups:
            continue

        heading = page_heading(page, config, header_y=min(h["y"] for h in header_groups))
        if not heading:
            stats["no_heading"] += 1
            heading = previous_heading
        else:
            previous_heading = heading
        if not heading:
            stats["no_name"] += 1
            continue

        # Split side-by-side headers at midpoints; a lone header owns the page.
        same_y = sorted({round(h["y"], 1) for h in header_groups})
        bounds: dict[float, list[float]] = {}
        for y in same_y:
            xs = sorted(h["x0"] for h in header_groups if round(h["y"], 1) == y)
            bounds[y] = [xs[0] - 120.0] + [(xs[i] + xs[i + 1]) / 2 for i in range(len(xs) - 1)] + [page.rect.width + 30]

        kept: list[tuple[str, tuple]] = []
        seen_codes: set[str] = set()
        for header in sorted(header_groups, key=lambda h: (h["y"], h["x0"])):
            y_key = round(header["y"], 1)
            same_line_bounds = bounds[y_key]
            # Find this header's index among same-y headers.
            same_y_headers = sorted([h for h in header_groups if round(h["y"], 1) == y_key], key=lambda h: h["x0"])
            h_index = same_y_headers.index(header)
            x_min = same_line_bounds[h_index]
            x_max = same_line_bounds[h_index + 1]
            y_min = header["y"] - 5
            following = [h["y"] for h in header_groups if h["y"] > header["y"] + 5]
            y_max = min(following) - 2 if following else page.rect.height

            for line in lines:
                if line.y0 < y_min or line.y0 > y_max:
                    continue
                for word in sorted(line.words, key=lambda item: item[0]):
                    # On the header line itself, only take words to the right
                    # of the label. This catches "Code No. 516-607".
                    if abs(line.y - header["y"]) < 3 and word[0] <= header["x1"]:
                        continue
                    if word[0] < x_min or word[0] > x_max:
                        continue
                    token = word[4].strip(".,;:()[]")
                    if not code_re.fullmatch(token):
                        continue
                    if token in seen_codes:
                        continue
                    seen_codes.add(token)
                    kept.append((token, word))

        stats["candidates"] += len(kept)
        if len(kept) > int(config.get("maxLinksPerPage", 250)):
            stats["over_cap"] += len(kept) - int(config.get("maxLinksPerPage", 250))
            kept = kept[: int(config.get("maxLinksPerPage", 250))]

        for token, word in kept:
            product = Product(
                brand=config["name"],
                code=token,
                name=heading,
                page=page_number,
                bbox=(word[0], word[1], word[2], word[3]),
                confidence="high",
                wa_message=make_message(config["name"], token, heading, page_number),
            )
            products.append(product)

    return products, stats


_MARVEL_STANDARDS = re.compile(
    r"\b(ASTM|ISO|UNI|EN|USEPA|AISI|RS232|RS422|USB|IP65|CFR|MCERTS|TUV)\b",
    re.IGNORECASE,
)
_MARVEL_PROSE = re.compile(
    r"\b(is|are|was|were|used|uses|with|this|it|its|can|be|has|have|available|provides|"
    r"allows|designed|from|which|that|display|readings|includes|both)\b",
    re.IGNORECASE,
)
_MARVEL_CODE_START = re.compile(r"^(with|for|and|the)\b", re.IGNORECASE)
_MARVEL_CODE_PROSE = re.compile(
    r"\b(audio|field|sensors|using|up|from|with|and|the|range|analysers|monitoring)\b",
    re.IGNORECASE,
)


def _marvel_name_ok(text: str) -> bool:
    text = text.strip()
    if len(_alpha_words(text)) < 2 or len(text) > 80:
        return False
    if text.endswith(".") or re.search(r"\d", text):
        return False
    if _MARVEL_PROSE.search(text) or _MARVEL_STANDARDS.search(text):
        return False
    return True


def extract_heading_codes(doc: fitz.Document, config: dict, number: str) -> tuple[list[Product], dict]:
    """Marvel: model numbers are inline headings in two columns, not table cells."""
    products: list[Product] = []
    stats = {"no_name": 0, "over_cap": 0, "candidates": 0, "skipped_pages": 0}
    code_re = re.compile(config["codeRegex"])
    code_zones = [tuple(pair) for pair in config["codeXZones"]]
    name_zones = [tuple(pair) for pair in config["nameXZones"]]
    standards = _MARVEL_STANDARDS

    for page_index in range(doc.page_count):
        page_number = page_index + 1
        if page_number_skipped(page_number, config):
            stats["skipped_pages"] += 1
            continue
        page = doc.load_page(page_index)
        lines = group_lines(page.get_text("words"), tolerance=1.5)

        names: dict[int, list[tuple[float, str]]] = {index: [] for index in range(len(code_zones))}
        for line in lines:
            for index, (_, name_x1) in enumerate(name_zones):
                name_x0 = name_zones[index][0]
                words = [
                    word
                    for word in line.words
                    if name_x0 <= word[0] < name_x1 and re.search(r"[A-Za-z]{2,}", word[4])
                ]
                text = clean_name(" ".join(word[4] for word in words))
                if _marvel_name_ok(text):
                    names[index].append((line.y, text))

        kept: list[tuple[str, tuple, Line, str, str, int]] = []
        seen_codes: set[str] = set()
        for line in lines:
            for index, (x0, x1) in enumerate(code_zones):
                zone_words = [word for word in line.words if x0 <= word[0] < x1]
                if not zone_words:
                    continue
                zone_words.sort(key=lambda word: word[0])
                code = ""
                for word in zone_words:
                    token = word[4]
                    if code and (token.startswith("-") or token.startswith("/")):
                        code += token
                    else:
                        code = f"{code} {token}".strip()
                code = code.strip(" .,;:")
                if not code or not code_re.fullmatch(code):
                    continue
                if (
                    not re.search(r"\d", code)
                    or standards.search(code)
                    or _MARVEL_CODE_START.search(code)
                    or _MARVEL_CODE_PROSE.search(code)
                ):
                    continue
                if re.fullmatch(r"\d{1,2}", code):
                    continue
                if code in seen_codes:
                    continue
                preceding = [item for item in names[index] if item[0] <= line.y + 2]
                if not preceding:
                    stats["no_name"] += 1
                    continue
                name = preceding[-1][1]
                confidence = "high" if abs(preceding[-1][0] - line.y) <= 4 else "medium"
                bbox = (
                    min(word[0] for word in zone_words),
                    min(word[1] for word in zone_words),
                    max(word[2] for word in zone_words),
                    max(word[3] for word in zone_words),
                )
                seen_codes.add(code)
                kept.append((code, bbox, line, name, confidence, index))

        stats["candidates"] += len(kept)
        if len(kept) > int(config.get("maxLinksPerPage", 250)):
            stats["over_cap"] += len(kept) - int(config.get("maxLinksPerPage", 250))
            kept = kept[: int(config.get("maxLinksPerPage", 250))]

        cards: dict[int, tuple[float, float, float, float]] = {}
        if config.get("linkMode") == "card":
            card_xzones = [tuple(pair) for pair in config.get("cardXZones", [])]
            bottom = float(config.get("cardBottomY", 795))
            for zone_index in sorted({item[5] for item in kept}):
                starts = sorted({round(item[2].y, 1) for item in kept if item[5] == zone_index})
                for position, start in enumerate(starts):
                    y0 = max(8.0, start - 6)
                    next_start = starts[position + 1] if position + 1 < len(starts) else bottom
                    y1 = min(bottom, max(y0 + 16, next_start - 6))
                    x0, x1 = card_xzones[zone_index] if zone_index < len(card_xzones) else (20.0, page.rect.width - 4)
                    cards[zone_index] = (x0, y0, x1, y1)
                    # Store per-start rectangles so products sharing a heading
                    # band use the same card.
                    cards[(zone_index, start)] = (x0, y0, x1, y1)

        for code, bbox, line, name, confidence, zone_index in kept:
            card = None
            if config.get("linkMode") == "card":
                card = cards.get((zone_index, round(line.y, 1))) or cards.get(zone_index)
            products.append(
                Product(
                    brand=config["name"],
                    code=code,
                    name=name,
                    page=page_number,
                    bbox=bbox,
                    confidence=confidence,
                    wa_message=make_message(config["name"], code, name, page_number),
                    card=card,
                )
            )

    return products, stats


def extract(doc: fitz.Document, config: dict, number: str) -> tuple[list[Product], dict]:
    if config.get("mode") == "table":
        return extract_mitutoyo(doc, config, number)
    if config.get("mode") == "heading":
        return extract_heading_codes(doc, config, number)
    return extract_insize(doc, config, number)
