# Data Enrichment Agent — Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Build a Python CLI that reads contact/company CSVs from `Unprocessed/`, enriches each row via OSINT and freemium APIs with confidence scoring, and writes verified results to `Enriched/`.

**Architecture:** Pipeline of pluggable enrichers ordered cheap-to-expensive. Schema detector auto-classifies input. SQLite cache avoids redundant lookups. Validator cross-references sources and assigns confidence scores. No mock data anywhere.

**Tech Stack:** Python 3.10+, pandas, openpyxl, dnspython, phonenumbers, requests, BeautifulSoup4, aiohttp, python-dotenv, sqlite3

---

### Task 1: Project Scaffolding & Configuration

**Files:**
- Create: `requirements.txt`
- Create: `.env.example`
- Create: `config.py`
- Create: `src/__init__.py`
- Create: `src/enrichers/__init__.py`
- Create: `src/utils/__init__.py`
- Create: `tests/__init__.py`

**Step 1: Create requirements.txt**

```
pandas>=2.0.0
openpyxl>=3.1.0
dnspython>=2.4.0
phonenumbers>=8.13.0
requests>=2.31.0
beautifulsoup4>=4.12.0
aiohttp>=3.9.0
python-dotenv>=1.0.0
pytest>=7.4.0
```

**Step 2: Create .env.example**

```
# Hunter.io — Email finder/verifier (https://hunter.io)
HUNTER_API_KEY=

# Abstract API — Email/phone validation (https://www.abstractapi.com)
ABSTRACT_API_KEY=

# Optional: request concurrency (default 5)
MAX_CONCURRENCY=5

# Optional: minimum confidence threshold (default 40)
MIN_CONFIDENCE=40

# Optional: cache expiry in days (default 7)
CACHE_EXPIRY_DAYS=7
```

**Step 3: Create config.py**

Load all settings from `.env` with `python-dotenv`. Expose a `Config` dataclass with typed fields. Every API key defaults to `None` (enricher is skipped when key is absent). No hard-coded API keys or fallback values.

```python
import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()

@dataclass
class Config:
    hunter_api_key: str | None = None
    abstract_api_key: str | None = None
    max_concurrency: int = 5
    min_confidence: int = 40
    cache_expiry_days: int = 7
    unprocessed_dir: str = "Unprocessed"
    enriched_dir: str = "Enriched"

    @classmethod
    def from_env(cls) -> "Config":
        return cls(
            hunter_api_key=os.getenv("HUNTER_API_KEY") or None,
            abstract_api_key=os.getenv("ABSTRACT_API_KEY") or None,
            max_concurrency=int(os.getenv("MAX_CONCURRENCY", "5")),
            min_confidence=int(os.getenv("MIN_CONFIDENCE", "40")),
            cache_expiry_days=int(os.getenv("CACHE_EXPIRY_DAYS", "7")),
        )
```

**Step 4: Create empty `__init__.py` files**

Create `src/__init__.py`, `src/enrichers/__init__.py`, `src/utils/__init__.py`, `tests/__init__.py` — all empty.

**Step 5: Install dependencies and verify**

Run: `pip install -r requirements.txt`
Expected: All packages install successfully.

**Step 6: Commit**

```bash
git add requirements.txt .env.example config.py src/ tests/
git commit -m "feat: project scaffolding with config and dependencies"
```

---

### Task 2: Data Models

**Files:**
- Create: `src/models.py`
- Create: `tests/test_models.py`

**Step 1: Write the failing test**

```python
# tests/test_models.py
from src.models import EnrichmentResult, ConfidenceScore, SourceTier

def test_confidence_score_from_tier1():
    score = ConfidenceScore(value=85, tier=SourceTier.TIER_1, source="dns_mx")
    assert score.value == 85
    assert score.tier == SourceTier.TIER_1
    assert score.is_high_confidence()

def test_confidence_score_from_tier4_is_low():
    score = ConfidenceScore(value=30, tier=SourceTier.TIER_4, source="pattern_guess")
    assert not score.is_high_confidence()
    assert score.needs_review()

def test_enrichment_result_merges_scores():
    r = EnrichmentResult(field="email", value="test@real.com")
    r.add_score(ConfidenceScore(value=80, tier=SourceTier.TIER_1, source="dns_mx"))
    r.add_score(ConfidenceScore(value=75, tier=SourceTier.TIER_2, source="hunter"))
    assert r.final_confidence() >= 80  # corroboration bonus

def test_enrichment_result_conflict_flags_review():
    r = EnrichmentResult(field="email", value="a@b.com")
    r.add_score(ConfidenceScore(value=80, tier=SourceTier.TIER_1, source="dns"))
    r.add_conflict("c@d.com", ConfidenceScore(value=70, tier=SourceTier.TIER_2, source="hunter"))
    assert r.has_conflict
    assert r.needs_review()
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_models.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'src.models'`

**Step 3: Implement models**

```python
# src/models.py
from dataclasses import dataclass, field
from enum import IntEnum
from datetime import datetime

class SourceTier(IntEnum):
    TIER_1 = 1  # 80-100: DNS/MX, SMTP, phonenumbers
    TIER_2 = 2  # 60-79: Hunter.io, Clearbit, LinkedIn
    TIER_3 = 3  # 40-59: Web scraping, social inference
    TIER_4 = 4  # 20-39: Pattern guesses

TIER_BASE_SCORES = {
    SourceTier.TIER_1: 80,
    SourceTier.TIER_2: 60,
    SourceTier.TIER_3: 40,
    SourceTier.TIER_4: 20,
}

CORROBORATION_BONUS_TWO = 15
CORROBORATION_BONUS_THREE_PLUS = 25
HIGH_CONFIDENCE_THRESHOLD = 70
REVIEW_THRESHOLD = 40

@dataclass
class ConfidenceScore:
    value: int
    tier: SourceTier
    source: str
    timestamp: datetime = field(default_factory=datetime.utcnow)

    def is_high_confidence(self) -> bool:
        return self.value >= HIGH_CONFIDENCE_THRESHOLD

    def needs_review(self) -> bool:
        return REVIEW_THRESHOLD <= self.value < HIGH_CONFIDENCE_THRESHOLD

@dataclass
class EnrichmentResult:
    field: str
    value: str | None = None
    scores: list[ConfidenceScore] = field(default_factory=list)
    conflicts: list[tuple[str, ConfidenceScore]] = field(default_factory=list)
    has_conflict: bool = False

    def add_score(self, score: ConfidenceScore) -> None:
        self.scores.append(score)

    def add_conflict(self, alt_value: str, score: ConfidenceScore) -> None:
        self.conflicts.append((alt_value, score))
        self.has_conflict = True

    def final_confidence(self) -> int:
        if not self.scores:
            return 0
        base = max(s.value for s in self.scores)
        agreeing = len(self.scores)
        if agreeing >= 3:
            base = min(100, base + CORROBORATION_BONUS_THREE_PLUS)
        elif agreeing == 2:
            base = min(100, base + CORROBORATION_BONUS_TWO)
        if self.has_conflict:
            base = min(s.value for s in self.scores)
        return base

    def needs_review(self) -> bool:
        fc = self.final_confidence()
        return self.has_conflict or (REVIEW_THRESHOLD <= fc < HIGH_CONFIDENCE_THRESHOLD)

    def above_threshold(self, min_confidence: int = 0) -> bool:
        return self.final_confidence() >= min_confidence


@dataclass
class ContactRecord:
    """Canonical representation of a contact row — original + enriched fields."""
    original_data: dict = field(default_factory=dict)
    enrichments: dict[str, EnrichmentResult] = field(default_factory=dict)
    row_index: int = 0

    def add_enrichment(self, result: EnrichmentResult) -> None:
        self.enrichments[result.field] = result

    def overall_confidence(self) -> float:
        if not self.enrichments:
            return 0.0
        scores = [e.final_confidence() for e in self.enrichments.values() if e.value]
        return sum(scores) / len(scores) if scores else 0.0

    def review_flags(self) -> list[str]:
        return [name for name, e in self.enrichments.items() if e.needs_review()]
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_models.py -v`
Expected: All 4 tests PASS.

**Step 5: Commit**

```bash
git add src/models.py tests/test_models.py
git commit -m "feat: data models with confidence scoring and corroboration"
```

---

### Task 3: SQLite Cache

**Files:**
- Create: `src/utils/cache.py`
- Create: `tests/test_cache.py`

**Step 1: Write the failing test**

```python
# tests/test_cache.py
import os
import tempfile
from src.utils.cache import LookupCache

def test_cache_set_and_get():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name
    try:
        cache = LookupCache(db_path, expiry_days=7)
        cache.set("email_mx", "test@example.com", {"valid": True, "mx": "mx.example.com"})
        result = cache.get("email_mx", "test@example.com")
        assert result is not None
        assert result["valid"] is True
    finally:
        os.unlink(db_path)

def test_cache_returns_none_for_missing():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name
    try:
        cache = LookupCache(db_path, expiry_days=7)
        result = cache.get("email_mx", "nonexistent@example.com")
        assert result is None
    finally:
        os.unlink(db_path)

def test_cache_expired_returns_none():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name
    try:
        cache = LookupCache(db_path, expiry_days=0)  # immediate expiry
        cache.set("email_mx", "test@example.com", {"valid": True})
        # With 0-day expiry, should return None
        result = cache.get("email_mx", "test@example.com")
        assert result is None
    finally:
        os.unlink(db_path)

def test_cache_clear():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name
    try:
        cache = LookupCache(db_path, expiry_days=7)
        cache.set("email_mx", "test@example.com", {"valid": True})
        cache.clear()
        result = cache.get("email_mx", "test@example.com")
        assert result is None
    finally:
        os.unlink(db_path)

def test_cache_age_in_days():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name
    try:
        cache = LookupCache(db_path, expiry_days=7)
        cache.set("email_mx", "test@example.com", {"valid": True})
        age = cache.age_in_days("email_mx", "test@example.com")
        assert age is not None
        assert age < 1  # just created
    finally:
        os.unlink(db_path)
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_cache.py -v`
Expected: FAIL — import error

