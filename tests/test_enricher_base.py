# tests/test_enricher_base.py
from src.enrichers.base import BaseEnricher
from src.models import ContactRecord, EnrichmentResult

def test_base_enricher_is_abstract():
    try:
        BaseEnricher(config=None, cache=None)
        assert False, "Should have raised TypeError"
    except TypeError:
        pass

def test_base_enricher_subclass_must_implement_enrich():
    class IncompleteEnricher(BaseEnricher):
        @property
        def name(self) -> str:
            return "incomplete"

    try:
        e = IncompleteEnricher(config=None, cache=None)
        assert False, "Should have raised TypeError"
    except TypeError:
        pass
