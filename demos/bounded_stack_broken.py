"""A deliberately broken bounded stack: pop takes the bottom.

The stack looks like the correct bounded stack, with one quiet
order swap: pop removes and returns the oldest frame (the
bottom) instead of the newest (the top). That is a queue wearing
a stack's name: pushes and peeks look fine, sizes stay right,
and every caller relying on LIFO order -- undo history, nested
evaluation, depth-first search -- silently unwinds in the wrong
direction. The pop clause -- clauses 4-5 as the two branches of
_after_pop, where the non-empty branch removes the last frame
and returns it -- catches it on the first pop of a stack holding
more than one frame, before any later peek would notice.

Run the checker:  python -m contractkit check demos/bounded_stack_broken.py
Expected: FAIL, with the pop ensures violation named.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from contractkit import ensures, requires

U32_MAX = 2**32 - 1


def _valid_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _valid_value(value):
    return _valid_int(value) and 0 <= value <= U32_MAX


def _items(stack):
    return tuple(stack._items)


def _after_pop(items):
    """Clauses 4-5, stated correctly: pop removes the top."""
    if items:
        return items[:-1], items[-1]
    return items, None


class BrokenBoundedStack:
    def __init__(self, capacity):
        if not _valid_int(capacity) or capacity < 1:
            raise ValueError("capacity must be an integer >= 1")
        self._capacity = capacity
        self._items = []

    @requires(lambda self, value: _valid_value(value))
    def push(self, value):
        if len(self._items) == self._capacity:
            return False
        self._items.append(value)
        return True

    @ensures(
        lambda self, result, old: (_items(self), result)
        == _after_pop(_items(old.self))
    )
    def pop(self):
        if not self._items:
            return None
        # The bug: the oldest frame is removed and returned, so
        # the stack unwinds first-in-first-out. A stack must
        # return the most recent push (clause 4).
        return self._items.pop(0)

    def snapshot(self):
        return list(self._items)


def example_pop_returns_top_lifo():
    s = BrokenBoundedStack(capacity=3)
    s.push(10)
    s.push(20)
    s.push(30)
    # LIFO: the first pop must return 30, the most recent push,
    # leaving [10, 20]. With bottom-pop the state becomes
    # [20, 30] and the pop clause catches it here, on the pop
    # itself.
    if s.pop() != 30:
        return False
    return s.snapshot() == [10, 20]
