"""A deliberately broken bounded set: add evicts when full.

The set looks like the correct bounded set, with one quiet policy
swap: adding an absent element to a full set evicts the oldest
resident to make room and reports success, instead of rejecting
the add and changing nothing. That is cache behaviour wearing a
set's name: every add "works", small examples look fine, and the
first element a caller still believes is present has silently
gone. The add clause -- clauses 2-4 as the three branches of
_after_add, where the full-and-absent branch is the identity with
a False return -- catches it on that first full add, before any
later contains call would notice the loss.

Run the checker:  python -m contractkit check demos/bounded_set_broken.py
Expected: FAIL, with the add ensures violation named.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from contractkit import ensures, requires

U32_MAX = 2**32 - 1


def _valid_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _valid_element(element):
    return _valid_int(element) and 0 <= element <= U32_MAX


def _elements(bounded_set):
    return tuple(bounded_set._elements)


def _contains(elements, element):
    return element in elements


def _after_add(elements, capacity, element):
    """Clauses 2-4, stated correctly: full-and-absent is rejected."""
    if _contains(elements, element):
        return elements, False
    if len(elements) < capacity:
        return elements + (element,), True
    return elements, False


class BrokenBoundedSet:
    def __init__(self, capacity):
        if not _valid_int(capacity) or capacity < 1:
            raise ValueError("capacity must be an integer >= 1")
        self._capacity = capacity
        self._elements = []

    @requires(lambda self, element: _valid_element(element))
    @ensures(
        lambda self, element, result, old: (_elements(self), result)
        == _after_add(_elements(old.self), old.self._capacity, element)
    )
    def add(self, element):
        if element in self._elements:
            return False
        if len(self._elements) == self._capacity:
            # The bug: the oldest resident is evicted to make room
            # and the add reports success, so a present element
            # silently stops being present. A bounded set must
            # reject this add and change nothing (clause 4).
            self._elements.pop(0)
        self._elements.append(element)
        return True

    def snapshot(self):
        return list(self._elements)


def example_add_when_full_is_rejected_without_eviction():
    s = BrokenBoundedSet(capacity=2)
    s.add(10)
    s.add(20)
    # Full and absent: the add must be rejected and both residents
    # must stay. With eviction the state becomes [20, 30] and the
    # add clause catches it here, on the add itself.
    if s.add(30) is not False:
        return False
    return s.snapshot() == [10, 20]
