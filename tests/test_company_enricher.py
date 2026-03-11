# tests/test_company_enricher.py
from src.enrichers.company_enricher import CompanyEnricher
from src.models import ContactRecord
from config import Config

def test_company_enricher_name():
    e = CompanyEnricher(config=Config.from_env(), cache=None)
    assert e.name == "company_enricher"

def test_extract_emails_from_html():
    e = CompanyEnricher(config=Config.from_env(), cache=None)
    html = '<html><body>Contact us at info@example.com or sales@example.com</body></html>'
    emails = e._extract_emails_from_html(html)
    assert "info@example.com" in emails
    assert "sales@example.com" in emails

def test_extract_phones_from_html():
    e = CompanyEnricher(config=Config.from_env(), cache=None)
    html = '<html><body>Call (555) 123-4567 or 800-555-0199</body></html>'
    phones = e._extract_phones_from_html(html)
    assert len(phones) >= 1

def test_no_enrich_without_website():
    e = CompanyEnricher(config=Config.from_env(), cache=None)
    record = ContactRecord(original_data={"Company Name": "Test Corp"}, row_index=0)
    results = e.enrich(record, website_column="Website")
    assert len(results) == 0

def test_find_contact_page_by_link_text():
    """Should find contact page from link text, not just href."""
    e = CompanyEnricher(config=Config.from_env(), cache=None)
    html = '<html><body><a href="/our-team-page">Get In Touch</a></body></html>'
    result = e._find_contact_page("https://example.com", html)
    assert result == "https://example.com/our-team-page"

def test_find_contact_page_common_patterns():
    """Should try common URL patterns when no link found."""
    e = CompanyEnricher(config=Config.from_env(), cache=None)
    html = '<html><body><p>No links here</p></body></html>'
    # Returns list of fallback URLs to try
    fallbacks = e._get_contact_page_fallbacks("https://example.com")
    assert "https://example.com/contact" in fallbacks
    assert "https://example.com/about" in fallbacks
    assert "https://example.com/contact-us" in fallbacks

def test_find_contact_page_broader_keywords():
    """Should match broader set of contact-related keywords in href."""
    e = CompanyEnricher(config=Config.from_env(), cache=None)
    html = '<html><body><a href="/connect-with-us">Connect</a></body></html>'
    result = e._find_contact_page("https://example.com", html)
    assert result is not None
