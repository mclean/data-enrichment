# Round 2 Improvements Design

**Goal:** Fix review flags, improve company scraping, add export filtering and per-row enrichment summaries.

## Problem Analysis (from real data)

- 2,777/2,777 rows flagged for review — flags are useless
- Flag messages are field names, not actionable descriptions
- Company scraping rate only 23% — missing contact pages
- No way to filter output by confidence tier
- Per-row summary is just a single number

## Design

### 1. Actionable Review Flags

Replace the current system where every field below 70 triggers a flag. New flag triggers:
- **Conflicts:** Two sources disagree on the same field
- **Very low confidence:** Any field below 30
- **Missing expected data:** Schema expects a field but enrichment found nothing
- **Alt email differs from primary:** Informational flag

Flag messages are descriptive: "email conflict: 2 sources disagree", "company_phone: low confidence (45) from web scrape".

**Files:** `src/models.py` (review_flags method), `src/validator.py`

### 2. Improved Company Scraping

Expand `_find_contact_page()` with:
- Broader link text patterns (Contact, About, Get in Touch, Reach Us, etc.)
- Fallback: try common URL patterns (`/contact`, `/about`, `/contact-us`, `/about-us`) if no link found on homepage

**Files:** `src/enrichers/company_enricher.py`

### 3. Export Filtering

Add `--export-filter` CLI flag with values: `high` (>=70), `review` (has flags), `all` (default).
Add `confidence_tier` column to output: High (>=70), Medium (40-69), Low (<40).

**Files:** `enrich.py`, `src/utils/io.py`

### 4. Enrichment Summary Column

Add `enrichment_summary` column with compact notation: "email:85 phone:90 linkedin:65".
Built from the enrichments dict on each record.

**Files:** `enrich.py` (output row building)
