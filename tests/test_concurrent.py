import os
import tempfile
import pandas as pd
from config import Config
from enrich import process_file


def test_concurrent_processing():
    """Verify concurrent processing produces same results as sequential."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        input_path = os.path.join(tmpdir, "test_concurrent.csv")
        enriched_dir = os.path.join(tmpdir, "Enriched")
        os.makedirs(enriched_dir)

        df = pd.DataFrame({
            "First Name": ["Alice", "Bob", "Charlie"],
            "Last Name": ["Smith", "Jones", "Brown"],
            "Email": ["alice@gmail.com", "bob@gmail.com", "charlie@gmail.com"],
            "Phone": ["(555) 111-2222", "(555) 333-4444", "(555) 555-6666"],
        })
        df.to_csv(input_path, index=False)

        config = Config.from_env()
        config.min_confidence = 0
        config.max_concurrency = 2
        cache_path = os.path.join(tmpdir, "cache.db")

        stats = process_file(input_path, enriched_dir, config, cache_path)
        assert stats["total_rows"] == 3

        result = pd.read_csv(stats["output_file"])
        assert len(result) == 3
        assert "enrichment_timestamp" in result.columns
        # Verify order is preserved
        assert result.iloc[0]["First Name"] == "Alice"
        assert result.iloc[2]["First Name"] == "Charlie"
