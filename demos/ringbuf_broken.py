"""A deliberately broken ring buffer: off-by-one wraparound modulus.

The push/pop logic looks like the correct ring buffer, with one
quiet change: the write index is computed modulo ``capacity - 1``
instead of modulo ``capacity``. Before head moves, small examples
can look fine; once the buffer wraps, a push lands one slot early,
overwriting a dead slot (or a live one) and leaving a hole where
the new value should be. The FIFO contents clause — after a
successful push, the contents are exactly the old contents with
the new value at the back — catches it on the first wrapped push.

Run the checker:  python -m contractkit check demos/ringbuf_broken.py
Expected: FAIL, with the FIFO-order violation named.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from contractkit import ensures, requires

U64_MAX = 2**64 - 1


def _valid_value(value):
    return (
        isinstance(value, int)
        and not isinstance(value, bool)
        and 0 <= value <= U64_MAX
    )


def _contents(buf):
    return tuple(
        buf._slots[(buf._head + offset) % buf._capacity]
        for offset in range(buf._count)
    )


def _state(buf):
    return (tuple(buf._slots), buf._head, buf._tail, buf._count, buf._capacity)


class BrokenRingBuffer:
    def __init__(self, capacity=4):
        if (
            not isinstance(capacity, int)
            or isinstance(capacity, bool)
            or capacity < 2
        ):
            raise ValueError("capacity must be an integer >= 2")
        self._slots = [None] * capacity
        self._head = 0
        self._tail = 0
        self._count = 0
        self._capacity = capacity

    @requires(lambda self, value: _valid_value(value))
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
        # The bug: the write index wraps modulo capacity - 1, one
        # slot early. After head has moved, this writes into the
        # wrong slot and leaves a hole at the true tail.
        write_index = (self._head + self._count) % (self._capacity - 1)
        self._slots[write_index] = value
        self._tail = (self._tail + 1) % self._capacity
        self._count += 1
        return True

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

    def snapshot(self):
        return _contents(self)


def example_wraparound_preserves_fifo_order():
    buf = BrokenRingBuffer(capacity=4)
    buf.push(10)
    buf.push(20)
    buf.push(30)
    if buf.pop() != 10:
        return False
    # Head has moved; this push must land at the back, giving
    # contents (20, 30, 40). The off-by-one modulus writes it into
    # slot 0 instead, and the contents clause catches the hole.
    buf.push(40)
    return buf.snapshot() == (20, 30, 40)
