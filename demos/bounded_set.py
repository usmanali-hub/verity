"""Runtime mirror of projects/verified-set.

The Rattle project's contract: a bounded set. The set holds at
most ``capacity`` distinct elements; snapshot order is insertion
order (order of first successful add since the element was last
removed or the set was cleared), and that order is part of the
observable state. Eight clauses state the contract:

1. Bounds and invariant: capacity > 0 is fixed at construction
   and never changes; 0 <= size <= capacity always; elements are
   distinct, so size is exactly the number of distinct present
   elements. A new set is empty.
2. Add inserts an absent element when there is room: add(element)
   returns True, size grows by one, the element becomes present
   (appended at the end of the snapshot order), and every other
   element stays present in its previous relative order.
3. Add of an existing element is a no-op: add(element) returns
   False and the whole state, snapshot order included, is exactly
   as it was. Size does not grow, the element does not move, and
   this holds even when the set is full.
4. Add of an absent element to a full set is rejected without
   eviction: add(element) returns False and the whole state is
   exactly as it was. No resident element is evicted, overwritten,
   or moved to make room, and the new element stays absent.
   Clauses 2-4 are the three branches of one spec function
   (_after_add, with its returned flag), so the program and the
   contract cannot drift into different full-set policies.
5. Remove returns whether the element was present: remove on a
   present element returns True, removes only that element,
   size drops by one, and the survivors keep their relative
   order; remove on an absent element returns False and changes
   nothing.
6. Contains is exact and observes without mutating:
   contains(element) is True if and only if the element is
   present -- added and not since removed or cleared -- and the
   state is unchanged by asking.
7. Snapshot and size report exactly the present elements:
   snapshot() returns the present elements in insertion order,
   with no duplicates and none missing, its length is size, and
   neither snapshot() nor size() mutates anything.
8. Clear empties: clear() leaves size 0 and an empty snapshot,
   every element absent, capacity unchanged, and the freed room
   is usable by later adds.

Elements are u32, as in the Rattle program, and the requires
clauses enforce that range. The implementation is a linear list
searched from the front, like verified-kvstore's entry list:
every operation is O(size), which the project README states as a
failure mode rather than hiding. The contract is about
distinctness and the full-set policy, not about speed.

This module states the same contract with contractkit decorators
and checks it at run time on every operation. Runtime checking
covers the executions tried; the Rattle proof would cover all
inputs. The Rattle program itself is not yet machine-checked (see
the project README); this demo is the bridge, not the destination.

Run the checker:  python -m contractkit check demos/bounded_set.py
"""

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from contractkit import ContractViolation, ensures, requires

U32_MAX = 2**32 - 1


def _valid_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _valid_element(element):
    return _valid_int(element) and 0 <= element <= U32_MAX


def _elements(bounded_set):
    """Observable state: present elements, insertion order."""
    return tuple(bounded_set._elements)


def _invariant(bounded_set):
    """Clause 1: positive fixed capacity, bounded size, distinct."""
    return (
        _valid_int(bounded_set._capacity)
        and bounded_set._capacity > 0
        and len(bounded_set._elements) <= bounded_set._capacity
        and len(set(bounded_set._elements)) == len(bounded_set._elements)
        and all(_valid_element(e) for e in bounded_set._elements)
    )


def _contains(elements, element):
    """The spec membership test over the observable element list."""
    return element in elements


def _without(elements, element):
    """The spec filter: elements with `element` removed, order kept."""
    return tuple(e for e in elements if e != element)


def _after_add(elements, capacity, element):
    """Clauses 2-4: (new elements, inserted flag), one branch each.

    Present: unchanged, False (clause 3). Absent with room:
    appended, True (clause 2). Absent and full: unchanged, False,
    nothing evicted (clause 4).
    """
    if _contains(elements, element):
        return elements, False
    if len(elements) < capacity:
        return elements + (element,), True
    return elements, False


