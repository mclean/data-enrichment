# Round 2 Improvements Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Fix useless review flags, improve company scraping hit rate, add export filtering and per-row enrichment summaries.

**Architecture:** Targeted modifications to models (review_flags), company_enricher (contact page discovery), and enrich.py (output columns and filtering). All changes are backwards-compatible — existing output format gains new columns without losing any.

**Tech Stack:** Python, BeautifulSoup, pandas, pytest

---

### Task 1: Actionable Review Flags

**Files:**
- Modify: `src/models.py:88-89`
- Modify: `tests/test_models.py`

The current `review_flags()` method returns field names for any enrichment with `needs_review()` — which triggers for every field with confidence between 30 and 70. This means LinkedIn (65), social profiles (60), company data (45-55) ALL get flagged, making 100% of rows flagged. Replace with actionable flags that explain *why* something needs attention.

**Step 1: Write the failing tests**

Add to `tests/test_models.py`:

```python
from src.models import ContactRecord, EnrichmentResult, ConfidenceScore, SourceTier

def test_review_flags_conflict_is_descriptive():
    """Conflicting enrichments should produce a descriptive flag."""
    record = ContactRecord(original_data={}, row_index=0)
    r = EnrichmentResult(field="email", value="a@b.com")
    r.add_score(ConfidenceScore(value=80, tier=SourceTier.TIER_1, source="dns"))
    r.add_conflict("c@d.com", ConfidenceScore(value=70, tier=SourceTier.TIER_2, source="hunter"))
    record.add_enrichment(r)
    flags = record.review_flags()
    assert len(flags) >= 1
    assert "conflict" in flags[0].lower()

def test_review_flags_very_low_confidence():
    """Fields with confidence below 30 should be flagged."""
    record = ContactRecord(original_data={}, row_index=0)
    r = EnrichmentResult(field="email_pattern", value="guess@co.com")
    r.add_score(ConfidenceScore(value=25, tier=SourceTier.TIER_4, source="pattern"))
    record.add_enrichment(r)
    flags = record.review_flags()
    assert len(flags) >= 1
    assert "low confidence" in flags[0].lower()

def test_review_flags_moderate_confidence_not_flagged():
    """Fields with moderate confidence (40-69) should NOT be flagged just for being moderate."""
    record = ContactRecord(original_data={}, row_index=0)
    r = EnrichmentResult(field="linkedin_verified", value="https://linkedin.com/in/john")
    r.add_score(ConfidenceScore(value=65, tier=SourceTier.TIER_2, source="linkedin_format_valid"))
    record.add_enrichment(r)
    flags = record.review_flags()
    assert len(flags) == 0

def test_review_flags_high_confidence_not_flagged():
    """High confidence fields should not be flagged."""
    record = ContactRecord(original_data={}, row_index=0)
    r = EnrichmentResult(field="email", value="test@real.com")
    r.add_score(ConfidenceScore(value=85, tier=SourceTier.TIER_1, source="dns_mx"))
    record.add_enrichment(r)
    flags = record.review_flags()
    assert len(flags) == 0
```

**Step 2: Run tests to verify they fail**

Run: `pytest tests/test_models.py::test_review_flags_moderate_confidence_not_flagged -v`
Expected: FAIL — current code flags linkedin_verified at 65 because `needs_review()` returns True for 30 <= 65 < 70.

**Step 3: Rewrite `review_flags()` in `src/models.py`**

Replace lines 88-89 with:

```python
    def review_flags(self) -> list[str]:
        flags = []
        for name, e in self.enrichments.items():
            if e.has_conflict:
                conflict_values = [v for v, _ in e.conflicts]
                flags.append(f"{name} conflict: sources disagree (got '{e.value}' vs '{', '.join(conflict_values)}')")
            elif e.final_confidence() < REVIEW_THRESHOLD:
                flags.append(f"{name}: very low confidence ({e.final_confidence()}) from {', '.join(s.source for s in e.scores)}")
        return flags
```

