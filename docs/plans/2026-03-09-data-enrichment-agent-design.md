# Data Enrichment Agent — System Design

**Date:** 2026-03-09
**Status:** Approved

## Purpose

A Python CLI tool that reads CSV/Excel contact and company lists from `Unprocessed/`, enriches each row with verified data from OSINT sources and freemium APIs, and outputs enriched files to `Enriched/`. Designed for CRM-quality data with strict verification — no mock or hard-coded data anywhere in the system.

## Input Data Profiles

The system handles two distinct input types, auto-detected by schema:

**Person-centric** (e.g., MedTechIntel sales contacts):
- Fields: name, email, phone, company, title, LinkedIn, bio, territories, specialties
- Enrichment focus: email verification, phone validation, LinkedIn confirmation, missing field discovery

**Company-centric** (e.g., Houzz providers):
- Fields: company name, phone, address, website, social links, categories, ratings
- Enrichment focus: finding decision-maker contacts, verifying phone/website, company intelligence

## Architecture

```
data-enrichment/
├── .env                          # API keys (gitignored)
├── .env.example                  # Template showing required keys (no values)
├── .gitignore
├── requirements.txt
├── enrich.py                     # CLI entry point
├── config.py                     # Settings, API key loading
├── Unprocessed/                  # Input files (gitignored)
├── Enriched/                     # Output files (gitignored)
├── src/
│   ├── __init__.py
│   ├── schema_detector.py        # Auto-detect input columns & type
│   ├── pipeline.py               # Orchestrates enrichment flow
│   ├── models.py                 # Contact/Company data models
│   ├── validator.py              # Cross-source validation & confidence scoring
│   ├── enrichers/
│   │   ├── __init__.py
│   │   ├── base.py               # Abstract enricher interface
│   │   ├── email_verifier.py     # DNS/MX + SMTP check + Hunter.io
│   │   ├── phone_validator.py    # Format validation + carrier lookup
│   │   ├── company_enricher.py   # Company info from web/APIs
│   │   ├── social_enricher.py    # LinkedIn/social profile verification
│   │   └── web_scraper.py        # Website scraping for contact info
│   └── utils/
│       ├── __init__.py
│       ├── rate_limiter.py       # Token bucket rate limiter per API
│       ├── cache.py              # SQLite cache with timestamps
│       └── io.py                 # CSV/Excel read/write
```

## Data Flow

```
Unprocessed/*.csv
       │
       ▼
Schema Detector (classify columns, map to canonical model)
       │
       ▼
Enrichment Pipeline (per row, ordered cheap→expensive)
       │
       ├── DNS/MX email check (Tier 1, deterministic)
       ├── Phone format validation via phonenumbers (Tier 1)
       ├── Hunter.io email finder/verifier (Tier 2, if API key present)
       ├── Clearbit company lookup (Tier 2, if API key present)
       ├── LinkedIn URL verification (Tier 2)
       ├── Company website scraping (Tier 3)
       └── Email pattern inference (Tier 4, lowest confidence)
       │
       ▼
Validator (cross-source corroboration, confidence scoring)
       │
       ▼
Enriched/*.csv (original columns + enriched columns + metadata)
```

## Confidence Scoring System

Every enriched field receives a confidence score (0–100) based on three factors.

### Source Reliability Tiers

| Tier | Score Range | Sources |
|------|-------------|---------|
| 1    | 80–100      | DNS/MX verification, SMTP handshake, phonenumbers carrier validation |
| 2    | 60–79       | Hunter.io, Clearbit, LinkedIn profile match with corroboration |
| 3    | 40–59       | Web-scraped data from company sites, social media inference |
| 4    | 20–39       | Pattern-based guesses (e.g., firstname.lastname@domain.com) |

### Cross-Source Corroboration

- Single source: base tier score
- Two agreeing sources: +15 points
- Three+ agreeing sources: +25 points
- Conflicting sources: score drops to lower tier, flagged for review

### Recency & Freshness

- Live verification: full score
- Cached data: -5 points per week of cache age (configurable)
- Cache stores timestamps; stale lookups re-verified on subsequent runs

### Output Thresholds

| Confidence | Behavior |
|------------|----------|
| 70–100     | Written to enriched columns, high confidence |
| 40–69      | Written but flagged in `review_flags` column |
| 0–39       | Excluded from enriched output, logged for transparency |

Per-row `overall_confidence` is the weighted average across all enriched fields.

## Enriched Output Columns

All original columns are preserved. Added columns:

- `enriched_email`, `email_confidence`, `email_source`
- `enriched_phone`, `phone_valid`, `phone_carrier`
- `company_website`, `company_size`, `company_industry`
- `linkedin_verified`, `social_profiles_found`
- `review_flags` (semicolon-delimited list of fields needing human review)
- `enrichment_timestamp`, `overall_confidence`

## Optimization Strategy

- **Cache-first:** Every lookup checks SQLite cache before network calls
- **Batch by domain:** Group rows by email domain for shared DNS/MX and email pattern detection
- **Cheap-first pipeline:** Fast deterministic checks run before slow/expensive API calls; skip expensive checks when cheap ones already yield high confidence
- **Async I/O:** Configurable concurrency for network-bound operations
- **Resume capability:** Processed-row tracking so interrupted runs pick up where they left off

## No Mock / No Hard-Coded Data Policy

- No sample CSVs with fake contacts in the repo
- No hard-coded fallback values for any enriched fields
- No stub responses in enrichers — missing API key or unavailable service returns `None` with a logged reason
- Test fixtures use RFC 2606 reserved domains (`example.com`) only, never real contact data
- `Unprocessed/` and `Enriched/` directories are gitignored
- `.env.example` contains key names only, no values

Every value in enriched output is either from the original input or from a live, verified lookup.

## Security (Public Repo)

- `.gitignore` excludes `.env`, `Unprocessed/`, `Enriched/`, `cache.db`, `__pycache__/`, `*.pyc`
- `.env.example` documents required API keys without values
- No credentials hardcoded anywhere
- Real contact data never committed

## Technology Stack

- **Python 3.10+**
- **pandas** — DataFrame operations, CSV/Excel I/O
- **openpyxl** — Excel file support
- **dnspython** — MX record lookups
- **phonenumbers** — Phone format validation and carrier lookup
- **requests** + **BeautifulSoup4** — Web scraping
- **aiohttp** — Async HTTP for concurrent lookups
- **python-dotenv** — Environment variable loading
- **sqlite3** (stdlib) — Caching layer

## Freemium APIs (user provides keys)

- **Hunter.io** — Email finder and verifier (50 free requests/month)
- **Clearbit** (or alternative)** — Company enrichment
- **Abstract API** — Email and phone validation
- All optional — system degrades gracefully without any API keys, using only OSINT methods

## CLI Usage

```bash
# Process all files in Unprocessed/
python enrich.py

# Process a specific file
python enrich.py --file Unprocessed/houzz_dallas_providers.csv

# Set minimum confidence threshold
python enrich.py --min-confidence 60

# Clear cache and re-enrich
python enrich.py --clear-cache
```

## Run Summary

After each run, the CLI prints:
- Total rows processed
- Enrichment rate per field (% of rows where new data was found)
- Average confidence score
- Count of rows flagged for review
- Processing time and cache hit rate