**Step 3: Implement cache**

```python
# src/utils/cache.py
import json
import sqlite3
from datetime import datetime, timedelta

class LookupCache:
    def __init__(self, db_path: str = "cache.db", expiry_days: int = 7):
        self.db_path = db_path
        self.expiry_days = expiry_days
        self._init_db()

    def _init_db(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS cache (
                    lookup_type TEXT NOT NULL,
                    lookup_key TEXT NOT NULL,
                    result_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (lookup_type, lookup_key)
                )
            """)

    def get(self, lookup_type: str, key: str) -> dict | None:
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT result_json, created_at FROM cache WHERE lookup_type = ? AND lookup_key = ?",
                (lookup_type, key),
            ).fetchone()
        if row is None:
            return None
        created = datetime.fromisoformat(row[1])
        if datetime.utcnow() - created > timedelta(days=self.expiry_days):
            return None
        return json.loads(row[0])

    def set(self, lookup_type: str, key: str, result: dict) -> None:
        now = datetime.utcnow().isoformat()
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO cache (lookup_type, lookup_key, result_json, created_at) VALUES (?, ?, ?, ?)",
                (lookup_type, key, json.dumps(result), now),
            )

    def age_in_days(self, lookup_type: str, key: str) -> float | None:
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT created_at FROM cache WHERE lookup_type = ? AND lookup_key = ?",
                (lookup_type, key),
            ).fetchone()
        if row is None:
            return None
        created = datetime.fromisoformat(row[0])
        return (datetime.utcnow() - created).total_seconds() / 86400

    def clear(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM cache")
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_cache.py -v`
Expected: All 5 tests PASS.

**Step 5: Commit**

```bash
git add src/utils/cache.py tests/test_cache.py
git commit -m "feat: SQLite lookup cache with expiry and age tracking"
```

---

### Task 4: Rate Limiter

**Files:**
- Create: `src/utils/rate_limiter.py`
- Create: `tests/test_rate_limiter.py`

**Step 1: Write the failing test**

```python
# tests/test_rate_limiter.py
import asyncio
from src.utils.rate_limiter import RateLimiter

def test_rate_limiter_allows_within_limit():
    limiter = RateLimiter(max_calls=5, period_seconds=1.0)
    for _ in range(5):
        assert limiter.try_acquire()

def test_rate_limiter_blocks_over_limit():
    limiter = RateLimiter(max_calls=2, period_seconds=60.0)
    assert limiter.try_acquire()
    assert limiter.try_acquire()
    assert not limiter.try_acquire()
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_rate_limiter.py -v`
Expected: FAIL — import error

**Step 3: Implement rate limiter**

```python
# src/utils/rate_limiter.py
import time
from collections import deque

class RateLimiter:
    def __init__(self, max_calls: int, period_seconds: float):
        self.max_calls = max_calls
        self.period = period_seconds
        self._calls: deque[float] = deque()

    def try_acquire(self) -> bool:
        now = time.monotonic()
        while self._calls and now - self._calls[0] >= self.period:
            self._calls.popleft()
        if len(self._calls) < self.max_calls:
            self._calls.append(now)
            return True
        return False

    def wait_and_acquire(self) -> None:
        while not self.try_acquire():
            time.sleep(0.1)
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_rate_limiter.py -v`
Expected: All 2 tests PASS.

**Step 5: Commit**

```bash
git add src/utils/rate_limiter.py tests/test_rate_limiter.py
git commit -m "feat: token bucket rate limiter"
```

---

### Task 5: File I/O Utilities

**Files:**
- Create: `src/utils/io.py`
- Create: `tests/test_io.py`

**Step 1: Write the failing test**

```python
# tests/test_io.py
import os
import tempfile
import pandas as pd
from src.utils.io import read_input_file, write_enriched_file

def test_read_csv():
    with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as f:
        f.write("Name,Email\nAlice,alice@example.com\n")
        path = f.name
    try:
        df = read_input_file(path)
        assert len(df) == 1
        assert "Name" in df.columns
    finally:
        os.unlink(path)

def test_read_xlsx():
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
        path = f.name
    try:
        df = pd.DataFrame({"Name": ["Bob"], "Phone": ["555-1234"]})
        df.to_excel(path, index=False)
        result = read_input_file(path)
        assert len(result) == 1
        assert "Phone" in result.columns
    finally:
        os.unlink(path)

def test_write_enriched_csv():
    df = pd.DataFrame({"Name": ["Alice"], "enriched_email": ["alice@example.com"]})
    with tempfile.TemporaryDirectory() as tmpdir:
        outpath = os.path.join(tmpdir, "enriched_test.csv")
        write_enriched_file(df, outpath)
        assert os.path.exists(outpath)
        result = pd.read_csv(outpath)
        assert len(result) == 1
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_io.py -v`
Expected: FAIL — import error

**Step 3: Implement I/O**

```python
# src/utils/io.py
import os
import logging
import pandas as pd

logger = logging.getLogger(__name__)

def read_input_file(path: str) -> pd.DataFrame:
    ext = os.path.splitext(path)[1].lower()
    if ext == ".csv":
        return pd.read_csv(path, dtype=str).fillna("")
    elif ext in (".xlsx", ".xls"):
        return pd.read_excel(path, dtype=str, engine="openpyxl").fillna("")
    else:
        raise ValueError(f"Unsupported file format: {ext}")

def write_enriched_file(df: pd.DataFrame, path: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    ext = os.path.splitext(path)[1].lower()
    if ext == ".csv":
        df.to_csv(path, index=False)
    elif ext in (".xlsx", ".xls"):
        df.to_excel(path, index=False, engine="openpyxl")
    else:
        df.to_csv(path, index=False)
    logger.info(f"Wrote enriched file: {path}")
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_io.py -v`
Expected: All 3 tests PASS.

**Step 5: Commit**

```bash
git add src/utils/io.py tests/test_io.py
git commit -m "feat: CSV/Excel read/write utilities"
```

---

### Task 6: Schema Detector

**Files:**
- Create: `src/schema_detector.py`
- Create: `tests/test_schema_detector.py`

**Step 1: Write the failing test**

Use column names from the actual input files (Houzz and MedTechIntel schemas):

```python
# tests/test_schema_detector.py
import pandas as pd
from src.schema_detector import SchemaDetector, SchemaType

def test_detect_person_centric():
    df = pd.DataFrame(columns=[
        "ID", "Name", "First Name", "Last Name", "Type", "Email",
        "Email Validated", "Office Phone", "Mobile Phone", "City", "State",
        "Distributorship Name", "LinkedIn", "Bio", "Profile URL",
    ])
    detector = SchemaDetector()
    result = detector.detect(df)
    assert result.schema_type == SchemaType.PERSON

def test_detect_company_centric():
    df = pd.DataFrame(columns=[
        "Company Name", "Phone", "Street Address", "City", "State", "ZIP",
        "Rating", "Number of Reviews", "Service Categories", "Website",
        "Houzz Profile URL", "Facebook", "LinkedIn", "Instagram",
    ])
    detector = SchemaDetector()
    result = detector.detect(df)
    assert result.schema_type == SchemaType.COMPANY

def test_column_mapping_person():
    df = pd.DataFrame(columns=["First Name", "Last Name", "Email", "Office Phone", "LinkedIn"])
    detector = SchemaDetector()
    result = detector.detect(df)
    assert result.field_map["first_name"] == "First Name"
    assert result.field_map["email"] == "Email"
    assert result.field_map["phone"] == "Office Phone"
    assert result.field_map["linkedin"] == "LinkedIn"

def test_column_mapping_company():
    df = pd.DataFrame(columns=["Company Name", "Phone", "Website", "Facebook"])
    detector = SchemaDetector()
    result = detector.detect(df)
    assert result.field_map["company_name"] == "Company Name"
    assert result.field_map["phone"] == "Phone"
    assert result.field_map["website"] == "Website"
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_schema_detector.py -v`
Expected: FAIL — import error

**Step 3: Implement schema detector**

The detector uses fuzzy column-name matching against known canonical fields. No hard-coded data — only column header analysis.

