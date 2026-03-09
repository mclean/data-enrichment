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
        if not url:
            return ""
        parsed = urlparse(url.strip())
        return urlunparse((parsed.scheme, parsed.netloc, parsed.path.rstrip("/") + "/", "", "", ""))

    def _check_url_reachable(self, url: str) -> bool:
        try:
            resp = requests.head(url, timeout=10, allow_redirects=True, headers={"User-Agent": "Mozilla/5.0 (compatible; DataEnrichmentBot/1.0)"})
            return resp.status_code < 400
        except Exception:
            return False

    def enrich(self, record: ContactRecord,
               linkedin_column: str = "LinkedIn",
               facebook_column: str = "Facebook",
               instagram_column: str = "Instagram") -> list[EnrichmentResult]:
        results = []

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

        facebook = record.original_data.get(facebook_column, "").strip()
        if facebook:
            r = EnrichmentResult(field="facebook_verified", value=self._normalize_url(facebook))
            reachable = self._check_url_reachable(facebook)
            score = 60 if reachable else 25
            tier = SourceTier.TIER_2 if reachable else SourceTier.TIER_4
            r.add_score(ConfidenceScore(value=score, tier=tier, source="facebook_head_check"))
            results.append(r)

        instagram = record.original_data.get(instagram_column, "").strip()
        if instagram:
            r = EnrichmentResult(field="instagram_verified", value=self._normalize_url(instagram))
            reachable = self._check_url_reachable(instagram)
            score = 60 if reachable else 25
            tier = SourceTier.TIER_2 if reachable else SourceTier.TIER_4
            r.add_score(ConfidenceScore(value=score, tier=tier, source="instagram_head_check"))
            results.append(r)

        return results
