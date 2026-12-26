"""Runtime mirror of projects/verified-stack.

The Rattle project's contract: a bounded stack. The stack holds
at most ``capacity`` values, bottom to top; duplicates are
separate frames, so size counts frames, not distinct values.
Eight clauses state the contract:

1. Bounds and invariant: capacity > 0 is fixed at construction
   and never changes; 0 <= size <= capacity always. A new stack
   is empty.
2. Push succeeds exactly when there is room: push(value) on a
   non-full stack returns True, size grows by one, value becomes
   the new top, and every frame below keeps its place.
3. Overflow is rejected: push(value) on a full stack returns
   False and the whole state is exactly as it was. No frame is
   overwritten, evicted from the bottom, or dropped to make
   room, and the rejected value is not on the stack. Clauses
   2-3 are the two branches of one spec function (_after_push,
   with its returned flag), so the program and the contract
   cannot drift into different overflow policies.
4. Pop is LIFO: pop() on a non-empty stack returns the top --
   the most recent successful push not yet popped -- size drops
   by one, and the frames below keep their order.
5. Underflow is reported, not invented: pop() on an empty stack
   returns None and changes nothing.
6. Peek observes the top: peek() returns the top value, or None
   when empty, and asking changes nothing -- the value peek
   returns is the value the next pop would return.
7. Snapshot, size, and flags report exactly: snapshot() is the
   frames bottom to top, its length is size, is_empty is true
   exactly when size is 0, is_full exactly when size is
   capacity, and none of them mutates anything.
8. Clear empties: clear() leaves size 0 and an empty snapshot,
   capacity unchanged, and the freed room is usable by later
   pushes.

Values are u32, as in the Rattle program, and the requires
clause enforces that range. The implementation is a plain list,
bottom first, appended and popped at the end: every operation
is O(1) except snapshot and clear, which are O(size). The
contract is about LIFO order and the overflow policy, not about
speed.

This module states the same contract with contractkit decorators
and checks it at run time on every operation. Runtime checking
covers the executions tried; the Rattle proof would cover all
inputs. The Rattle program itself is not yet machine-checked
(see the project README); this demo is the bridge, not the
destination.

Run the checker:  python -m contractkit check demos/bounded_stack.py
"""

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from contractkit import ContractViolation, ensures, requires

U32_MAX = 2**32 - 1


def _valid_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _valid_value(value):
    return _valid_int(value) and 0 <= value <= U32_MAX


def _items(stack):
    """Observable state: frames, bottom to top."""
    return tuple(stack._items)


def _invariant(stack):
    """Clause 1: positive fixed capacity, size within capacity."""
    return (
        _valid_int(stack._capacity)
        and stack._capacity > 0
        and len(stack._items) <= stack._capacity
        and all(_valid_value(v) for v in stack._items)
    )


def _top(items):
    """The spec top: the last frame, or None when empty."""
    return items[-1] if items else None


def _after_push(items, capacity, value):
    """Clauses 2-3: (new items, pushed flag), one branch each.

    Room: value appended on top, True (clause 2). Full:
    unchanged, False, nothing overwritten or evicted (clause 3).
    """
    if len(items) < capacity:
        return items + (value,), True
    return items, False


def _after_pop(items):
    """Clauses 4-5: (new items, popped value or None).

    Non-empty: the top frame removed and returned, frames below
    untouched (clause 4). Empty: unchanged, None (clause 5).
    """
    if items:
        return items[:-1], items[-1]
    return items, None


