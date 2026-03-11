# src/models.py
from dataclasses import dataclass, field
from enum import IntEnum
from datetime import datetime, timezone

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
REVIEW_THRESHOLD = 30

@dataclass
class ConfidenceScore:
    value: int
    tier: SourceTier
    source: str
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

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
        flags = []
        for name, e in self.enrichments.items():
            if e.has_conflict:
                conflict_values = [v for v, _ in e.conflicts]
                flags.append(f"{name} conflict: sources disagree (got '{e.value}' vs '{', '.join(conflict_values)}')")
            elif e.final_confidence() < REVIEW_THRESHOLD:
                flags.append(f"{name}: very low confidence ({e.final_confidence()}) from {', '.join(s.source for s in e.scores)}")
        return flags
