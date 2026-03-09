import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()

@dataclass
class Config:
    hunter_api_key: str | None = None
    abstract_api_key: str | None = None
    max_concurrency: int = 5
    min_confidence: int = 40
    cache_expiry_days: int = 7
    unprocessed_dir: str = "Unprocessed"
    enriched_dir: str = "Enriched"

    @classmethod
    def from_env(cls) -> "Config":
        return cls(
            hunter_api_key=os.getenv("HUNTER_API_KEY") or None,
            abstract_api_key=os.getenv("ABSTRACT_API_KEY") or None,
            max_concurrency=int(os.getenv("MAX_CONCURRENCY", "5")),
            min_confidence=int(os.getenv("MIN_CONFIDENCE", "40")),
            cache_expiry_days=int(os.getenv("CACHE_EXPIRY_DAYS", "7")),
        )
