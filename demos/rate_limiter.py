"""Runtime mirror of projects/verified-rate-limiter.

The Rattle project's contract: a token-bucket rate limiter. Eight
clauses state the contract:

1. Bounds and invariant: capacity > 0 and refill_rate >= 0 are
   fixed at construction and never change; 0 <= tokens <= capacity
   always. A new limiter starts full (tokens == capacity) with
   last_refill == now.
2. Refill is exact and capped: refill(now) sets
   tokens = min(capacity, old_tokens + refill_rate * (now - old_last))
   and last_refill = now. Tokens never exceed capacity, and refill
   beyond capacity is discarded, not banked for later.
3. Refill is monotonic in time: refill never decreases tokens,
   refilling at the same time changes no tokens, and the tokens
   available at a later time are never fewer than at an earlier
   time (from the same state).
4. Time never goes backwards: refill(now) and available(now)
   require now >= last_refill. An earlier time is a precondition
   violation, not silently clamped, so a broken clock surfaces
   instead of being hidden. The caller supplies a monotonic tick
   count; the limiter reads no clock itself.
5. Acquire succeeds exactly when affordable: try_acquire(n), for
   n >= 0, returns True if and only if tokens >= n, and then
   tokens decrease by exactly n. Capacity, refill_rate, and
   last_refill do not change.
6. A failed acquire changes nothing: if tokens < n, try_acquire
   returns False and the whole state is exactly as it was. In
   particular n > capacity can never succeed, however long the
   caller waits, because tokens <= capacity < n always.
7. Acquiring zero always succeeds: try_acquire(0) returns True
   (0 <= tokens always) and changes nothing. A negative n is a
   precondition violation.
8. available(now) observes without mutating: it returns exactly
   what refill(now) would set tokens to, and changes no state.
   available(last_refill) == tokens.

Everything is integer arithmetic: capacity, tokens, refill_rate
(tokens per time tick), and time itself (a tick count in whatever
unit the caller chooses) are integers. That keeps every clause an
exact equality over integers instead of an approximate statement
about floats, where rounding would make "decrease by exactly n"
and the refill formula unprovable as written. The cost is
granularity, stated in the project README: rates below one token
per tick need scaled units.

Refill is explicit: the caller calls refill(now) and then
try_acquire(n). try_acquire itself never refills, which is what
makes clause 6 (a failed acquire changes nothing) exact rather
than "nothing except the refill".

This module states the same contract with contractkit decorators
and checks it at run time on every operation. Runtime checking
covers the executions tried; the Rattle proof would cover all
inputs. The Rattle program itself is not yet machine-checked (see
the project README); this demo is the bridge, not the destination.

Run the checker:  python -m contractkit check demos/rate_limiter.py
"""

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from contractkit import ContractViolation, ensures, requires


def _valid_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _state(limiter):
    """Full representation state, for the changes-nothing clauses."""
    return (
        limiter._capacity,
        limiter._refill_rate,
        limiter._tokens,
        limiter._last_refill,
    )


def _invariant(limiter):
    """Clause 1: positive capacity, non-negative rate, bounded tokens."""
    return (
        _valid_int(limiter._capacity)
        and limiter._capacity > 0
        and _valid_int(limiter._refill_rate)
        and limiter._refill_rate >= 0
        and _valid_int(limiter._tokens)
        and 0 <= limiter._tokens <= limiter._capacity
        and _valid_int(limiter._last_refill)
        and limiter._last_refill >= 0
    )


def _refilled(tokens, capacity, refill_rate, elapsed):
    """The spec formula (clause 2): what refill sets tokens to."""
    return min(capacity, tokens + refill_rate * elapsed)