```python
# src/schema_detector.py
import logging
from dataclasses import dataclass, field
from enum import Enum
import pandas as pd

logger = logging.getLogger(__name__)

class SchemaType(Enum):
    PERSON = "person"
    COMPANY = "company"
    UNKNOWN = "unknown"

# Canonical field -> list of known column name patterns (lowercased)
PERSON_FIELD_PATTERNS: dict[str, list[str]] = {
    "first_name": ["first name", "first_name", "firstname", "given name"],
    "last_name": ["last name", "last_name", "lastname", "surname", "family name"],
    "full_name": ["name", "full name", "full_name", "contact name"],
    "email": ["email", "e-mail", "email address", "e-mail address"],
    "phone": ["phone", "office phone", "mobile phone", "telephone", "cell phone", "mobile"],
    "company": ["company", "company name", "organization", "distributorship name", "employer"],
    "title": ["title", "job title", "position", "role", "type"],
    "linkedin": ["linkedin", "linkedin url", "linkedin profile"],
    "website": ["website", "url", "web", "company website"],
    "address": ["address", "street address", "street"],
    "city": ["city"],
    "state": ["state", "province", "region"],
    "zip": ["zip", "zip code", "postal code", "zipcode"],
    "bio": ["bio", "biography", "description", "about"],
}

COMPANY_FIELD_PATTERNS: dict[str, list[str]] = {
    "company_name": ["company name", "business name", "organization", "firm name"],
    "phone": ["phone", "telephone", "business phone"],
    "website": ["website", "url", "web", "company website"],
    "address": ["address", "street address", "street"],
    "city": ["city"],
    "state": ["state", "province"],
    "zip": ["zip", "zip code", "postal code"],
    "email": ["email", "e-mail", "contact email"],
    "facebook": ["facebook", "facebook url"],
    "linkedin": ["linkedin", "linkedin url"],
    "instagram": ["instagram", "instagram url"],
    "industry": ["industry", "service categories", "category", "sector"],
    "rating": ["rating", "score", "stars"],
    "reviews": ["reviews", "number of reviews", "review count"],
}

PERSON_INDICATORS = {"first name", "last name", "firstname", "lastname", "bio", "given name"}
COMPANY_INDICATORS = {"company name", "business name", "rating", "number of reviews", "service categories"}

@dataclass
class DetectedSchema:
    schema_type: SchemaType
    field_map: dict[str, str] = field(default_factory=dict)  # canonical -> original column name
    unmapped_columns: list[str] = field(default_factory=list)

class SchemaDetector:
    def detect(self, df: pd.DataFrame) -> DetectedSchema:
        columns = list(df.columns)
        col_lower = [c.lower().strip() for c in columns]

        person_score = sum(1 for c in col_lower if c in PERSON_INDICATORS)
        company_score = sum(1 for c in col_lower if c in COMPANY_INDICATORS)

        if company_score > person_score:
            schema_type = SchemaType.COMPANY
            patterns = COMPANY_FIELD_PATTERNS
        elif person_score > 0 or any(c in col_lower for c in ["email", "e-mail", "first name", "last name"]):
            schema_type = SchemaType.PERSON
            patterns = PERSON_FIELD_PATTERNS
        else:
            schema_type = SchemaType.UNKNOWN
            patterns = PERSON_FIELD_PATTERNS

        field_map: dict[str, str] = {}
        mapped_cols: set[str] = set()

        for canonical, known_names in patterns.items():
            for i, cl in enumerate(col_lower):
                if cl in known_names and columns[i] not in mapped_cols:
                    field_map[canonical] = columns[i]
                    mapped_cols.add(columns[i])
                    break

        unmapped = [c for c in columns if c not in mapped_cols]

        logger.info(f"Detected schema: {schema_type.value}, mapped {len(field_map)} fields, {len(unmapped)} unmapped")
        return DetectedSchema(schema_type=schema_type, field_map=field_map, unmapped_columns=unmapped)
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_schema_detector.py -v`
Expected: All 4 tests PASS.

**Step 5: Commit**

```bash
git add src/schema_detector.py tests/test_schema_detector.py
git commit -m "feat: auto-detect person vs company schema with column mapping"
```

---

### Task 7: Base Enricher Interface

**Files:**
- Create: `src/enrichers/base.py`
- Create: `tests/test_enricher_base.py`

**Step 1: Write the failing test**

```python
# tests/test_enricher_base.py
from src.enrichers.base import BaseEnricher
from src.models import ContactRecord, EnrichmentResult

def test_base_enricher_is_abstract():
    """Verify BaseEnricher cannot be instantiated directly."""
    try:
        BaseEnricher(config=None, cache=None)
        assert False, "Should have raised TypeError"
    except TypeError:
        pass

def test_base_enricher_subclass_must_implement_enrich():
    class IncompleteEnricher(BaseEnricher):
        @property
        def name(self) -> str:
            return "incomplete"

    try:
        e = IncompleteEnricher(config=None, cache=None)
        assert False, "Should have raised TypeError"
    except TypeError:
        pass
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_enricher_base.py -v`
Expected: FAIL — import error

**Step 3: Implement base enricher**

```python
# src/enrichers/base.py
from abc import ABC, abstractmethod
import logging
from src.models import ContactRecord, EnrichmentResult
from src.utils.cache import LookupCache

class BaseEnricher(ABC):
    def __init__(self, config, cache: LookupCache | None):
        self.config = config
        self.cache = cache
        self.logger = logging.getLogger(self.__class__.__name__)

    @property
    @abstractmethod
    def name(self) -> str:
        """Unique name for this enricher, used as cache key prefix."""
        ...

    @abstractmethod
    def enrich(self, record: ContactRecord) -> list[EnrichmentResult]:
        """Run enrichment on a single record. Returns list of enrichment results."""
        ...

    def is_available(self) -> bool:
        """Override to check if required API keys or dependencies are present."""
        return True

    def _cache_get(self, key: str) -> dict | None:
        if self.cache is None:
            return None
        return self.cache.get(self.name, key)

    def _cache_set(self, key: str, value: dict) -> None:
        if self.cache is not None:
            self.cache.set(self.name, key, value)

    def _cache_age(self, key: str) -> float | None:
        if self.cache is None:
            return None
        return self.cache.age_in_days(self.name, key)
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_enricher_base.py -v`
Expected: All 2 tests PASS.

**Step 5: Commit**

```bash
git add src/enrichers/base.py tests/test_enricher_base.py
git commit -m "feat: abstract base enricher with cache integration"
```

---

### Task 8: Email Verifier Enricher

**Files:**
- Create: `src/enrichers/email_verifier.py`
- Create: `tests/test_email_verifier.py`

**Step 1: Write the failing test**

Tests use RFC 2606 reserved domains (`example.com`) — these have real DNS behavior (no MX records).

```python
# tests/test_email_verifier.py
from src.enrichers.email_verifier import EmailVerifier
from src.models import ContactRecord, SourceTier
from config import Config

def test_email_verifier_name():
    config = Config.from_env()
    verifier = EmailVerifier(config=config, cache=None)
    assert verifier.name == "email_verifier"

def test_email_format_validation_valid():
    verifier = EmailVerifier(config=Config.from_env(), cache=None)
    assert verifier._is_valid_format("user@example.com")

def test_email_format_validation_invalid():
    verifier = EmailVerifier(config=Config.from_env(), cache=None)
    assert not verifier._is_valid_format("not-an-email")
    assert not verifier._is_valid_format("")
    assert not verifier._is_valid_format("@example.com")
    assert not verifier._is_valid_format("user@")

def test_mx_lookup_real_domain():
    """Test MX lookup against a real domain — gmail.com has MX records."""
    verifier = EmailVerifier(config=Config.from_env(), cache=None)
    has_mx = verifier._check_mx("gmail.com")
    assert has_mx is True

def test_mx_lookup_nonexistent_domain():
    """RFC 2606: .invalid TLD guaranteed to not exist."""
    verifier = EmailVerifier(config=Config.from_env(), cache=None)
    has_mx = verifier._check_mx("this-domain-does-not-exist.invalid")
    assert has_mx is False

def test_enrich_with_valid_email():
    config = Config.from_env()
    verifier = EmailVerifier(config=config, cache=None)
    record = ContactRecord(original_data={"Email": "test@gmail.com"}, row_index=0)
    # Manually set the field map context
    results = verifier.enrich(record, email_column="Email")
    assert len(results) >= 1
    email_result = results[0]
    assert email_result.field == "email"
    assert email_result.scores[0].tier == SourceTier.TIER_1

def test_enrich_with_no_email():
    config = Config.from_env()
    verifier = EmailVerifier(config=config, cache=None)
    record = ContactRecord(original_data={"Email": ""}, row_index=0)
    results = verifier.enrich(record, email_column="Email")
    assert len(results) == 0
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_email_verifier.py -v`
Expected: FAIL — import error

**Step 3: Implement email verifier**

