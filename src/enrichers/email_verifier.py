# src/enrichers/email_verifier.py
import re
import dns.resolver
from src.enrichers.base import BaseEnricher
from src.models import ContactRecord, EnrichmentResult, ConfidenceScore, SourceTier

EMAIL_RE = re.compile(r"^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$")


class EmailVerifier(BaseEnricher):
    def __init__(self, config, cache=None, **kwargs):
        super().__init__(config, cache, **kwargs)
        self._domain_mx_cache: dict[str, bool] = {}

    def _check_mx_cached(self, domain: str) -> bool:
        if domain in self._domain_mx_cache:
            return self._domain_mx_cache[domain]
        result = self._check_mx(domain)
        self._domain_mx_cache[domain] = result
        return result

    @property
    def name(self) -> str:
        return "email_verifier"

    def _is_valid_format(self, email: str) -> bool:
        if not email or not isinstance(email, str):
            return False
        return bool(EMAIL_RE.match(email.strip()))

    def _check_mx(self, domain: str) -> bool:
        try:
            answers = dns.resolver.resolve(domain, "MX")
            return len(answers) > 0
        except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN,
                dns.resolver.NoNameservers, dns.exception.Timeout, Exception):
            return False

    def _get_mx_host(self, domain: str) -> str | None:
        """Get the primary MX host for a domain."""
        try:
            import dns.resolver
            answers = dns.resolver.resolve(domain, "MX")
            # Sort by preference (lowest = highest priority)
            mx_records = sorted(answers, key=lambda r: r.preference)
            if mx_records:
                return str(mx_records[0].exchange).rstrip(".")
        except Exception:
            pass
        return None

    def _check_smtp(self, email: str, mx_host: str) -> dict | None:
        """Attempt SMTP RCPT TO verification. Returns result dict or None on failure."""
        import smtplib
        try:
            with smtplib.SMTP(mx_host, 25, timeout=10) as smtp:
                smtp.helo("verify.local")
                smtp.mail("verify@verify.local")
                code, _ = smtp.rcpt(email)
                return {
                    "deliverable": code == 250,
                    "smtp_code": code,
                }
        except (smtplib.SMTPException, OSError, TimeoutError) as e:
            self.logger.debug(f"SMTP check failed for {email} via {mx_host}: {e}")
            return None

    def _check_hunter(self, email: str) -> dict | None:
        if not self.config or not self.config.hunter_api_key:
            return None
        import requests
        try:
            self._rate_limit()
            resp = requests.get(
                "https://api.hunter.io/v2/email-verifier",
                params={"email": email, "api_key": self.config.hunter_api_key},
                timeout=10,
            )
            if resp.status_code == 200:
                data = resp.json().get("data", {})
                return {
                    "status": data.get("status"),
                    "score": data.get("score"),
                    "result": data.get("result"),
                }
        except Exception as e:
            self.logger.warning(f"Hunter.io API error for {email}: {e}")
        return None

    def enrich(self, record: ContactRecord, email_column: str = "Email") -> list[EnrichmentResult]:
        email = record.original_data.get(email_column, "").strip()
        if not email:
            return []

        results = []
        result = EnrichmentResult(field="email", value=email)

        cached = self._cache_get(email)
        if cached is not None:
            cache_age = self._cache_age(email)
            freshness_penalty = int((cache_age or 0) / 7) * 5
            score = max(0, cached.get("confidence", 0) - freshness_penalty)
            result.add_score(ConfidenceScore(
                value=score, tier=SourceTier(cached.get("tier", 1)),
                source=f"cache ({cached.get('source', 'unknown')})",
            ))
            results.append(result)
            return results

        if not self._is_valid_format(email):
            self.logger.info(f"Invalid email format: {email}")
            return []

        domain = email.split("@")[1]
        has_mx = self._check_mx_cached(domain)
        if has_mx:
            mx_score = 85
            result.add_score(ConfidenceScore(value=mx_score, tier=SourceTier.TIER_1, source="dns_mx"))
            self._cache_set(email, {"confidence": mx_score, "tier": 1, "source": "dns_mx", "valid": True})
        else:
            result.add_score(ConfidenceScore(value=20, tier=SourceTier.TIER_4, source="dns_mx_fail"))
            self._cache_set(email, {"confidence": 20, "tier": 4, "source": "dns_mx_fail", "valid": False})

        # Tier 1: SMTP RCPT TO verification (if MX passed)
        if has_mx:
            mx_host = self._get_mx_host(domain)
            if mx_host:
                self._rate_limit()
                smtp_result = self._check_smtp(email, mx_host)
                if smtp_result:
                    if smtp_result["deliverable"]:
                        result.add_score(ConfidenceScore(
                            value=95, tier=SourceTier.TIER_1, source="smtp_rcpt_verified"
                        ))
                        self._cache_set(email, {
                            "confidence": 95, "tier": 1,
                            "source": "smtp_rcpt_verified", "valid": True
                        })
                    else:
                        # SMTP says not deliverable — reduce confidence
                        result.add_score(ConfidenceScore(
                            value=30, tier=SourceTier.TIER_4, source="smtp_rcpt_rejected"
                        ))

        hunter_result = self._check_hunter(email)
        if hunter_result:
            hunter_score = hunter_result.get("score", 0)
            if hunter_score >= 80:
                tier = SourceTier.TIER_2
                confidence = min(79, hunter_score)
            elif hunter_score >= 50:
                tier = SourceTier.TIER_3
                confidence = hunter_score
            else:
                tier = SourceTier.TIER_4
                confidence = hunter_score
            result.add_score(ConfidenceScore(value=confidence, tier=tier, source="hunter_io"))

        results.append(result)
        return results