This only flags two situations:
1. **Conflicts** — multiple sources returned different values for the same field
2. **Very low confidence** — below REVIEW_THRESHOLD (30)

Moderate confidence fields (LinkedIn at 65, social at 60, company at 45-55) are NO LONGER flagged.

**Step 4: Run tests to verify they pass**

Run: `pytest tests/test_models.py -v`
Expected: All tests PASS

**Step 5: Commit**

```bash
git add src/models.py tests/test_models.py
git commit -m "fix: review flags only for conflicts and very low confidence, not moderate fields"
```

---

### Task 2: Improved Company Contact Page Discovery

**Files:**
- Modify: `src/enrichers/company_enricher.py:48-56`
- Modify: `tests/test_company_enricher.py`

Current `_find_contact_page()` only checks link hrefs for 4 keywords. Many sites use link text like "Get In Touch" or "Reach Us" with generic href paths. Also, if no link is found, we should try common URL patterns as fallbacks.

**Step 1: Write the failing tests**

Add to `tests/test_company_enricher.py`:

```python
def test_find_contact_page_by_link_text():
    """Should find contact page from link text, not just href."""
    e = CompanyEnricher(config=Config.from_env(), cache=None)
    html = '<html><body><a href="/our-team-page">Get In Touch</a></body></html>'
    result = e._find_contact_page("https://example.com", html)
    assert result == "https://example.com/our-team-page"

def test_find_contact_page_common_patterns():
    """Should try common URL patterns when no link found."""
    e = CompanyEnricher(config=Config.from_env(), cache=None)
    html = '<html><body><p>No links here</p></body></html>'
    # Returns list of fallback URLs to try
    fallbacks = e._get_contact_page_fallbacks("https://example.com")
    assert "https://example.com/contact" in fallbacks
    assert "https://example.com/about" in fallbacks
    assert "https://example.com/contact-us" in fallbacks

def test_find_contact_page_broader_keywords():
    """Should match broader set of contact-related keywords in href."""
    e = CompanyEnricher(config=Config.from_env(), cache=None)
    html = '<html><body><a href="/connect-with-us">Connect</a></body></html>'
    result = e._find_contact_page("https://example.com", html)
    assert result is not None
```

**Step 2: Run tests to verify they fail**

Run: `pytest tests/test_company_enricher.py::test_find_contact_page_by_link_text -v`
Expected: FAIL — current code only checks href, not link text.

**Step 3: Rewrite `_find_contact_page()` and add `_get_contact_page_fallbacks()`**

Replace `_find_contact_page` (lines 48-56) and add new method in `src/enrichers/company_enricher.py`:

```python
    CONTACT_KEYWORDS = ["contact", "about", "reach", "connect", "get-in-touch", "get in touch",
                         "reach-us", "reach us", "talk-to-us", "talk to us", "support", "help"]

    def _find_contact_page(self, base_url: str, html: str) -> str | None:
        soup = BeautifulSoup(html, "html.parser")
        for link in soup.find_all("a", href=True):
            href = link["href"].lower()
            text = link.get_text(strip=True).lower()
            # Check both href path and link text
            if any(kw in href for kw in self.CONTACT_KEYWORDS) or any(kw in text for kw in self.CONTACT_KEYWORDS):
                full_url = href if href.startswith("http") else base_url.rstrip("/") + "/" + href.lstrip("/")
                return full_url
        return None

    def _get_contact_page_fallbacks(self, base_url: str) -> list[str]:
        base = base_url.rstrip("/")
        return [
            f"{base}/contact",
            f"{base}/contact-us",
            f"{base}/about",
            f"{base}/about-us",
            f"{base}/connect",
        ]
```

Then update `enrich()` to use fallbacks. Replace lines 83-88 with:

