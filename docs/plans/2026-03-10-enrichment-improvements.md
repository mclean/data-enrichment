# Enrichment Improvements Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Fix broken LinkedIn verification, add batch DNS optimization, async concurrency, bio email extraction, phone formatting, email verifier for company schema, rate limiter wiring, and proper cache cleanup.

**Architecture:** Targeted modifications to existing enrichers and pipeline. LinkedIn switches from HEAD-request verification to format+DNS validation. Email verifier gains domain-level MX caching. Pipeline gains async support. Bio text gets regex-scanned for emails.

**Tech Stack:** Existing stack + `asyncio`/`aiohttp` (already in requirements.txt)

---

### Task 1: Fix LinkedIn Verification (Stop Using HEAD Requests)

**Files:**
- Modify: `src/enrichers/social_enricher.py`
- Modify: `tests/test_social_enricher.py`

LinkedIn blocks HEAD requests from bots (returns 999). The current approach caches every URL as "unreachable" (confidence 35) which gets filtered out. Fix: validate URL format + verify linkedin.com DNS resolves (it always does, but confirms network) + accept well-formed URLs at Tier 2 confidence without HTTP verification.

**Step 1: Write the failing test**

Add to `tests/test_social_enricher.py`:

```python
def test_enrich_linkedin_produces_result():
    """LinkedIn URLs with valid format should get Tier 2 confidence."""
    e = SocialEnricher(config=Config.from_env(), cache=None)
    record = ContactRecord(
        original_data={"LinkedIn": "https://www.linkedin.com/in/johndoe/"},
        row_index=0,
    )
    results = e.enrich(record)
    assert len(results) >= 1
    li = [r for r in results if r.field == "linkedin_verified"][0]
    assert li.final_confidence() >= 60

def test_enrich_linkedin_invalid_format_low_confidence():
    """LinkedIn URLs with bad format should get low confidence."""
    e = SocialEnricher(config=Config.from_env(), cache=None)
    record = ContactRecord(
        original_data={"LinkedIn": "https://linkedin.com/not-a-profile"},
        row_index=0,
    )
    results = e.enrich(record)
    if results:
        li = [r for r in results if r.field == "linkedin_verified"]
        if li:
            assert li[0].final_confidence() < 40
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_social_enricher.py::test_enrich_linkedin_produces_result -v`
Expected: FAIL (confidence < 60 because HEAD check returns unreachable)

**Step 3: Rewrite `enrich` method for LinkedIn**

Replace the LinkedIn block in `social_enricher.py`. Remove `_check_url_reachable` for LinkedIn. Instead:
- Valid LinkedIn format → confidence 65, Tier 2, source "linkedin_format_valid"
- Invalid format → confidence 20, Tier 4, source "linkedin_invalid_format"
- Keep `_check_url_reachable` for Facebook/Instagram (those still work)

```python
# Replace LinkedIn section in enrich() method:
        linkedin = record.original_data.get(linkedin_column, "").strip()
        if linkedin:
            cached = self._cache_get(f"linkedin:{linkedin}")
            if cached is not None:
                r = EnrichmentResult(field="linkedin_verified", value=cached.get("normalized", linkedin))
                cache_age = self._cache_age(f"linkedin:{linkedin}")
                penalty = int((cache_age or 0) / 7) * 5
                score = max(0, cached.get("confidence", 0) - penalty)
                r.add_score(ConfidenceScore(value=score, tier=SourceTier(cached.get("tier", 2)), source="cache"))
                results.append(r)
            else:
                normalized = self._normalize_url(linkedin)
                r = EnrichmentResult(field="linkedin_verified", value=normalized)
                if self._is_valid_linkedin_url(normalized):
                    # LinkedIn blocks bot HEAD requests (999 status).
                    # Accept well-formed LinkedIn URLs at Tier 2 confidence.
                    r.add_score(ConfidenceScore(value=65, tier=SourceTier.TIER_2, source="linkedin_format_valid"))
                    self._cache_set(f"linkedin:{linkedin}", {"normalized": normalized, "confidence": 65, "tier": 2, "reachable": True})
                else:
                    r.add_score(ConfidenceScore(value=20, tier=SourceTier.TIER_4, source="linkedin_invalid_format"))
                    self._cache_set(f"linkedin:{linkedin}", {"normalized": normalized, "confidence": 20, "tier": 4, "reachable": False})
                results.append(r)
```