```python
# src/enrichers/email_verifier.py
import re
import dns.resolver
from src.enrichers.base import BaseEnricher
from src.models import ContactRecord, EnrichmentResult, ConfidenceScore, SourceTier

EMAIL_RE = re.compile(r"^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$")

class EmailVerifier(BaseEnricher):
    @property
    def name(self) -> str:
        return "email_verifier"

    def _is_valid_format(self, email: str) -> bool:
        if not email or not isinstance(email, str):
            return False
        return bool(EMAIL_RE.match(email.strip()))

    def _check_mx(self, domain: str) -> bool:
        try:
            answers = dns.resolver.resolve(domain, "MX")
            return len(answers) > 0
        except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN,
                dns.resolver.NoNameservers, dns.exception.Timeout,
                Exception):
            return False

    def _check_hunter(self, email: str) -> dict | None:
        """Verify email via Hunter.io API. Returns None if API key not configured."""
        if not self.config or not self.config.hunter_api_key:
            return None
        import requests
        try:
            resp = requests.get(
                "https://api.hunter.io/v2/email-verifier",
                params={"email": email, "api_key": self.config.hunter_api_key},
                timeout=10,
            )
            if resp.status_code == 200:
                data = resp.json().get("data", {})
                return {
                    "status": data.get("status"),
                    "score": data.get("score"),
                    "result": data.get("result"),
                }
        except Exception as e:
            self.logger.warning(f"Hunter.io API error for {email}: {e}")
        return None

    def enrich(self, record: ContactRecord, email_column: str = "Email") -> list[EnrichmentResult]:
        email = record.original_data.get(email_column, "").strip()
        if not email:
            return []

        results = []
        result = EnrichmentResult(field="email", value=email)

        # Check cache first
        cached = self._cache_get(email)
        if cached is not None:
            cache_age = self._cache_age(email)
            freshness_penalty = int((cache_age or 0) / 7) * 5
            score = max(0, cached.get("confidence", 0) - freshness_penalty)
            result.add_score(ConfidenceScore(
                value=score,
                tier=SourceTier(cached.get("tier", 1)),
                source=f"cache ({cached.get('source', 'unknown')})",
            ))
            results.append(result)
            return results

        # Tier 1: Format validation
        if not self._is_valid_format(email):
            self.logger.info(f"Invalid email format: {email}")
            return []

        # Tier 1: MX record check
        domain = email.split("@")[1]
        has_mx = self._check_mx(domain)
        if has_mx:
            mx_score = 85
            result.add_score(ConfidenceScore(
                value=mx_score, tier=SourceTier.TIER_1, source="dns_mx",
            ))
            self._cache_set(email, {"confidence": mx_score, "tier": 1, "source": "dns_mx", "valid": True})
        else:
            result.add_score(ConfidenceScore(
                value=20, tier=SourceTier.TIER_4, source="dns_mx_fail",
            ))
            self._cache_set(email, {"confidence": 20, "tier": 4, "source": "dns_mx_fail", "valid": False})

        # Tier 2: Hunter.io verification (if available)
        hunter_result = self._check_hunter(email)
        if hunter_result:
            hunter_score = hunter_result.get("score", 0)
            if hunter_score >= 80:
                tier = SourceTier.TIER_2
                confidence = min(79, hunter_score)
            elif hunter_score >= 50:
                tier = SourceTier.TIER_3
                confidence = hunter_score
            else:
                tier = SourceTier.TIER_4
                confidence = hunter_score
            result.add_score(ConfidenceScore(
                value=confidence, tier=tier, source="hunter_io",
            ))

        results.append(result)
        return results
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_email_verifier.py -v`
Expected: All 7 tests PASS (MX tests require network).

**Step 5: Commit**

```bash
git add src/enrichers/email_verifier.py tests/test_email_verifier.py
git commit -m "feat: email verifier with DNS/MX check and Hunter.io integration"
```

---

### Task 9: Phone Validator Enricher

**Files:**
- Create: `src/enrichers/phone_validator.py`
- Create: `tests/test_phone_validator.py`

**Step 1: Write the failing test**

```python
# tests/test_phone_validator.py
from src.enrichers.phone_validator import PhoneValidator
from src.models import ContactRecord, SourceTier
from config import Config

def test_phone_validator_name():
    v = PhoneValidator(config=Config.from_env(), cache=None)
    assert v.name == "phone_validator"

def test_valid_us_phone():
    v = PhoneValidator(config=Config.from_env(), cache=None)
    result = v._validate_phone("(972) 786-5849")
    assert result is not None
    assert result["valid"] is True
    assert result["country_code"] == "US"

def test_invalid_phone():
    v = PhoneValidator(config=Config.from_env(), cache=None)
    result = v._validate_phone("not a phone")
    assert result is not None
    assert result["valid"] is False

def test_empty_phone():
    v = PhoneValidator(config=Config.from_env(), cache=None)
    result = v._validate_phone("")
    assert result is None

def test_enrich_with_phone():
    v = PhoneValidator(config=Config.from_env(), cache=None)
    record = ContactRecord(original_data={"Phone": "(314) 616-2497"}, row_index=0)
    results = v.enrich(record, phone_column="Phone")
    assert len(results) == 1
    assert results[0].field == "phone"
    assert results[0].scores[0].tier == SourceTier.TIER_1
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_phone_validator.py -v`
Expected: FAIL — import error

**Step 3: Implement phone validator**

```python
# src/enrichers/phone_validator.py
import phonenumbers
from phonenumbers import carrier, geocoder
from src.enrichers.base import BaseEnricher
from src.models import ContactRecord, EnrichmentResult, ConfidenceScore, SourceTier

class PhoneValidator(BaseEnricher):
    @property
    def name(self) -> str:
        return "phone_validator"

    def _validate_phone(self, phone: str, default_region: str = "US") -> dict | None:
        if not phone or not phone.strip():
            return None
        try:
            parsed = phonenumbers.parse(phone.strip(), default_region)
            is_valid = phonenumbers.is_valid_number(parsed)
            formatted = phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
            region = geocoder.country_name_for_number(parsed, "en")
            country_code = phonenumbers.region_code_for_number(parsed) or default_region
            phone_carrier = ""
            try:
                phone_carrier = carrier.name_for_number(parsed, "en")
            except Exception:
                pass
            return {
                "valid": is_valid,
                "formatted": formatted,
                "country_code": country_code,
                "region": region,
                "carrier": phone_carrier,
                "number_type": phonenumbers.number_type(parsed),
            }
        except phonenumbers.NumberParseException:
            return {"valid": False, "formatted": phone, "country_code": "", "region": "", "carrier": "", "number_type": -1}

    def enrich(self, record: ContactRecord, phone_column: str = "Phone") -> list[EnrichmentResult]:
        phone = record.original_data.get(phone_column, "").strip()
        if not phone:
            return []

        # Check cache
        cached = self._cache_get(phone)
        if cached is not None:
            result = EnrichmentResult(field="phone", value=cached.get("formatted", phone))
            cache_age = self._cache_age(phone)
            penalty = int((cache_age or 0) / 7) * 5
            score = max(0, cached.get("confidence", 0) - penalty)
            result.add_score(ConfidenceScore(
                value=score, tier=SourceTier(cached.get("tier", 1)), source="cache",
            ))
            return [result]

        validation = self._validate_phone(phone)
        if validation is None:
            return []

        result = EnrichmentResult(field="phone", value=validation["formatted"])

        if validation["valid"]:
            confidence = 90
            result.add_score(ConfidenceScore(
                value=confidence, tier=SourceTier.TIER_1, source="phonenumbers_valid",
            ))
            self._cache_set(phone, {
                "confidence": confidence, "tier": 1, "source": "phonenumbers",
                "formatted": validation["formatted"],
                "carrier": validation["carrier"],
                "valid": True,
            })
        else:
            confidence = 15
            result.add_score(ConfidenceScore(
                value=confidence, tier=SourceTier.TIER_4, source="phonenumbers_invalid",
            ))
            self._cache_set(phone, {
                "confidence": confidence, "tier": 4, "source": "phonenumbers",
                "formatted": validation["formatted"],
                "carrier": "",
                "valid": False,
            })

        return [result]
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_phone_validator.py -v`
Expected: All 5 tests PASS.

**Step 5: Commit**

```bash
git add src/enrichers/phone_validator.py tests/test_phone_validator.py
git commit -m "feat: phone validator with phonenumbers library and carrier lookup"
```

---

### Task 10: Company Enricher (Web Scraping)

**Files:**
- Create: `src/enrichers/company_enricher.py`
- Create: `tests/test_company_enricher.py`

**Step 1: Write the failing test**

```python
# tests/test_company_enricher.py
from src.enrichers.company_enricher import CompanyEnricher
from src.models import ContactRecord
from config import Config

def test_company_enricher_name():
    e = CompanyEnricher(config=Config.from_env(), cache=None)
    assert e.name == "company_enricher"

def test_extract_emails_from_html():
    e = CompanyEnricher(config=Config.from_env(), cache=None)
    html = '<html><body>Contact us at info@example.com or sales@example.com</body></html>'
    emails = e._extract_emails_from_html(html)
    assert "info@example.com" in emails
    assert "sales@example.com" in emails

def test_extract_phones_from_html():
    e = CompanyEnricher(config=Config.from_env(), cache=None)
    html = '<html><body>Call (555) 123-4567 or 800-555-0199</body></html>'
    phones = e._extract_phones_from_html(html)
    assert len(phones) >= 1

def test_no_enrich_without_website():
    e = CompanyEnricher(config=Config.from_env(), cache=None)
    record = ContactRecord(original_data={"Company Name": "Test Corp"}, row_index=0)
    results = e.enrich(record, website_column="Website")
    assert len(results) == 0
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_company_enricher.py -v`
Expected: FAIL — import error

**Step 3: Implement company enricher**

