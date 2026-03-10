# tests/test_email_verifier.py
from src.enrichers.email_verifier import EmailVerifier
from src.models import ContactRecord, SourceTier
from config import Config

def test_email_verifier_name():
    config = Config.from_env()
    verifier = EmailVerifier(config=config, cache=None)
    assert verifier.name == "email_verifier"

def test_email_format_validation_valid():
    verifier = EmailVerifier(config=Config.from_env(), cache=None)
    assert verifier._is_valid_format("user@example.com")

def test_email_format_validation_invalid():
    verifier = EmailVerifier(config=Config.from_env(), cache=None)
    assert not verifier._is_valid_format("not-an-email")
    assert not verifier._is_valid_format("")
    assert not verifier._is_valid_format("@example.com")
    assert not verifier._is_valid_format("user@")

def test_mx_lookup_real_domain():
    verifier = EmailVerifier(config=Config.from_env(), cache=None)
    has_mx = verifier._check_mx("gmail.com")
    assert has_mx is True

def test_mx_lookup_nonexistent_domain():
    verifier = EmailVerifier(config=Config.from_env(), cache=None)
    has_mx = verifier._check_mx("this-domain-does-not-exist.invalid")
    assert has_mx is False

def test_enrich_with_valid_email():
    config = Config.from_env()
    verifier = EmailVerifier(config=config, cache=None)
    record = ContactRecord(original_data={"Email": "test@gmail.com"}, row_index=0)
    results = verifier.enrich(record, email_column="Email")
    assert len(results) >= 1
    email_result = results[0]
    assert email_result.field == "email"
    assert email_result.scores[0].tier == SourceTier.TIER_1

def test_domain_mx_cache_avoids_duplicate_lookups():
    config = Config.from_env()
    verifier = EmailVerifier(config=config, cache=None)
    verifier._check_mx_cached("gmail.com")
    result = verifier._check_mx_cached("gmail.com")
    assert result is True
    assert "gmail.com" in verifier._domain_mx_cache

def test_enrich_with_no_email():
    config = Config.from_env()
    verifier = EmailVerifier(config=config, cache=None)
    record = ContactRecord(original_data={"Email": ""}, row_index=0)
    results = verifier.enrich(record, email_column="Email")
    assert len(results) == 0

def test_get_mx_host_real_domain():
    config = Config.from_env()
    verifier = EmailVerifier(config=config, cache=None)
    mx_host = verifier._get_mx_host("gmail.com")
    assert mx_host is not None
    assert "google" in mx_host.lower() or "gmail" in mx_host.lower()

def test_get_mx_host_invalid_domain():
    config = Config.from_env()
    verifier = EmailVerifier(config=config, cache=None)
    mx_host = verifier._get_mx_host("this-domain-does-not-exist.invalid")
    assert mx_host is None

def test_check_smtp_returns_none_on_timeout():
    """SMTP to a non-existent host should return None (timeout/error), not crash."""
    config = Config.from_env()
    verifier = EmailVerifier(config=config, cache=None)
    result = verifier._check_smtp("test@example.com", "nonexistent.invalid")
    assert result is None