**Step 4: Run tests**

Run: `pytest tests/test_social_enricher.py -v`
Expected: All tests PASS (including new ones)

**Step 5: Commit**

```bash
git add src/enrichers/social_enricher.py tests/test_social_enricher.py
git commit -m "fix: LinkedIn verification uses format validation instead of blocked HEAD requests"
```

---

### Task 2: Batch DNS Lookups by Domain

**Files:**
- Modify: `src/enrichers/email_verifier.py`
- Modify: `tests/test_email_verifier.py`

Currently each row does its own MX lookup even if 500 rows share `@gmail.com`. Add a domain-level MX cache (in-memory dict) that persists across rows within a pipeline run.

**Step 1: Write the failing test**

Add to `tests/test_email_verifier.py`:

```python
def test_domain_mx_cache_avoids_duplicate_lookups():
    """Two emails with same domain should only trigger one DNS lookup."""
    config = Config.from_env()
    verifier = EmailVerifier(config=config, cache=None)
    # First call populates domain cache
    verifier._check_mx_cached("gmail.com")
    # Second call should return from domain cache without DNS
    result = verifier._check_mx_cached("gmail.com")
    assert result is True
    assert "gmail.com" in verifier._domain_mx_cache
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_email_verifier.py::test_domain_mx_cache_avoids_duplicate_lookups -v`
Expected: FAIL — `_check_mx_cached` doesn't exist

**Step 3: Add domain MX cache to EmailVerifier**

Add `_domain_mx_cache: dict[str, bool]` in `__init__` override, add `_check_mx_cached` method, update `enrich` to use it instead of `_check_mx`.

In `email_verifier.py`, add after the class definition line:

```python
    def __init__(self, config, cache=None):
        super().__init__(config, cache)
        self._domain_mx_cache: dict[str, bool] = {}

    def _check_mx_cached(self, domain: str) -> bool:
        if domain in self._domain_mx_cache:
            return self._domain_mx_cache[domain]
        result = self._check_mx(domain)
        self._domain_mx_cache[domain] = result
        return result
```

Then in `enrich()`, replace `self._check_mx(domain)` with `self._check_mx_cached(domain)`.

**Step 4: Run tests**

Run: `pytest tests/test_email_verifier.py -v`
Expected: All tests PASS

**Step 5: Commit**

```bash
git add src/enrichers/email_verifier.py tests/test_email_verifier.py
git commit -m "perf: in-memory domain MX cache to avoid duplicate DNS lookups"
```

---

### Task 3: Preserve Human-Readable Phone Format

**Files:**
- Modify: `src/enrichers/phone_validator.py`
- Modify: `tests/test_phone_validator.py`

Currently outputs only E.164 (`+18656944477`). Add a national format column alongside.

**Step 1: Write the failing test**

Add to `tests/test_phone_validator.py`:

```python
def test_enrich_includes_formatted_phone():
    """Enrichment should include both E164 and human-readable format."""
    v = PhoneValidator(config=Config.from_env(), cache=None)
    record = ContactRecord(original_data={"Phone": "(972) 786-5849"}, row_index=0)
    results = v.enrich(record, phone_column="Phone")
    assert len(results) == 1
    phone_result = results[0]
    # Should have a phone_formatted enrichment too
    # Check the main result has e164 value
    assert phone_result.value.startswith("+")
```

And a new test for the formatted result:

```python
def test_validate_phone_includes_national_format():
    v = PhoneValidator(config=Config.from_env(), cache=None)
    result = v._validate_phone("(972) 786-5849")
    assert "national" in result
    assert "972" in result["national"]
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_phone_validator.py::test_validate_phone_includes_national_format -v`
Expected: FAIL — key "national" not in result

