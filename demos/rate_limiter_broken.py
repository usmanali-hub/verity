"""A deliberately broken rate limiter: refill without the cap.

The refill logic looks like the correct token bucket, with one
quiet omission: tokens grow by refill_rate * elapsed with no
min(capacity, ...) cap. Small examples look fine while the bucket
is below capacity; the first long wait banks far more tokens than
the capacity allows, and the limiter stops limiting. The refill
clause — tokens after refill are exactly
min(capacity, old_tokens + refill_rate * elapsed), and never above
capacity — catches it on that first over-capacity refill.

Run the checker:  python -m contractkit check demos/rate_limiter_broken.py
Expected: FAIL, with the refill ensures violation named.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from contractkit import ensures, requires


def _valid_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _state(limiter):
    return (
        limiter._capacity,
        limiter._refill_rate,
        limiter._tokens,
        limiter._last_refill,
    )


def _refilled(tokens, capacity, refill_rate, elapsed):
    return min(capacity, tokens + refill_rate * elapsed)


class BrokenRateLimiter:
    def __init__(self, capacity, refill_rate, now=0):
        if not _valid_int(capacity) or capacity < 1:
            raise ValueError("capacity must be an integer >= 1")
        if not _valid_int(refill_rate) or refill_rate < 0:
            raise ValueError("refill_rate must be an integer >= 0")
        if not _valid_int(now) or now < 0:
            raise ValueError("now must be an integer >= 0")
        self._capacity = capacity
        self._refill_rate = refill_rate
        self._tokens = capacity
        self._last_refill = now

    @requires(
        lambda self, now: _valid_int(now) and now >= self._last_refill
    )
    @ensures(
        lambda self, now, result, old: self._tokens
        == _refilled(
            old.self._tokens,
            old.self._capacity,
            old.self._refill_rate,
            now - old.self._last_refill,
        )
        and 0 <= self._tokens <= self._capacity
        and self._last_refill == now
        and result == self._tokens
    )
    def refill(self, now):
        # The bug: no cap. A long wait banks unlimited tokens, so
        # the bucket silently stops being a rate limiter.
        self._tokens += self._refill_rate * (now - self._last_refill)
        self._last_refill = now
        return self._tokens

    @requires(lambda self, n: _valid_int(n) and n >= 0)
    @ensures(
        lambda self, n, result, old: (result is True)
        == (old.self._tokens >= n)
        and (
            result is not True
            or self._tokens == old.self._tokens - n
        )
    )
    @ensures(
        lambda self, n, result, old: (result is False)
        == (old.self._tokens < n)
        and (result is not False or _state(self) == _state(old.self))
    )
    def try_acquire(self, n):
        if self._tokens < n:
            return False
        self._tokens -= n
        return True

    def stored_tokens(self):
        return self._tokens


def example_refill_capped_at_capacity():
    limiter = BrokenRateLimiter(capacity=5, refill_rate=2, now=0)
    limiter.try_acquire(1)
    # 100 ticks at 2 per tick: the contract says the bucket stops
    # at its capacity of 5. The uncapped refill banks 204 tokens,
    # and the refill clause catches it here.
    limiter.refill(100)
    return limiter.stored_tokens() == 5
