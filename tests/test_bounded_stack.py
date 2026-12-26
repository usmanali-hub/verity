"""Tests for the verified-stack runtime mirror (demos/bounded_stack.py)."""

import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "demos"))

from contractkit import ContractViolation
from contractkit.checker import check

from bounded_stack import BoundedStack
from bounded_stack_broken import BrokenBoundedStack


def test_push_peek_and_snapshot_bottom_to_top():
    s = BoundedStack(capacity=4)
    assert s.capacity == 4
    assert s.size() == 0
    assert s.snapshot() == []
    assert s.is_empty() is True
    assert s.is_full() is False
    assert s.push(10) is True
    assert s.push(20) is True
    assert s.push(30) is True
    assert s.snapshot() == [10, 20, 30]
    assert s.size() == 3
    assert s.peek() == 30
    assert s.is_empty() is False


def test_pop_is_lifo_exact_reverse_order():
    s = BoundedStack(capacity=5)
    for value in (10, 20, 30, 40):
        s.push(value)
    assert s.pop() == 40
    assert s.snapshot() == [10, 20, 30]
    assert s.pop() == 30
    assert s.pop() == 20
    assert s.peek() == 10
    assert s.pop() == 10
    assert s.is_empty() is True
    assert s.snapshot() == []


def test_overflow_rejected_without_overwrite_or_eviction():
    s = BoundedStack(capacity=3)
    for value in (10, 20, 30):
        s.push(value)
    assert s.is_full() is True
    assert s.push(40) is False
    # Top not overwritten, bottom not evicted, 40 not present.
    assert s.snapshot() == [10, 20, 30]
    assert s.size() == 3
    assert s.peek() == 30
    # Repeated rejected pushes keep changing nothing.
    assert s.push(50) is False
    assert s.snapshot() == [10, 20, 30]
    # One pop frees exactly one slot.
    assert s.pop() == 30
    assert s.push(40) is True
    assert s.snapshot() == [10, 20, 40]


def test_underflow_pop_and_peek_return_none():
    s = BoundedStack(capacity=2)
    assert s.pop() is None
    assert s.peek() is None
    assert s.size() == 0
    assert s.snapshot() == []
    # Repeated underflow never drives size negative.
    assert s.pop() is None
    assert s.pop() is None
    assert s.size() == 0
    assert s.push(7) is True
    assert s.pop() == 7
    assert s.pop() is None


def test_capacity_one_edges():
    s = BoundedStack(capacity=1)
    assert s.peek() is None
    assert s.push(7) is True
    assert s.is_full() is True
    assert s.push(8) is False
    assert s.snapshot() == [7]
    assert s.peek() == 7
    assert s.pop() == 7
    assert s.pop() is None
    assert s.push(8) is True
    assert s.snapshot() == [8]


def test_duplicates_are_separate_frames():
    s = BoundedStack(capacity=3)
    assert s.push(7) is True
    assert s.push(7) is True
    assert s.push(7) is True
    assert s.size() == 3
    assert s.snapshot() == [7, 7, 7]
    assert s.push(7) is False
    assert s.pop() == 7
    assert s.size() == 2
    assert s.pop() == 7
    assert s.pop() == 7
    assert s.pop() is None


def test_peek_and_snapshot_observe_without_mutating():
    s = BoundedStack(capacity=3)
    for value in (10, 20, 30):
        s.push(value)
    assert s.peek() == 30
    assert s.peek() == 30
    assert s.size() == 3
    first = s.snapshot()
    assert first == [10, 20, 30]
    assert s.snapshot() == [10, 20, 30]
    # The snapshot is a copy: mutating it cannot reach the stack.
    first.append(99)
    first[0] = 99
    assert s.snapshot() == [10, 20, 30]
    assert s.pop() == 30


def test_clear_empties_and_frees_capacity():
    s = BoundedStack(capacity=2)
    s.push(10)
    s.push(20)
    s.clear()
    assert s.size() == 0
    assert s.snapshot() == []
    assert s.peek() is None
    assert s.pop() is None
    assert s.capacity == 2
    # Clearing an already-empty stack changes nothing further.
    s.clear()
    assert s.size() == 0
    assert s.push(10) is True
    assert s.push(30) is True
    assert s.push(40) is False
    assert s.snapshot() == [10, 30]


