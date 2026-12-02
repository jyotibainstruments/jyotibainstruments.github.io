#!/usr/bin/env node
/**
 * Catalogue data and repository-safety checks.
 * Run by `npm run catalogues:check` and as part of `npm run audit`.
 */
import { existsSync, readFileSync, statSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('..', import.meta.url));
const companies = JSON.parse(readFileSync(`${root}/src/data/companies.json`, 'utf8'));
const collections = JSON.parse(readFileSync(`${root}/src/data/catalogues.json`, 'utf8'));

let failures = 0;
let warnings = 0;

const fail = (message) => {
  failures += 1;
  console.log(`FAIL  ${message}`);
};
const warn = (message) => {
  warnings += 1;
  console.log(`WARN  ${message}`);
};

function trackedFiles(...patterns) {
  try {
    return execFileSync('git', ['ls-files', '-z', '--', ...patterns], {
      cwd: root,
      encoding: 'utf8',
    })
      .split('\0')
      .filter(Boolean);
  } catch (error) {
    warn(`could not query git tracking: ${error.message}`);
    return [];
  }
}

const companyBySlug = new Map(companies.map((company) => [company.slug, company]));
const collectionByCompany = new Map();

console.log('Company catalogue modes:');
for (const company of companies) {
  const cat = company.catalogue;
  const collection = collections.find((item) => item.company === company.slug);

  if (collection) {
    if (collectionByCompany.has(company.slug)) {
      fail(`${company.slug}: duplicate catalogue set`);
    }
    collectionByCompany.set(company.slug, collection);
  }

  if (cat) {
    const permission = cat.permission || 'pending';
    const embed = cat.embed || 'external';
    const driveId = cat.driveId ?? null;
    const officialUrl = cat.officialUrl ?? null;
    const localPdf = embed === 'self' && company.pdf ? `${root}/public${company.pdf}` : null;
    const hasLocalPdf = localPdf ? existsSync(localPdf) : false;
    const embeddable = permission === 'granted' && (!!driveId || hasLocalPdf) && embed !== 'external';

    console.log(
      `  ${company.slug.padEnd(10)} embed=${embed.padEnd(8)} permission=${permission.padEnd(8)} ` +
        `drive=${driveId ? 'yes' : 'no'} official=${officialUrl ? 'yes' : 'no'} published=${company.published ? 'yes' : 'no'}`,
    );

    if (driveId && permission !== 'granted') {
      fail(`${company.slug}: driveId present while permission is "${permission}"`);
    }
    if (embed === 'drive' && permission === 'granted' && !driveId) {
      fail(`${company.slug}: Drive embed requires a driveId once permission is granted`);
    }
    if (embed === 'self' && !company.pdf) {
      fail(`${company.slug}: embed "self" requires a company.pdf path`);
    }
    if (embed === 'self' && company.pdf && !hasLocalPdf) {
      warn(`${company.slug}: local PDF ${company.pdf} is not present`);
    }
    if (company.published && !embeddable) {
      fail(`${company.slug}: published but not embeddable (needs granted permission plus Drive ID or local PDF)`);
    }
    if (embeddable && !company.published) {
      warn(`${company.slug}: embeddable but not published`);
    }
    if (permission === 'granted' && embed === 'drive' && !cat.enquirePdfBuilt) {
      warn(`${company.slug}: permission granted but enquirePdfBuilt is false — was the annotated copy uploaded?`);
    }
    if (embed === 'external' && !officialUrl) {
      warn(`${company.slug}: external catalogue mode has no officialUrl; only the WhatsApp enquiry will show`);
    }

    if (hasLocalPdf) {
      const bytes = statSync(localPdf).size;
      if (bytes > 90_000_000) fail(`${company.slug}: local PDF is ${bytes} bytes (over 90 MB)`);
      else if (bytes > 25_000_000) warn(`${company.slug}: local PDF is ${bytes} bytes (over 25 MB)`);
    }
  } else if (collection) {
    const entries = collection.groups.flatMap((group) => group.catalogues);
    const granted = entries.filter((entry) => entry.permission === 'granted' && entry.driveId).length;
    console.log(
      `  ${company.slug.padEnd(10)} groups=${collection.groups.length} catalogues=${entries.length} ` +
        `granted=${granted} published=${company.published ? 'yes' : 'no'}`,
    );
  } else {
    console.log(`  ${company.slug.padEnd(10)} no catalogue record`);
    if (company.published) fail(`${company.slug}: published without a catalogue or product groups`);
  }

  if (cat && collection) {
    fail(`${company.slug}: has both a single catalogue and product groups; keep one source of truth`);
  }
}

console.log('\nProduct groups:');
const seenDriveIds = new Map();

for (const collection of collections) {
  const company = companyBySlug.get(collection.company);
  if (!company) {
    fail(`${collection.company}: catalogue set has no matching company record`);
  }

  const catalogueSlugs = new Set();
  for (const group of collection.groups) {
    const pages = group.catalogues.reduce((total, entry) => total + (entry.pages || 0), 0);
    const publishable = group.catalogues.every(
      (entry) => entry.permission === 'granted' && Boolean(entry.driveId),
    );
    console.log(
      `  ${`${collection.company}/${group.slug}`.padEnd(52)} catalogues=${String(group.catalogues.length).padEnd(2)} ` +
        `pages=${String(pages).padEnd(4)} publishable=${publishable ? 'yes' : 'no'}`,
    );

    if (company?.published && !publishable) {
      fail(`${collection.company}/${group.slug}: published company has a catalogue without permission and a Drive ID`);
    }

    for (const entry of group.catalogues) {
      const label = `${collection.company}/${group.slug}/${entry.slug}`;
      if (catalogueSlugs.has(entry.slug)) {
        fail(`${label}: duplicate catalogue slug`);
      }
      catalogueSlugs.add(entry.slug);

      if (entry.permission !== 'granted' && entry.driveId) {
        fail(`${label}: driveId present while permission is "${entry.permission}"`);
      }
      if (entry.permission === 'granted' && !entry.driveId) {
        fail(`${label}: granted catalogue has no Drive file ID`);
      }
      if (!Number.isInteger(entry.pages) || entry.pages < 1) {
        fail(`${label}: page count must be a positive integer`);
      }
      if (entry.driveId) {
        const existing = seenDriveIds.get(entry.driveId);
        if (existing) fail(`${label}: Drive file ID already used by ${existing}`);
        seenDriveIds.set(entry.driveId, label);
      }
    }
  }
}

if (existsSync(`${root}/public/Catalogues`)) {
  fail('raw catalogues found under public/Catalogues; keep source PDFs in inbox/Catalogues and embed from Drive');
}

const generated = trackedFiles('inbox', 'build', 'reports');
if (generated.length) {
  fail('tracked files found under inbox/build/reports:');
  for (const file of generated) console.log(`      ${file}`);
}

for (const file of trackedFiles('*.pdf', '**/*.pdf')) {
  const path = `${root}/${file}`;
  if (!existsSync(path)) continue;
  const bytes = statSync(path).size;
  if (bytes > 50_000_000) {
    fail(`PDF over 50 MB is tracked by git: ${file} (${bytes} bytes)`);
  }
}

console.log(
  `\n${companies.length} company record(s), ${collections.length} grouped catalogue set(s), ` +
    `${seenDriveIds.size} Drive file(s): ${failures} failure(s), ${warnings} warning(s).`,
);
process.exitCode = failures === 0 ? 0 : 1;