class BoundedStack:
    """A bounded stack: push reports whether it landed, overflow
    is rejected without overwriting anything, pop and peek return
    None on underflow instead of inventing a value."""

    def __init__(self, capacity):
        if not _valid_int(capacity) or capacity < 1:
            raise ValueError("capacity must be an integer >= 1")
        self._capacity = capacity
        # Frames, bottom first; the top is the last element.
        self._items = []

    @property
    def capacity(self):
        return self._capacity

    @requires(lambda self, value: _valid_value(value))
    @ensures(
        lambda self, value, result, old: _invariant(self)
        and self._capacity == old.self._capacity
    )
    @ensures(
        lambda self, value, result, old: (_items(self), result)
        == _after_push(_items(old.self), old.self._capacity, value)
    )
    def push(self, value):
        if len(self._items) == self._capacity:
            # Full: reject before any mutation. No frame is
            # overwritten or evicted to make room (clause 3).
            return False
        self._items.append(value)
        return True

    @ensures(
        lambda self, result, old: _invariant(self)
        and self._capacity == old.self._capacity
    )
    @ensures(
        lambda self, result, old: (_items(self), result)
        == _after_pop(_items(old.self))
    )
    def pop(self):
        if not self._items:
            # Underflow: report None, change nothing (clause 5).
            return None
        return self._items.pop()

    @ensures(
        lambda self, result, old: result == _top(_items(old.self))
        and _items(self) == _items(old.self)
        and _invariant(self)
    )
    def peek(self):
        return self._items[-1] if self._items else None

    @ensures(
        lambda self, result, old: result == list(_items(self))
        and _items(self) == _items(old.self)
        and _invariant(self)
    )
    def snapshot(self):
        return list(self._items)

    @ensures(
        lambda self, result, old: result == len(self._items)
        and 0 <= result <= self._capacity
        and _invariant(self)
    )
    def size(self):
        return len(self._items)

    @ensures(
        lambda self, result, old: (result is True)
        == (len(self._items) == 0)
        and _items(self) == _items(old.self)
        and _invariant(self)
    )
    def is_empty(self):
        return len(self._items) == 0

    @ensures(
        lambda self, result, old: (result is True)
        == (len(self._items) == self._capacity)
        and _items(self) == _items(old.self)
        and _invariant(self)
    )
    def is_full(self):
        return len(self._items) == self._capacity

    @ensures(
        lambda self, result, old: _items(self) == ()
        and self._capacity == old.self._capacity
        and _invariant(self)
    )
    def clear(self):
        self._items = []


def example_push_peek_pop_lifo_order():
    s = BoundedStack(capacity=4)
    if s.size() != 0 or s.peek() is not None or not s.is_empty():
        return False
    for value in (10, 20, 30):
        if s.push(value) is not True:
            return False
    if s.snapshot() != [10, 20, 30] or s.size() != 3:
        return False
    # Peek is the top, and peeking does not consume it.
    if s.peek() != 30 or s.peek() != 30 or s.size() != 3:
        return False
    # Pops come back in exact reverse push order: 30, 20, 10.
    return (
        s.pop() == 30
        and s.peek() == 20
        and s.pop() == 20
        and s.pop() == 10
        and s.is_empty()
        and s.snapshot() == []
    )


def example_overflow_rejected_and_changes_nothing():
    s = BoundedStack(capacity=3)
    for value in (10, 20, 30):
        s.push(value)
    if not s.is_full():
        return False
    # Full: rejected, and neither the top nor the bottom frame
    # is overwritten or evicted to make room.
    if s.push(40) is not False or s.push(50) is not False:
        return False
    if s.snapshot() != [10, 20, 30] or s.size() != 3:
        return False
    if s.peek() != 30:
        return False
    # One pop frees exactly one slot, and the rejected values
    # never landed.
    return (
        s.pop() == 30
        and s.push(40) is True
        and s.snapshot() == [10, 20, 40]
    )


def example_underflow_returns_none_and_changes_nothing():
    s = BoundedStack(capacity=2)
    if s.pop() is not None or s.peek() is not None:
        return False
    if s.size() != 0 or s.snapshot() != []:
        return False
    # Repeated underflow does not drive size negative or break
    # the stack; the next push lands normally.
    if s.pop() is not None or s.pop() is not None:
        return False
    return (
        s.push(7) is True
        and s.pop() == 7
        and s.pop() is None
        and s.is_empty()
    )


