# tests/test_rate_limiter.py
from src.utils.rate_limiter import RateLimiter

def test_rate_limiter_allows_within_limit():
    limiter = RateLimiter(max_calls=5, period_seconds=1.0)
    for _ in range(5):
        assert limiter.try_acquire()

def test_rate_limiter_blocks_over_limit():
    limiter = RateLimiter(max_calls=2, period_seconds=60.0)
    assert limiter.try_acquire()
    assert limiter.try_acquire()
    assert not limiter.try_acquire()