def test_zero_is_a_real_value():
    s = BoundedStack(capacity=2)
    assert s.push(0) is True
    assert s.peek() == 0
    assert s.peek() is not None
    assert s.snapshot() == [0]
    assert s.pop() == 0
    assert s.pop() is None
    assert s.size() == 0


def test_invalid_construction_rejected():
    for bad_capacity in (0, -1, True, 2.5, "3", None):
        with pytest.raises(ValueError):
            BoundedStack(capacity=bad_capacity)


def test_requires_rejects_bad_value_arguments():
    s = BoundedStack(capacity=2)
    s.push(10)
    for call in (
        lambda: s.push(-1),
        lambda: s.push(2**32),
        lambda: s.push(True),
        lambda: s.push(1.5),
        lambda: s.push("10"),
        lambda: s.push(None),
    ):
        with pytest.raises(ContractViolation) as excinfo:
            call()
        assert excinfo.value.clause == "requires"
    # None of the rejected calls touched the stack.
    assert s.snapshot() == [10]
    assert s.size() == 1


def test_property_random_operations_match_list_oracle():
    # Seeded random operations across capacities (including 1),
    # checked against an independent oracle after every operation:
    # a plain Python list used as a stack (append below capacity,
    # pop from the end, peek at the end). The contractkit ensures
    # clauses also run on every call, so each operation is checked
    # twice: against the oracle and against the contract. Push is
    # weighted above pop so overflow rejections occur constantly
    # rather than as a rare path, and occasional clears exercise
    # clause 8; underflow pops occur whenever a clear or a drain
    # empties the stack.
    total_operations = 0
    total_pushes = 0
    total_overflow_rejections = 0
    total_pops = 0
    total_underflow_pops = 0
    total_peeks = 0
    total_clears = 0
    for capacity, seed in ((1, 11), (2, 22), (3, 33), (7, 44), (16, 55)):
        s = BoundedStack(capacity=capacity)
        oracle = []
        rng = random.Random(seed)
        for _ in range(2_500):
            total_operations += 1
            value = rng.randrange(0, 10)
            roll = rng.random()
            if roll < 0.45:
                expected = len(oracle) < capacity
                if expected:
                    total_pushes += 1
                else:
                    total_overflow_rejections += 1
                assert s.push(value) is expected
                if expected:
                    oracle.append(value)
            elif roll < 0.75:
                if oracle:
                    total_pops += 1
                    expected = oracle.pop()
                else:
                    total_underflow_pops += 1
                    expected = None
                assert s.pop() == expected
            elif roll < 0.85:
                total_peeks += 1
                expected = oracle[-1] if oracle else None
                assert s.peek() == expected
            elif roll < 0.95:
                assert s.snapshot() == oracle
            else:
                total_clears += 1
                s.clear()
                oracle.clear()
            assert s.snapshot() == oracle
            assert s.size() == len(oracle)
            assert s.is_empty() is (len(oracle) == 0)
            assert s.is_full() is (len(oracle) == capacity)
            assert 0 <= s.size() <= capacity
            assert s.capacity == capacity
    assert total_operations == 12_500
    # Every path really occurred; the oracle agreement is not a
    # trivial-path artifact.
    assert total_pushes > 1_000
    assert total_overflow_rejections > 100
    assert total_pops > 1_000
    assert total_underflow_pops > 10
    assert total_peeks > 500
    assert total_clears > 100


def test_broken_bottom_pop_is_caught_by_pop_clause():
    s = BrokenBoundedStack(capacity=3)
    s.push(10)
    s.push(20)
    s.push(30)
    with pytest.raises(ContractViolation) as excinfo:
        s.pop()
    assert excinfo.value.clause == "ensures"
    assert "pop" in excinfo.value.function


def test_bounded_stack_demo_passes_checker():
    root = Path(__file__).resolve().parent.parent
    passed, report = check(root / "demos" / "bounded_stack.py")
    assert passed, report
    assert "Contracts registered (11)" in report
    assert report.count("PASS  example_") == 9


def test_broken_bounded_stack_demo_is_caught():
    root = Path(__file__).resolve().parent.parent
    passed, report = check(root / "demos" / "bounded_stack_broken.py")
    assert not passed
    assert "FAIL  example_pop_returns_top_lifo" in report
    assert "ensures clause failed" in report
