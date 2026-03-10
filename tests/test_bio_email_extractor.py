from src.enrichers.bio_email_extractor import BioEmailExtractor
from src.models import ContactRecord, SourceTier
from config import Config

def test_bio_extractor_name():
    e = BioEmailExtractor(config=Config.from_env(), cache=None)
    assert e.name == "bio_email_extractor"

def test_extracts_email_from_bio():
    e = BioEmailExtractor(config=Config.from_env(), cache=None)
    record = ContactRecord(
        original_data={
            "Bio": "Contact me. Alternative email: john.riley@mercurymedicalgroup.com",
            "Email": "johntriley@me.com",
        },
        row_index=0,
    )
    results = e.enrich(record, bio_column="Bio", email_column="Email")
    assert len(results) == 1
    assert results[0].value == "john.riley@mercurymedicalgroup.com"
    assert results[0].field == "alt_email"

def test_skips_if_bio_email_matches_primary():
    e = BioEmailExtractor(config=Config.from_env(), cache=None)
    record = ContactRecord(
        original_data={
            "Bio": "Reach me at johntriley@me.com for details.",
            "Email": "johntriley@me.com",
        },
        row_index=0,
    )
    results = e.enrich(record, bio_column="Bio", email_column="Email")
    assert len(results) == 0

def test_no_result_for_empty_bio():
    e = BioEmailExtractor(config=Config.from_env(), cache=None)
    record = ContactRecord(original_data={"Bio": "", "Email": "x@y.com"}, row_index=0)
    results = e.enrich(record, bio_column="Bio", email_column="Email")
    assert len(results) == 0
