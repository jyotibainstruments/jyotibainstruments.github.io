# Catalogue tools (dev only)

These scripts profile the manufacturer PDFs in `inbox/Catalogues/`, build WhatsApp-annotated copies and run a quality gate. They run **outside** the Astro build and CI. Python 3 + PyMuPDF is used because the catalogues run to 576 pages / 190 MB.

## Rules

- Originals stay in `inbox/Catalogues/` (git-ignored). Never modify them.
- All generated output goes to `build/catalogues/` and `reports/catalogues/` (git-ignored).
- Tools refuse to write PDFs, CSVs or product data under `public/`, `src/` or `docs/`.
- `git ls-files inbox build reports` must print nothing.
- Insize and Mahr are exceptions to the annotation flow. Insize's 21 catalogues are published unchanged from Drive, grouped in `src/data/catalogues.json`; Mahr's 49-page `MAHR/MAHR.pdf` is published unchanged through its single `companies.json` catalogue record. Neither has links added inside the PDFs. Those originals live in `inbox/Catalogues/INSIZE/` and `inbox/Catalogues/MAHR/`. Never copy them under `public/`; `npm run catalogues:check` fails if `public/Catalogues` exists.
- Extracted product lists derive from copyrighted catalogues: never publish them and never generate HTML product pages from them.
- The only PDF changes are URI link annotations over product codes and small crimson "Enquire" pills where there is free space. No re-typing, recolouring, cropping, redaction, recompression or removal of branding.
- No invented data. Names and codes come only from page text. No prices.
- Visible **Enquire now** buttons are ~76×20 pt crimson with a gold edge and bold white base-14 text. Each button is its own link annotation; the underlying code cell keeps its link too. Buttons are placed only where they do not overlap catalogue content, other buttons or link rectangles.
- For catalogues with a `linkMode: "card"` config (Marvel), the button is a **transparent link over the whole product card** instead: title, code, description and image are all tappable, so every product gets a button even where there is no free space for a visible pill. Card rectangles are read from the brochure's drawn header/description/image boxes, not estimated from heading gaps. Cards without a printed model number use the card title; three Marvel model cells that contradict their card are withheld (see `brands/marvel.json`). The code-level link is replaced, not duplicated, to keep link rectangles non-overlapping.

## Setup (Windows)

```powershell
py -3 -m venv tools/catalogues/.venv
tools/catalogues/.venv/Scripts/python.exe -m pip install --upgrade pip pymupdf playwright
```

Playwright is used only by `qa.py` to verify the vendored PDF.js viewer with the local Chromium install. Set `CHROME_PATH` if Chromium is elsewhere. It is not an npm dependency.

## Usage

```bash
npm run catalogues:profile              # profile every catalogue (or -- mahr)
npm run catalogues:build -- insize      # build the annotated copy
npm run catalogues:build -- mitutoyo -- --split 250
npm run catalogues:qa -- insize         # print pass/fail and write review.html
npm run catalogues:check                # site data and repository-safety checks
```

An omitted brand argument processes every mapped catalogue. Brand configs live in `brands/<brand>.json`.

## Outputs

- `reports/catalogues/<brand>/profile.md` — file size, pages, text ratio, fonts, links, sample pages with word positions.
- `build/catalogues/<brand>/products.json` / `.csv` — local-only extracted codes, names, page numbers and boxes.
- `build/catalogues/<brand>/<brand>-enquire.pdf` — annotated copy to upload to Drive.
- `reports/catalogues/<brand>/build.md` — counts, sizes, pills, warnings.
- `reports/catalogues/<brand>/qa.md` — every quality gate as pass/fail.
- `reports/catalogues/<brand>/review.html` — 40-link contact sheet for owner review.
- `reports/catalogues/<brand>/{before,after}-{page-1,middle}.png` — visual regression evidence.

## Brand mapping

- `108B.pdf` → Insize (cover page text and INSIZE copyright); included in every build.
- `D-BOOK_2024E.pdf` → Mitutoyo (Mitutoyo accreditation lists and legal notice).
- `Mahr-Metrology-EN-US.pdf` → Mahr (676-page PDF product catalog; `Order no.` tables). Page 2 is image-only and skipped.
- `Marvel Products Catalog.pdf` → Marvel (owner confirmed 2026-11-18 that "Markvel" was a typo). Card-grid extraction via `brands/marvel.json`; 105 cards (82 with a model number, 23 title-only, 3 mismatched model cells withheld).
- `inbox/Catalogues/INSIZE/*.pdf` → the 21 catalogue originals behind `src/data/catalogues.json`. They are embedded as supplied and are not annotated, so the build/profile steps do not apply to them.
- `inbox/Catalogues/MAHR/MAHR.pdf` → the 49-page Mahr catalogue published as supplied at `/products/mahr/`; not annotated. `Mahr-Metrology-EN-US.pdf` is the separate 676-page annotation source and is not published.