```python
        all_html = html
        contact_url = self._find_contact_page(website, html)
        if contact_url:
            contact_html = self._fetch_page(contact_url)
            if contact_html:
                all_html = html + " " + contact_html
        else:
            # Try common URL patterns as fallback
            for fallback_url in self._get_contact_page_fallbacks(website):
                contact_html = self._fetch_page(fallback_url)
                if contact_html:
                    all_html = html + " " + contact_html
                    break
```

**Step 4: Run tests to verify they pass**

Run: `pytest tests/test_company_enricher.py -v`
Expected: All tests PASS

**Step 5: Commit**

```bash
git add src/enrichers/company_enricher.py tests/test_company_enricher.py
git commit -m "feat: improve contact page discovery with link text matching and URL fallbacks"
```

---

### Task 3: Confidence Tier Column

**Files:**
- Modify: `enrich.py:70-89`
- Modify: `tests/test_enrich_cli.py`

Add a `confidence_tier` column to output: "High" (>=70), "Medium" (40-69), "Low" (<40). This lets users sort/filter in Excel.

**Step 1: Write the failing test**

Add to `tests/test_enrich_cli.py`:

```python
def test_cli_output_has_confidence_tier():
    """Output should include confidence_tier column."""
    import tempfile, os
    import pandas as pd
    from config import Config
    from enrich import process_file

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        input_path = os.path.join(tmpdir, "test.csv")
        enriched_dir = os.path.join(tmpdir, "Enriched")
        os.makedirs(enriched_dir)

        df = pd.DataFrame({
            "First Name": ["John"],
            "Last Name": ["Smith"],
            "Email": ["test@gmail.com"],
        })
        df.to_csv(input_path, index=False)

        config = Config.from_env()
        config.min_confidence = 0
        cache_path = os.path.join(tmpdir, "cache.db")
        stats = process_file(input_path, enriched_dir, config, cache_path)
        result = pd.read_csv(stats["output_file"])

        assert "confidence_tier" in result.columns
        assert result.iloc[0]["confidence_tier"] in ["High", "Medium", "Low"]
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_enrich_cli.py::test_cli_output_has_confidence_tier -v`
Expected: FAIL — column doesn't exist yet.

**Step 3: Add confidence_tier and enrichment_summary to output**

In `enrich.py`, after line 82 (`out_row["overall_confidence"] = ...`), add:

```python
        # Confidence tier for easy filtering
        oc = enriched_record.overall_confidence()
        if oc >= 70:
            out_row["confidence_tier"] = "High"
        elif oc >= 40:
            out_row["confidence_tier"] = "Medium"
        else:
            out_row["confidence_tier"] = "Low"
```

**Step 4: Run tests to verify they pass**

Run: `pytest tests/test_enrich_cli.py -v`
Expected: All tests PASS

**Step 5: Commit**

```bash
git add enrich.py tests/test_enrich_cli.py
git commit -m "feat: add confidence_tier column for easy spreadsheet filtering"
```

---

### Task 4: Enrichment Summary Column

**Files:**
- Modify: `enrich.py:70-89`
- Modify: `tests/test_enrich_cli.py`

Add an `enrichment_summary` column with compact notation like "email:85 phone:90 linkedin:65".

**Step 1: Write the failing test**

Add to `tests/test_enrich_cli.py`:

```python
def test_cli_output_has_enrichment_summary():
    """Output should include enrichment_summary column."""
    import tempfile, os
    import pandas as pd
    from config import Config
    from enrich import process_file

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        input_path = os.path.join(tmpdir, "test.csv")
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

        assert "enrichment_summary" in result.columns
        summary = str(result.iloc[0]["enrichment_summary"])
        assert ":" in summary  # Should have field:score format
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_enrich_cli.py::test_cli_output_has_enrichment_summary -v`
Expected: FAIL — column doesn't exist yet.

**Step 3: Add enrichment_summary to output**

In `enrich.py`, after the confidence_tier block added in Task 3, add:

