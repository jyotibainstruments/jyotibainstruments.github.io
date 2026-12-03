# JIE Website — © Jyotiba Instruments Enterprises

The public website of Jyotiba Instruments Enterprises (JIE), Belgaum: calibration, repairs and sales of industrial measuring instruments. A fully static Astro site hosted on **GitHub Pages** at <https://jyotibainstruments.github.io>, built to rank for calibration searches and to send every enquiry to **WhatsApp**.

## Documentation

| File | What it holds |
|---|---|
| `AGENTS.md` | Project rules: stack, design tokens, SEO, performance budgets, content integrity |
| `docs/CONTENT.md` | **Every fact that may appear on the site.** Nothing outside it is allowed |
| `docs/BRIEF.md` | Routes, page specs, design, SEO, performance budgets |
| `docs/PHASES.md` | The build order the site was constructed in |
| `docs/OPEN_QUESTIONS.md` | Questions for the owner; missing facts are omitted until answered |
| `docs/ASSETS_NEEDED.md` | Photos, logos and catalogue PDFs still to be supplied |
| `docs/SEO_CHECKLIST.md` | Launch and post-launch SEO steps |
| `docs/DECISIONS.md` | Every engineering decision and deviation, newest last |

## Requirements

- Node.js **22.23.4 or newer**

## Run locally

```bash
npm install

npm run dev        # dev server; drafted (unpublished) companies visible with PUBLIC_SHOW_DRAFTS=1
npm run preview    # serve the last production build from dist/
```

Windows tip: the TypeScript checker can need headroom on some machines. If `npm run build` runs out of memory, prefix with a larger heap:

```bash
export NODE_OPTIONS="--max-old-space-size=4096"   # (bash)
# or PowerShell: $env:NODE_OPTIONS="--max-old-space-size=4096"
```

## Quality gates

```bash
npm run check      # astro check — 0 errors, 0 warnings, 0 hints must pass
npm run build      # check + production build (the deploy gate)
npm run links      # linkinator on dist/ (skips the live origin and Google Maps links)
npm run lighthouse # Lighthouse CI on /, a service page, /products/ and /contact/ (see .lighthouserc.json)
npm run audit      # build + links + lighthouse in one go
```

Lighthouse needs a browser. On the owner's Windows machine:

```bash
CHROME_PATH="C:/Users/Vighnesh Nilajakar/AppData/Local/Chromium/Application/chrome.exe" npm run lighthouse
```

Targets (AGENTS.md): Performance 95+, Accessibility / Best Practices / SEO 100, LCP ≤ 2.0 s, CLS < 0.05. Current state: **100/100/100/100 on all four audited pages**.

## Deploy

- Push to `main` → the **"Deploy to GitHub Pages"** workflow in `.github/workflows/deploy.yml` builds and publishes automatically. Green run = live site updated.
- GitHub may also show a legacy "pages build and deployment" run failing on every push; that pipeline tries to run Jekyll over `.astro` files and is **harmless noise**. Only the *Deploy to GitHub Pages* run matters.
- Pages source is already set to *GitHub Actions* (Settings → Pages). Do not switch back to branch deployment.
- The built site is in `dist/` (with `public/.nojekyll`). Nothing to run remotely — it is a static host.

### Custom domain (if ever added)

Set `ASTRO_SITE` (canonical origin), add `public/CNAME`, redeploy, and update `docs/SEO_CHECKLIST.md` items.

## Day-to-day content editing

All page copy lives in **`src/data/*.json`** and is type-checked with Zod at build time — a wrong field, an over-long meta title/description or a broken reference **fails the build** with a readable message naming the file and field. There is no need to touch any `.astro` file for content.

| Task | File |
|---|---|
| Home page copy | `src/data/home.json` |
| Service pages (incl. FAQs) | `src/data/services.json` + `src/data/services-page.json` |
| Product page copy | `src/data/products-page.json` |
| Clients page / About / Contact | `src/data/clients-page.json`, `about-page.json`, `contact-page.json` |
| Locations hub + city pages | `src/data/locations.json` (each city `narrative` must stay ≥ 250 words) |
| Privacy / 404 | `src/data/privacy-page.json`, `not-found.json` |
| Process steps | `src/data/process.json` |

Rules that must not drift:

- **Facts only from `docs/CONTENT.md`.** If a fact is missing, omit it and add a line to `docs/OPEN_QUESTIONS.md` instead of guessing.
- Meta titles ≤ 60 characters, meta descriptions ≤ 155 characters (enforced by the schemas).
- Keep the schema-required fields intact when editing.

