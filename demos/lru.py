"""Runtime mirror of projects/verified-lru.

The Rattle project's contract: a bounded least-recently-used (LRU)
cache. Entries are ordered least-recently-used first,
most-recently-used last, and that order is part of the observable
state: it decides what the next eviction removes. Eight clauses
state the contract:

1. Bounds and invariant: capacity > 0 is fixed at construction
   and never changes; 0 <= size <= capacity always; keys are
   unique, so every key has exactly one value and one position in
   the order. A new cache is empty.
2. A get hit promotes: get(key) on a present key returns its
   stored value and moves the key to most-recently-used. Every
   other entry keeps its value and its relative order; size and
   capacity do not change. A get is a write to the order, not a
   pure read.
3. A get miss changes nothing: get(key) on an absent key returns
   None and the whole state, order included, is exactly as it
   was. A miss does not create an entry and does not protect or
   endanger any resident key.
4. Put on an existing key updates and promotes: the value is
   replaced, the key becomes most-recently-used, size is
   unchanged, and nothing is evicted, even when the cache is
   full. Other entries keep their values and relative order.
5. Put of a new key into a non-full cache inserts it as
   most-recently-used, size grows by one, nothing is evicted
   (put returns None), and resident entries keep their values
   and relative order.
6. Put of a new key into a full cache evicts exactly the
   least-recently-used entry, inserts the new key as
   most-recently-used, and size stays at capacity. Put returns
   the evicted key, so eviction is reported, never silent. The
   survivors keep their values and relative order; the evicted
   key is gone. Capacity 1 is the sharp case: every new key
   evicts the sole resident.
7. peek and keys observe without mutating: peek(key) returns the
   stored value or None and does not promote, so peeking at the
   least-recently-used key does not save it from eviction.
   keys() returns the resident keys least-recently-used first
   and changes nothing.
8. Delete removes only its key: delete(key) on a present key
   returns True, removes that entry, and the survivors keep
   their values and relative order; on an absent key it returns
   False and changes nothing.

Keys are u32 and values u64, as in the Rattle program, and the
requires clauses enforce those ranges. The implementation is a
linear list searched from the least-recently-used end, like
verified-kvstore's entry list: every operation is O(size), which
the project README states as a failure mode rather than hiding.
The contract is about the eviction order, not about speed.

This module states the same contract with contractkit decorators
and checks it at run time on every operation. Runtime checking
covers the executions tried; the Rattle proof would cover all
inputs. The Rattle program itself is not yet machine-checked (see
the project README); this demo is the bridge, not the destination.

Run the checker:  python -m contractkit check demos/lru.py
"""

import random
import sys
from collections import OrderedDict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from contractkit import ContractViolation, ensures, requires

U32_MAX = 2**32 - 1
U64_MAX = 2**64 - 1


def _valid_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _valid_key(key):
    return _valid_int(key) and 0 <= key <= U32_MAX


def _valid_value(value):
    return _valid_int(value) and 0 <= value <= U64_MAX


def _entries(cache):
    """Observable state: (key, value) pairs, LRU first, MRU last."""
    return tuple((key, value) for key, value in cache._entries)


def _invariant(cache):
    """Clause 1: positive fixed capacity, bounded size, unique keys."""
    keys = [key for key, _ in cache._entries]
    return (
        _valid_int(cache._capacity)
        and cache._capacity > 0
        and len(cache._entries) <= cache._capacity
        and len(set(keys)) == len(keys)
        and all(_valid_key(key) for key in keys)
        and all(_valid_value(value) for _, value in cache._entries)
    )


def _lookup(entries, key):
    """The spec lookup: the stored value, or None if absent."""
    for entry_key, value in entries:
        if entry_key == key:
            return value
    return None


def _without(entries, key):
    """The spec filter: entries with `key` removed, order kept."""
    return tuple(entry for entry in entries if entry[0] != key)


def _after_get(entries, key):
    """Clauses 2-3: a hit promotes to MRU; a miss changes nothing."""
    value = _lookup(entries, key)
    if value is None:
        return entries
    return _without(entries, key) + ((key, value),)


def _after_put(entries, capacity, key, value):
    """Clauses 4-6: (new entries, evicted key or None)."""
    if _lookup(entries, key) is not None:
        # Existing key: update and promote, evict nothing.
        return _without(entries, key) + ((key, value),), None
    if len(entries) < capacity:
        return entries + ((key, value),), None
    # Full and new: evict exactly the LRU entry (the head).
    return entries[1:] + ((key, value),), entries[0][0]


