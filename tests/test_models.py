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
