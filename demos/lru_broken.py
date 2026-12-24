"""A deliberately broken LRU cache: get does not promote.

The cache looks like the correct LRU, with one quiet omission:
get returns the stored value but leaves the entry where it sits,
so eviction order is insertion order (FIFO), not recency order.
Every value it returns is right, and small examples look fine;
the first eviction after a re-read removes the entry that was
just used. The get clause — a hit moves the key to
most-recently-used, other entries keeping their relative order —
catches it on that first re-read, before any eviction happens.

Run the checker:  python -m contractkit check demos/lru_broken.py
Expected: FAIL, with the get ensures violation named.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from contractkit import ensures, requires

U32_MAX = 2**32 - 1
U64_MAX = 2**64 - 1


def _valid_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _valid_key(key):
    return _valid_int(key) and 0 <= key <= U32_MAX


def _valid_value(value):
    return _valid_int(value) and 0 <= value <= U64_MAX


def _entries(cache):
    return tuple((key, value) for key, value in cache._entries)


def _lookup(entries, key):
    for entry_key, value in entries:
        if entry_key == key:
            return value
    return None


def _without(entries, key):
    return tuple(entry for entry in entries if entry[0] != key)


def _after_get(entries, key):
    value = _lookup(entries, key)
    if value is None:
        return entries
    return _without(entries, key) + ((key, value),)


def _after_put(entries, capacity, key, value):
    if _lookup(entries, key) is not None:
        return _without(entries, key) + ((key, value),), None
    if len(entries) < capacity:
        return entries + ((key, value),), None
    return entries[1:] + ((key, value),), entries[0][0]


class BrokenLruCache:
    def __init__(self, capacity):
        if not _valid_int(capacity) or capacity < 1:
            raise ValueError("capacity must be an integer >= 1")
        self._capacity = capacity
        self._entries = []

    def _find(self, key):
        for index, (entry_key, _) in enumerate(self._entries):
            if entry_key == key:
                return index
        return None

    @requires(lambda self, key: _valid_key(key))
    @ensures(
        lambda self, key, result, old: result
        == _lookup(_entries(old.self), key)
        and _entries(self) == _after_get(_entries(old.self), key)
    )
    def get(self, key):
        index = self._find(key)
        if index is None:
            return None
        # The bug: the value is returned but the entry is not
        # promoted, so a just-read key stays least-recently-used
        # and is the next eviction victim. FIFO wearing LRU's
        # name.
        return self._entries[index][1]

    @requires(lambda self, key, value: _valid_key(key))
    @requires(lambda self, key, value: _valid_value(value))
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

    def keys(self):
        return [key for key, _ in self._entries]


def example_get_promotes_so_recently_used_survives():
    cache = BrokenLruCache(capacity=3)
    cache.put(1, 100)
    cache.put(2, 200)
    cache.put(3, 300)
    # Reading 1 must make 2 the least-recently-used, so inserting
    # 4 evicts 2. Without promotion the order is still [1, 2, 3]
    # and the get clause catches it here, on the read itself.
    cache.get(1)
    return cache.put(4, 400) == 2 and cache.keys() == [3, 1, 4]
