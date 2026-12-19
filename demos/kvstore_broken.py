"""A deliberately broken key-value store: put drops every other key.

This is the bug class the frame clause exists to catch. The code
looks like a tidy "replace the mapping" refactor, passes a casual
read, and silently loses every other entry on each write. The
ensures clause (other keys unchanged) catches it on the first
execution that has a second key to lose.

Run the checker:  python -m contractkit check demos/kvstore_broken.py
Expected: FAIL, with the isolation violation named.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from contractkit import ensures, requires

U32_MAX = 2**32 - 1
U64_MAX = 2**64 - 1


def _others_unchanged(before, after, key):
    return all(
        after.get(k) == before.get(k) and (k in after) == (k in before)
        for k in set(before) | set(after)
        if k != key
    )


class BrokenKvStore:
    def __init__(self, capacity=128):
        self._data = {}
        self._capacity = capacity

    @requires(lambda self, key, value: 0 <= key <= U32_MAX)
    @requires(lambda self, key, value: 0 <= value <= U64_MAX)
    @ensures(
        lambda self, key, value, result, old: (
            result is True
            and self._data[key] == value
            and _others_unchanged(old.self._data, self._data, key)
        )
        or (result is False and self._data == old.self._data)
    )
    def put(self, key, value):
        if key not in self._data and len(self._data) >= self._capacity:
            return False
        # The bug: a "fresh mapping" refactor that replaces the whole
        # store instead of updating one key. Every other key is lost.
        self._data = {key: value}
        return True

    def get(self, key):
        return self._data.get(key)


def example_overwrite_changes_only_that_key():
    store = BrokenKvStore()
    store.put(1, 100)
    store.put(2, 200)
    store.put(2, 999)
    return store.get(1) == 100 and store.get(2) == 999