class BoundedSet:
    """A bounded set: add reports whether it inserted, a duplicate
    add is a no-op, and an add to a full set is rejected without
    evicting anything."""

    def __init__(self, capacity):
        if not _valid_int(capacity) or capacity < 1:
            raise ValueError("capacity must be an integer >= 1")
        self._capacity = capacity
        # Present elements in insertion order, each at most once.
        self._elements = []

    @property
    def capacity(self):
        return self._capacity

    @requires(lambda self, element: _valid_element(element))
    @ensures(
        lambda self, element, result, old: _invariant(self)
        and self._capacity == old.self._capacity
    )
    @ensures(
        lambda self, element, result, old: (_elements(self), result)
        == _after_add(_elements(old.self), old.self._capacity, element)
    )
    def add(self, element):
        if element in self._elements:
            # Already present: no-op, full or not (clause 3).
            return False
        if len(self._elements) == self._capacity:
            # Full and absent: reject, evict nothing (clause 4).
            return False
        self._elements.append(element)
        return True

    @requires(lambda self, element: _valid_element(element))
    @ensures(
        lambda self, element, result, old: _invariant(self)
        and self._capacity == old.self._capacity
        and (result is True) == _contains(_elements(old.self), element)
        and _elements(self) == _without(_elements(old.self), element)
    )
    def remove(self, element):
        if element not in self._elements:
            return False
        self._elements.remove(element)
        return True

    @requires(lambda self, element: _valid_element(element))
    @ensures(
        lambda self, element, result, old: (result is True)
        == _contains(_elements(old.self), element)
        and _elements(self) == _elements(old.self)
        and _invariant(self)
    )
    def contains(self, element):
        return element in self._elements

    @ensures(
        lambda self, result, old: result == list(_elements(self))
        and len(result) == len(set(result))
        and _elements(self) == _elements(old.self)
        and _invariant(self)
    )
    def snapshot(self):
        return list(self._elements)

    @ensures(
        lambda self, result, old: result == len(self._elements)
        and result == len(set(self._elements))
        and 0 <= result <= self._capacity
        and _invariant(self)
    )
    def size(self):
        return len(self._elements)

    @ensures(
        lambda self, result, old: _elements(self) == ()
        and self._capacity == old.self._capacity
        and _invariant(self)
    )
    def clear(self):
        self._elements = []


def example_add_inserts_and_reports_true():
    s = BoundedSet(capacity=3)
    if s.size() != 0 or s.snapshot() != []:
        return False
    if s.add(10) is not True or s.add(20) is not True:
        return False
    return (
        s.size() == 2
        and s.snapshot() == [10, 20]
        and s.contains(10) is True
        and s.contains(30) is False
    )


def example_duplicate_add_is_a_noop():
    s = BoundedSet(capacity=3)
    s.add(10)
    s.add(20)
    # Duplicate add: False, size unchanged, element does not move
    # to the end of the snapshot order.
    if s.add(10) is not False:
        return False
    if s.size() != 2 or s.snapshot() != [10, 20]:
        return False
    # The room the duplicate did not consume is still there.
    return s.add(30) is True and s.snapshot() == [10, 20, 30]


def example_add_when_full_is_rejected_without_eviction():
    s = BoundedSet(capacity=2)
    s.add(10)
    s.add(20)
    # Full and absent: rejected, and neither resident is evicted
    # or overwritten to make room.
    if s.add(30) is not False:
        return False
    if s.snapshot() != [10, 20] or s.size() != 2:
        return False
    if s.contains(30) is not False:
        return False
    # A duplicate add while full is still just a no-op.
    if s.add(10) is not False or s.snapshot() != [10, 20]:
        return False
    # Removing one frees exactly one slot.
    return (
        s.remove(10) is True
        and s.add(30) is True
        and s.snapshot() == [20, 30]
    )