class RateLimiter:
    """A token bucket: capacity tokens, refilling at refill_rate
    tokens per time tick, starting full.

    The caller supplies monotonic integer time: refill(now) first,
    then try_acquire(n). try_acquire returns False and changes
    nothing when fewer than n tokens are stored; it never blocks
    and never refills on its own.
    """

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

    @property
    def capacity(self):
        return self._capacity

    @property
    def refill_rate(self):
        return self._refill_rate

    @ensures(
        lambda self, result, old: result == self._tokens
        and 0 <= result <= self._capacity
        and _invariant(self)
    )
    def stored_tokens(self):
        return self._tokens

    @ensures(
        lambda self, result, old: result == self._last_refill
        and _invariant(self)
    )
    def last_refill(self):
        return self._last_refill

    @requires(
        lambda self, now: _valid_int(now) and now >= self._last_refill
    )
    @ensures(
        lambda self, now, result, old: result
        == _refilled(
            old.self._tokens,
            old.self._capacity,
            old.self._refill_rate,
            now - old.self._last_refill,
        )
        and old.self._tokens <= result <= old.self._capacity
        and _state(self) == _state(old.self)
        and _invariant(self)
    )
    def available(self, now):
        return _refilled(
            self._tokens,
            self._capacity,
            self._refill_rate,
            now - self._last_refill,
        )

    @requires(
        lambda self, now: _valid_int(now) and now >= self._last_refill
    )
    @ensures(
        lambda self, now, result, old: _invariant(self)
        and self._capacity == old.self._capacity
        and self._refill_rate == old.self._refill_rate
        and 0 <= self._tokens <= self._capacity
    )
    @ensures(
        lambda self, now, result, old: self._tokens
        == _refilled(
            old.self._tokens,
            old.self._capacity,
            old.self._refill_rate,
            now - old.self._last_refill,
        )
        and self._tokens >= old.self._tokens
        and self._last_refill == now
        and result == self._tokens
    )
    def refill(self, now):
        elapsed = now - self._last_refill
        room = self._capacity - self._tokens
        # Overflow-safe form of min(capacity, tokens + rate*elapsed),
        # mirroring the Rattle program: when elapsed exceeds
        # room // refill_rate the bucket fills, and the multiply in
        # the other branch is bounded by room, so it cannot overflow
        # a fixed-width integer. Python integers do not overflow,
        # but the branch shape is the same one the proof checks.
        if self._refill_rate > 0 and elapsed > room // self._refill_rate:
            self._tokens = self._capacity
        else:
            self._tokens += self._refill_rate * elapsed
        self._last_refill = now
        return self._tokens

    @requires(lambda self, n: _valid_int(n) and n >= 0)
    @ensures(
        lambda self, n, result, old: _invariant(self)
        and self._capacity == old.self._capacity
        and self._refill_rate == old.self._refill_rate
        and self._last_refill == old.self._last_refill
        and 0 <= self._tokens <= self._capacity
    )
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


def example_starts_full_burst_then_rejected():
    limiter = RateLimiter(capacity=5, refill_rate=2, now=100)
    if limiter.stored_tokens() != 5 or limiter.last_refill() != 100:
        return False
    if limiter.try_acquire(5) is not True or limiter.stored_tokens() != 0:
        return False
    if limiter.try_acquire(1) is not False or limiter.stored_tokens() != 0:
        return False
    # Two ticks at 2 tokens per tick: exactly 4 tokens back.
    return (
        limiter.refill(102) == 4
        and limiter.try_acquire(4) is True
        and limiter.stored_tokens() == 0
    )


def example_refill_capped_and_excess_discarded():
    limiter = RateLimiter(capacity=5, refill_rate=2, now=0)
    limiter.try_acquire(1)
    # 100 ticks would add 200 tokens uncapped; the cap holds at 5.
    if limiter.refill(100) != 5:
        return False
    limiter.try_acquire(5)
    # The discarded excess was not banked: one more tick adds
    # exactly the rate, 2 tokens, not the earlier surplus.
    return limiter.refill(101) == 2 and limiter.stored_tokens() == 2


def example_refill_exact_monotonic_and_same_time_noop():
    limiter = RateLimiter(capacity=10, refill_rate=3, now=0)
    limiter.try_acquire(10)
    seen = [limiter.available(t) for t in (0, 1, 2, 3, 4, 100)]
    if seen != [0, 3, 6, 9, 10, 10]:
        return False
    if seen != sorted(seen):
        return False
    # Refilling at the current time adds nothing, twice over.
    return (
        limiter.refill(2) == 6
        and limiter.refill(2) == 6
        and limiter.available(2) == 6
        and limiter.stored_tokens() == 6
    )


