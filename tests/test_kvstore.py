"""Tests for the verified-kvstore runtime mirror (demos/kvstore.py)."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "demos"))

from contractkit import ContractViolation
from contractkit.checker import check

from kvstore import KvStore
from kvstore_broken import BrokenKvStore


def test_get_after_put_returns_stored_value():
    store = KvStore()
    assert store.put(7, 4_200) is True
    assert store.get(7) == 4_200


def test_overwrite_isolation_holds_for_all_other_keys():
    store = KvStore()
    for key in range(20):
        store.put(key, key * 10)
    store.put(7, 999)
    assert store.get(7) == 999
    assert all(store.get(k) == k * 10 for k in range(20) if k != 7)
    assert store.size() == 20


def test_delete_makes_get_none_and_leaves_others():
    store = KvStore()
    store.put(1, 100)
    store.put(2, 200)
    assert store.delete(1) is True
    assert store.get(1) is None
    assert store.get(2) == 200
    assert store.delete(1) is False
    assert store.size() == 1


def test_full_store_rejects_new_key_and_changes_nothing():
    store = KvStore(capacity=2)
    store.put(1, 10)
    store.put(2, 20)
    assert store.put(3, 30) is False
    assert store.get(3) is None
    assert store.get(1) == 10 and store.get(2) == 20
    # Overwrite still works at capacity.
    assert store.put(1, 11) is True
    assert store.get(1) == 11
    assert store.size() == 2


def test_requires_rejects_out_of_range_key_and_value():
    store = KvStore()
    with pytest.raises(ContractViolation):
        store.put(2**32, 1)
    with pytest.raises(ContractViolation):
        store.put(1, 2**64)
    with pytest.raises(ContractViolation):
        store.get(-1)
    assert store.size() == 0


def test_model_matches_dict_oracle_over_mixed_operations():
    store = KvStore(capacity=40)
    oracle = {}
    for i in range(500):
        key = (i * 53) % 35
        if i % 4 == 3:
            assert store.delete(key) is (key in oracle)
            oracle.pop(key, None)
        else:
            value = i * 7 + 1
            assert store.put(key, value) is True
            oracle[key] = value
        assert store.get(key) == oracle.get(key)
        assert store.size() == len(oracle)
    assert all(store.get(k) == v for k, v in oracle.items())


def test_broken_put_is_caught_by_isolation_clause():
    store = BrokenKvStore()
    store.put(1, 100)
    with pytest.raises(ContractViolation) as excinfo:
        store.put(2, 200)
    assert excinfo.value.clause == "ensures"
    assert "put" in excinfo.value.function


def test_kvstore_demo_passes_checker():
    root = Path(__file__).resolve().parent.parent
    passed, report = check(root / "demos" / "kvstore.py")
    assert passed, report
    assert report.count("PASS  example_") == 7


def test_broken_kvstore_demo_is_caught():
    root = Path(__file__).resolve().parent.parent
    passed, report = check(root / "demos" / "kvstore_broken.py")
    assert not passed
    assert "FAIL  example_overwrite_changes_only_that_key" in report
    assert "ensures clause failed" in report
