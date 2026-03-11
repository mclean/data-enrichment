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
    """Moderate confidence (55) should NOT be flagged -- only conflicts and very low confidence are flagged."""
    v = Validator(min_confidence=40)
    record = ContactRecord(original_data={"Name": "Test"}, row_index=0)
    mid = EnrichmentResult(field="phone", value="555-1234")
    mid.add_score(ConfidenceScore(value=55, tier=SourceTier.TIER_3, source="scrape"))
    record.add_enrichment(mid)
    filtered = v.apply_thresholds(record)
    assert "phone" in filtered.enrichments
    assert len(filtered.review_flags()) == 0

def test_validator_merges_duplicate_fields():
    v = Validator(min_confidence=40)
    r1 = EnrichmentResult(field="email", value="user@example.com")
    r1.add_score(ConfidenceScore(value=85, tier=SourceTier.TIER_1, source="mx"))
    r2 = EnrichmentResult(field="email", value="user@example.com")
    r2.add_score(ConfidenceScore(value=70, tier=SourceTier.TIER_2, source="hunter"))
    merged = v.merge_results([r1, r2])
    assert len(merged) == 1
    assert merged[0].final_confidence() >= 85

def test_validator_detects_conflicts():
    v = Validator(min_confidence=40)
    r1 = EnrichmentResult(field="email", value="a@example.com")
    r1.add_score(ConfidenceScore(value=85, tier=SourceTier.TIER_1, source="mx"))
    r2 = EnrichmentResult(field="email", value="b@example.com")
    r2.add_score(ConfidenceScore(value=70, tier=SourceTier.TIER_2, source="hunter"))
    merged = v.merge_results([r1, r2])
    assert len(merged) == 1
    assert merged[0].has_conflict
