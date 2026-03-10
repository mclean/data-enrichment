# src/enrichers/phone_validator.py
import phonenumbers
from phonenumbers import carrier, geocoder
from src.enrichers.base import BaseEnricher
from src.models import ContactRecord, EnrichmentResult, ConfidenceScore, SourceTier


class PhoneValidator(BaseEnricher):
    @property
    def name(self) -> str:
        return "phone_validator"

    def _validate_phone(self, phone: str, default_region: str = "US") -> dict | None:
        if not phone or not phone.strip():
            return None
        try:
            parsed = phonenumbers.parse(phone.strip(), default_region)
            is_valid = phonenumbers.is_valid_number(parsed)
            formatted = phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
            national = phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.NATIONAL)
            region = geocoder.country_name_for_number(parsed, "en")
            country_code = phonenumbers.region_code_for_number(parsed) or default_region
            phone_carrier = ""
            try:
                phone_carrier = carrier.name_for_number(parsed, "en")
            except Exception:
                pass
            return {
                "valid": is_valid,
                "formatted": formatted,
                "national": national,
                "country_code": country_code,
                "region": region,
                "carrier": phone_carrier,
                "number_type": phonenumbers.number_type(parsed),
            }
        except phonenumbers.NumberParseException:
            return {
                "valid": False,
                "formatted": phone,
                "country_code": "",
                "region": "",
                "carrier": "",
                "number_type": -1,
            }

    def enrich(self, record: ContactRecord, phone_column: str = "Phone") -> list[EnrichmentResult]:
        phone = record.original_data.get(phone_column, "").strip()
        if not phone:
            return []

        cached = self._cache_get(phone)
        if cached is not None:
            result = EnrichmentResult(field="phone", value=cached.get("formatted", phone))
            cache_age = self._cache_age(phone)
            penalty = int((cache_age or 0) / 7) * 5
            score = max(0, cached.get("confidence", 0) - penalty)
            result.add_score(ConfidenceScore(
                value=score, tier=SourceTier(cached.get("tier", 1)), source="cache"
            ))
            return [result]

        validation = self._validate_phone(phone)
        if validation is None:
            return []

        result = EnrichmentResult(field="phone", value=validation["formatted"])

        if validation["valid"]:
            confidence = 90
            result.add_score(ConfidenceScore(
                value=confidence, tier=SourceTier.TIER_1, source="phonenumbers_valid"
            ))
            self._cache_set(phone, {
                "confidence": confidence, "tier": 1, "source": "phonenumbers",
                "formatted": validation["formatted"], "carrier": validation["carrier"],
                "valid": True,
            })
        else:
            confidence = 15
            result.add_score(ConfidenceScore(
                value=confidence, tier=SourceTier.TIER_4, source="phonenumbers_invalid"
            ))
            self._cache_set(phone, {
                "confidence": confidence, "tier": 4, "source": "phonenumbers",
                "formatted": validation["formatted"], "carrier": "", "valid": False,
            })

        results = [result]
        if validation["valid"] and validation.get("national"):
            fmt_result = EnrichmentResult(field="phone_formatted", value=validation["national"])
            fmt_result.add_score(ConfidenceScore(
                value=confidence, tier=SourceTier.TIER_1, source="phonenumbers_national"
            ))
            results.append(fmt_result)
        return results
