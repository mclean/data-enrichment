# tests/test_web_scraper.py
from src.enrichers.web_scraper import WebScraperEnricher
from config import Config

def test_web_scraper_name():
    e = WebScraperEnricher(config=Config.from_env(), cache=None)
    assert e.name == "web_scraper"

def test_generate_email_patterns():
    e = WebScraperEnricher(config=Config.from_env(), cache=None)
    patterns = e._generate_email_patterns("John", "Doe", "acme.com")
    assert "john.doe@acme.com" in patterns
    assert "jdoe@acme.com" in patterns
    assert "john@acme.com" in patterns
    assert "johnd@acme.com" in patterns

def test_generate_email_patterns_empty_name():
    e = WebScraperEnricher(config=Config.from_env(), cache=None)
    patterns = e._generate_email_patterns("", "", "acme.com")
    assert len(patterns) == 0

def test_extract_domain_from_url():
    e = WebScraperEnricher(config=Config.from_env(), cache=None)
    assert e._extract_domain("https://www.acme.com/about") == "acme.com"
    assert e._extract_domain("http://sdhomedesigns.com/publications/") == "sdhomedesigns.com"
