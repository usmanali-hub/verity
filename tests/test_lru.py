"""Tests for the verified-lru runtime mirror (demos/lru.py)."""

import random
import sys
from collections import OrderedDict
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "demos"))

from contractkit import ContractViolation
from contractkit.checker import check

from lru import LruCache
from lru_broken import BrokenLruCache


def test_put_get_and_order_lru_first():
    cache = LruCache(capacity=3)
    assert cache.capacity == 3
    assert cache.size() == 0
    assert cache.keys() == []
    assert cache.put(1, 100) is None
    assert cache.put(2, 200) is None
    assert cache.put(3, 300) is None
    assert cache.keys() == [1, 2, 3]
    assert cache.size() == 3
    assert cache.get(2) == 200
    # The read promoted 2 to most-recently-used.
    assert cache.keys() == [1, 3, 2]


def test_get_hit_promotes_so_recently_used_survives_eviction():
    cache = LruCache(capacity=3)
    cache.put(1, 100)
    cache.put(2, 200)
    cache.put(3, 300)
    assert cache.get(1) == 100
    assert cache.keys() == [2, 3, 1]
    # 2 is now least-recently-used, so it is the eviction victim,
    # not the just-read 1.
    assert cache.put(4, 400) == 2
    assert cache.keys() == [3, 1, 4]
    assert cache.peek(2) is None
    assert cache.peek(1) == 100


def test_get_miss_returns_none_and_changes_nothing():
    cache = LruCache(capacity=3)
    cache.put(1, 100)
    cache.put(2, 200)
    assert cache.get(9) is None
    assert cache.keys() == [1, 2]
    assert cache.size() == 2
    # The miss did not protect 1: it is still evicted first.
    assert cache.put(3, 300) is None
    assert cache.put(4, 400) == 1
    assert cache.keys() == [2, 3, 4]


def test_put_existing_updates_promotes_and_evicts_nothing_when_full():
    cache = LruCache(capacity=2)
    cache.put(1, 100)
    cache.put(2, 200)
    assert cache.put(1, 111) is None
    assert cache.keys() == [2, 1]
    assert cache.size() == 2
    assert cache.peek(1) == 111
    assert cache.peek(2) == 200
    # 2 became least-recently-used by 1's promotion.
    assert cache.put(3, 300) == 2
    assert cache.keys() == [1, 3]


def test_put_new_into_full_evicts_exactly_the_lru():
    cache = LruCache(capacity=3)
    for key in (1, 2, 3):
        assert cache.put(key, key * 10) is None
    assert cache.put(4, 40) == 1
    assert cache.size() == 3
    assert cache.keys() == [2, 3, 4]
    assert cache.peek(1) is None
    assert [cache.peek(k) for k in (2, 3, 4)] == [20, 30, 40]
    # Repeated evictions walk the order: 2 goes next.
    assert cache.put(5, 50) == 2
    assert cache.keys() == [3, 4, 5]


def test_capacity_one_edges():
    cache = LruCache(capacity=1)
    assert cache.get(1) is None
    assert cache.put(1, 100) is None
    assert cache.get(1) == 100
    assert cache.keys() == [1]
    # Updating the sole resident evicts nothing.
    assert cache.put(1, 101) is None
    assert cache.peek(1) == 101
    # A new key evicts the sole resident and reports it.
    assert cache.put(2, 200) == 1
    assert cache.keys() == [2]
    assert cache.get(1) is None
    assert cache.size() == 1


def test_peek_and_keys_observe_without_promoting():
    cache = LruCache(capacity=2)
    cache.put(1, 100)
    cache.put(2, 200)
    assert cache.peek(1) == 100
    assert cache.peek(9) is None
    assert cache.keys() == [1, 2]
    assert cache.keys() == [1, 2]
    # Peeking did not save 1 from eviction.
    assert cache.put(3, 300) == 1
    assert cache.keys() == [2, 3]


def test_delete_present_and_absent():
    cache = LruCache(capacity=3)
    for key in (1, 2, 3):
        cache.put(key, key * 10)
    assert cache.delete(2) is True
    assert cache.keys() == [1, 3]
    assert cache.size() == 2
    assert cache.delete(2) is False
    assert cache.keys() == [1, 3]
    # Survivors keep values and order; the freed slot takes the
    # next new key without an eviction.
    assert cache.peek(1) == 10
    assert cache.peek(3) == 30
    assert cache.put(4, 40) is None
    assert cache.keys() == [1, 3, 4]


