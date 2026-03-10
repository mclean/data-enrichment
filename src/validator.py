# src/validator.py
import logging
from src.models import ContactRecord, EnrichmentResult

logger = logging.getLogger(__name__)

class Validator:
    def __init__(self, min_confidence: int = 40):
        self.min_confidence = min_confidence

    def merge_results(self, results: list[EnrichmentResult]) -> list[EnrichmentResult]:
        by_field: dict[str, list[EnrichmentResult]] = {}
        for r in results:
            by_field.setdefault(r.field, []).append(r)

        merged = []
        for field, field_results in by_field.items():
            if len(field_results) == 1:
                merged.append(field_results[0])
                continue

            by_value: dict[str, list[EnrichmentResult]] = {}
            for r in field_results:
                key = (r.value or "").lower().strip()
                by_value.setdefault(key, []).append(r)

            if len(by_value) == 1:
                primary = field_results[0]
                for other in field_results[1:]:
                    for score in other.scores:
                        primary.add_score(score)
                merged.append(primary)
            else:
                all_results = sorted(field_results, key=lambda r: max((s.value for s in r.scores), default=0), reverse=True)
                primary = all_results[0]
                for other in all_results[1:]:
                    for score in other.scores:
                        primary.add_conflict(other.value or "", score)
                merged.append(primary)

        return merged

    def apply_thresholds(self, record: ContactRecord) -> ContactRecord:
        filtered_enrichments = {}
        for field, result in record.enrichments.items():
            confidence = result.final_confidence()
            if confidence >= self.min_confidence:
                filtered_enrichments[field] = result
            else:
                logger.debug(f"Row {record.row_index}: dropped {field} (confidence {confidence} < {self.min_confidence})")
        record.enrichments = filtered_enrichments
        return record
