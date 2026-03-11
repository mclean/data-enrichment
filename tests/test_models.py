# tests/test_models.py
from src.models import ContactRecord, EnrichmentResult, ConfidenceScore, SourceTier

def test_confidence_score_from_tier1():
    score = ConfidenceScore(value=85, tier=SourceTier.TIER_1, source="dns_mx")
    assert score.value == 85
    assert score.tier == SourceTier.TIER_1
    assert score.is_high_confidence()

def test_confidence_score_from_tier4_is_low():
    score = ConfidenceScore(value=25, tier=SourceTier.TIER_4, source="pattern_guess")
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