```python
# src/enrichers/company_enricher.py
import re
import requests
from bs4 import BeautifulSoup
from src.enrichers.base import BaseEnricher
from src.models import ContactRecord, EnrichmentResult, ConfidenceScore, SourceTier

EMAIL_PATTERN = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")
PHONE_PATTERN = re.compile(r"[\(]?\d{3}[\)]?[\s.\-]?\d{3}[\s.\-]?\d{4}")

# Common non-contact emails to filter out
IGNORE_EMAIL_PATTERNS = {"noreply@", "no-reply@", "mailer-daemon@", "postmaster@", "webmaster@"}

class CompanyEnricher(BaseEnricher):
    @property
    def name(self) -> str:
        return "company_enricher"

    def _fetch_page(self, url: str) -> str | None:
        try:
            if not url.startswith(("http://", "https://")):
                url = "https://" + url
            resp = requests.get(url, timeout=10, headers={
                "User-Agent": "Mozilla/5.0 (compatible; DataEnrichmentBot/1.0)"
            })
            resp.raise_for_status()
            return resp.text
        except Exception as e:
            self.logger.warning(f"Failed to fetch {url}: {e}")
            return None

    def _extract_emails_from_html(self, html: str) -> list[str]:
        emails = EMAIL_PATTERN.findall(html)
        # Filter out image file extensions and common non-contact emails
        filtered = []
        for email in emails:
            email_lower = email.lower()
            if any(email_lower.startswith(p) for p in IGNORE_EMAIL_PATTERNS):
                continue
            if email_lower.endswith((".png", ".jpg", ".gif", ".svg", ".css", ".js")):
                continue
            filtered.append(email)
        return list(set(filtered))

    def _extract_phones_from_html(self, html: str) -> list[str]:
        soup = BeautifulSoup(html, "html.parser")
        text = soup.get_text(separator=" ")
        phones = PHONE_PATTERN.findall(text)
        return list(set(phones))

    def _find_contact_page(self, base_url: str, html: str) -> str | None:
        soup = BeautifulSoup(html, "html.parser")
        contact_keywords = ["contact", "about", "reach-us", "get-in-touch"]
        for link in soup.find_all("a", href=True):
            href = link["href"].lower()
            if any(kw in href for kw in contact_keywords):
                full_url = href if href.startswith("http") else base_url.rstrip("/") + "/" + href.lstrip("/")
                return full_url
        return None

    def enrich(self, record: ContactRecord, website_column: str = "Website") -> list[EnrichmentResult]:
        website = record.original_data.get(website_column, "").strip()
        if not website:
            return []

        # Check cache
        cached = self._cache_get(website)
        if cached is not None:
            results = []
            for field_name, field_data in cached.items():
                if isinstance(field_data, dict) and "value" in field_data:
                    r = EnrichmentResult(field=field_name, value=field_data["value"])
                    cache_age = self._cache_age(website)
                    penalty = int((cache_age or 0) / 7) * 5
                    score = max(0, field_data.get("confidence", 0) - penalty)
                    r.add_score(ConfidenceScore(
                        value=score,
                        tier=SourceTier(field_data.get("tier", 3)),
                        source="cache",
                    ))
                    results.append(r)
            return results

        # Fetch main page
        html = self._fetch_page(website)
        if html is None:
            return []

        results = []
        cache_data = {}

        # Try to find and fetch contact page too
        all_html = html
        contact_url = self._find_contact_page(website, html)
        if contact_url:
            contact_html = self._fetch_page(contact_url)
            if contact_html:
                all_html = html + " " + contact_html

        # Extract emails from website
        emails = self._extract_emails_from_html(all_html)
        if emails:
            r = EnrichmentResult(field="company_email", value=emails[0])
            r.add_score(ConfidenceScore(
                value=50, tier=SourceTier.TIER_3, source="website_scrape",
            ))
            results.append(r)
            cache_data["company_email"] = {"value": emails[0], "confidence": 50, "tier": 3}

        # Extract phones from website
        phones = self._extract_phones_from_html(all_html)
        if phones:
            r = EnrichmentResult(field="company_phone", value=phones[0])
            r.add_score(ConfidenceScore(
                value=45, tier=SourceTier.TIER_3, source="website_scrape",
            ))
            results.append(r)
            cache_data["company_phone"] = {"value": phones[0], "confidence": 45, "tier": 3}

        # Extract page title / description as company description
        soup = BeautifulSoup(html, "html.parser")
        meta_desc = soup.find("meta", attrs={"name": "description"})
        if meta_desc and meta_desc.get("content"):
            desc = meta_desc["content"].strip()
            if len(desc) > 10:
                r = EnrichmentResult(field="company_description", value=desc)
                r.add_score(ConfidenceScore(
                    value=55, tier=SourceTier.TIER_3, source="website_meta",
                ))
                results.append(r)
                cache_data["company_description"] = {"value": desc, "confidence": 55, "tier": 3}

        if cache_data:
            self._cache_set(website, cache_data)

        return results
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_company_enricher.py -v`
Expected: All 4 tests PASS.

**Step 5: Commit**

```bash
git add src/enrichers/company_enricher.py tests/test_company_enricher.py
git commit -m "feat: company enricher with website scraping and contact extraction"
```

---

### Task 11: Social Profile Enricher

**Files:**
- Create: `src/enrichers/social_enricher.py`
- Create: `tests/test_social_enricher.py`

**Step 1: Write the failing test**

```python
# tests/test_social_enricher.py
from src.enrichers.social_enricher import SocialEnricher
from src.models import ContactRecord, SourceTier
from config import Config

def test_social_enricher_name():
    e = SocialEnricher(config=Config.from_env(), cache=None)
    assert e.name == "social_enricher"

def test_validate_linkedin_url_format():
    e = SocialEnricher(config=Config.from_env(), cache=None)
    assert e._is_valid_linkedin_url("https://www.linkedin.com/in/johndoe/")
    assert e._is_valid_linkedin_url("https://linkedin.com/company/acme/")
    assert not e._is_valid_linkedin_url("https://facebook.com/johndoe")
    assert not e._is_valid_linkedin_url("")
    assert not e._is_valid_linkedin_url("not a url")

def test_normalize_social_urls():
    e = SocialEnricher(config=Config.from_env(), cache=None)
    assert "linkedin.com" in e._normalize_url("https://www.linkedin.com/in/johndoe/?viewAsMember=true")

def test_enrich_with_no_social_data():
    e = SocialEnricher(config=Config.from_env(), cache=None)
    record = ContactRecord(original_data={}, row_index=0)
    results = e.enrich(record)
    assert len(results) == 0
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_social_enricher.py -v`
Expected: FAIL — import error

**Step 3: Implement social enricher**

```python
# src/enrichers/social_enricher.py
import re
from urllib.parse import urlparse, urlunparse
import requests
from src.enrichers.base import BaseEnricher
from src.models import ContactRecord, EnrichmentResult, ConfidenceScore, SourceTier

LINKEDIN_URL_RE = re.compile(r"https?://(www\.)?linkedin\.com/(in|company|pub)/[a-zA-Z0-9\-_%]+/?")

class SocialEnricher(BaseEnricher):
    @property
    def name(self) -> str:
        return "social_enricher"

    def _is_valid_linkedin_url(self, url: str) -> bool:
        if not url or not isinstance(url, str):
            return False
        return bool(LINKEDIN_URL_RE.match(url.strip()))

    def _normalize_url(self, url: str) -> str:
        """Remove tracking params like ?viewAsMember=true."""
        if not url:
            return ""
        parsed = urlparse(url.strip())
        return urlunparse((parsed.scheme, parsed.netloc, parsed.path.rstrip("/") + "/", "", "", ""))

    def _check_url_reachable(self, url: str) -> bool:
        """HEAD request to verify URL exists (not 404)."""
        try:
            resp = requests.head(url, timeout=10, allow_redirects=True, headers={
                "User-Agent": "Mozilla/5.0 (compatible; DataEnrichmentBot/1.0)"
            })
            return resp.status_code < 400
        except Exception:
            return False

    def enrich(self, record: ContactRecord,
               linkedin_column: str = "LinkedIn",
               facebook_column: str = "Facebook",
               instagram_column: str = "Instagram") -> list[EnrichmentResult]:
        results = []

        # LinkedIn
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
                    reachable = self._check_url_reachable(normalized)
                    if reachable:
                        r.add_score(ConfidenceScore(value=75, tier=SourceTier.TIER_2, source="linkedin_head_check"))
                        self._cache_set(f"linkedin:{linkedin}", {"normalized": normalized, "confidence": 75, "tier": 2, "reachable": True})
                    else:
                        r.add_score(ConfidenceScore(value=35, tier=SourceTier.TIER_4, source="linkedin_unreachable"))
                        self._cache_set(f"linkedin:{linkedin}", {"normalized": normalized, "confidence": 35, "tier": 4, "reachable": False})
                else:
                    r.add_score(ConfidenceScore(value=20, tier=SourceTier.TIER_4, source="linkedin_invalid_format"))
                    self._cache_set(f"linkedin:{linkedin}", {"normalized": normalized, "confidence": 20, "tier": 4, "reachable": False})
                results.append(r)

        # Facebook — validate URL reachable
        facebook = record.original_data.get(facebook_column, "").strip()
        if facebook:
            r = EnrichmentResult(field="facebook_verified", value=self._normalize_url(facebook))
            reachable = self._check_url_reachable(facebook)
            score = 60 if reachable else 25
            tier = SourceTier.TIER_2 if reachable else SourceTier.TIER_4
            r.add_score(ConfidenceScore(value=score, tier=tier, source="facebook_head_check"))
            results.append(r)

        # Instagram — validate URL reachable
        instagram = record.original_data.get(instagram_column, "").strip()
        if instagram:
            r = EnrichmentResult(field="instagram_verified", value=self._normalize_url(instagram))
            reachable = self._check_url_reachable(instagram)
            score = 60 if reachable else 25
            tier = SourceTier.TIER_2 if reachable else SourceTier.TIER_4
            r.add_score(ConfidenceScore(value=score, tier=tier, source="instagram_head_check"))
            results.append(r)

        return results
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_social_enricher.py -v`
Expected: All 4 tests PASS.

**Step 5: Commit**

```bash
git add src/enrichers/social_enricher.py tests/test_social_enricher.py
git commit -m "feat: social profile enricher with LinkedIn/Facebook/Instagram verification"
```

---

### Task 12: Web Scraper Enricher (Email Pattern Inference)

**Files:**
- Create: `src/enrichers/web_scraper.py`
- Create: `tests/test_web_scraper.py`

