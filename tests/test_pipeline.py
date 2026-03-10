# tests/test_pipeline.py
import tempfile
from src.pipeline import EnrichmentPipeline
from src.schema_detector import SchemaDetector, SchemaType
from src.models import ContactRecord
from config import Config


def _make_pipeline():
    config = Config.from_env()
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    return EnrichmentPipeline(config, cache_path=tmp.name)


def test_pipeline_initializes_enrichers():
    pipeline = _make_pipeline()
    assert len(pipeline.enrichers) > 0


def test_pipeline_selects_enrichers_for_person():
    pipeline = _make_pipeline()
    enricher_names = pipeline.get_enricher_names_for_schema(SchemaType.PERSON)
    assert "email_verifier" in enricher_names
    assert "phone_validator" in enricher_names


def test_pipeline_selects_enrichers_for_company():
    pipeline = _make_pipeline()
    enricher_names = pipeline.get_enricher_names_for_schema(SchemaType.COMPANY)
    assert "phone_validator" in enricher_names
    assert "company_enricher" in enricher_names


def test_pipeline_company_schema_includes_email_verifier():
    config = Config.from_env()
    pipeline = EnrichmentPipeline(config)
    enricher_names = pipeline.get_enricher_names_for_schema(SchemaType.COMPANY)
    assert "email_verifier" in enricher_names
