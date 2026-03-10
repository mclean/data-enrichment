# tests/test_phone_validator.py
from src.enrichers.phone_validator import PhoneValidator
from src.models import ContactRecord, SourceTier
from config import Config

def test_phone_validator_name():
    v = PhoneValidator(config=Config.from_env(), cache=None)
    assert v.name == "phone_validator"

def test_valid_us_phone():
    v = PhoneValidator(config=Config.from_env(), cache=None)
    result = v._validate_phone("(972) 786-5849")
    assert result is not None
    assert result["valid"] is True
    assert result["country_code"] == "US"

def test_invalid_phone():
    v = PhoneValidator(config=Config.from_env(), cache=None)
    result = v._validate_phone("not a phone")
    assert result is not None
    assert result["valid"] is False

def test_empty_phone():
    v = PhoneValidator(config=Config.from_env(), cache=None)
    result = v._validate_phone("")
    assert result is None

def test_enrich_with_phone():
    v = PhoneValidator(config=Config.from_env(), cache=None)
    record = ContactRecord(original_data={"Phone": "(314) 616-2497"}, row_index=0)
    results = v.enrich(record, phone_column="Phone")
    assert len(results) == 2
    assert results[0].field == "phone"
    assert results[0].scores[0].tier == SourceTier.TIER_1

def test_validate_phone_includes_national_format():
    v = PhoneValidator(config=Config.from_env(), cache=None)
    result = v._validate_phone("(972) 786-5849")
    assert "national" in result
    assert "972" in result["national"]

def test_enrich_includes_formatted_phone():
    v = PhoneValidator(config=Config.from_env(), cache=None)
    record = ContactRecord(original_data={"Phone": "(972) 786-5849"}, row_index=0)
    results = v.enrich(record, phone_column="Phone")
    fields = [r.field for r in results]
    assert "phone" in fields
    assert "phone_formatted" in fields
