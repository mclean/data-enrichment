# src/pipeline.py
import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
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
from src.enrichers.bio_email_extractor import BioEmailExtractor
from src.utils.rate_limiter import RateLimiter

logger = logging.getLogger(__name__)

class EnrichmentPipeline:
    def __init__(self, config, cache_path: str = "cache.db"):
        self.config = config
        self.cache = LookupCache(cache_path, expiry_days=config.cache_expiry_days)
        self.validator = Validator(min_confidence=config.min_confidence)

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
        self.enrichers = [e for e in self.enrichers if e.is_available()]

    def get_enricher_names_for_schema(self, schema_type: SchemaType) -> list[str]:
        person_enrichers = {"email_verifier", "phone_validator", "social_enricher", "web_scraper", "bio_email_extractor"}
        company_enrichers = {"email_verifier", "phone_validator", "company_enricher", "social_enricher"}
        if schema_type == SchemaType.COMPANY:
            applicable = company_enrichers
        else:
            applicable = person_enrichers
        return [e.name for e in self.enrichers if e.name in applicable]

    def _build_enricher_kwargs(self, enricher: BaseEnricher, schema: DetectedSchema) -> dict:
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
        elif enricher.name == "bio_email_extractor":
            if "bio" in fm:
                kwargs["bio_column"] = fm["bio"]
            if "email" in fm:
                kwargs["email_column"] = fm["email"]
        return kwargs

    def process_record(self, record: ContactRecord, schema: DetectedSchema) -> ContactRecord:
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

        merged = self.validator.merge_results(all_results)
        for result in merged:
            record.add_enrichment(result)
        record = self.validator.apply_thresholds(record)
        return record

    def process_records_batch(self, records: list[ContactRecord], schema: DetectedSchema,
                               max_workers: int = 5) -> list[ContactRecord]:
        """Process multiple records concurrently using thread pool."""
        results = [None] * len(records)

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_idx = {
                executor.submit(self.process_record, record, schema): i
                for i, record in enumerate(records)
            }
            for future in as_completed(future_to_idx):
                idx = future_to_idx[future]
                try:
                    results[idx] = future.result()
                except Exception as e:
                    logger.error(f"Failed to process record {records[idx].row_index}: {e}")
                    results[idx] = records[idx]  # Return original on failure

        return results

    def close(self) -> None:
        self.cache.close()

    def clear_cache(self) -> None:
        self.cache.clear()
        logger.info("Cache cleared.")

    def get_stats(self) -> dict:
        return {
            "enrichers_loaded": len(self.enrichers),
            "enricher_names": [e.name for e in self.enrichers],
        }