### Edit clients

`src/data/clients.json` — one entry per named customer, all four fields required:

```json
{
  "slug": "bagalkot-cement-factory",
  "name": "Bagalkot Cement Factory",
  "location": "Bagalkot",
  "sector": "Cement and construction",
  "featured": true,
  "city": null
}
```

- `sector` must be one of the seven sectors already used; `city` is one of `"belgaum" | "hubli" | "dharwad"` or `null` (null = shown on `/clients/` only, not the city pages).
- `featured: true` = appears in the home marquee and gets the gold tag on `/clients/`.
- Locations as printed in the company's documents; spellings follow the brochure. When the owner corrects a spelling, change it here and it propagates to every page.

## Adding or updating a brand catalogue (annotated copy)

Brand seeds live in `src/data/companies.json` (Mahr, Mitutoyo, Insize, Baker, WIKA, Marvel). Every catalogue starts `permission: "pending"` and `published: false`; only the owner may publish one. Insize and Mahr are exceptions: Insize publishes the supplied originals through `src/data/catalogues.json` (see the next section), and Mahr publishes `inbox/Catalogues/MAHR/MAHR.pdf` through its single catalogue record with `enquirePdfBuilt: false`. Neither uses the annotated-copy flow below.

1. **Put the manufacturer's PDF in `inbox/Catalogues/`.** This folder is git-ignored; originals are never edited or committed.
2. **Build the annotated copy:** `npm run catalogues:build -- <brand>` (for example `marvel`). Omit the brand to process every mapped catalogue. Output goes to `build/catalogues/<brand>/<brand>-enquire.pdf`; extracted rows and reports go to `build/catalogues/` and `reports/catalogues/`, all git-ignored.
3. **Review the QA report and contact sheet:** `npm run catalogues:qa -- <brand>`, then open `reports/catalogues/<brand>/review.html`. Check that codes, names and link boxes make sense. Automated checks cannot replace this review.
4. **Upload the PDF to Google Drive** with the **same filename**. For an update, use "Manage versions" on the existing Drive file so the link keeps working. Set "Anyone with the link: Viewer".
5. **Paste the Drive file ID** into `companies.json` as `catalogue.driveId`.
6. **Publish** only after the manufacturer has allowed the annotated copy in writing: set `catalogue.permission: "granted"` and `published: true`. A build fails if a Drive copy is embedded without `granted`, or if a company is published without both `granted` and a file ID.
7. Run `npm run catalogues:check` (also part of `npm run audit`). It prints every company's embed mode and fails on ungranted embeds or tracked catalogue data.

Notes:

- `catalogue.embed` is `drive` for a Drive-hosted catalogue shown inline, `external` for a manufacturer's website link plus WhatsApp, and `self` for a small self-hosted PDF.js file (the only mode still opened on tap). Drive catalogues render with `loading="lazy"`; Google Drive is contacted when a page with an embedded catalogue is viewed.
- The Mitutoyo copy is ~192 MB; Drive previews can fail on files that large. `npm run catalogues:build -- mitutoyo -- --split 250` writes smaller parts. Test a real embed before granting permission.
- Mahr publishes the 49-page `inbox/Catalogues/MAHR/MAHR.pdf` as supplied, so it is not annotated. The larger `Mahr-Metrology-EN-US.pdf` (676 pages) stays available for the annotation pipeline but is not published. The older official Mahr flipbook is never scraped.
- `PUBLIC_SHOW_DRAFTS=1 npm run dev` previews unpublished companies during development only.

## Product-area catalogues (Insize originals)

Insize publishes the 21 catalogues exactly as supplied, grouped into eight product areas. The data lives in `src/data/catalogues.json`, not in the per-company `catalogue` object.

- `company` must match a slug in `companies.json`. A company may have either a single `catalogue` object or grouped entries, never both.
- Each group has a `slug`, `title` and `summary`; each catalogue has a `slug`, `title`, `pages`, `permission` and `driveId`.
- `/products/insize/` lists the areas and all 21 titles; `/products/insize/<group>/` embeds that area's catalogues with `CatalogueEmbed`. Every catalogue is shown in place and lazily loaded as the visitor scrolls; there is no per-catalogue "Open catalogue" button.
- All 21 entries are `permission: "granted"` with a public Drive ID. `npm run catalogues:check` fails a published company if any entry lacks either, if a Drive ID is reused, if a company has both data sources, or if `public/Catalogues` exists.
- Source PDFs live in `inbox/Catalogues/INSIZE/` (git-ignored). Never copy them into `public/`.
- To update a catalogue, use "Manage versions" on the same Drive file so the ID stays valid, then update `pages` if the page count changed.
- These PDFs are unchanged: they contain no JIE WhatsApp links. The enquiry buttons sit on the page around the viewer.

