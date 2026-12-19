"""Runtime mirror of projects/verified-kvstore.

The Rattle project's contract: get after put returns the stored
value, put overwrites only its own key, delete makes get return
None and leaves other keys unchanged, the store never exceeds its
capacity, and failed operations change nothing. This module states
the same contract with contractkit decorators and checks it at run
time. Keys are u32 and values u64, as in the Rattle program, and
the requires clauses enforce those ranges. Runtime checking covers
the executions tried; the Rattle proof would cover all inputs.

Run the checker:  python -m contractkit check demos/kvstore.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from contractkit import ContractViolation, ensures, requires

U32_MAX = 2**32 - 1
U64_MAX = 2**64 - 1


def _others_unchanged(before, after, key):
    """Every key except `key` has the same presence and value."""
    return all(
        after.get(k) == before.get(k) and (k in after) == (k in before)
        for k in set(before) | set(after)
        if k != key
    )


class KvStore:
    def __init__(self, capacity=128):
        self._data = {}
        self._capacity = capacity

    @requires(lambda self, key: 0 <= key <= U32_MAX)
    @ensures(
        lambda self, key, result, old: result == old.self._data.get(key)
        and self._data == old.self._data
    )
    def get(self, key):
        return self._data.get(key)

    @requires(lambda self, key, value: 0 <= key <= U32_MAX)
    @requires(lambda self, key, value: 0 <= value <= U64_MAX)
    @ensures(
        lambda self, key, value, result, old: (
            result is True
            and self._data[key] == value
            and _others_unchanged(old.self._data, self._data, key)
            and len(self._data)
            == len(old.self._data) + (0 if key in old.self._data else 1)
        )
        or (
            result is False
            and key not in old.self._data
            and len(old.self._data) == self._capacity
            and self._data == old.self._data
        )
    )
    def put(self, key, value):
        if key not in self._data and len(self._data) >= self._capacity:
            return False
        self._data[key] = value
        return True

    @requires(lambda self, key: 0 <= key <= U32_MAX)
    @ensures(
        lambda self, key, result, old: (
            result is True
            and key in old.self._data
            and key not in self._data
            and len(self._data) == len(old.self._data) - 1
        )
        or (
            result is False
            and key not in old.self._data
            and self._data == old.self._data
        )
    )
    def delete(self, key):
        if key not in self._data:
            return False
        del self._data[key]
        return True

    def size(self):
        return len(self._data)


def example_get_after_put_returns_value():
    store = KvStore()
    store.put(7, 4_200)
    return store.get(7) == 4_200


def example_overwrite_changes_only_that_key():
    store = KvStore()
    store.put(1, 100)
    store.put(2, 200)
    store.put(3, 300)
    store.put(2, 999)
    return store.get(1) == 100 and store.get(2) == 999 and store.get(3) == 300


def example_delete_is_final_and_isolated():
    store = KvStore()
    store.put(1, 100)
    store.put(2, 200)
    deleted = store.delete(1)
    return (
        deleted is True
        and store.get(1) is None
        and store.get(2) == 200
        and store.size() == 1
    )


def example_missing_key_get_none_delete_false():
    store = KvStore()
    store.put(5, 50)
    return store.get(9) is None and store.delete(9) is False and store.size() == 1


def example_full_store_rejects_new_key_but_allows_overwrite():
    store = KvStore(capacity=3)
    store.put(1, 10)
    store.put(2, 20)
    store.put(3, 30)
    rejected = store.put(4, 40)
    overwritten = store.put(2, 22)
    return (
        rejected is False
        and store.get(4) is None
        and overwritten is True
        and store.get(2) == 22
        and store.size() == 3
    )


def example_out_of_range_key_and_value_rejected():
    store = KvStore()
    try:
        store.put(2**32, 1)
    except ContractViolation:
        pass
    else:
        return False
    try:
        store.put(1, -1)
    except ContractViolation:
        return store.size() == 0
    return False


def example_many_operations_match_a_plain_dict():
    store = KvStore(capacity=64)
    oracle = {}
    for i in range(300):
        key = (i * 37) % 50
        if i % 5 == 4:
            expected = key in oracle
            if store.delete(key) is not expected:
                return False
            oracle.pop(key, None)
        else:
            value = i * 11 + 7
            if store.put(key, value) is not True:
                return False
            oracle[key] = value
        if store.get(key) != oracle.get(key):
            return False
    return store.size() == len(oracle) and all(
        store.get(k) == v for k, v in oracle.items()
    )
