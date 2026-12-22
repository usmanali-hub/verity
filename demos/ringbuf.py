"""Runtime mirror of projects/verified-ringbuf.

The Rattle project's contract: a fixed-capacity ring buffer with
reject-on-full semantics. Seven clauses state the contract:

1. Bounds and invariant: 0 <= len <= capacity always, capacity never
   changes, head/tail stay in range with tail exactly `len` steps
   ahead of head around the ring, live slots hold values and dead
   slots hold nothing.
2. FIFO order: the observable contents are a queue. `push` appends
   at the back; `pop` removes and returns the oldest value.
3. Push succeeds exactly when the buffer is not full, and then the
   contents gain the new value at the back and the length grows by
   one.
4. Push on full is rejected (returns False) and changes nothing:
   no overwrite of the oldest value, no silent drop of any other
   value, no state change at all.
5. Pop on empty returns None and changes nothing; pop on non-empty
   returns the oldest value, the contents lose exactly that value,
   and the length drops by one.
6. `peek` and `snapshot` observe without mutating: peek is the
   oldest value (None when empty), snapshot is the contents in
   FIFO order, and neither changes any state.
7. Wraparound transparency: the observable contents depend only on
   the operation sequence, never on where head sits in the ring or
   how many times it has wrapped. The contents model below (read
   `count` slots starting at head, wrapping modulo capacity) is
   what every clause is stated against, so a wraparound bug is a
   contents mismatch, not a special case.

This module states the same contract with contractkit decorators
and checks it at run time on every operation. Values are u64, as in
the Rattle program, and the requires clause enforces that range.
Runtime checking covers the executions tried; the Rattle proof
would cover all inputs. The Rattle program itself is not yet
machine-checked (see the project README); this demo is the bridge,
not the destination.

Run the checker:  python -m contractkit check demos/ringbuf.py
"""

import random
import sys
from collections import deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from contractkit import ContractViolation, ensures, requires

U64_MAX = 2**64 - 1


def _valid_value(value):
    return (
        isinstance(value, int)
        and not isinstance(value, bool)
        and 0 <= value <= U64_MAX
    )


def _contents(buf):
    """The observable queue: `count` slots from head, wrapping."""
    return tuple(
        buf._slots[(buf._head + offset) % buf._capacity]
        for offset in range(buf._count)
    )


def _state(buf):
    """Full representation state, for the changes-nothing clauses."""
    return (tuple(buf._slots), buf._head, buf._tail, buf._count, buf._capacity)


def _invariant(buf):
    """Clause 1: bounds, ring geometry, live/dead slot discipline."""
    if not (
        isinstance(buf._capacity, int)
        and not isinstance(buf._capacity, bool)
        and buf._capacity >= 1
        and len(buf._slots) == buf._capacity
        and 0 <= buf._head < buf._capacity
        and 0 <= buf._tail < buf._capacity
        and 0 <= buf._count <= buf._capacity
        and buf._tail == (buf._head + buf._count) % buf._capacity
    ):
        return False
    live = {
        (buf._head + offset) % buf._capacity for offset in range(buf._count)
    }
    return all(
        _valid_value(slot) if index in live else slot is None
        for index, slot in enumerate(buf._slots)
    )


class RingBuffer:
    """A fixed-capacity FIFO queue over a ring of slots.

    Reject-on-full: `push` into a full buffer returns False and
    changes nothing; it never overwrites the oldest value. `pop`
    on an empty buffer returns None and changes nothing. Capacity
    is fixed at construction and must be at least 1.
    """

    def __init__(self, capacity=128):
        if (
            not isinstance(capacity, int)
            or isinstance(capacity, bool)
            or capacity < 1
        ):
            raise ValueError("capacity must be an integer >= 1")
        self._slots = [None] * capacity
        self._head = 0
        self._tail = 0
        self._count = 0
        self._capacity = capacity

    @property
    def capacity(self):
        return self._capacity

    @ensures(
        lambda self, result, old: result == self._count
        and 0 <= result <= self._capacity
        and _invariant(self)
    )
    def __len__(self):
        return self._count

    @ensures(lambda self, result, old: result is (self._count == 0))
    def is_empty(self):
        return self._count == 0

    @ensures(
        lambda self, result, old: result is (self._count == self._capacity)
    )
    def is_full(self):
        return self._count == self._capacity

    @requires(lambda self, value: _valid_value(value))
    @ensures(
        lambda self, value, result, old: _invariant(self)
        and self._capacity == old.self._capacity
        and 0 <= self._count <= self._capacity
    )
    @ensures(
        lambda self, value, result, old: (
            result is False
        )
        == (old.self._count == old.self._capacity)
        and (result is not False or _state(self) == _state(old.self))
    )
    @ensures(
        lambda self, value, result, old: (
            result is True
        )
        == (old.self._count < old.self._capacity)
        and (
            result is not True
            or (
                _contents(self) == _contents(old.self) + (value,)
                and self._count == old.self._count + 1
            )
        )
    )
    def push(self, value):
        if self._count == self._capacity:
            return False
        self._slots[self._tail] = value
        self._tail = (self._tail + 1) % self._capacity
        self._count += 1
        return True

    @ensures(
        lambda self, result, old: _invariant(self)
        and self._capacity == old.self._capacity
        and 0 <= self._count <= self._capacity
    )
    @ensures(
        lambda self, result, old: (
            result is None
            and old.self._count == 0
            and _state(self) == _state(old.self)
        )
        or (
            result is not None
            and old.self._count > 0
            and result == _contents(old.self)[0]
            and _contents(self) == _contents(old.self)[1:]
            and self._count == old.self._count - 1
        )
    )
    def pop(self):
        if self._count == 0:
            return None
        value = self._slots[self._head]
        self._slots[self._head] = None
        self._head = (self._head + 1) % self._capacity
        self._count -= 1
        return value

    @ensures(lambda self, result, old: _invariant(self))
    @ensures(
        lambda self, result, old: result
        == (_contents(old.self)[0] if old.self._count else None)
        and _state(self) == _state(old.self)
    )
    def peek(self):
        if self._count == 0:
            return None
        return self._slots[self._head]

    @ensures(lambda self, result, old: _invariant(self))
    @ensures(
        lambda self, result, old: result == _contents(old.self)
        and _state(self) == _state(old.self)
    )
    def snapshot(self):
        return _contents(self)


