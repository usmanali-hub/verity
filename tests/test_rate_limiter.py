"""Tests for the verified-rate-limiter runtime mirror
(demos/rate_limiter.py)."""

import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "demos"))

from contractkit import ContractViolation
from contractkit.checker import check

from rate_limiter import RateLimiter
from rate_limiter_broken import BrokenRateLimiter


def test_starts_full_burst_then_rejected_until_refill():
    limiter = RateLimiter(capacity=5, refill_rate=2, now=100)
    assert limiter.capacity == 5
    assert limiter.refill_rate == 2
    assert limiter.stored_tokens() == 5
    assert limiter.last_refill() == 100
    assert limiter.try_acquire(5) is True
    assert limiter.stored_tokens() == 0
    assert limiter.try_acquire(1) is False
    # Two ticks at 2 tokens per tick: exactly 4 back, no more.
    assert limiter.refill(102) == 4
    assert limiter.try_acquire(4) is True
    assert limiter.stored_tokens() == 0
    assert limiter.last_refill() == 102


def test_acquire_decreases_by_exactly_n():
    limiter = RateLimiter(capacity=10, refill_rate=1, now=0)
    for n, remaining in ((1, 9), (2, 7), (3, 4), (4, 0)):
        assert limiter.try_acquire(n) is True
        assert limiter.stored_tokens() == remaining
    # Acquiring never touches last_refill, capacity, or rate.
    assert limiter.last_refill() == 0
    assert limiter.capacity == 10
    assert limiter.refill_rate == 1


def test_refill_exact_capped_and_excess_discarded():
    limiter = RateLimiter(capacity=5, refill_rate=2, now=0)
    assert limiter.try_acquire(1) is True
    # 100 ticks would add 200 tokens uncapped; the cap holds at 5.
    assert limiter.refill(100) == 5
    assert limiter.try_acquire(5) is True
    # The discarded excess was not banked: one more tick adds
    # exactly the rate.
    assert limiter.refill(101) == 2
    assert limiter.stored_tokens() == 2


def test_refill_monotonic_in_time_and_same_time_noop():
    limiter = RateLimiter(capacity=10, refill_rate=3, now=0)
    assert limiter.try_acquire(10) is True
    seen = [limiter.available(t) for t in range(0, 21)]
    assert seen == sorted(seen)
    assert seen[:6] == [0, 3, 6, 9, 10, 10]
    assert limiter.refill(2) == 6
    # Refilling again at the same time adds nothing.
    assert limiter.refill(2) == 6
    assert limiter.available(2) == 6
    # A later refill never goes below the earlier token count.
    assert limiter.refill(3) == 9
    assert limiter.refill(3) == 9


def test_failed_acquire_changes_nothing():
    limiter = RateLimiter(capacity=4, refill_rate=1, now=7)
    assert limiter.try_acquire(3) is True
    before = (limiter.stored_tokens(), limiter.last_refill())
    assert limiter.try_acquire(2) is False
    assert (limiter.stored_tokens(), limiter.last_refill()) == before
    assert limiter.capacity == 4
    assert limiter.refill_rate == 1


def test_acquire_above_capacity_never_succeeds():
    limiter = RateLimiter(capacity=4, refill_rate=10, now=0)
    # Even full, and even after waiting effectively forever.
    assert limiter.try_acquire(5) is False
    assert limiter.refill(1_000_000) == 4
    assert limiter.try_acquire(5) is False
    assert limiter.stored_tokens() == 4
    # Exactly capacity still succeeds.
    assert limiter.try_acquire(4) is True


def test_acquire_zero_always_succeeds_and_changes_nothing():
    limiter = RateLimiter(capacity=3, refill_rate=1, now=5)
    assert limiter.try_acquire(0) is True
    assert limiter.stored_tokens() == 3
    assert limiter.try_acquire(3) is True
    # Empty bucket: zero still succeeds, state untouched.
    assert limiter.try_acquire(0) is True
    assert limiter.stored_tokens() == 0
    assert limiter.last_refill() == 5


def test_time_never_goes_backwards():
    limiter = RateLimiter(capacity=5, refill_rate=1, now=50)
    assert limiter.try_acquire(5) is True
    assert limiter.refill(60) == 5
    for call in (
        lambda: limiter.refill(59),
        lambda: limiter.available(59),
        lambda: limiter.available(0),
    ):
        with pytest.raises(ContractViolation) as excinfo:
            call()
        assert excinfo.value.clause == "requires"
    # The rejected calls changed nothing; equal time is fine.
    assert limiter.stored_tokens() == 5
    assert limiter.last_refill() == 60
    assert limiter.refill(60) == 5
    assert limiter.available(60) == 5


def test_zero_refill_rate_never_refills():
    limiter = RateLimiter(capacity=3, refill_rate=0, now=0)
    assert limiter.try_acquire(2) is True
    assert limiter.available(1_000_000) == 1
    assert limiter.refill(1_000_000) == 1
    assert limiter.last_refill() == 1_000_000
    assert limiter.try_acquire(1) is True
    assert limiter.try_acquire(1) is False


def test_available_observes_without_mutating():
    limiter = RateLimiter(capacity=10, refill_rate=3, now=0)
    assert limiter.try_acquire(10) is True
    assert limiter.available(0) == 0
    assert limiter.available(2) == 6
    assert limiter.available(100) == 10
    # None of those observations stored tokens or moved the clock.
    assert limiter.stored_tokens() == 0
    assert limiter.last_refill() == 0
    # Refilling to a time gives exactly what available promised.
    assert limiter.refill(2) == 6
    assert limiter.available(2) == limiter.stored_tokens()