**Step 3: Add national format to _validate_phone**

In `phone_validator.py`, add after the `formatted = ...` line:

```python
            national = phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.NATIONAL)
```

And add `"national": national` to the return dict.

Then in `enrich()`, after creating the `EnrichmentResult` for a valid phone, also create a `phone_formatted` enrichment:

```python
        # After the main phone result, add readable format
        if validation["valid"] and validation.get("national"):
            fmt_result = EnrichmentResult(field="phone_formatted", value=validation["national"])
            fmt_result.add_score(ConfidenceScore(
                value=confidence, tier=SourceTier.TIER_1, source="phonenumbers_national"
            ))
            results.append(fmt_result)
```

Return `results` (list) instead of `[result]`.

**Step 4: Run tests**

Run: `pytest tests/test_phone_validator.py -v`
Expected: All tests PASS

**Step 5: Commit**

```bash
git add src/enrichers/phone_validator.py tests/test_phone_validator.py
git commit -m "feat: preserve human-readable phone format alongside E.164"
```

---

### Task 4: Add Email Verifier to Company Schema

**Files:**
- Modify: `src/pipeline.py:35`
- Modify: `tests/test_pipeline.py`

Company schema currently excludes `email_verifier`. Add it so companies with email fields get verification.

**Step 1: Write the failing test**

Add to `tests/test_pipeline.py`:

```python
def test_pipeline_company_schema_includes_email_verifier():
    config = Config.from_env()
    pipeline = EnrichmentPipeline(config)
    enricher_names = pipeline.get_enricher_names_for_schema(SchemaType.COMPANY)
    assert "email_verifier" in enricher_names
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_pipeline.py::test_pipeline_company_schema_includes_email_verifier -v`
Expected: FAIL

**Step 3: Add email_verifier to company enrichers**

In `src/pipeline.py`, line 35, change:

```python
        company_enrichers = {"phone_validator", "company_enricher", "social_enricher"}
```

to:

```python
        company_enrichers = {"email_verifier", "phone_validator", "company_enricher", "social_enricher"}
```

**Step 4: Run tests**

Run: `pytest tests/test_pipeline.py -v`
Expected: All tests PASS

**Step 5: Commit**

```bash
git add src/pipeline.py tests/test_pipeline.py
git commit -m "feat: add email verifier to company schema enrichment"
```

---

### Task 5: Extract Emails from Bio/Description Text

**Files:**
- Create: `src/enrichers/bio_email_extractor.py`
- Create: `tests/test_bio_email_extractor.py`
- Modify: `src/pipeline.py` (add to enricher list and person enrichers set)
- Modify: `src/enrichers/__init__.py`

The MedTech bios contain phrases like "Alternative email: john.riley@mercurymedicalgroup.com". Extract these.

**Step 1: Write the failing test**

```python
# tests/test_bio_email_extractor.py
from src.enrichers.bio_email_extractor import BioEmailExtractor
from src.models import ContactRecord, SourceTier
from config import Config

def test_bio_extractor_name():
    e = BioEmailExtractor(config=Config.from_env(), cache=None)
    assert e.name == "bio_email_extractor"

def test_extracts_email_from_bio():
    e = BioEmailExtractor(config=Config.from_env(), cache=None)
    record = ContactRecord(
        original_data={
            "Bio": "Contact me. Alternative email: john.riley@mercurymedicalgroup.com",
            "Email": "johntriley@me.com",
        },
        row_index=0,
    )
    results = e.enrich(record, bio_column="Bio", email_column="Email")
    assert len(results) == 1
    assert results[0].value == "john.riley@mercurymedicalgroup.com"
    assert results[0].field == "alt_email"

def test_skips_if_bio_email_matches_primary():
    e = BioEmailExtractor(config=Config.from_env(), cache=None)
    record = ContactRecord(
        original_data={
            "Bio": "Reach me at johntriley@me.com for details.",
            "Email": "johntriley@me.com",
        },
        row_index=0,
    )
    results = e.enrich(record, bio_column="Bio", email_column="Email")
    assert len(results) == 0

def test_no_result_for_empty_bio():
    e = BioEmailExtractor(config=Config.from_env(), cache=None)
    record = ContactRecord(original_data={"Bio": "", "Email": "x@y.com"}, row_index=0)
    results = e.enrich(record, bio_column="Bio", email_column="Email")
    assert len(results) == 0
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_bio_email_extractor.py -v`
Expected: FAIL — import error