class LruCache:
    """A bounded LRU cache: get and put promote to
    most-recently-used; put of a new key into a full cache evicts
    the least-recently-used entry and returns its key."""

    def __init__(self, capacity):
        if not _valid_int(capacity) or capacity < 1:
            raise ValueError("capacity must be an integer >= 1")
        self._capacity = capacity
        # [key, value] pairs, least-recently-used first.
        self._entries = []

    @property
    def capacity(self):
        return self._capacity

    def _find(self, key):
        for index, (entry_key, _) in enumerate(self._entries):
            if entry_key == key:
                return index
        return None

    @requires(lambda self, key: _valid_key(key))
    @ensures(
        lambda self, key, result, old: _invariant(self)
        and self._capacity == old.self._capacity
        and len(self._entries) == len(old.self._entries)
    )
    @ensures(
        lambda self, key, result, old: result
        == _lookup(_entries(old.self), key)
        and _entries(self) == _after_get(_entries(old.self), key)
    )
    def get(self, key):
        index = self._find(key)
        if index is None:
            return None
        entry = self._entries.pop(index)
        self._entries.append(entry)
        return entry[1]

    @requires(lambda self, key, value: _valid_key(key))
    @requires(lambda self, key, value: _valid_value(value))
    @ensures(
        lambda self, key, value, result, old: _invariant(self)
        and self._capacity == old.self._capacity
    )
    @ensures(
        lambda self, key, value, result, old: (_entries(self), result)
        == _after_put(
            _entries(old.self), old.self._capacity, key, value
        )
    )
    def put(self, key, value):
        index = self._find(key)
        if index is not None:
            self._entries.pop(index)
            self._entries.append([key, value])
            return None
        evicted = None
        if len(self._entries) == self._capacity:
            evicted = self._entries.pop(0)[0]
        self._entries.append([key, value])
        return evicted

    @requires(lambda self, key: _valid_key(key))
    @ensures(
        lambda self, key, result, old: result
        == _lookup(_entries(old.self), key)
        and _entries(self) == _entries(old.self)
        and _invariant(self)
    )
    def peek(self, key):
        index = self._find(key)
        if index is None:
            return None
        return self._entries[index][1]

    @requires(lambda self, key: _valid_key(key))
    @ensures(
        lambda self, key, result, old: _invariant(self)
        and self._capacity == old.self._capacity
        and (result is True)
        == (_lookup(_entries(old.self), key) is not None)
        and _entries(self) == _without(_entries(old.self), key)
    )
    def delete(self, key):
        index = self._find(key)
        if index is None:
            return False
        self._entries.pop(index)
        return True

    @ensures(
        lambda self, result, old: result == len(self._entries)
        and 0 <= result <= self._capacity
        and _invariant(self)
    )
    def size(self):
        return len(self._entries)

    @ensures(
        lambda self, result, old: result
        == [key for key, _ in _entries(self)]
        and _entries(self) == _entries(old.self)
        and _invariant(self)
    )
    def keys(self):
        return [key for key, _ in self._entries]


def example_get_promotes_so_recently_used_survives():
    cache = LruCache(capacity=3)
    cache.put(1, 100)
    cache.put(2, 200)
    cache.put(3, 300)
    # Reading 1 makes 2 the least-recently-used.
    if cache.get(1) != 100 or cache.keys() != [2, 3, 1]:
        return False
    # So inserting 4 evicts 2, not the just-read 1.
    return (
        cache.put(4, 400) == 2
        and cache.keys() == [3, 1, 4]
        and cache.peek(2) is None
        and cache.peek(1) == 100
    )


def example_get_miss_returns_none_and_changes_nothing():
    cache = LruCache(capacity=3)
    cache.put(1, 100)
    cache.put(2, 200)
    if cache.get(9) is not None:
        return False
    # The miss neither created an entry nor moved the order:
    # 1 is still least-recently-used and is evicted next-but-one.
    if cache.keys() != [1, 2] or cache.size() != 2:
        return False
    cache.put(3, 300)
    return cache.put(4, 400) == 1 and cache.keys() == [2, 3, 4]