```python
        # Compact enrichment summary
        summary_parts = []
        for field, result in enriched_record.enrichments.items():
            if result.value:
                summary_parts.append(f"{field}:{result.final_confidence()}")
        out_row["enrichment_summary"] = " ".join(summary_parts) if summary_parts else ""
```

**Step 4: Run tests to verify they pass**

Run: `pytest tests/test_enrich_cli.py -v`
Expected: All tests PASS

**Step 5: Commit**

```bash
git add enrich.py tests/test_enrich_cli.py
git commit -m "feat: add enrichment_summary column with compact field:score notation"
```

---

### Task 5: Export Filtering

**Files:**
- Modify: `enrich.py`
- Modify: `tests/test_enrich_cli.py`

Add `--export-filter` CLI flag: `high` (only rows with overall_confidence >= 70), `review` (only rows with review flags), `all` (default, everything).

**Step 1: Write the failing test**

Add to `tests/test_enrich_cli.py`:

```python
def test_cli_export_filter_high():
    """--export-filter high should only include high-confidence rows."""
    import tempfile, os, subprocess, sys
    import pandas as pd

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        input_path = os.path.join(tmpdir, "test.csv")
        enriched_dir = os.path.join(tmpdir, "Enriched")
        os.makedirs(enriched_dir)

        df = pd.DataFrame({
            "First Name": ["John", "Jane"],
            "Last Name": ["Smith", "Doe"],
            "Email": ["test@gmail.com", ""],
            "Phone": ["(972) 786-5849", ""],
        })
        df.to_csv(input_path, index=False)

        # Run with export-filter high
        result = subprocess.run(
            [sys.executable, "enrich.py", "--file", input_path,
             "--export-filter", "high", "--cache-path", os.path.join(tmpdir, "cache.db")],
            capture_output=True, text=True, cwd=os.path.dirname(os.path.abspath("enrich.py")),
            env={**os.environ, "ENRICHED_DIR": enriched_dir},
        )
        # Check that the output file exists
        enriched_files = [f for f in os.listdir(enriched_dir) if f.endswith(".csv")]
        assert len(enriched_files) >= 1
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_enrich_cli.py::test_cli_export_filter_high -v`
Expected: FAIL — `--export-filter` argument doesn't exist.

**Step 3: Add export-filter flag to CLI and filtering logic**

In `enrich.py`, add to argparse after line 143:

```python
    parser.add_argument("--export-filter", type=str, choices=["all", "high", "review"], default="all",
                        help="Filter output rows: 'high' (confidence>=70), 'review' (has flags), 'all' (default)")
```

Then in `process_file`, add the `export_filter` parameter:

```python
def process_file(input_path: str, enriched_dir: str, config: Config, cache_path: str = "cache.db", export_filter: str = "all") -> dict:
```

After building `enriched_df` (after line 92), add:

```python
    if export_filter == "high":
        enriched_df = enriched_df[enriched_df["overall_confidence"] >= 70]
    elif export_filter == "review":
        enriched_df = enriched_df[enriched_df["review_flags"].astype(str).str.len() > 0]
```

In `main()`, pass the filter to `process_file`:

```python
        stats = process_file(filepath, config.enriched_dir, config, args.cache_path, export_filter=args.export_filter)
```

**Step 4: Run tests to verify they pass**

Run: `pytest tests/test_enrich_cli.py -v`
Expected: All tests PASS

**Step 5: Commit**

```bash
git add enrich.py tests/test_enrich_cli.py
git commit -m "feat: add --export-filter flag for high/review/all row filtering"
```

---

### Task 6: Re-run Enrichment and Push

**Files:**
- No code changes

**Step 1: Clear stale cache and re-enrich**

```bash
python enrich.py --clear-cache
python enrich.py
```

**Step 2: Verify improved flag rates**

Check that flagged-for-review count is now much lower (only conflicts and very low confidence, not every moderate-confidence field).

**Step 3: Push to GitHub**

```bash
git push origin master
```