def test_invalid_construction_rejected():
    for kwargs in (
        {"capacity": 0, "refill_rate": 1},
        {"capacity": -1, "refill_rate": 1},
        {"capacity": True, "refill_rate": 1},
        {"capacity": 2.5, "refill_rate": 1},
        {"capacity": "5", "refill_rate": 1},
        {"capacity": 5, "refill_rate": -1},
        {"capacity": 5, "refill_rate": 0.5},
        {"capacity": 5, "refill_rate": True},
        {"capacity": 5, "refill_rate": 1, "now": -1},
        {"capacity": 5, "refill_rate": 1, "now": 1.5},
    ):
        with pytest.raises(ValueError):
            RateLimiter(**kwargs)


def test_requires_rejects_bad_acquire_and_time_arguments():
    limiter = RateLimiter(capacity=5, refill_rate=1, now=0)
    for call in (
        lambda: limiter.try_acquire(-1),
        lambda: limiter.try_acquire(True),
        lambda: limiter.try_acquire(1.5),
        lambda: limiter.try_acquire("1"),
        lambda: limiter.refill(1.5),
        lambda: limiter.refill(True),
        lambda: limiter.available(None),
    ):
        with pytest.raises(ContractViolation) as excinfo:
            call()
        assert excinfo.value.clause == "requires"
    assert limiter.stored_tokens() == 5
    assert limiter.last_refill() == 0


def test_capacity_one_and_rate_above_capacity_edges():
    limiter = RateLimiter(capacity=1, refill_rate=100, now=0)
    assert limiter.try_acquire(1) is True
    assert limiter.try_acquire(1) is False
    # One tick at rate 100 still stops at capacity 1.
    assert limiter.refill(1) == 1
    assert limiter.available(1_000) == 1
    assert limiter.try_acquire(2) is False
    assert limiter.try_acquire(1) is True


def test_property_random_operations_match_oracle():
    # Seeded random operations across capacities and rates
    # (including a zero rate), checked against an independent
    # oracle model after every operation: plain integers and the
    # spec formula min(capacity, tokens + rate * elapsed), written
    # out here rather than imported from the implementation. The
    # contractkit ensures clauses also run on every call, so each
    # operation is checked twice: against the oracle and against
    # the contract. Acquire sizes include 0 and sizes above
    # capacity; time only moves forward, as the contract requires.
    total_operations = 0
    total_acquire_successes = 0
    total_acquire_failures = 0
    total_over_capacity = 0
    for (capacity, refill_rate), seed in (
        ((1, 0), 11),
        ((1, 1), 22),
        ((5, 2), 33),
        ((10, 3), 44),
        ((100, 7), 55),
    ):
        limiter = RateLimiter(
            capacity=capacity, refill_rate=refill_rate, now=0
        )
        oracle_tokens, oracle_last, now = capacity, 0, 0
        rng = random.Random(seed)
        for _ in range(2_500):
            total_operations += 1
            roll = rng.random()
            if roll < 0.4:
                now += rng.randrange(0, 8)
                oracle_tokens = min(
                    capacity,
                    oracle_tokens + refill_rate * (now - oracle_last),
                )
                oracle_last = now
                assert limiter.refill(now) == oracle_tokens
            elif roll < 0.9:
                n = rng.randrange(0, capacity + 4)
                if n > capacity:
                    total_over_capacity += 1
                expected = oracle_tokens >= n
                assert limiter.try_acquire(n) is expected
                if expected:
                    oracle_tokens -= n
                    total_acquire_successes += 1
                else:
                    total_acquire_failures += 1
            else:
                future = now + rng.randrange(0, 30)
                expected = min(
                    capacity,
                    oracle_tokens
                    + refill_rate * (future - oracle_last),
                )
                assert limiter.available(future) == expected
            assert limiter.stored_tokens() == oracle_tokens
            assert limiter.last_refill() == oracle_last
            assert 0 <= limiter.stored_tokens() <= capacity
            assert limiter.capacity == capacity
            assert limiter.refill_rate == refill_rate
    assert total_operations == 12_500
    # Both acquire outcomes and the over-capacity case really
    # occurred; the oracle agreement is not a trivial-path artifact.
    assert total_acquire_successes > 1_000
    assert total_acquire_failures > 1_000
    assert total_over_capacity > 100


def test_broken_uncapped_refill_is_caught_by_refill_clause():
    limiter = BrokenRateLimiter(capacity=5, refill_rate=2, now=0)
    assert limiter.try_acquire(1) is True
    with pytest.raises(ContractViolation) as excinfo:
        limiter.refill(100)
    assert excinfo.value.clause == "ensures"
    assert "refill" in excinfo.value.function


def test_rate_limiter_demo_passes_checker():
    root = Path(__file__).resolve().parent.parent
    passed, report = check(root / "demos" / "rate_limiter.py")
    assert passed, report
    assert "Contracts registered (11)" in report
    assert report.count("PASS  example_") == 9


def test_broken_rate_limiter_demo_is_caught():
    root = Path(__file__).resolve().parent.parent
    passed, report = check(root / "demos" / "rate_limiter_broken.py")
    assert not passed
    assert "FAIL  example_refill_capped_at_capacity" in report
    assert "ensures clause failed" in report
