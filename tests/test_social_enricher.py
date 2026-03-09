# tests/test_social_enricher.py
from src.enrichers.social_enricher import SocialEnricher
from src.models import ContactRecord, SourceTier
from config import Config

def test_social_enricher_name():
    e = SocialEnricher(config=Config.from_env(), cache=None)
    assert e.name == "social_enricher"

def test_validate_linkedin_url_format():
    e = SocialEnricher(config=Config.from_env(), cache=None)
    assert e._is_valid_linkedin_url("https://www.linkedin.com/in/johndoe/")
    assert e._is_valid_linkedin_url("https://linkedin.com/company/acme/")
    assert not e._is_valid_linkedin_url("https://facebook.com/johndoe")
    assert not e._is_valid_linkedin_url("")
    assert not e._is_valid_linkedin_url("not a url")

def test_normalize_social_urls():
    e = SocialEnricher(config=Config.from_env(), cache=None)
    assert "linkedin.com" in e._normalize_url("https://www.linkedin.com/in/johndoe/?viewAsMember=true")

def test_enrich_with_no_social_data():
    e = SocialEnricher(config=Config.from_env(), cache=None)
    record = ContactRecord(original_data={}, row_index=0)
    results = e.enrich(record)
    assert len(results) == 0
