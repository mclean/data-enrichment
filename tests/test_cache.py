import os
import tempfile
from src.utils.cache import LookupCache

def test_cache_set_and_get():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name
    try:
        cache = LookupCache(db_path, expiry_days=7)
        cache.set("email_mx", "test@example.com", {"valid": True, "mx": "mx.example.com"})
        result = cache.get("email_mx", "test@example.com")
        assert result is not None
        assert result["valid"] is True
    finally:
        cache.close()
        os.unlink(db_path)

def test_cache_returns_none_for_missing():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name
    try:
        cache = LookupCache(db_path, expiry_days=7)
        result = cache.get("email_mx", "nonexistent@example.com")
        assert result is None
    finally:
        cache.close()
        os.unlink(db_path)

def test_cache_expired_returns_none():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name
    try:
        cache = LookupCache(db_path, expiry_days=0)  # immediate expiry
        cache.set("email_mx", "test@example.com", {"valid": True})
        result = cache.get("email_mx", "test@example.com")
        assert result is None
    finally:
        cache.close()
        os.unlink(db_path)

def test_cache_clear():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name
    try:
        cache = LookupCache(db_path, expiry_days=7)
        cache.set("email_mx", "test@example.com", {"valid": True})
        cache.clear()
        result = cache.get("email_mx", "test@example.com")
        assert result is None
    finally:
        cache.close()
        os.unlink(db_path)

def test_cache_clear_by_type():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name
    try:
        cache = LookupCache(db_path, expiry_days=7)
        cache.set("email_mx", "a@example.com", {"valid": True})
        cache.set("phone", "555-1234", {"valid": True})
        count = cache.clear_by_type("email_mx")
        assert count == 1
        assert cache.get("email_mx", "a@example.com") is None
        assert cache.get("phone", "555-1234") is not None
        cache.close()
    finally:
        os.unlink(db_path)

def test_cache_age_in_days():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name
    try:
        cache = LookupCache(db_path, expiry_days=7)
        cache.set("email_mx", "test@example.com", {"valid": True})
        age = cache.age_in_days("email_mx", "test@example.com")
        assert age is not None
        assert age < 1  # just created
    finally:
        cache.close()
        os.unlink(db_path)