**Step 1: Write the failing test**

```python
# tests/test_web_scraper.py
from src.enrichers.web_scraper import WebScraperEnricher
from config import Config

def test_web_scraper_name():
    e = WebScraperEnricher(config=Config.from_env(), cache=None)
    assert e.name == "web_scraper"

def test_generate_email_patterns():
    e = WebScraperEnricher(config=Config.from_env(), cache=None)
    patterns = e._generate_email_patterns("John", "Doe", "acme.com")
    assert "john.doe@acme.com" in patterns
    assert "jdoe@acme.com" in patterns
    assert "john@acme.com" in patterns
    assert "johnd@acme.com" in patterns

def test_generate_email_patterns_empty_name():
    e = WebScraperEnricher(config=Config.from_env(), cache=None)
    patterns = e._generate_email_patterns("", "", "acme.com")
    assert len(patterns) == 0

def test_extract_domain_from_url():
    e = WebScraperEnricher(config=Config.from_env(), cache=None)
    assert e._extract_domain("https://www.acme.com/about") == "acme.com"
    assert e._extract_domain("http://sdhomedesigns.com/publications/") == "sdhomedesigns.com"
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_web_scraper.py -v`
Expected: FAIL — import error

**Step 3: Implement web scraper enricher**

This enricher generates candidate email patterns from name + domain and validates them with MX checks. It's a Tier 4 (pattern guess) enricher.

```python
# src/enrichers/web_scraper.py
from urllib.parse import urlparse
import dns.resolver
from src.enrichers.base import BaseEnricher
from src.models import ContactRecord, EnrichmentResult, ConfidenceScore, SourceTier

class WebScraperEnricher(BaseEnricher):
    @property
    def name(self) -> str:
        return "web_scraper"

    def _extract_domain(self, url: str) -> str:
        if not url:
            return ""
        if not url.startswith(("http://", "https://")):
            url = "https://" + url
        parsed = urlparse(url)
        domain = parsed.netloc or parsed.path.split("/")[0]
        if domain.startswith("www."):
            domain = domain[4:]
        return domain.lower()

    def _generate_email_patterns(self, first_name: str, last_name: str, domain: str) -> list[str]:
        if not first_name or not last_name or not domain:
            return []
        f = first_name.lower().strip()
        l = last_name.lower().strip()
        return [
            f"{f}.{l}@{domain}",
            f"{f}{l}@{domain}",
            f"{f[0]}{l}@{domain}",
            f"{f}@{domain}",
            f"{f}{l[0]}@{domain}",
            f"{l}.{f}@{domain}",
            f"{f[0]}.{l}@{domain}",
            f"{l}@{domain}",
        ]

    def _domain_has_mx(self, domain: str) -> bool:
        try:
            answers = dns.resolver.resolve(domain, "MX")
            return len(answers) > 0
        except Exception:
            return False

    def enrich(self, record: ContactRecord,
               first_name_col: str = "First Name",
               last_name_col: str = "Last Name",
               website_col: str = "Website",
               company_col: str = "Company Name") -> list[EnrichmentResult]:

        first = record.original_data.get(first_name_col, "").strip()
        last = record.original_data.get(last_name_col, "").strip()
        website = record.original_data.get(website_col, "").strip()

        if not first or not last:
            return []

        domain = self._extract_domain(website) if website else ""
        if not domain:
            return []

        # Check cache for this domain's pattern
        cache_key = f"pattern:{first.lower()}:{last.lower()}:{domain}"
        cached = self._cache_get(cache_key)
        if cached is not None:
            if cached.get("email"):
                r = EnrichmentResult(field="email_pattern", value=cached["email"])
                cache_age = self._cache_age(cache_key)
                penalty = int((cache_age or 0) / 7) * 5
                score = max(0, cached.get("confidence", 30) - penalty)
                r.add_score(ConfidenceScore(value=score, tier=SourceTier.TIER_4, source="cache"))
                return [r]
            return []

        # Only generate patterns if the domain has MX records
        if not self._domain_has_mx(domain):
            self._cache_set(cache_key, {"email": None, "confidence": 0})
            return []

        patterns = self._generate_email_patterns(first, last, domain)
        if not patterns:
            return []

        # We can't verify which pattern is correct without SMTP,
        # so we return the most common pattern with low confidence
        best_guess = patterns[0]  # first.last@domain is most common
        r = EnrichmentResult(field="email_pattern", value=best_guess)
        r.add_score(ConfidenceScore(
            value=30, tier=SourceTier.TIER_4, source="email_pattern_guess",
        ))
        self._cache_set(cache_key, {"email": best_guess, "confidence": 30})
        return [r]
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_web_scraper.py -v`
Expected: All 4 tests PASS.

**Step 5: Commit**

```bash
git add src/enrichers/web_scraper.py tests/test_web_scraper.py
git commit -m "feat: web scraper enricher with email pattern inference"
```

---

### Task 13: Validator (Cross-Source Aggregation)

**Files:**
- Create: `src/validator.py`
- Create: `tests/test_validator.py`

**Step 1: Write the failing test**

```python
# tests/test_validator.py
from src.validator import Validator
from src.models import ContactRecord, EnrichmentResult, ConfidenceScore, SourceTier
from config import Config

def test_validator_filters_low_confidence():
    v = Validator(min_confidence=40)
    record = ContactRecord(original_data={"Name": "Test"}, row_index=0)
    low = EnrichmentResult(field="email", value="bad@example.com")
    low.add_score(ConfidenceScore(value=20, tier=SourceTier.TIER_4, source="guess"))
    record.add_enrichment(low)
    filtered = v.apply_thresholds(record)
    assert "email" not in filtered.enrichments

def test_validator_keeps_high_confidence():
    v = Validator(min_confidence=40)
    record = ContactRecord(original_data={"Name": "Test"}, row_index=0)
    high = EnrichmentResult(field="email", value="good@example.com")
    high.add_score(ConfidenceScore(value=85, tier=SourceTier.TIER_1, source="mx"))
    record.add_enrichment(high)
    filtered = v.apply_thresholds(record)
    assert "email" in filtered.enrichments

def test_validator_flags_review():
    v = Validator(min_confidence=40)
    record = ContactRecord(original_data={"Name": "Test"}, row_index=0)
    mid = EnrichmentResult(field="phone", value="555-1234")
    mid.add_score(ConfidenceScore(value=55, tier=SourceTier.TIER_3, source="scrape"))
    record.add_enrichment(mid)
    filtered = v.apply_thresholds(record)
    assert "phone" in filtered.enrichments
    assert "phone" in filtered.review_flags()

def test_validator_merges_duplicate_fields():
    v = Validator(min_confidence=40)
    r1 = EnrichmentResult(field="email", value="user@example.com")
    r1.add_score(ConfidenceScore(value=85, tier=SourceTier.TIER_1, source="mx"))
    r2 = EnrichmentResult(field="email", value="user@example.com")
    r2.add_score(ConfidenceScore(value=70, tier=SourceTier.TIER_2, source="hunter"))
    merged = v.merge_results([r1, r2])
    assert len(merged) == 1
    assert merged[0].final_confidence() >= 85  # corroboration

def test_validator_detects_conflicts():
    v = Validator(min_confidence=40)
    r1 = EnrichmentResult(field="email", value="a@example.com")
    r1.add_score(ConfidenceScore(value=85, tier=SourceTier.TIER_1, source="mx"))
    r2 = EnrichmentResult(field="email", value="b@example.com")
    r2.add_score(ConfidenceScore(value=70, tier=SourceTier.TIER_2, source="hunter"))
    merged = v.merge_results([r1, r2])
    assert len(merged) == 1
    assert merged[0].has_conflict
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_validator.py -v`
Expected: FAIL — import error

**Step 3: Implement validator**

```python
# src/validator.py
import logging
from src.models import ContactRecord, EnrichmentResult

logger = logging.getLogger(__name__)

class Validator:
    def __init__(self, min_confidence: int = 40):
        self.min_confidence = min_confidence

    def merge_results(self, results: list[EnrichmentResult]) -> list[EnrichmentResult]:
        """Merge multiple results for the same field, detecting agreements and conflicts."""
        by_field: dict[str, list[EnrichmentResult]] = {}
        for r in results:
            by_field.setdefault(r.field, []).append(r)

        merged = []
        for field, field_results in by_field.items():
            if len(field_results) == 1:
                merged.append(field_results[0])
                continue

            # Group by value
            by_value: dict[str, list[EnrichmentResult]] = {}
            for r in field_results:
                key = (r.value or "").lower().strip()
                by_value.setdefault(key, []).append(r)

            if len(by_value) == 1:
                # All agree — merge scores into one result
                primary = field_results[0]
                for other in field_results[1:]:
                    for score in other.scores:
                        primary.add_score(score)
                merged.append(primary)
            else:
                # Conflict — pick highest confidence, mark conflict
                all_results = sorted(field_results, key=lambda r: max((s.value for s in r.scores), default=0), reverse=True)
                primary = all_results[0]
                for other in all_results[1:]:
                    for score in other.scores:
                        primary.add_conflict(other.value or "", score)
                merged.append(primary)

        return merged

    def apply_thresholds(self, record: ContactRecord) -> ContactRecord:
        """Remove enrichments below min_confidence threshold."""
        filtered_enrichments = {}
        for field, result in record.enrichments.items():
            confidence = result.final_confidence()
            if confidence >= self.min_confidence:
                filtered_enrichments[field] = result
            else:
                logger.debug(f"Row {record.row_index}: dropped {field} (confidence {confidence} < {self.min_confidence})")
        record.enrichments = filtered_enrichments
        return record
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_validator.py -v`
Expected: All 5 tests PASS.