**Step 3: Implement bio email extractor**

```python
# src/enrichers/bio_email_extractor.py
import re
from src.enrichers.base import BaseEnricher
from src.models import ContactRecord, EnrichmentResult, ConfidenceScore, SourceTier

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")

class BioEmailExtractor(BaseEnricher):
    @property
    def name(self) -> str:
        return "bio_email_extractor"

    def enrich(self, record: ContactRecord,
               bio_column: str = "Bio",
               email_column: str = "Email") -> list[EnrichmentResult]:
        bio = record.original_data.get(bio_column, "").strip()
        if not bio:
            return []

        primary_email = record.original_data.get(email_column, "").strip().lower()
        found_emails = EMAIL_RE.findall(bio)

        for email in found_emails:
            if email.lower() == primary_email:
                continue
            # Filter out obvious non-emails
            if email.lower().endswith((".png", ".jpg", ".gif", ".svg", ".css", ".js")):
                continue
            result = EnrichmentResult(field="alt_email", value=email)
            result.add_score(ConfidenceScore(
                value=55, tier=SourceTier.TIER_3, source="bio_text_extraction",
            ))
            return [result]  # Return first alt email found

        return []
```

**Step 4: Register in pipeline**

In `src/pipeline.py`, add import:
```python
from src.enrichers.bio_email_extractor import BioEmailExtractor
```

Add to enricher list (after WebScraperEnricher):
```python
            BioEmailExtractor(config=config, cache=self.cache),
```

Add `"bio_email_extractor"` to the `person_enrichers` set.

In `_build_enricher_kwargs`, add:
```python
        elif enricher.name == "bio_email_extractor":
            if "bio" in fm:
                kwargs["bio_column"] = fm["bio"]
            if "email" in fm:
                kwargs["email_column"] = fm["email"]
```

In `src/enrichers/__init__.py`, add the import and export.

**Step 5: Run tests**

Run: `pytest tests/test_bio_email_extractor.py tests/test_pipeline.py -v`
Expected: All tests PASS

**Step 6: Commit**

```bash
git add src/enrichers/bio_email_extractor.py tests/test_bio_email_extractor.py src/pipeline.py src/enrichers/__init__.py
git commit -m "feat: extract alternative emails from bio/description text"
```

---

### Task 6: Wire Rate Limiter into Enrichers

**Files:**
- Modify: `src/enrichers/base.py`
- Modify: `src/enrichers/email_verifier.py`
- Modify: `src/enrichers/company_enricher.py`
- Modify: `src/enrichers/social_enricher.py`
- Modify: `src/pipeline.py`

The `RateLimiter` class exists but isn't used. Wire it into enrichers that make HTTP requests.

**Step 1: Add rate limiter to BaseEnricher**

In `src/enrichers/base.py`, add import and parameter:

```python
from src.utils.rate_limiter import RateLimiter
```

Update `__init__`:
```python
    def __init__(self, config, cache=None, rate_limiter: RateLimiter | None = None):
        self.config = config
        self.cache = cache
        self.rate_limiter = rate_limiter
        self.logger = logging.getLogger(self.__class__.__name__)
```

Add helper:
```python
    def _rate_limit(self) -> None:
        if self.rate_limiter is not None:
            self.rate_limiter.wait_and_acquire()
```

**Step 2: Call `_rate_limit()` before HTTP requests**

In `email_verifier.py` `_check_hunter()`: add `self._rate_limit()` before `requests.get(...)`.

In `company_enricher.py` `_fetch_page()`: add `self._rate_limit()` before `requests.get(...)`.