def example_put_existing_updates_promotes_evicts_nothing():
    cache = LruCache(capacity=2)
    cache.put(1, 100)
    cache.put(2, 200)
    # Full, but 1 already exists: update and promote, no eviction.
    if cache.put(1, 111) is not None:
        return False
    if cache.keys() != [2, 1] or cache.size() != 2:
        return False
    # Now 2 is least-recently-used and goes first.
    return (
        cache.put(3, 300) == 2
        and cache.peek(1) == 111
        and cache.keys() == [1, 3]
    )


def example_put_new_into_full_evicts_exactly_the_lru():
    cache = LruCache(capacity=3)
    for key in (1, 2, 3):
        if cache.put(key, key * 10) is not None:
            return False
    evicted = cache.put(4, 40)
    return (
        evicted == 1
        and cache.size() == 3
        and cache.keys() == [2, 3, 4]
        and cache.peek(1) is None
        and [cache.peek(k) for k in (2, 3, 4)] == [20, 30, 40]
    )


def example_capacity_one_evicts_the_sole_resident():
    cache = LruCache(capacity=1)
    if cache.put(1, 100) is not None or cache.get(1) != 100:
        return False
    if cache.put(1, 101) is not None or cache.peek(1) != 101:
        return False
    return (
        cache.put(2, 200) == 1
        and cache.keys() == [2]
        and cache.get(1) is None
        and cache.size() == 1
    )


def example_peek_does_not_promote():
    cache = LruCache(capacity=2)
    cache.put(1, 100)
    cache.put(2, 200)
    # Peeking at the LRU key observes it without saving it.
    if cache.peek(1) != 100 or cache.peek(9) is not None:
        return False
    if cache.keys() != [1, 2]:
        return False
    return cache.put(3, 300) == 1 and cache.keys() == [2, 3]


def example_delete_present_and_absent():
    cache = LruCache(capacity=3)
    for key in (1, 2, 3):
        cache.put(key, key * 10)
    if cache.delete(2) is not True or cache.keys() != [1, 3]:
        return False
    if cache.delete(2) is not False or cache.keys() != [1, 3]:
        return False
    # The freed slot means the next new key evicts nothing.
    return (
        cache.put(4, 40) is None
        and cache.keys() == [1, 3, 4]
        and cache.size() == 3
    )


def example_invalid_arguments_rejected():
    for bad_capacity in (0, -1, True, 2.5, "3"):
        try:
            LruCache(capacity=bad_capacity)
        except ValueError:
            pass
        else:
            return False
    cache = LruCache(capacity=2)
    cache.put(1, 100)
    for bad_call in (
        lambda: cache.get(-1),
        lambda: cache.get(2**32),
        lambda: cache.get(True),
        lambda: cache.put(2, -1),
        lambda: cache.put(2, 2**64),
        lambda: cache.peek(1.5),
        lambda: cache.delete("1"),
    ):
        try:
            bad_call()
        except ContractViolation:
            pass
        else:
            return False
    return cache.keys() == [1] and cache.peek(1) == 100


def example_random_operations_match_ordered_dict_oracle():
    capacity = 5
    cache = LruCache(capacity=capacity)
    # Independent oracle: collections.OrderedDict, whose
    # move_to_end / popitem(last=False) are the standard library's
    # own statement of LRU order, written out here rather than
    # imported from the implementation.
    oracle = OrderedDict()
    rng = random.Random(20261224)
    for _ in range(2_000):
        key = rng.randrange(0, 12)
        roll = rng.random()
        if roll < 0.45:
            expected = oracle.get(key)
            if cache.get(key) != expected:
                return False
            if expected is not None:
                oracle.move_to_end(key)
        elif roll < 0.85:
            value = rng.randrange(0, 1_000_000)
            if key in oracle:
                expected_evicted = None
                oracle[key] = value
                oracle.move_to_end(key)
            elif len(oracle) < capacity:
                expected_evicted = None
                oracle[key] = value
            else:
                expected_evicted = next(iter(oracle))
                del oracle[expected_evicted]
                oracle[key] = value
            if cache.put(key, value) != expected_evicted:
                return False
        elif roll < 0.95:
            if cache.peek(key) != oracle.get(key):
                return False
        else:
            expected = key in oracle
            if cache.delete(key) is not expected:
                return False
            oracle.pop(key, None)
        if cache.keys() != list(oracle.keys()):
            return False
        if cache.size() != len(oracle):
            return False
        if not 0 <= cache.size() <= capacity:
            return False
    return True