def example_capacity_one_edges():
    s = BoundedStack(capacity=1)
    if s.push(7) is not True or not s.is_full():
        return False
    if s.push(8) is not False or s.snapshot() != [7]:
        return False
    if s.peek() != 7 or s.size() != 1:
        return False
    return (
        s.pop() == 7
        and s.pop() is None
        and s.push(8) is True
        and s.snapshot() == [8]
    )


def example_duplicates_are_separate_frames():
    s = BoundedStack(capacity=3)
    # The same value pushed three times is three frames: size
    # counts frames, not distinct values.
    for _ in range(3):
        if s.push(7) is not True:
            return False
    if s.size() != 3 or s.snapshot() != [7, 7, 7]:
        return False
    if s.push(7) is not False:
        return False
    return (
        s.pop() == 7
        and s.size() == 2
        and s.pop() == 7
        and s.pop() == 7
        and s.pop() is None
    )


def example_peek_and_snapshot_observe_without_mutating():
    s = BoundedStack(capacity=3)
    for value in (10, 20, 30):
        s.push(value)
    if s.peek() != 30 or s.size() != 3:
        return False
    first = s.snapshot()
    if first != [10, 20, 30] or s.snapshot() != first:
        return False
    # Mutating the returned list does not reach into the stack.
    first.append(99)
    first[0] = 99
    return s.snapshot() == [10, 20, 30] and s.pop() == 30


def example_clear_empties_and_frees_capacity():
    s = BoundedStack(capacity=2)
    s.push(10)
    s.push(20)
    s.clear()
    if s.size() != 0 or s.snapshot() != [] or s.peek() is not None:
        return False
    if s.capacity != 2 or s.pop() is not None:
        return False
    # Clearing an empty stack is fine, and the room is usable.
    s.clear()
    return (
        s.push(10) is True
        and s.push(30) is True
        and s.push(40) is False
        and s.snapshot() == [10, 30]
    )


def example_invalid_arguments_rejected():
    for bad_capacity in (0, -1, True, 2.5, "3"):
        try:
            BoundedStack(capacity=bad_capacity)
        except ValueError:
            pass
        else:
            return False
    s = BoundedStack(capacity=2)
    s.push(10)
    for bad_call in (
        lambda: s.push(-1),
        lambda: s.push(2**32),
        lambda: s.push(True),
        lambda: s.push(1.5),
        lambda: s.push("10"),
    ):
        try:
            bad_call()
        except ContractViolation:
            pass
        else:
            return False
    return s.snapshot() == [10] and s.size() == 1


def example_random_operations_match_list_oracle():
    capacity = 5
    s = BoundedStack(capacity=capacity)
    # Independent oracle: a plain Python list used as a stack,
    # written out here rather than imported from the
    # implementation. Push appends only below capacity, pop
    # takes from the end, peek reads the end.
    oracle = []
    rng = random.Random(20261226)
    for _ in range(2_000):
        value = rng.randrange(0, 10)
        roll = rng.random()
        if roll < 0.45:
            expected = len(oracle) < capacity
            if s.push(value) is not expected:
                return False
            if expected:
                oracle.append(value)
        elif roll < 0.75:
            expected = oracle.pop() if oracle else None
            if s.pop() != expected:
                return False
        elif roll < 0.85:
            expected = oracle[-1] if oracle else None
            if s.peek() != expected:
                return False
        elif roll < 0.95:
            if s.snapshot() != oracle:
                return False
        else:
            s.clear()
            oracle.clear()
        if s.snapshot() != oracle:
            return False
        if s.size() != len(oracle):
            return False
        if s.is_empty() is not (len(oracle) == 0):
            return False
        if s.is_full() is not (len(oracle) == capacity):
            return False
        if not 0 <= s.size() <= capacity:
            return False
    return True