def test_zero_value_is_a_real_value_not_a_miss():
    cache = LruCache(capacity=2)
    cache.put(1, 0)
    cache.put(2, 200)
    # 0 is stored, so get returns 0 (not None) and promotes.
    assert cache.get(1) == 0
    assert cache.keys() == [2, 1]
    assert cache.put(3, 300) == 2
    assert cache.peek(1) == 0


def test_invalid_construction_rejected():
    for bad_capacity in (0, -1, True, 2.5, "3", None):
        with pytest.raises(ValueError):
            LruCache(capacity=bad_capacity)


def test_requires_rejects_bad_key_and_value_arguments():
    cache = LruCache(capacity=2)
    cache.put(1, 100)
    for call in (
        lambda: cache.get(-1),
        lambda: cache.get(2**32),
        lambda: cache.get(True),
        lambda: cache.get(1.5),
        lambda: cache.put(-1, 100),
        lambda: cache.put(2, -1),
        lambda: cache.put(2, 2**64),
        lambda: cache.put(2, True),
        lambda: cache.peek("1"),
        lambda: cache.delete(None),
    ):
        with pytest.raises(ContractViolation) as excinfo:
            call()
        assert excinfo.value.clause == "requires"
    # None of the rejected calls touched the cache.
    assert cache.keys() == [1]
    assert cache.peek(1) == 100


def test_property_random_operations_match_ordered_dict_oracle():
    # Seeded random operations across capacities (including 1),
    # checked against an independent oracle after every operation:
    # collections.OrderedDict, whose move_to_end and
    # popitem(last=False) are the standard library's own statement
    # of LRU order. The contractkit ensures clauses also run on
    # every call, so each operation is checked twice: against the
    # oracle and against the contract. Key spaces are about twice
    # the capacity, so hits, misses, promotions, and evictions all
    # occur constantly rather than as rare paths.
    total_operations = 0
    total_hits = 0
    total_misses = 0
    total_evictions = 0
    total_existing_puts = 0
    for capacity, seed in ((1, 11), (2, 22), (3, 33), (7, 44), (16, 55)):
        cache = LruCache(capacity=capacity)
        oracle = OrderedDict()
        rng = random.Random(seed)
        key_space = capacity * 2 + 3
        for _ in range(2_500):
            total_operations += 1
            key = rng.randrange(0, key_space)
            roll = rng.random()
            if roll < 0.45:
                expected = oracle.get(key)
                assert cache.get(key) == expected
                if expected is not None:
                    total_hits += 1
                    oracle.move_to_end(key)
                else:
                    total_misses += 1
            elif roll < 0.85:
                value = rng.randrange(0, 1_000_000)
                if key in oracle:
                    total_existing_puts += 1
                    expected_evicted = None
                    oracle[key] = value
                    oracle.move_to_end(key)
                elif len(oracle) < capacity:
                    expected_evicted = None
                    oracle[key] = value
                else:
                    total_evictions += 1
                    expected_evicted = next(iter(oracle))
                    del oracle[expected_evicted]
                    oracle[key] = value
                assert cache.put(key, value) == expected_evicted
            elif roll < 0.95:
                assert cache.peek(key) == oracle.get(key)
            else:
                expected = key in oracle
                assert cache.delete(key) is expected
                oracle.pop(key, None)
            assert cache.keys() == list(oracle.keys())
            assert cache.size() == len(oracle)
            assert 0 <= cache.size() <= capacity
            assert cache.capacity == capacity
    assert total_operations == 12_500
    # Every path really occurred; the oracle agreement is not a
    # trivial-path artifact.
    assert total_hits > 1_000
    assert total_misses > 1_000
    assert total_evictions > 1_000
    assert total_existing_puts > 1_000


def test_broken_get_without_promotion_is_caught_by_get_clause():
    cache = BrokenLruCache(capacity=3)
    cache.put(1, 100)
    cache.put(2, 200)
    cache.put(3, 300)
    with pytest.raises(ContractViolation) as excinfo:
        cache.get(1)
    assert excinfo.value.clause == "ensures"
    assert "get" in excinfo.value.function


def test_lru_demo_passes_checker():
    root = Path(__file__).resolve().parent.parent
    passed, report = check(root / "demos" / "lru.py")
    assert passed, report
    assert "Contracts registered (13)" in report
    assert report.count("PASS  example_") == 9


def test_broken_lru_demo_is_caught():
    root = Path(__file__).resolve().parent.parent
    passed, report = check(root / "demos" / "lru_broken.py")
    assert not passed
    assert "FAIL  example_get_promotes_so_recently_used_survives" in report
    assert "ensures clause failed" in report
