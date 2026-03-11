# src/enrichers/company_enricher.py
import re
import requests
from bs4 import BeautifulSoup
from src.enrichers.base import BaseEnricher
from src.models import ContactRecord, EnrichmentResult, ConfidenceScore, SourceTier

EMAIL_PATTERN = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")
PHONE_PATTERN = re.compile(r"[\(]?\d{3}[\)]?[\s.\-]?\d{3}[\s.\-]?\d{4}")

IGNORE_EMAIL_PATTERNS = {"noreply@", "no-reply@", "mailer-daemon@", "postmaster@", "webmaster@"}

class CompanyEnricher(BaseEnricher):
    CONTACT_KEYWORDS = ["contact", "about", "reach", "connect", "get-in-touch", "get in touch",
                         "reach-us", "reach us", "talk-to-us", "talk to us", "support", "help"]

    @property
    def name(self) -> str:
        return "company_enricher"

    def _fetch_page(self, url: str) -> str | None:
        try:
            if not url.startswith(("http://", "https://")):
                url = "https://" + url
            self._rate_limit()
            resp = requests.get(url, timeout=10, headers={"User-Agent": "Mozilla/5.0 (compatible; DataEnrichmentBot/1.0)"})
            resp.raise_for_status()
            return resp.text
        except Exception as e:
            self.logger.warning(f"Failed to fetch {url}: {e}")
            return None

    def _extract_emails_from_html(self, html: str) -> list[str]:
        emails = EMAIL_PATTERN.findall(html)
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
        for link in soup.find_all("a", href=True):
            href = link["href"].lower()
            text = link.get_text(strip=True).lower()
            # Check both href path and link text
            if any(kw in href for kw in self.CONTACT_KEYWORDS) or any(kw in text for kw in self.CONTACT_KEYWORDS):
                full_url = href if href.startswith("http") else base_url.rstrip("/") + "/" + href.lstrip("/")
                return full_url
        return None

    def _get_contact_page_fallbacks(self, base_url: str) -> list[str]:
        base = base_url.rstrip("/")
        return [
            f"{base}/contact",
            f"{base}/contact-us",
            f"{base}/about",
            f"{base}/about-us",
            f"{base}/connect",
        ]

    def enrich(self, record: ContactRecord, website_column: str = "Website") -> list[EnrichmentResult]:
        website = record.original_data.get(website_column, "").strip()
        if not website:
            return []

        cached = self._cache_get(website)
        if cached is not None:
            results = []
            for field_name, field_data in cached.items():
                if isinstance(field_data, dict) and "value" in field_data:
                    r = EnrichmentResult(field=field_name, value=field_data["value"])
                    cache_age = self._cache_age(website)
                    penalty = int((cache_age or 0) / 7) * 5
                    score = max(0, field_data.get("confidence", 0) - penalty)
                    r.add_score(ConfidenceScore(value=score, tier=SourceTier(field_data.get("tier", 3)), source="cache"))
                    results.append(r)
            return results

        html = self._fetch_page(website)
        if html is None:
            return []

        results = []
        cache_data = {}

        all_html = html
        contact_url = self._find_contact_page(website, html)
        if contact_url:
            contact_html = self._fetch_page(contact_url)
            if contact_html:
                all_html = html + " " + contact_html
        else:
            # Try common URL patterns as fallback
            for fallback_url in self._get_contact_page_fallbacks(website):
                contact_html = self._fetch_page(fallback_url)
                if contact_html:
                    all_html = html + " " + contact_html
                    break

        emails = self._extract_emails_from_html(all_html)
        if emails:
            r = EnrichmentResult(field="company_email", value=emails[0])
            r.add_score(ConfidenceScore(value=50, tier=SourceTier.TIER_3, source="website_scrape"))
            results.append(r)
            cache_data["company_email"] = {"value": emails[0], "confidence": 50, "tier": 3}

        phones = self._extract_phones_from_html(all_html)
        if phones:
            r = EnrichmentResult(field="company_phone", value=phones[0])
            r.add_score(ConfidenceScore(value=45, tier=SourceTier.TIER_3, source="website_scrape"))
            results.append(r)
            cache_data["company_phone"] = {"value": phones[0], "confidence": 45, "tier": 3}

        soup = BeautifulSoup(html, "html.parser")
        meta_desc = soup.find("meta", attrs={"name": "description"})
        if meta_desc and meta_desc.get("content"):
            desc = meta_desc["content"].strip()
            if len(desc) > 10:
                r = EnrichmentResult(field="company_description", value=desc)
                r.add_score(ConfidenceScore(value=55, tier=SourceTier.TIER_3, source="website_meta"))
                results.append(r)
                cache_data["company_description"] = {"value": desc, "confidence": 55, "tier": 3}

        if cache_data:
            self._cache_set(website, cache_data)

        return results