In `social_enricher.py` `_check_url_reachable()`: add `self._rate_limit()` before `requests.head(...)`.

**Step 3: Create rate limiters in pipeline**

In `src/pipeline.py`, add import:
```python
from src.utils.rate_limiter import RateLimiter
```

In `__init__`, create rate limiters and pass to enrichers:

```python
        http_limiter = RateLimiter(max_calls=10, period_seconds=1.0)
        hunter_limiter = RateLimiter(max_calls=5, period_seconds=1.0)

        self.enrichers: list[BaseEnricher] = [
            EmailVerifier(config=config, cache=self.cache, rate_limiter=hunter_limiter),
            PhoneValidator(config=config, cache=self.cache),
            SocialEnricher(config=config, cache=self.cache, rate_limiter=http_limiter),
            CompanyEnricher(config=config, cache=self.cache, rate_limiter=http_limiter),
            WebScraperEnricher(config=config, cache=self.cache),
            BioEmailExtractor(config=config, cache=self.cache),
        ]
```

**Step 4: Run tests**

Run: `pytest tests/ -v`
Expected: All tests PASS (rate_limiter=None is default, backwards compatible)

**Step 5: Commit**

```bash
git add src/enrichers/base.py src/enrichers/email_verifier.py src/enrichers/company_enricher.py src/enrichers/social_enricher.py src/pipeline.py
git commit -m "feat: wire rate limiter into HTTP-making enrichers"
```

---

### Task 7: Close Cache Properly

**Files:**
- Modify: `src/pipeline.py`
- Modify: `enrich.py`

The pipeline creates a `LookupCache` but never closes it. Add cleanup.

**Step 1: Add close method to pipeline**

In `src/pipeline.py`, add:
```python
    def close(self) -> None:
        self.cache.close()
```

**Step 2: Call close in enrich.py**

In `enrich.py` `process_file()`, after `write_enriched_file(...)`, add:
```python
    pipeline.close()
```

Or better, restructure to use the pipeline as a context manager. Simpler: just call `pipeline.close()` before returning stats.

**Step 3: Run tests**

Run: `pytest tests/ -v`
Expected: All pass

**Step 4: Commit**

```bash
git add src/pipeline.py enrich.py
git commit -m "fix: properly close SQLite cache connection after processing"
```

---

### Task 8: Add Progress Bar with tqdm

**Files:**
- Modify: `requirements.txt` (add `tqdm>=4.66.0`)
- Modify: `enrich.py`

**Step 1: Add tqdm to requirements**

Add line to `requirements.txt`:
```
tqdm>=4.66.0
```

Run: `pip install tqdm`

**Step 2: Replace manual progress logging with tqdm**

In `enrich.py`, add import:
```python
from tqdm import tqdm
```

Replace the `for idx, row in df.iterrows():` loop with:
```python
    for idx, row in tqdm(df.iterrows(), total=total_rows, desc=f"Enriching {os.path.basename(input_path)}", unit="rows"):
```

Remove the manual `if (int(idx) + 1) % 50 == 0:` progress log.

**Step 3: Run manually to verify**

Run: `python enrich.py --file Unprocessed/houzz_dallas_providers.csv`
Expected: Progress bar shows

**Step 4: Commit**

```bash
git add requirements.txt enrich.py
git commit -m "feat: add tqdm progress bar for enrichment processing"
```

---

### Task 9: Integration Test for Improvements

**Files:**
- Modify: `tests/test_integration.py`

**Step 1: Add integration tests for new features**