def example_capacity_one_edges():
    s = BoundedSet(capacity=1)
    if s.add(7) is not True or s.add(7) is not False:
        return False
    if s.add(8) is not False or s.snapshot() != [7]:
        return False
    if s.remove(8) is not False or s.snapshot() != [7]:
        return False
    return (
        s.remove(7) is True
        and s.size() == 0
        and s.add(8) is True
        and s.snapshot() == [8]
    )


def example_remove_present_and_absent():
    s = BoundedSet(capacity=3)
    for element in (10, 20, 30):
        s.add(element)
    if s.remove(20) is not True or s.snapshot() != [10, 30]:
        return False
    if s.remove(20) is not False or s.snapshot() != [10, 30]:
        return False
    if s.contains(20) is not False or s.size() != 2:
        return False
    # Re-adding a removed element appends it at the end: its
    # insertion order starts over.
    return s.add(20) is True and s.snapshot() == [10, 30, 20]


def example_contains_and_snapshot_observe_without_mutating():
    s = BoundedSet(capacity=3)
    for element in (10, 20, 30):
        s.add(element)
    if s.contains(10) is not True or s.contains(99) is not False:
        return False
    first = s.snapshot()
    if first != [10, 20, 30] or s.snapshot() != first:
        return False
    # Mutating the returned list does not reach into the set.
    first.append(99)
    return s.snapshot() == [10, 20, 30] and s.size() == 3


def example_clear_empties_and_frees_capacity():
    s = BoundedSet(capacity=2)
    s.add(10)
    s.add(20)
    s.clear()
    if s.size() != 0 or s.snapshot() != []:
        return False
    if s.contains(10) is not False or s.contains(20) is not False:
        return False
    if s.capacity != 2:
        return False
    # Clearing an empty set is fine, and the room is usable again.
    s.clear()
    return (
        s.add(10) is True
        and s.add(30) is True
        and s.add(40) is False
        and s.snapshot() == [10, 30]
    )


def example_invalid_arguments_rejected():
    for bad_capacity in (0, -1, True, 2.5, "3"):
        try:
            BoundedSet(capacity=bad_capacity)
        except ValueError:
            pass
        else:
            return False
    s = BoundedSet(capacity=2)
    s.add(10)
    for bad_call in (
        lambda: s.add(-1),
        lambda: s.add(2**32),
        lambda: s.add(True),
        lambda: s.remove(1.5),
        lambda: s.contains("10"),
    ):
        try:
            bad_call()
        except ContractViolation:
            pass
        else:
            return False
    return s.snapshot() == [10] and s.size() == 1


def example_random_operations_match_set_oracle():
    capacity = 5
    s = BoundedSet(capacity=capacity)
    # Independent oracle: a plain Python set for membership and
    # size, plus a plain list tracking insertion order for the
    # snapshot, both written out here rather than imported from
    # the implementation. The set is the membership authority;
    # the list is checked to hold exactly the set's elements.
    oracle = set()
    order = []
    rng = random.Random(20261225)
    for _ in range(2_000):
        element = rng.randrange(0, 12)
        roll = rng.random()
        if roll < 0.50:
            expected = element not in oracle and len(oracle) < capacity
            if s.add(element) is not expected:
                return False
            if expected:
                oracle.add(element)
                order.append(element)
        elif roll < 0.75:
            expected = element in oracle
            if s.remove(element) is not expected:
                return False
            if expected:
                oracle.discard(element)
                order.remove(element)
        elif roll < 0.90:
            if s.contains(element) is not (element in oracle):
                return False
        elif roll < 0.95:
            if s.snapshot() != order or set(order) != oracle:
                return False
        else:
            s.clear()
            oracle.clear()
            order.clear()
        if s.snapshot() != order:
            return False
        if set(s.snapshot()) != oracle:
            return False
        if s.size() != len(oracle):
            return False
        if not 0 <= s.size() <= capacity:
            return False
    return True
