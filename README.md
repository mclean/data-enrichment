# Data Enrichment Agent

A Python CLI tool for enriching contact and company data from CSV/Excel files using OSINT methods and freemium APIs. Drop your spreadsheets in, get enriched data out -- with confidence scores, source attribution, and conflict detection on every value.

## Features

- **Auto-detects person vs company schemas** from column headers
- **Email verification** via DNS/MX lookups, SMTP RCPT TO, and Hunter.io
- **Phone validation** using the `phonenumbers` library (E.164 + human-readable formats)
- **Company website scraping** to discover contact info
- **Social profile verification** for LinkedIn, Facebook, and Instagram
- **Email pattern inference** from name + domain
- **Bio/description email extraction** from free-text fields
- **Confidence scoring (0--100)** with tiered source weighting
- **Cross-source corroboration** and automatic conflict detection
- **Duplicate detection** by email and phone number
- **Concurrent processing** with configurable thread pool
- **SQLite caching** with configurable expiry and per-enricher cache clearing
- **HTML summary reports** with enrichment statistics
- **Rate limiting** per API with token bucket algorithm

## Installation

```bash
git clone https://github.com/your-org/data-enrichment.git
cd data-enrichment
pip install -r requirements.txt
cp .env.example .env
# Edit .env with your API keys (optional -- the tool works without them)
```

**Requirements:** Python 3.11+

## Usage

```bash
python enrich.py                                    # Process all files in Unprocessed/
python enrich.py --file Unprocessed/contacts.csv    # Process a specific file
python enrich.py --min-confidence 60                # Set confidence threshold
python enrich.py --concurrency 10                   # Set concurrent workers (default 5)
python enrich.py --clear-cache                      # Clear the entire lookup cache
python enrich.py --clear-cache-type social_enricher # Clear cache for one enricher
python enrich.py --cache-path custom.db             # Use a custom cache file
python enrich.py -v                                 # Verbose/debug logging
```

## How It Works

1. Place CSV or Excel files (`.csv`, `.xlsx`, `.xls`) in the `Unprocessed/` directory.
2. Run `python enrich.py`.
3. Enriched files appear in `Enriched/` with an `_enriched` suffix.

The pipeline follows four stages:

```
Schema Detection --> Enrichment (cheap-first) --> Validation --> Output
```

Each output row includes:
- `enriched_*` columns with discovered values
- `*_confidence` scores per field
- `*_source` attribution (which enricher produced the value)
- `review_flags` for values that need human attention
- `overall_confidence` aggregate score
- `duplicate_of` if the row matches another by email or phone
- `enrichment_timestamp` in UTC

After processing, an HTML summary report is generated in the `Enriched/` directory with visual enrichment rate bars and run statistics.

## Confidence Scoring

Every enriched value carries a confidence score from 0 to 100, determined by the source tier:

| Tier | Score Range | Sources |
|------|------------|---------|
| Tier 1 | 80--100 | DNS/MX verification, SMTP RCPT TO (95), phone validation |
| Tier 2 | 60--79 | API responses (Hunter.io), LinkedIn verification |
| Tier 3 | 40--59 | Web scraping, social inference |
| Tier 4 | 20--39 | Pattern guesses |

**Cross-source corroboration** boosts confidence when multiple sources agree:
- 2 agreeing sources: **+15** to base score
- 3+ agreeing sources: **+25** to base score

**Conflicts** occur when sources return different values for the same field. Conflicting fields are capped at the lowest source score and flagged for human review.

## API Keys

All API keys are optional. Configure them in `.env`:

| Key | Service | Purpose |
|-----|---------|---------|
| `HUNTER_API_KEY` | [Hunter.io](https://hunter.io) | Email finding and verification |
| `ABSTRACT_API_KEY` | [Abstract API](https://www.abstractapi.com) | Email and phone validation |

**The system works with zero API keys** using OSINT-only methods (DNS/MX lookups, `phonenumbers` validation, web scraping, social profile checks).

## Architecture

```
enrich.py                  CLI entry point
config.py                  Configuration from environment
src/
  models.py                ContactRecord, EnrichmentResult, ConfidenceScore
  schema_detector.py       Auto-detect person vs company schema
  pipeline.py              Orchestrates enrichers with concurrent batch processing
  validator.py             Merges results, applies thresholds, flags conflicts
  dedup.py                 Duplicate detection by email and phone
  report.py                HTML summary report generator
  enrichers/
    base.py                BaseEnricher abstract class
    email_verifier.py      DNS/MX + SMTP RCPT TO + Hunter.io email verification
    phone_validator.py     phonenumbers-based phone validation (E.164 + national)
    company_enricher.py    Company website scraping for contact info
    social_enricher.py     LinkedIn, Facebook, Instagram verification
    web_scraper.py         Email pattern inference from name + domain
    bio_email_extractor.py Extract emails from bio/description text
  utils/
    cache.py               Thread-safe SQLite cache with per-type clearing
    io.py                  CSV/Excel read and write helpers
    rate_limiter.py        Token bucket rate limiting for external requests
tests/                     82 tests across 19 test files
```

The pipeline runs enrichers in **cheap-first order**: free local checks (DNS, phonenumbers) execute before API calls and web scraping. This minimizes API usage and keeps costs at zero when possible.

## No Mock Data Policy

Every value in the output is either from the original input or from live verification. There are no hard-coded fallbacks, placeholder values, or synthetic data. If an enricher cannot verify a value, the field is left empty rather than filled with a guess.

## Running Tests

```bash
pytest tests/ -v
```

## Adding New Enrichers

1. Create a new file in `src/enrichers/`.
2. Extend `BaseEnricher` and implement the required interface:

```python
from src.enrichers.base import BaseEnricher
from src.models import ContactRecord, EnrichmentResult

class MyEnricher(BaseEnricher):
    @property
    def name(self) -> str:
        return "my_enricher"

    def enrich(self, record: ContactRecord, **kwargs) -> list[EnrichmentResult]:
        # Your enrichment logic here
        return []
```

3. Register it in `src/pipeline.py` by adding it to the `self.enrichers` list in `EnrichmentPipeline.__init__`.

The `BaseEnricher` class provides built-in cache helpers (`_cache_get`, `_cache_set`, `_cache_age`) and an `is_available()` hook for conditional activation (e.g., only when an API key is configured).

## License

MIT