**Step 5: Commit**

```bash
git add src/validator.py tests/test_validator.py
git commit -m "feat: validator with cross-source merging, conflict detection, and thresholds"
```

---

### Task 14: Enrichment Pipeline

**Files:**
- Create: `src/pipeline.py`
- Create: `tests/test_pipeline.py`

**Step 1: Write the failing test**

```python
# tests/test_pipeline.py
from src.pipeline import EnrichmentPipeline
from src.schema_detector import SchemaDetector, SchemaType
from src.models import ContactRecord
from config import Config

def test_pipeline_initializes_enrichers():
    config = Config.from_env()
    pipeline = EnrichmentPipeline(config)
    assert len(pipeline.enrichers) > 0

def test_pipeline_selects_enrichers_for_person():
    config = Config.from_env()
    pipeline = EnrichmentPipeline(config)
    enricher_names = pipeline.get_enricher_names_for_schema(SchemaType.PERSON)
    assert "email_verifier" in enricher_names
    assert "phone_validator" in enricher_names

def test_pipeline_selects_enrichers_for_company():
    config = Config.from_env()
    pipeline = EnrichmentPipeline(config)
    enricher_names = pipeline.get_enricher_names_for_schema(SchemaType.COMPANY)
    assert "phone_validator" in enricher_names
    assert "company_enricher" in enricher_names
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_pipeline.py -v`
Expected: FAIL — import error

**Step 3: Implement pipeline**

```python
# src/pipeline.py
import logging
import time
from datetime import datetime
from src.models import ContactRecord, EnrichmentResult
from src.schema_detector import SchemaDetector, SchemaType, DetectedSchema
from src.validator import Validator
from src.utils.cache import LookupCache
from src.enrichers.base import BaseEnricher
from src.enrichers.email_verifier import EmailVerifier
from src.enrichers.phone_validator import PhoneValidator
from src.enrichers.company_enricher import CompanyEnricher
from src.enrichers.social_enricher import SocialEnricher
from src.enrichers.web_scraper import WebScraperEnricher

logger = logging.getLogger(__name__)

class EnrichmentPipeline:
    def __init__(self, config, cache_path: str = "cache.db"):
        self.config = config
        self.cache = LookupCache(cache_path, expiry_days=config.cache_expiry_days)
        self.validator = Validator(min_confidence=config.min_confidence)

        # Initialize all enrichers — ordered cheap to expensive
        self.enrichers: list[BaseEnricher] = [
            EmailVerifier(config=config, cache=self.cache),
            PhoneValidator(config=config, cache=self.cache),
            SocialEnricher(config=config, cache=self.cache),
            CompanyEnricher(config=config, cache=self.cache),
            WebScraperEnricher(config=config, cache=self.cache),
        ]

        # Filter to only available enrichers
        self.enrichers = [e for e in self.enrichers if e.is_available()]

    def get_enricher_names_for_schema(self, schema_type: SchemaType) -> list[str]:
        """Return enricher names applicable to a schema type."""
        person_enrichers = {"email_verifier", "phone_validator", "social_enricher", "web_scraper"}
        company_enrichers = {"phone_validator", "company_enricher", "social_enricher"}

        if schema_type == SchemaType.COMPANY:
            applicable = company_enrichers
        else:
            applicable = person_enrichers

        return [e.name for e in self.enrichers if e.name in applicable]

    def _build_enricher_kwargs(self, enricher: BaseEnricher, schema: DetectedSchema) -> dict:
        """Map detected schema columns to enricher keyword arguments."""
        fm = schema.field_map
        kwargs = {}

        if enricher.name == "email_verifier":
            if "email" in fm:
                kwargs["email_column"] = fm["email"]
        elif enricher.name == "phone_validator":
            if "phone" in fm:
                kwargs["phone_column"] = fm["phone"]
        elif enricher.name == "company_enricher":
            if "website" in fm:
                kwargs["website_column"] = fm["website"]
        elif enricher.name == "social_enricher":
            if "linkedin" in fm:
                kwargs["linkedin_column"] = fm["linkedin"]
            if "facebook" in fm:
                kwargs["facebook_column"] = fm["facebook"]
            if "instagram" in fm:
                kwargs["instagram_column"] = fm["instagram"]
        elif enricher.name == "web_scraper":
            if "first_name" in fm:
                kwargs["first_name_col"] = fm["first_name"]
            if "last_name" in fm:
                kwargs["last_name_col"] = fm["last_name"]
            if "website" in fm:
                kwargs["website_col"] = fm["website"]
            if "company_name" in fm:
                kwargs["company_col"] = fm["company_name"]

        return kwargs

    def process_record(self, record: ContactRecord, schema: DetectedSchema) -> ContactRecord:
        """Run all applicable enrichers on a single record."""
        applicable_names = self.get_enricher_names_for_schema(schema.schema_type)
        all_results: list[EnrichmentResult] = []

        for enricher in self.enrichers:
            if enricher.name not in applicable_names:
                continue
            try:
                kwargs = self._build_enricher_kwargs(enricher, schema)
                results = enricher.enrich(record, **kwargs)
                all_results.extend(results)
            except Exception as e:
                logger.error(f"Enricher {enricher.name} failed on row {record.row_index}: {e}")

        # Merge and validate
        merged = self.validator.merge_results(all_results)
        for result in merged:
            record.add_enrichment(result)

        record = self.validator.apply_thresholds(record)
        return record

    def clear_cache(self) -> None:
        self.cache.clear()
        logger.info("Cache cleared.")

    def get_stats(self) -> dict:
        """Return pipeline statistics for the summary report."""
        return {
            "enrichers_loaded": len(self.enrichers),
            "enricher_names": [e.name for e in self.enrichers],
        }
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_pipeline.py -v`
Expected: All 3 tests PASS.

**Step 5: Commit**

```bash
git add src/pipeline.py tests/test_pipeline.py
git commit -m "feat: enrichment pipeline with cheap-first ordering and schema-based routing"
```

---

### Task 15: CLI Entry Point

**Files:**
- Create: `enrich.py`
- Create: `tests/test_enrich_cli.py`

**Step 1: Write the failing test**

```python
# tests/test_enrich_cli.py
import os
import sys
import tempfile
import pandas as pd

def test_cli_imports():
    """Verify the CLI module can be imported without errors."""
    import enrich
    assert hasattr(enrich, "main")

def test_cli_processes_csv(tmp_path):
    """End-to-end: process a minimal CSV and produce enriched output."""
    # Create a minimal input CSV with a real domain for MX checking
    input_csv = tmp_path / "Unprocessed" / "test_input.csv"
    input_csv.parent.mkdir(parents=True)
    df = pd.DataFrame({
        "First Name": ["Test"],
        "Last Name": ["User"],
        "Email": ["test@gmail.com"],
        "Phone": ["(555) 123-4567"],
        "LinkedIn": [""],
    })
    df.to_csv(str(input_csv), index=False)

    enriched_dir = tmp_path / "Enriched"
    enriched_dir.mkdir()

    from enrich import process_file
    from config import Config
    config = Config.from_env()
    config.min_confidence = 0  # accept everything for testing
    cache_path = str(tmp_path / "test_cache.db")

    process_file(str(input_csv), str(enriched_dir), config, cache_path)

    output_files = list(enriched_dir.glob("*.csv"))
    assert len(output_files) == 1
    result = pd.read_csv(str(output_files[0]))
    assert len(result) == 1
    assert "enrichment_timestamp" in result.columns
    assert "overall_confidence" in result.columns
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_enrich_cli.py -v`
Expected: FAIL — import error

**Step 3: Implement CLI**

