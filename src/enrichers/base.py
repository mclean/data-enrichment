# src/enrichers/base.py
from abc import ABC, abstractmethod
import logging
from src.models import ContactRecord, EnrichmentResult
from src.utils.cache import LookupCache
from src.utils.rate_limiter import RateLimiter


class BaseEnricher(ABC):
    def __init__(self, config, cache: LookupCache | None = None, rate_limiter: RateLimiter | None = None):
        self.config = config
        self.cache = cache
        self.rate_limiter = rate_limiter
        self.logger = logging.getLogger(self.__class__.__name__)

    @property
    @abstractmethod
    def name(self) -> str:
        ...

    @abstractmethod
    def enrich(self, record: ContactRecord) -> list[EnrichmentResult]:
        ...

    def is_available(self) -> bool:
        return True

    def _rate_limit(self) -> None:
        if self.rate_limiter is not None:
            self.rate_limiter.wait_and_acquire()

    def _cache_get(self, key: str) -> dict | None:
        if self.cache is None:
            return None
        return self.cache.get(self.name, key)

    def _cache_set(self, key: str, value: dict) -> None:
        if self.cache is not None:
            self.cache.set(self.name, key, value)

    def _cache_age(self, key: str) -> float | None:
        if self.cache is None:
            return None
        return self.cache.age_in_days(self.name, key)
