"""Tests for the verified-set runtime mirror (demos/bounded_set.py)."""

import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "demos"))

from contractkit import ContractViolation
from contractkit.checker import check

from bounded_set import BoundedSet
from bounded_set_broken import BrokenBoundedSet


def test_add_contains_and_snapshot_insertion_order():
    s = BoundedSet(capacity=3)
    assert s.capacity == 3
    assert s.size() == 0
    assert s.snapshot() == []
    assert s.add(10) is True
    assert s.add(20) is True
    assert s.add(30) is True
    assert s.snapshot() == [10, 20, 30]
    assert s.size() == 3
    assert s.contains(20) is True
    assert s.contains(99) is False


def test_duplicate_add_is_a_noop_and_does_not_move_element():
    s = BoundedSet(capacity=3)
    s.add(10)
    s.add(20)
    assert s.add(10) is False
    # Size did not grow and 10 did not move to the end.
    assert s.size() == 2
    assert s.snapshot() == [10, 20]
    # The room the duplicate did not consume is still usable.
    assert s.add(30) is True
    assert s.snapshot() == [10, 20, 30]


def test_add_when_full_rejected_without_eviction():
    s = BoundedSet(capacity=2)
    s.add(10)
    s.add(20)
    assert s.add(30) is False
    # Neither resident was evicted or overwritten; 30 stays absent.
    assert s.snapshot() == [10, 20]
    assert s.size() == 2
    assert s.contains(10) is True
    assert s.contains(20) is True
    assert s.contains(30) is False
    # Repeated rejected adds keep changing nothing.
    assert s.add(40) is False
    assert s.snapshot() == [10, 20]


def test_duplicate_add_when_full_is_still_a_noop():
    s = BoundedSet(capacity=2)
    s.add(10)
    s.add(20)
    # Full, but 10 is already present: clause 3, not clause 4, and
    # either way nothing changes and nothing is evicted.
    assert s.add(10) is False
    assert s.snapshot() == [10, 20]
    assert s.size() == 2


def test_capacity_one_edges():
    s = BoundedSet(capacity=1)
    assert s.contains(7) is False
    assert s.add(7) is True
    assert s.add(7) is False
    assert s.add(8) is False
    assert s.snapshot() == [7]
    assert s.remove(8) is False
    assert s.snapshot() == [7]
    assert s.remove(7) is True
    assert s.size() == 0
    assert s.add(8) is True
    assert s.snapshot() == [8]


def test_remove_present_and_absent():
    s = BoundedSet(capacity=3)
    for element in (10, 20, 30):
        s.add(element)
    assert s.remove(20) is True
    assert s.snapshot() == [10, 30]
    assert s.size() == 2
    assert s.contains(20) is False
    assert s.remove(20) is False
    assert s.snapshot() == [10, 30]
    # The freed slot takes a new element without any eviction,
    # and re-adding the removed element appends it at the end.
    assert s.add(20) is True
    assert s.snapshot() == [10, 30, 20]


def test_contains_and_snapshot_observe_without_mutating():
    s = BoundedSet(capacity=3)
    for element in (10, 20, 30):
        s.add(element)
    assert s.contains(10) is True
    assert s.contains(99) is False
    first = s.snapshot()
    assert first == [10, 20, 30]
    assert s.snapshot() == [10, 20, 30]
    # The snapshot is a copy: mutating it cannot reach the set.
    first.append(99)
    first.remove(10)
    assert s.snapshot() == [10, 20, 30]
    assert s.size() == 3


def test_clear_empties_and_frees_capacity():
    s = BoundedSet(capacity=2)
    s.add(10)
    s.add(20)
    s.clear()
    assert s.size() == 0
    assert s.snapshot() == []
    assert s.contains(10) is False
    assert s.contains(20) is False
    assert s.capacity == 2
    # Clearing an already-empty set changes nothing further.
    s.clear()
    assert s.size() == 0
    assert s.add(10) is True
    assert s.add(30) is True
    assert s.add(40) is False
    assert s.snapshot() == [10, 30]


def test_zero_is_a_real_element():
    s = BoundedSet(capacity=2)
    assert s.add(0) is True
    assert s.contains(0) is True
    assert s.add(0) is False
    assert s.snapshot() == [0]
    assert s.remove(0) is True
    assert s.contains(0) is False
    assert s.size() == 0