```python
# enrich.py
"""Data Enrichment Agent — CLI Entry Point"""
import argparse
import logging
import os
import sys
import time
from datetime import datetime, timezone

import pandas as pd

from config import Config
from src.schema_detector import SchemaDetector
from src.pipeline import EnrichmentPipeline
from src.models import ContactRecord
from src.utils.io import read_input_file, write_enriched_file

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("enrich")


def process_file(input_path: str, enriched_dir: str, config: Config, cache_path: str = "cache.db") -> dict:
    """Process a single input file and write enriched output. Returns run stats."""
    logger.info(f"Processing: {input_path}")
    start_time = time.time()

    # Read input
    df = read_input_file(input_path)
    total_rows = len(df)
    logger.info(f"Loaded {total_rows} rows, {len(df.columns)} columns")

    # Detect schema
    detector = SchemaDetector()
    schema = detector.detect(df)
    logger.info(f"Schema: {schema.schema_type.value} | Mapped fields: {list(schema.field_map.keys())}")

    # Initialize pipeline
    pipeline = EnrichmentPipeline(config, cache_path=cache_path)
    stats = pipeline.get_stats()
    logger.info(f"Enrichers loaded: {stats['enricher_names']}")

    # Process each row
    enriched_rows = []
    enrichment_counts: dict[str, int] = {}
    confidence_sum = 0.0
    review_count = 0

    for idx, row in df.iterrows():
        record = ContactRecord(original_data=row.to_dict(), row_index=int(idx))
        enriched_record = pipeline.process_record(record, schema)

        # Build output row: original data + enrichments
        out_row = dict(record.original_data)

        for field, result in enriched_record.enrichments.items():
            if result.value:
                out_row[f"enriched_{field}"] = result.value
                out_row[f"{field}_confidence"] = result.final_confidence()
                out_row[f"{field}_source"] = ", ".join(s.source for s in result.scores)
                enrichment_counts[field] = enrichment_counts.get(field, 0) + 1

        flags = enriched_record.review_flags()
        out_row["review_flags"] = "; ".join(flags) if flags else ""
        out_row["overall_confidence"] = round(enriched_record.overall_confidence(), 1)
        out_row["enrichment_timestamp"] = datetime.now(timezone.utc).isoformat()

        confidence_sum += enriched_record.overall_confidence()
        if flags:
            review_count += 1

        enriched_rows.append(out_row)

        if (int(idx) + 1) % 50 == 0:
            logger.info(f"  Processed {int(idx) + 1}/{total_rows} rows...")

    # Write output
    enriched_df = pd.DataFrame(enriched_rows)
    basename = os.path.splitext(os.path.basename(input_path))[0]
    output_path = os.path.join(enriched_dir, f"{basename}_enriched.csv")
    write_enriched_file(enriched_df, output_path)

    elapsed = time.time() - start_time
    avg_confidence = confidence_sum / total_rows if total_rows > 0 else 0

    run_stats = {
        "file": os.path.basename(input_path),
        "total_rows": total_rows,
        "enrichment_rates": {f: f"{(c / total_rows) * 100:.1f}%" for f, c in enrichment_counts.items()},
        "avg_confidence": round(avg_confidence, 1),
        "review_flagged": review_count,
        "elapsed_seconds": round(elapsed, 1),
        "output_file": output_path,
    }
    return run_stats


def print_summary(all_stats: list[dict]) -> None:
    """Print a summary report of all processed files."""
    print("\n" + "=" * 60)
    print("  DATA ENRICHMENT — RUN SUMMARY")
    print("=" * 60)

    for stats in all_stats:
        print(f"\n  File: {stats['file']}")
        print(f"  Rows processed: {stats['total_rows']}")
        print(f"  Average confidence: {stats['avg_confidence']}")
        print(f"  Rows flagged for review: {stats['review_flagged']}")
        print(f"  Processing time: {stats['elapsed_seconds']}s")
        print(f"  Output: {stats['output_file']}")
        if stats["enrichment_rates"]:
            print("  Enrichment rates:")
            for field, rate in stats["enrichment_rates"].items():
                print(f"    - {field}: {rate}")

    print("\n" + "=" * 60)


def main():
    parser = argparse.ArgumentParser(description="Data Enrichment Agent — Enrich contact and company data from CSV/Excel files.")
    parser.add_argument("--file", type=str, help="Process a specific file (default: all files in Unprocessed/)")
    parser.add_argument("--min-confidence", type=int, help="Minimum confidence threshold (0-100)")
    parser.add_argument("--clear-cache", action="store_true", help="Clear the lookup cache before processing")
    parser.add_argument("--cache-path", type=str, default="cache.db", help="Path to cache database")
    parser.add_argument("--verbose", "-v", action="store_true", help="Enable debug logging")
    args = parser.parse_args()

    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    config = Config.from_env()
    if args.min_confidence is not None:
        config.min_confidence = args.min_confidence

    if args.clear_cache:
        from src.utils.cache import LookupCache
        cache = LookupCache(args.cache_path)
        cache.clear()
        logger.info("Cache cleared.")

    # Determine files to process
    if args.file:
        files = [args.file]
    else:
        unprocessed = config.unprocessed_dir
        if not os.path.isdir(unprocessed):
            logger.error(f"Unprocessed directory not found: {unprocessed}")
            sys.exit(1)
        files = [
            os.path.join(unprocessed, f)
            for f in os.listdir(unprocessed)
            if f.lower().endswith((".csv", ".xlsx", ".xls"))
        ]
        if not files:
            logger.info("No files to process in Unprocessed/")
            return

    logger.info(f"Files to process: {len(files)}")
    all_stats = []

    for filepath in sorted(files):
        try:
            stats = process_file(filepath, config.enriched_dir, config, args.cache_path)
            all_stats.append(stats)
        except Exception as e:
            logger.error(f"Failed to process {filepath}: {e}", exc_info=True)

    print_summary(all_stats)


if __name__ == "__main__":
    main()
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_enrich_cli.py -v`
Expected: All 2 tests PASS.

**Step 5: Commit**

```bash
git add enrich.py tests/test_enrich_cli.py
git commit -m "feat: CLI entry point with file processing, progress logging, and run summary"
```

---

### Task 16: Enricher Registry in __init__.py

**Files:**
- Modify: `src/enrichers/__init__.py`

**Step 1: Add enricher exports**

```python
# src/enrichers/__init__.py
from src.enrichers.email_verifier import EmailVerifier
from src.enrichers.phone_validator import PhoneValidator
from src.enrichers.company_enricher import CompanyEnricher
from src.enrichers.social_enricher import SocialEnricher
from src.enrichers.web_scraper import WebScraperEnricher

__all__ = [
    "EmailVerifier",
    "PhoneValidator",
    "CompanyEnricher",
    "SocialEnricher",
    "WebScraperEnricher",
]
```

**Step 2: Commit**

```bash
git add src/enrichers/__init__.py
git commit -m "feat: enricher registry exports"
```

---

### Task 17: Integration Test — Full Pipeline

**Files:**
- Create: `tests/test_integration.py`

**Step 1: Write integration test**

This tests the full flow from file read to enriched output. Uses a temp directory and real network calls (DNS/MX).

```python
# tests/test_integration.py
import os
import tempfile
import pandas as pd
from config import Config
from enrich import process_file

def test_full_pipeline_person_schema():
    """End-to-end: person-centric CSV through full pipeline."""
    with tempfile.TemporaryDirectory() as tmpdir:
        # Create input matching MedTechIntel schema
        input_path = os.path.join(tmpdir, "test_person.csv")
        enriched_dir = os.path.join(tmpdir, "Enriched")
        os.makedirs(enriched_dir)

        df = pd.DataFrame({
            "First Name": ["John"],
            "Last Name": ["Smith"],
            "Email": ["test@gmail.com"],
            "Office Phone": ["(314) 616-2497"],
            "LinkedIn": ["https://www.linkedin.com/in/test-user/"],
        })
        df.to_csv(input_path, index=False)

        config = Config.from_env()
        config.min_confidence = 0
        cache_path = os.path.join(tmpdir, "cache.db")

        stats = process_file(input_path, enriched_dir, config, cache_path)

        assert stats["total_rows"] == 1
        assert os.path.exists(stats["output_file"])

        result = pd.read_csv(stats["output_file"])
        assert "enrichment_timestamp" in result.columns
        assert "overall_confidence" in result.columns
        # Original columns preserved
        assert "First Name" in result.columns
        assert result.iloc[0]["First Name"] == "John"

def test_full_pipeline_company_schema():
    """End-to-end: company-centric CSV through full pipeline."""
    with tempfile.TemporaryDirectory() as tmpdir:
        input_path = os.path.join(tmpdir, "test_company.csv")
        enriched_dir = os.path.join(tmpdir, "Enriched")
        os.makedirs(enriched_dir)

        df = pd.DataFrame({
            "Company Name": ["Example Corp"],
            "Phone": ["(555) 123-4567"],
            "Rating": ["4.5"],
            "Number of Reviews": ["10"],
            "Service Categories": ["Technology"],
        })
        df.to_csv(input_path, index=False)

        config = Config.from_env()
        config.min_confidence = 0
        cache_path = os.path.join(tmpdir, "cache.db")

        stats = process_file(input_path, enriched_dir, config, cache_path)

        assert stats["total_rows"] == 1
        result = pd.read_csv(stats["output_file"])
        assert "Company Name" in result.columns
```

**Step 2: Run integration tests**

Run: `pytest tests/test_integration.py -v`
Expected: All 2 tests PASS.

**Step 3: Commit**

```bash
git add tests/test_integration.py
git commit -m "test: integration tests for full person and company enrichment pipelines"
```

---

### Task 18: README

**Files:**
- Create: `README.md`

**Step 1: Write README**

Document installation, configuration, usage, architecture, and confidence scoring. Include the no-mock-data policy. Reference `.env.example` for API key setup.

Content should cover:
- Project description and purpose
- Installation (`pip install -r requirements.txt`)
- Configuration (copy `.env.example` to `.env`, add API keys)
- Usage examples (all CLI flags)
- Architecture overview (pipeline, enrichers, validator)
- Confidence scoring explanation (tiers, corroboration, thresholds)
- Adding new enrichers (extend BaseEnricher)
- Security notes

**Step 2: Commit**

```bash
git add README.md
git commit -m "docs: README with installation, usage, and architecture guide"
```

---

### Task 19: Final Verification

**Step 1: Run full test suite**

Run: `pytest tests/ -v`
Expected: All tests PASS.

**Step 2: Run linting check**

Run: `python -m py_compile enrich.py && python -m py_compile config.py && echo "Syntax OK"`
Expected: "Syntax OK"

**Step 3: Test against real data**

Run: `python enrich.py --file Unprocessed/houzz_dallas_providers.csv --min-confidence 40 -v`
Expected: Processes all rows, prints summary, creates `Enriched/houzz_dallas_providers_enriched.csv`

**Step 4: Verify enriched output**

Run: `head -2 Enriched/houzz_dallas_providers_enriched.csv`
Expected: Original columns plus enriched columns with confidence scores and timestamps. No mock data.

**Step 5: Final commit**

```bash
git add -A
git commit -m "chore: final verification pass"
```
