# tests/test_report.py
import os
import tempfile
from src.report import generate_html_report


def test_generate_report():
    stats = [{
        "file": "test.csv",
        "total_rows": 100,
        "enrichment_rates": {"email": "85.0%", "phone": "92.0%"},
        "avg_confidence": 82.5,
        "review_flagged": 12,
        "elapsed_seconds": 15.3,
        "output_file": "Enriched/test_enriched.csv",
    }]
    with tempfile.TemporaryDirectory() as tmpdir:
        path = generate_html_report(stats, tmpdir)
        assert os.path.exists(path)
        assert path.endswith(".html")
        with open(path) as f:
            html = f.read()
        assert "test.csv" in html
        assert "85.0%" in html
        assert "82.5" in html


def test_report_multiple_files():
    stats = [
        {"file": "a.csv", "total_rows": 50, "enrichment_rates": {"email": "90.0%"}, "avg_confidence": 80.0, "review_flagged": 5, "elapsed_seconds": 10.0, "output_file": "a.csv"},
        {"file": "b.csv", "total_rows": 100, "enrichment_rates": {"phone": "75.0%"}, "avg_confidence": 70.0, "review_flagged": 20, "elapsed_seconds": 25.0, "output_file": "b.csv"},
    ]
    with tempfile.TemporaryDirectory() as tmpdir:
        path = generate_html_report(stats, tmpdir)
        with open(path) as f:
            html = f.read()
        assert "a.csv" in html
        assert "b.csv" in html
        assert "150" in html  # total rows


def test_report_empty_stats():
    with tempfile.TemporaryDirectory() as tmpdir:
        path = generate_html_report([], tmpdir)
        assert os.path.exists(path)