def test_invalid_construction_rejected():
    for bad_capacity in (0, -1, True, 2.5, "3", None):
        with pytest.raises(ValueError):
            BoundedSet(capacity=bad_capacity)


def test_requires_rejects_bad_element_arguments():
    s = BoundedSet(capacity=2)
    s.add(10)
    for call in (
        lambda: s.add(-1),
        lambda: s.add(2**32),
        lambda: s.add(True),
        lambda: s.add(1.5),
        lambda: s.remove("10"),
        lambda: s.contains(None),
    ):
        with pytest.raises(ContractViolation) as excinfo:
            call()
        assert excinfo.value.clause == "requires"
    # None of the rejected calls touched the set.
    assert s.snapshot() == [10]
    assert s.size() == 1


def test_property_random_operations_match_set_oracle():
    # Seeded random operations across capacities (including 1),
    # checked against an independent oracle after every operation:
    # a plain Python set for membership and size, plus a plain
    # list tracking insertion order for the snapshot. The
    # contractkit ensures clauses also run on every call, so each
    # operation is checked twice: against the oracle and against
    # the contract. Element spaces are about twice the capacity,
    # so inserts, duplicate adds, full rejections, and removes of
    # present and absent elements all occur constantly rather
    # than as rare paths; occasional clears exercise clause 8.
    total_operations = 0
    total_inserts = 0
    total_duplicate_adds = 0
    total_full_rejections = 0
    total_removes_present = 0
    total_removes_absent = 0
    total_clears = 0
    for capacity, seed in ((1, 11), (2, 22), (3, 33), (7, 44), (16, 55)):
        s = BoundedSet(capacity=capacity)
        oracle = set()
        order = []
        rng = random.Random(seed)
        element_space = capacity * 2 + 3
        for _ in range(2_500):
            total_operations += 1
            element = rng.randrange(0, element_space)
            roll = rng.random()
            if roll < 0.50:
                if element in oracle:
                    total_duplicate_adds += 1
                    expected = False
                elif len(oracle) < capacity:
                    total_inserts += 1
                    expected = True
                else:
                    total_full_rejections += 1
                    expected = False
                assert s.add(element) is expected
                if expected:
                    oracle.add(element)
                    order.append(element)
            elif roll < 0.75:
                expected = element in oracle
                if expected:
                    total_removes_present += 1
                else:
                    total_removes_absent += 1
                assert s.remove(element) is expected
                if expected:
                    oracle.discard(element)
                    order.remove(element)
            elif roll < 0.90:
                assert s.contains(element) is (element in oracle)
            elif roll < 0.95:
                assert s.snapshot() == order
            else:
                total_clears += 1
                s.clear()
                oracle.clear()
                order.clear()
            assert s.snapshot() == order
            assert set(s.snapshot()) == oracle
            assert len(s.snapshot()) == len(set(s.snapshot()))
            assert s.size() == len(oracle)
            assert 0 <= s.size() <= capacity
            assert s.capacity == capacity
    assert total_operations == 12_500
    # Every path really occurred; the oracle agreement is not a
    # trivial-path artifact.
    assert total_inserts > 1_000
    assert total_duplicate_adds > 1_000
    assert total_full_rejections > 100
    assert total_removes_present > 500
    assert total_removes_absent > 500
    assert total_clears > 100


def test_broken_evict_on_full_is_caught_by_add_clause():
    s = BrokenBoundedSet(capacity=2)
    s.add(10)
    s.add(20)
    with pytest.raises(ContractViolation) as excinfo:
        s.add(30)
    assert excinfo.value.clause == "ensures"
    assert "add" in excinfo.value.function


def test_bounded_set_demo_passes_checker():
    root = Path(__file__).resolve().parent.parent
    passed, report = check(root / "demos" / "bounded_set.py")
    assert passed, report
    assert "Contracts registered (10)" in report
    assert report.count("PASS  example_") == 9


def test_broken_bounded_set_demo_is_caught():
    root = Path(__file__).resolve().parent.parent
    passed, report = check(root / "demos" / "bounded_set_broken.py")
    assert not passed
    assert (
        "FAIL  example_add_when_full_is_rejected_without_eviction"
        in report
    )
    assert "ensures clause failed" in report
