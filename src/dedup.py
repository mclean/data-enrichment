# src/dedup.py
import logging
from collections import defaultdict
import pandas as pd

logger = logging.getLogger(__name__)

def detect_duplicates(df: pd.DataFrame, email_col: str | None = None,
                      phone_col: str | None = None) -> pd.DataFrame:
    """Add 'duplicate_of' column flagging rows that share email or phone with earlier rows.

    Returns the DataFrame with 'duplicate_of' column added. Value is empty string for
    unique rows, or a semicolon-delimited list of matching row indices for duplicates.
    """
    email_seen: dict[str, int] = {}  # normalized email -> first row index
    phone_seen: dict[str, int] = {}  # normalized phone -> first row index
    duplicate_flags: list[str] = []

    for idx, row in df.iterrows():
        matches = []

        if email_col and email_col in df.columns:
            email = str(row.get(email_col, "")).strip().lower()
            if email and email != "nan":
                if email in email_seen:
                    matches.append(f"email_match:row_{email_seen[email]}")
                else:
                    email_seen[email] = idx

        if phone_col and phone_col in df.columns:
            # Normalize phone: strip non-digits
            phone = "".join(c for c in str(row.get(phone_col, "")) if c.isdigit())
            if phone and len(phone) >= 7:
                if phone in phone_seen:
                    matches.append(f"phone_match:row_{phone_seen[phone]}")
                else:
                    phone_seen[phone] = idx

        duplicate_flags.append("; ".join(matches))

    df = df.copy()
    df["duplicate_of"] = duplicate_flags

    dup_count = sum(1 for f in duplicate_flags if f)
    if dup_count > 0:
        logger.info(f"Found {dup_count} potential duplicate rows")

    return df