## Change the WhatsApp number

- The number lives in **one place**: `whatsapp` inside `src/config/site.ts`. Every WhatsApp button on the site is built from it; it is never hard-coded in components. The catalogue tools read the same value, so they never retype it either.
- The pre-filled message templates live in `src/lib/whatsapp.ts` (`productEnquiry`, `serviceEnquiry`). The template inside each annotated catalogue PDF also includes the number, so changing it means rebuilding and re-uploading every annotated catalogue before the update goes live. The Insize product-area PDFs and the Mahr original are unchanged and contain no number, so they need no rebuild.
- Each button carries a `data-wa="<placement>"` attribute used by analytics.

## Analytics (optional)

The site ships no third-party script by default. Setting the environment variable `PUBLIC_GA_ID` to a GA4 Measurement ID (`G-XXXXXXX`) during build enables a self-contained gtag loader with IP anonymisation and a single `whatsapp_click` event carrying the button placement. Everything analytics-related renders only when the ID is set — matching `src/data/privacy-page.json`. Add it as a GitHub Actions secret/env or locally when testing.

## Claims and certificates

`showIsoClaim`/`showDealerStatus` remain `false`. `showNablClaim`, `showAuthorisedBrands` and `showAwards` are enabled for confirmed, verified certificates in `src/data/certificates.json` (`docs/CERTIFICATES_EXTRACTED.md`). NABL claims follow the certificate wording and accredited scope only (Belgaum laboratory and site-facility schedule; no accreditation wording on Hubli, Pune, Ahmedabad or Repairs, Sales or Spares pages; no NABL logo/symbol). "Authorised" brand claims require a confirmed, in-date certificate for the stated brand, territory and period.

**Expiry:** certificates past `validUntil` are automatically hidden at build time (Asia/Kolkata, expiry date inclusive) with a build warning; `check-certificates` warns within 60 days but does not fail on expired hidden items. A scheduled GitHub Actions rebuild runs daily at 18:35 UTC (00:05 IST) so expired items drop off without a push. **Note:** GitHub pauses scheduled workflow runs after 60 days of repository inactivity.

## When a certificate renews

1. Save the new source document in `inbox/certificates/` (original, not committed) and place the public file in `public/certificates/` with the stable descriptive name used in `src/data/certificates.json` (or update the `file` path if the name must change). Do not edit the document content.
2. Read/confirm the exact printed details and update `docs/CERTIFICATES_EXTRACTED.md` and `docs/CONTENT.md` with confirmed facts/quoted wording only.
3. Update the matching entry in `src/data/certificates.json`: `number`, `issued`, `validUntil`, `summary`, `pages`, `alt`, `disciplineScopes`/fields as applicable, and set `verified: true` only when confirmed.
4. Generate/update preview assets (PDF page 1 to AVIF/WebP; images via `astro:assets` in `src/assets/certificates/` as applicable) and set `preview` paths.
5. Commit and push (or let the next scheduled rebuild pick up an already-updated `validUntil` only if committed). Run `npm run certificates` and `NODE_OPTIONS="--max-old-space-size=4096" npm run build` (or `npm run audit`) and confirm `dist/` renders only permitted claims. Update `docs/OPEN_QUESTIONS.md`/`docs/ASSETS_NEEDED.md` if anything remains pending.

## Repository layout

```
src/pages/            one .astro file per route (plus templates for services, products, locations)
src/components/       section + UI components (scoped <style> blocks, plain CSS)
src/layouts/          BaseLayout (head, SEO, analytics) + SiteLayout (shell)
src/data/             all page copy and datasets, Zod-validated in src/lib/content.ts
src/config/site.ts    name, contacts, WhatsApp number, unconfirmed-claim flags
src/lib/              whatsapp.ts (enquiry URLs), seo.ts (JSON-LD), url.ts, content.ts, slug.ts
src/styles/           tokens.css (design tokens) + global.css (reset, buttons, focus, print)
public/               favicons, Logo/, pdfjs/ (vendored viewer), robots.txt/sitemap generated into dist
scripts/brand-assets.mjs   rebuilds optimised logo variants into src/assets/brand/
docs/                 the source-of-truth documents (see table above)
```