def example_failed_acquire_changes_nothing():
    limiter = RateLimiter(capacity=4, refill_rate=1, now=7)
    limiter.try_acquire(3)
    before = (limiter.stored_tokens(), limiter.last_refill())
    if limiter.try_acquire(2) is not False:
        return False
    if (limiter.stored_tokens(), limiter.last_refill()) != before:
        return False
    # n > capacity can never succeed, even full after a long wait.
    limiter.refill(10_000)
    return (
        limiter.stored_tokens() == 4
        and limiter.try_acquire(5) is False
        and limiter.stored_tokens() == 4
    )


def example_acquire_zero_always_succeeds():
    limiter = RateLimiter(capacity=3, refill_rate=1, now=0)
    limiter.try_acquire(3)
    # Empty bucket: zero still succeeds and changes nothing.
    return (
        limiter.stored_tokens() == 0
        and limiter.try_acquire(0) is True
        and limiter.stored_tokens() == 0
        and limiter.last_refill() == 0
    )


def example_time_never_goes_backwards():
    limiter = RateLimiter(capacity=5, refill_rate=1, now=50)
    limiter.try_acquire(5)
    limiter.refill(60)
    for call in (lambda: limiter.refill(59), lambda: limiter.available(0)):
        try:
            call()
        except ContractViolation:
            pass
        else:
            return False
    # The rejected calls changed nothing; equal time is fine.
    return (
        limiter.stored_tokens() == 5
        and limiter.last_refill() == 60
        and limiter.refill(60) == 5
    )


def example_zero_refill_rate_never_refills():
    limiter = RateLimiter(capacity=3, refill_rate=0, now=0)
    limiter.try_acquire(2)
    return (
        limiter.available(1_000_000) == 1
        and limiter.refill(1_000_000) == 1
        and limiter.try_acquire(1) is True
        and limiter.try_acquire(1) is False
    )


def example_invalid_arguments_rejected():
    for kwargs in (
        {"capacity": 0, "refill_rate": 1},
        {"capacity": -1, "refill_rate": 1},
        {"capacity": True, "refill_rate": 1},
        {"capacity": 5, "refill_rate": -1},
        {"capacity": 5, "refill_rate": 0.5},
        {"capacity": 5, "refill_rate": 1, "now": -1},
    ):
        try:
            RateLimiter(**kwargs)
        except ValueError:
            pass
        else:
            return False
    limiter = RateLimiter(capacity=5, refill_rate=1, now=0)
    for bad_call in (
        lambda: limiter.try_acquire(-1),
        lambda: limiter.try_acquire(True),
        lambda: limiter.try_acquire(1.5),
        lambda: limiter.refill(1.5),
        lambda: limiter.available("later"),
    ):
        try:
            bad_call()
        except ContractViolation:
            pass
        else:
            return False
    return limiter.stored_tokens() == 5 and limiter.last_refill() == 0


def example_random_operations_match_oracle():
    capacity, refill_rate = 10, 3
    limiter = RateLimiter(capacity=capacity, refill_rate=refill_rate, now=0)
    # Independent oracle: plain integers and the spec formula,
    # written out here rather than imported from the implementation.
    oracle_tokens, oracle_last, now = capacity, 0, 0
    rng = random.Random(20261223)
    for _ in range(2_000):
        roll = rng.random()
        if roll < 0.4:
            now += rng.randrange(0, 6)
            oracle_tokens = min(
                capacity, oracle_tokens + refill_rate * (now - oracle_last)
            )
            oracle_last = now
            if limiter.refill(now) != oracle_tokens:
                return False
        elif roll < 0.9:
            # Includes n == 0 and n > capacity.
            n = rng.randrange(0, capacity + 4)
            expected = oracle_tokens >= n
            if limiter.try_acquire(n) is not expected:
                return False
            if expected:
                oracle_tokens -= n
        else:
            future = now + rng.randrange(0, 20)
            expected = min(
                capacity, oracle_tokens + refill_rate * (future - oracle_last)
            )
            if limiter.available(future) != expected:
                return False
        if limiter.stored_tokens() != oracle_tokens:
            return False
        if limiter.last_refill() != oracle_last:
            return False
        if not 0 <= limiter.stored_tokens() <= capacity:
            return False
    return True
