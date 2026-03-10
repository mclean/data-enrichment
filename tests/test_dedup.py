# tests/test_dedup.py
import pandas as pd
from src.dedup import detect_duplicates

def test_detects_duplicate_emails():
    df = pd.DataFrame({
        "Email": ["alice@example.com", "bob@example.com", "alice@example.com"],
        "Name": ["Alice", "Bob", "Alice2"],
    })
    result = detect_duplicates(df, email_col="Email")
    assert "duplicate_of" in result.columns
    assert result.iloc[0]["duplicate_of"] == ""
    assert result.iloc[1]["duplicate_of"] == ""
    assert "email_match" in result.iloc[2]["duplicate_of"]

def test_detects_duplicate_phones():
    df = pd.DataFrame({
        "Phone": ["(555) 123-4567", "555-987-6543", "(555) 123-4567"],
        "Name": ["Alice", "Bob", "Charlie"],
    })
    result = detect_duplicates(df, phone_col="Phone")
    assert result.iloc[0]["duplicate_of"] == ""
    assert "phone_match" in result.iloc[2]["duplicate_of"]

def test_no_duplicates():
    df = pd.DataFrame({
        "Email": ["a@example.com", "b@example.com", "c@example.com"],
    })
    result = detect_duplicates(df, email_col="Email")
    assert all(result["duplicate_of"] == "")

def test_handles_missing_columns():
    df = pd.DataFrame({"Name": ["Alice"]})
    result = detect_duplicates(df, email_col="Email", phone_col="Phone")
    assert "duplicate_of" in result.columns
    assert result.iloc[0]["duplicate_of"] == ""

def test_case_insensitive_email():
    df = pd.DataFrame({
        "Email": ["Alice@Example.COM", "bob@example.com", "alice@example.com"],
    })
    result = detect_duplicates(df, email_col="Email")
    assert "email_match" in result.iloc[2]["duplicate_of"]