def example_fifo_order_oldest_first():
    buf = RingBuffer(capacity=4)
    for value in (10, 20, 30):
        if buf.push(value) is not True:
            return False
    return (
        buf.snapshot() == (10, 20, 30)
        and buf.pop() == 10
        and buf.pop() == 20
        and buf.snapshot() == (30,)
        and len(buf) == 1
    )


def example_push_on_full_rejected_and_changes_nothing():
    buf = RingBuffer(capacity=3)
    for value in (1, 2, 3):
        buf.push(value)
    rejected = buf.push(4)
    return (
        rejected is False
        and buf.is_full()
        and buf.snapshot() == (1, 2, 3)
        and buf.pop() == 1
        and buf.push(4) is True
        and buf.snapshot() == (2, 3, 4)
    )


def example_pop_on_empty_returns_none_and_changes_nothing():
    buf = RingBuffer(capacity=2)
    if buf.pop() is not None or not buf.is_empty() or len(buf) != 0:
        return False
    buf.push(7)
    return buf.pop() == 7 and buf.pop() is None and buf.snapshot() == ()


def example_peek_observes_oldest_without_mutating():
    buf = RingBuffer(capacity=3)
    if buf.peek() is not None:
        return False
    buf.push(5)
    buf.push(6)
    return (
        buf.peek() == 5
        and buf.peek() == 5
        and buf.snapshot() == (5, 6)
        and buf.pop() == 5
        and buf.peek() == 6
    )


def example_wraparound_preserves_fifo_order():
    buf = RingBuffer(capacity=3)
    expected = deque()
    for value in range(150):
        if len(expected) == 3:
            if buf.push(value) is not False:
                return False
            if buf.pop() != expected.popleft():
                return False
        if buf.push(value) is not True:
            return False
        expected.append(value)
        if buf.snapshot() != tuple(expected):
            return False
    return [buf.pop(), buf.pop(), buf.pop()] == [147, 148, 149]


def example_capacity_one_edge():
    buf = RingBuffer(capacity=1)
    return (
        buf.push(0) is True
        and buf.is_full()
        and buf.push(1) is False
        and buf.peek() == 0
        and buf.pop() == 0
        and buf.is_empty()
        and buf.pop() is None
        and buf.push(U64_MAX) is True
        and buf.pop() == U64_MAX
    )


def example_out_of_range_value_rejected():
    buf = RingBuffer(capacity=2)
    buf.push(1)
    for bad in (-1, 2**64, True, 1.5):
        try:
            buf.push(bad)
        except ContractViolation:
            pass
        else:
            return False
    return buf.snapshot() == (1,)


def example_length_bounds_and_flags_through_fill_and_drain():
    buf = RingBuffer(capacity=5)
    for value in range(5):
        if buf.push(value) is not True or len(buf) != value + 1:
            return False
        if not 0 <= len(buf) <= buf.capacity:
            return False
    if not buf.is_full() or buf.is_empty():
        return False
    for value in range(5):
        if buf.pop() != value or len(buf) != 4 - value:
            return False
    return buf.is_empty() and not buf.is_full() and buf.capacity == 5


def example_random_operations_match_deque_oracle():
    buf = RingBuffer(capacity=7)
    oracle = deque()
    rng = random.Random(20261222)
    for _ in range(2_000):
        if rng.random() < 0.55:
            value = rng.randrange(0, 1_000_000)
            expected = len(oracle) < 7
            if buf.push(value) is not expected:
                return False
            if expected:
                oracle.append(value)
        else:
            expected = oracle.popleft() if oracle else None
            if buf.pop() != expected:
                return False
        if buf.snapshot() != tuple(oracle):
            return False
        if len(buf) != len(oracle) or not 0 <= len(buf) <= 7:
            return False
        if buf.peek() != (oracle[0] if oracle else None):
            return False
    return True
