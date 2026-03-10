# tests/test_integration.py
import os
import tempfile
import pandas as pd
from config import Config
from enrich import process_file

def test_full_pipeline_person_schema():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        input_path = os.path.join(tmpdir, "test_person.csv")
        enriched_dir = os.path.join(tmpdir, "Enriched")
        os.makedirs(enriched_dir)

        df = pd.DataFrame({
            "First Name": ["John"],
            "Last Name": ["Smith"],
            "Email": ["test@gmail.com"],
            "Office Phone": ["(314) 616-2497"],
            "LinkedIn": ["https://www.linkedin.com/in/test-user/"],
        })
        df.to_csv(input_path, index=False)

        config = Config.from_env()
        config.min_confidence = 0
        cache_path = os.path.join(tmpdir, "cache.db")

        stats = process_file(input_path, enriched_dir, config, cache_path)

        assert stats["total_rows"] == 1
        assert os.path.exists(stats["output_file"])

        result = pd.read_csv(stats["output_file"])
        assert "enrichment_timestamp" in result.columns
        assert "overall_confidence" in result.columns
        assert "First Name" in result.columns
        assert result.iloc[0]["First Name"] == "John"

def test_full_pipeline_company_schema():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        input_path = os.path.join(tmpdir, "test_company.csv")
        enriched_dir = os.path.join(tmpdir, "Enriched")
        os.makedirs(enriched_dir)

        df = pd.DataFrame({
            "Company Name": ["Example Corp"],
            "Phone": ["(555) 123-4567"],
            "Rating": ["4.5"],
            "Number of Reviews": ["10"],
            "Service Categories": ["Technology"],
        })
        df.to_csv(input_path, index=False)

        config = Config.from_env()
        config.min_confidence = 0
        cache_path = os.path.join(tmpdir, "cache.db")

        stats = process_file(input_path, enriched_dir, config, cache_path)

        assert stats["total_rows"] == 1
        result = pd.read_csv(stats["output_file"])
        assert "Company Name" in result.columns
