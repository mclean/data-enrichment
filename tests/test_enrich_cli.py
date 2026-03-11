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


def test_cli_output_has_confidence_tier():
    """Output should include confidence_tier column."""
    import tempfile, os
    import pandas as pd
    from config import Config
    from enrich import process_file

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        input_path = os.path.join(tmpdir, "test.csv")
        enriched_dir = os.path.join(tmpdir, "Enriched")
        os.makedirs(enriched_dir)

        df = pd.DataFrame({
            "First Name": ["John"],
            "Last Name": ["Smith"],
            "Email": ["test@gmail.com"],
        })
        df.to_csv(input_path, index=False)

        config = Config.from_env()
        config.min_confidence = 0
        cache_path = os.path.join(tmpdir, "cache.db")
        stats = process_file(input_path, enriched_dir, config, cache_path)
        result = pd.read_csv(stats["output_file"])

        assert "confidence_tier" in result.columns
        assert result.iloc[0]["confidence_tier"] in ["High", "Medium", "Low"]


def test_cli_output_has_enrichment_summary():
    """Output should include enrichment_summary column."""
    import tempfile, os
    import pandas as pd
    from config import Config
    from enrich import process_file

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        input_path = os.path.join(tmpdir, "test.csv")
        enriched_dir = os.path.join(tmpdir, "Enriched")
        os.makedirs(enriched_dir)

        df = pd.DataFrame({
            "First Name": ["John"],
            "Last Name": ["Smith"],
            "Email": ["test@gmail.com"],
            "Phone": ["(972) 786-5849"],
        })
        df.to_csv(input_path, index=False)

        config = Config.from_env()
        config.min_confidence = 0
        cache_path = os.path.join(tmpdir, "cache.db")
        stats = process_file(input_path, enriched_dir, config, cache_path)
        result = pd.read_csv(stats["output_file"])

        assert "enrichment_summary" in result.columns
        summary = str(result.iloc[0]["enrichment_summary"])
        assert ":" in summary  # Should have field:score format


def test_cli_export_filter_high():
    """--export-filter high should only include high-confidence rows."""
    import tempfile, os
    import pandas as pd
    from config import Config
    from enrich import process_file

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        input_path = os.path.join(tmpdir, "test.csv")
        enriched_dir = os.path.join(tmpdir, "Enriched")
        os.makedirs(enriched_dir)

        # Create 2 rows: one with valid email (will get high confidence), one empty
        df = pd.DataFrame({
            "First Name": ["John", ""],
            "Last Name": ["Smith", ""],
            "Email": ["test@gmail.com", ""],
            "Phone": ["(972) 786-5849", ""],
        })
        df.to_csv(input_path, index=False)

        config = Config.from_env()
        config.min_confidence = 0
        cache_path = os.path.join(tmpdir, "cache.db")
        stats = process_file(input_path, enriched_dir, config, cache_path, export_filter="high")
        result = pd.read_csv(stats["output_file"])

        # All remaining rows should have high confidence
        for _, row in result.iterrows():
            assert row["overall_confidence"] >= 70
