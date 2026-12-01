from __future__ import annotations

from app.clients.policy_client import ProductCache


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_cache_fresh_then_stale():
    """ARCHITECTURE §4.1: product bounds cached for 5 minutes; stale copy kept as fallback."""
    clock = FakeClock()
    cache = ProductCache(300, clock=clock)
    assert cache.get("HEALTH_SILVER") is None
    cache.put("HEALTH_SILVER", {"code": "HEALTH_SILVER"})
    clock.now += 299
    assert cache.get("HEALTH_SILVER") == {"code": "HEALTH_SILVER"}
    clock.now += 2
    assert cache.get("HEALTH_SILVER") is None
    assert cache.get("HEALTH_SILVER", allow_stale=True) == {"code": "HEALTH_SILVER"}
