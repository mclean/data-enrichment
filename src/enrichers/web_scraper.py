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

        if not self._domain_has_mx(domain):
            self._cache_set(cache_key, {"email": None, "confidence": 0})
            return []

        patterns = self._generate_email_patterns(first, last, domain)
        if not patterns:
            return []

        best_guess = patterns[0]
        r = EnrichmentResult(field="email_pattern", value=best_guess)
        r.add_score(ConfidenceScore(value=30, tier=SourceTier.TIER_4, source="email_pattern_guess"))
        self._cache_set(cache_key, {"email": best_guess, "confidence": 30})
        return [r]
