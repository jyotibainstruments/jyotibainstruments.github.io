# Assets needed

The site never renders "to be supplied"-style captions. Where an image is missing, the slot is redesigned around real content (for example the home hero's quick-contact card and the neutral catalogue cover). Do not use stock-photo hotlinks or invented logos. A hero photo dropped in at `public/images/hero.(avif|webp|jpg|jpeg|png)` is picked up automatically at build time.

## Photographs (from JIE, with permission)

- [ ] Hero photograph: lab, instrument or team image, landscape, at least 2000px wide.
- [ ] Calibration lab interior, Belgaum.
- [ ] Instruments: pressure gauge, vernier/micrometer, torque wrench, temperature calibrator.
- [ ] On-site calibration visit.
- [ ] Team at work (no names required; captions will stay generic).
- [ ] Workshop / repair bench.
- [ ] Civil testing equipment (UTM/CTM or cube testing) if available.
- [ ] Medical equipment calibration (pulse oximeter, defibrillator) if available.
- [ ] One image per calibration discipline for the six service pages (mechanical, electro-technical, thermal, fluid and flow, medical, civil); optional, the pages read correctly without them.

For each image: permission to publish, a short caption, and a note on what it shows. Images will be converted to AVIF/WebP with `astro:assets`.

## Brand assets

- [x] Primary logo (supplied 2026-11-06 as `public/Logo/JIE_light.svg`, `JIE_dark.svg` plus PNGs).
- [x] Favicon set (supplied 2026-11-06 in `public/Logo/favicon/`).
- [ ] Confirmation that the favicon gauge mark is the intended icon at 16px; it differs from the full wordmark logo.

## Brand logos (with permission)

- [ ] Mahr
- [ ] Mitutoyo
- [ ] Insize
- [ ] Baker
- [ ] WIKA
- [ ] Any other brand to be listed (Markvel, Mass, Kains, Crystal, Luthra, Britool, Micro, SHRIJI, Reliable, Shimaden)

Prefer SVG; otherwise a transparent PNG at least 400px wide.

## Customer logos (with written permission)

- [ ] The featured clients named in CONTENT.md section 7.
- [ ] Any additional client logo the owner wants displayed.

Until permission and files arrive, the site shows text wordmarks.

## Catalogues

Originals belong in `inbox/Catalogues/` (git-ignored). Generated, WhatsApp-annotated copies belong in `build/catalogues/` (git-ignored) and are uploaded by the owner to Google Drive. Do not commit PDFs, reports or extracted product lists.

- [x] Insize source: `inbox/Catalogues/108B.pdf` (identified from page text).
- [x] Mitutoyo source: `inbox/Catalogues/D-BOOK_2024E.pdf` (identified from page text).
- [x] Marvel source: `inbox/Catalogues/Marvel Products Catalog.pdf` — identity confirmed by the owner 2026-11-18; 13-page annotated copy built and ready for Drive upload.
- [x] Mahr source: `inbox/Catalogues/Mahr-Metrology-EN-US.pdf` (676-page PDF product catalog; the online flipbook is not scraped).
- [ ] Manufacturer's written permission to host an annotated copy for each brand to be published.
- [ ] Google Drive file ID and "Anyone with the link: Viewer" sharing for each approved copy.
- [ ] Owner review of `reports/catalogues/<brand>/review.html` before granting permission.
- [ ] Confirm the WhatsApp number before upload; it is baked into every PDF link and a change means rebuilding and re-uploading.
- [ ] Optional first-page posters only if a small PDF is self-hosted with `embed: "self"` (not needed for Drive).

## Certificates and recognition

Confirmed certificates/recognition are published (see `docs/CERTIFICATES_EXTRACTED.md`, `src/data/certificates.json`). Originals remain in `inbox/certificates/` (gitignored, not committed). Public PDFs are in `public/certificates/` (descriptive names); JPEG recognitions are in `src/assets/certificates/` via `astro:assets`.

- [ ] **Upright scan of the Mahr certificate:** `public/certificates/jie-mahr-authorization-certificate.pdf` is a photograph of the framed certificate turned 90 degrees; no lossless rotation tool was available, so it is published as-is (neutral cover shown). Replace with an upright scan/PDF when available.
- [ ] **Mahr reference number:** confirm `MMIPL/DIS/ALY2026/27SE` (sideways in photo, not published).
- [ ] **PDF page-1 previews:** generate page-1 previews for PDF certificates as AVIF/WebP when a rasterization path is available (Playwright/Chromium viewer capture was not executed in this environment); `preview` is currently `null`.
- [ ] **Renewals for 2027:** supply renewed Mahr and Insize authorization certificates before 31 Dec 2026 (auto-hidden after expiry, Asia/Kolkata inclusive; daily scheduled rebuild configured).
- [ ] On renewal/replacement: supply the new document, confirm details, update data/validity, and replace files as described in `README.md`.

## Other

- [ ] Privacy policy wording, if analytics is enabled.
- [ ] Product photographs for the four highlighted products, if available.
