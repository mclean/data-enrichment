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
            if email.lower().endswith((".png", ".jpg", ".gif", ".svg", ".css", ".js")):
                continue
            result = EnrichmentResult(field="alt_email", value=email)
            result.add_score(ConfidenceScore(
                value=55, tier=SourceTier.TIER_3, source="bio_text_extraction",
            ))
            return [result]

        return []
