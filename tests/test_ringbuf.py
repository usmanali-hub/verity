"""Tests for the verified-ringbuf runtime mirror (demos/ringbuf.py)."""

import random
import sys
from collections import deque
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "demos"))

from contractkit import ContractViolation
from contractkit.checker import check

from ringbuf import U64_MAX, RingBuffer
from ringbuf_broken import BrokenRingBuffer


def test_fifo_order_oldest_first():
    buf = RingBuffer(capacity=4)
    for value in (10, 20, 30):
        assert buf.push(value) is True
    assert buf.snapshot() == (10, 20, 30)
    assert buf.pop() == 10
    assert buf.pop() == 20
    assert buf.snapshot() == (30,)
    assert len(buf) == 1


def test_push_on_full_rejected_no_overwrite_changes_nothing():
    buf = RingBuffer(capacity=3)
    for value in (1, 2, 3):
        assert buf.push(value) is True
    assert buf.is_full()
    # Reject-on-full: the oldest value is not overwritten and no
    # other value moves.
    assert buf.push(4) is False
    assert buf.snapshot() == (1, 2, 3)
    assert len(buf) == 3
    # After one pop there is room again, and the new value lands at
    # the back, wrapping around the ring.
    assert buf.pop() == 1
    assert buf.push(4) is True
    assert buf.snapshot() == (2, 3, 4)


def test_pop_on_empty_returns_none_and_changes_nothing():
    buf = RingBuffer(capacity=2)
    assert buf.pop() is None
    assert buf.is_empty()
    assert len(buf) == 0
    assert buf.snapshot() == ()
    # The buffer is still usable after an empty pop.
    assert buf.push(7) is True
    assert buf.pop() == 7
    assert buf.pop() is None
    assert buf.snapshot() == ()


def test_peek_and_snapshot_observe_without_mutating():
    buf = RingBuffer(capacity=3)
    assert buf.peek() is None
    assert buf.snapshot() == ()
    buf.push(5)
    buf.push(6)
    snap = buf.snapshot()
    assert buf.peek() == 5
    assert buf.peek() == 5
    assert snap == (5, 6)
    assert len(buf) == 2
    assert buf.pop() == 5
    assert buf.peek() == 6
    # The earlier snapshot is a tuple: later operations do not
    # reach back into it.
    assert snap == (5, 6)


def test_capacity_one_edge():
    buf = RingBuffer(capacity=1)
    assert buf.push(0) is True
    assert buf.is_full()
    assert buf.push(1) is False
    assert buf.peek() == 0
    assert buf.pop() == 0
    assert buf.is_empty()
    assert buf.pop() is None
    assert buf.push(U64_MAX) is True
    assert buf.pop() == U64_MAX


def test_invalid_capacity_rejected():
    for bad in (0, -1, True, 1.5, "4", None):
        with pytest.raises(ValueError):
            RingBuffer(capacity=bad)


def test_requires_rejects_out_of_range_values():
    buf = RingBuffer(capacity=2)
    assert buf.push(1) is True
    for bad in (-1, 2**64, True, 1.5, "x", None):
        with pytest.raises(ContractViolation) as excinfo:
            buf.push(bad)
        assert excinfo.value.clause == "requires"
    assert buf.snapshot() == (1,)
    # The u64 extremes themselves are valid values.
    assert buf.push(U64_MAX) is True
    assert buf.pop() == 1
    assert buf.push(0) is True
    assert buf.snapshot() == (U64_MAX, 0)


def test_wraparound_many_cycles_exact_sequence():
    buf = RingBuffer(capacity=3)
    expected = deque()
    popped = []
    for value in range(300):
        if len(expected) == 3:
            assert buf.push(value) is False
            popped.append(buf.pop())
            expected.popleft()
        assert buf.push(value) is True
        expected.append(value)
        assert buf.snapshot() == tuple(expected)
        assert len(buf) == len(expected)
    assert popped == list(range(297))
    assert [buf.pop(), buf.pop(), buf.pop()] == [297, 298, 299]
    assert buf.pop() is None


def test_fill_drain_refill_phases_match_oracle():
    buf = RingBuffer(capacity=4)
    oracle = deque()
    next_value = 0
    for _phase in range(25):
        while len(oracle) < 4:
            assert buf.push(next_value) is True
            oracle.append(next_value)
            next_value += 1
        assert buf.is_full()
        assert buf.push(next_value) is False
        while oracle:
            assert buf.peek() == oracle[0]
            assert buf.pop() == oracle.popleft()
            assert buf.snapshot() == tuple(oracle)
        assert buf.is_empty()
        assert buf.pop() is None


def test_property_random_operations_match_deque_oracle():
    # Thousands of seeded random operations per capacity, including
    # capacity 1, checked against a collections.deque oracle after
    # every operation. The contractkit ensures clauses also run on
    # every push/pop/peek/snapshot, so each operation is checked
    # twice: against the oracle and against the contract.
    total_wraps = 0
    total_operations = 0
    for capacity, seed in ((1, 11), (2, 22), (3, 33), (7, 44), (16, 55)):
        buf = RingBuffer(capacity=capacity)
        oracle = deque()
        rng = random.Random(seed)
        previous_head = buf._head
        for _ in range(2_000):
            total_operations += 1
            roll = rng.random()
            if roll < 0.55:
                # Occasionally push the u64 extremes.
                value = rng.choice(
                    (0, U64_MAX, rng.randrange(0, 1_000_000))
                )
                expected = len(oracle) < capacity
                assert buf.push(value) is expected
                if expected:
                    oracle.append(value)
            elif roll < 0.90:
                expected = oracle.popleft() if oracle else None
                assert buf.pop() == expected
            else:
                assert buf.peek() == (oracle[0] if oracle else None)
            if buf._head < previous_head:
                total_wraps += 1
            previous_head = buf._head
            assert buf.snapshot() == tuple(oracle)
            assert len(buf) == len(oracle)
            assert 0 <= len(buf) <= capacity
            assert buf.capacity == capacity
            assert buf.is_empty() is (len(oracle) == 0)
            assert buf.is_full() is (len(oracle) == capacity)
            assert buf.peek() == (oracle[0] if oracle else None)
    assert total_operations == 10_000
    # Head really did wrap around the ring many times; the oracle
    # agreement above is not an unwrapped-buffer artifact.
    assert total_wraps > 100


def test_broken_wraparound_is_caught_by_fifo_clause():
    buf = BrokenRingBuffer(capacity=4)
    buf.push(10)
    buf.push(20)
    buf.push(30)
    assert buf.pop() == 10
    with pytest.raises(ContractViolation) as excinfo:
        buf.push(40)
    assert excinfo.value.clause == "ensures"
    assert "push" in excinfo.value.function


def test_ringbuf_demo_passes_checker():
    root = Path(__file__).resolve().parent.parent
    passed, report = check(root / "demos" / "ringbuf.py")
    assert passed, report
    assert "Contracts registered (13)" in report
    assert report.count("PASS  example_") == 9


def test_broken_ringbuf_demo_is_caught():
    root = Path(__file__).resolve().parent.parent
    passed, report = check(root / "demos" / "ringbuf_broken.py")
    assert not passed
    assert "FAIL  example_wraparound_preserves_fifo_order" in report
    assert "ensures clause failed" in report
