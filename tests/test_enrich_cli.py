# tests/test_enrich_cli.py
import os
import sys
import tempfile
import pandas as pd

def test_cli_imports():
    import enrich
    assert hasattr(enrich, "main")

def test_cli_processes_csv(tmp_path):
    input_csv = tmp_path / "Unprocessed" / "test_input.csv"
    input_csv.parent.mkdir(parents=True)
    df = pd.DataFrame({
        "First Name": ["Test"],
        "Last Name": ["User"],
        "Email": ["test@gmail.com"],
        "Phone": ["(555) 123-4567"],
        "LinkedIn": [""],
    })
    df.to_csv(str(input_csv), index=False)

    enriched_dir = tmp_path / "Enriched"
    enriched_dir.mkdir()

    from enrich import process_file
    from config import Config
    config = Config.from_env()
    config.min_confidence = 0
    cache_path = str(tmp_path / "test_cache.db")

    process_file(str(input_csv), str(enriched_dir), config, cache_path)

    output_files = list(enriched_dir.glob("*.csv"))
    assert len(output_files) == 1
    result = pd.read_csv(str(output_files[0]))
    assert len(result) == 1
    assert "enrichment_timestamp" in result.columns
    assert "overall_confidence" in result.columns