```python
def test_person_schema_enriches_linkedin():
    """Verify LinkedIn URLs now produce enrichment results."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        input_path = os.path.join(tmpdir, "test_linkedin.csv")
        enriched_dir = os.path.join(tmpdir, "Enriched")
        os.makedirs(enriched_dir)

        df = pd.DataFrame({
            "First Name": ["John"],
            "Last Name": ["Smith"],
            "Email": ["test@gmail.com"],
            "Office Phone": ["(314) 616-2497"],
            "LinkedIn": ["https://www.linkedin.com/in/john-smith-abc123/"],
        })
        df.to_csv(input_path, index=False)

        config = Config.from_env()
        config.min_confidence = 0
        cache_path = os.path.join(tmpdir, "cache.db")

        stats = process_file(input_path, enriched_dir, config, cache_path)
        result = pd.read_csv(stats["output_file"])

        assert "enriched_linkedin_verified" in result.columns
        assert result.iloc[0]["enriched_linkedin_verified"] != ""
        assert pd.notna(result.iloc[0]["enriched_linkedin_verified"])

def test_person_schema_extracts_bio_email():
    """Verify alt emails are extracted from bio text."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        input_path = os.path.join(tmpdir, "test_bio.csv")
        enriched_dir = os.path.join(tmpdir, "Enriched")
        os.makedirs(enriched_dir)

        df = pd.DataFrame({
            "First Name": ["John"],
            "Last Name": ["Riley"],
            "Email": ["johntriley@me.com"],
            "Bio": ["Alternative email: john.riley@mercurymedicalgroup.com"],
        })
        df.to_csv(input_path, index=False)

        config = Config.from_env()
        config.min_confidence = 0
        cache_path = os.path.join(tmpdir, "cache.db")

        stats = process_file(input_path, enriched_dir, config, cache_path)
        result = pd.read_csv(stats["output_file"])

        assert "enriched_alt_email" in result.columns
        assert "mercurymedicalgroup.com" in str(result.iloc[0]["enriched_alt_email"])

def test_phone_enrichment_includes_formatted():
    """Verify phone enrichment includes human-readable format."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        input_path = os.path.join(tmpdir, "test_phone.csv")
        enriched_dir = os.path.join(tmpdir, "Enriched")
        os.makedirs(enriched_dir)

        df = pd.DataFrame({
            "First Name": ["John"],
            "Last Name": ["Smith"],
            "Email": ["test@gmail.com"],
            "Phone": ["(972) 786-5849"],
        })
        df.to_csv(input_path, index=False)

        config = Config.from_env()
        config.min_confidence = 0
        cache_path = os.path.join(tmpdir, "cache.db")

        stats = process_file(input_path, enriched_dir, config, cache_path)
        result = pd.read_csv(stats["output_file"])

        assert "enriched_phone_formatted" in result.columns
```

**Step 2: Run tests**

Run: `pytest tests/test_integration.py -v`
Expected: All tests PASS

**Step 3: Commit**

```bash
git add tests/test_integration.py
git commit -m "test: integration tests for LinkedIn fix, bio extraction, and phone formatting"
```

---

### Task 10: Clear Stale LinkedIn Cache Entries

**Files:**
- No new files — run a one-time cache cleanup

Since the existing `cache.db` contains ~1,258 LinkedIn entries cached as "unreachable" with confidence 35, these stale entries will prevent re-enrichment. The cache needs to be cleared for `social_enricher` entries, or entirely.

**Step 1: Add selective cache clear to LookupCache**

In `src/utils/cache.py`, add method:

```python
    def clear_by_type(self, lookup_type: str) -> int:
        cursor = self._conn.execute(
            "DELETE FROM cache WHERE lookup_type = ?", (lookup_type,)
        )
        self._conn.commit()
        return cursor.rowcount
```

**Step 2: Add --clear-cache-type CLI flag**

In `enrich.py`, add argument:
```python
    parser.add_argument("--clear-cache-type", type=str, help="Clear cache for a specific enricher (e.g., social_enricher)")
```

And handler:
```python
    if args.clear_cache_type:
        from src.utils.cache import LookupCache
        cache = LookupCache(args.cache_path)
        count = cache.clear_by_type(args.clear_cache_type)
        logger.info(f"Cleared {count} cache entries for {args.clear_cache_type}")
        cache.close()
```

**Step 3: Run tests**

Run: `pytest tests/ -v`
Expected: All pass

**Step 4: Commit**

```bash
git add src/utils/cache.py enrich.py
git commit -m "feat: selective cache clearing by enricher type"
```
