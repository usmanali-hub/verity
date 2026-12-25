# verified-set

A bounded set whose distinctness and full-set policy are stated as proof-carrying contracts — runtime-checked today, machine proof pending hardware (see Status).

## The set

The set holds at most `capacity` distinct elements. Snapshot order is insertion order: the order of first successful add since the element was last removed or the set was cleared. That order is part of the observable state, so a duplicate add moving an element would be an observable change, not a detail. `add` returns whether it inserted. Adding an absent element to a full set is rejected and changes nothing — no resident is evicted or overwritten to make room, because that is cache behaviour and this is a set (verified-lru is the project where eviction is the contract). Capacity must be at least 1. Elements are `u32`.

The representation is a list of elements searched linearly, rebuilt without the removed element on `remove`, like verified-kvstore's entry list. Every operation is O(size). That is a deliberate contract decision, not an oversight: the properties worth stating are distinctness and the full-set policy, and a hash table would add representation invariants (bucket chains, hash quality) that say nothing about either. The price is speed, stated under Failure modes; the contract is what a faster representation would have to preserve.

## The contract, in plain English

`new(capacity)` requires `capacity > 0`. Eight clauses state what the operations guarantee, all over the observable element list (insertion order):

1. **Bounds and invariant:** `capacity > 0` is fixed at construction and never changes; `0 <= size <= capacity` always; elements are distinct, so size is exactly the number of distinct present elements (`specs.well_formed`, the type's ghost invariant). A new set is empty.
2. **Add inserts an absent element when there is room:** `add(element)` returns true, size grows by one, the element becomes present (appended at the end of the snapshot order), and every other element stays present in its previous relative order.
3. **Add of an existing element is a no-op:** `add(element)` returns false and the whole state, snapshot order included, is exactly as it was. Size does not grow, the element does not move, and this holds even when the set is full.
4. **Add of an absent element to a full set is rejected without eviction:** `add(element)` returns false and the whole state is exactly as it was. No resident element is evicted, overwritten, or moved to make room, and the new element stays absent. Capacity 1 is the sharp case: the sole resident simply stays, and only a remove or clear frees the slot.
5. **Remove returns whether the element was present:** `remove(element)` on a present element returns true, removes only that element, size drops by one, and the survivors keep their relative order; on an absent element it returns false and changes nothing. Re-adding a removed element appends it at the end: its insertion order starts over.
6. **Contains is exact and observes without mutating:** `contains(element)` is true if and only if the element is present — added and not since removed or cleared — and asking changes nothing.
7. **Snapshot and size report exactly the present elements:** `snapshot()` returns the present elements in insertion order, with no duplicates and none missing, its length is size, and neither `snapshot()` nor `size()` mutates anything.
8. **Clear empties:** `clear()` leaves size 0 and an empty snapshot, every element absent, capacity unchanged, and the freed room is usable by later adds.

Clauses 2–4 are the three branches of one spec function (`specs.after_add`, with `specs.inserted_on_add` for the return value), stated once so the program and the contract cannot drift into different full-set policies. A false return from `add` therefore means one of two things — already present, or full — and clauses 3 and 4 state that the state is unchanged in both, which is what lets a caller tell them apart afterwards with `contains`. Every function is `#[total]`: the loops (`find`, `without`, `snapshot`) are bounded by the element count.

## Failure modes, stated plainly

- **O(size) operations.** Every add, remove, and contains scans the element list. At capacity 16 that is nothing; at capacity 1,000,000 it is the wrong data structure, and no clause here claims otherwise. A production set is a hash table with expected O(1) operations; this contract is the specification such an implementation would have to meet, not a competitor to it.
- **Reject-on-full pushes backpressure onto the caller.** A caller that ignores the false return loses the element it tried to add — by its own choice, in the open, not by the set silently evicting something older. A caller who wants eviction wants a cache, which is a different contract (verified-lru); a caller who wants growth wants an unbounded set. This one deliberately claims neither.
- **Capacity is fixed.** There is no growth and no shrink; a caller that outgrows the capacity must build a bigger set and drain into it. Zero capacity is rejected at construction rather than being a set that rejects every add.
- **Insertion order is observable.** Snapshot order is specified exactly (clause 7), so callers can come to depend on it even where membership was all they needed, and a faster representation would have to preserve it or renegotiate the contract. That is the honest cost of making duplicate-add-no-move (clause 3) checkable.
- **No set algebra, no persistence.** Union, intersection, and difference are not provided; nothing survives the process. Each would be a clause change, not a silent extension.

## What the proof must show

- `without_element`'s frame and length lemmas (induction over the element list): filtering out one element leaves every other element's membership unchanged, removes the element itself, drops the length by one exactly when the element was present, and preserves distinctness. Clause 5 reads off these; the length half needs the distinctness invariant, since without it the filter could remove several copies.
- `find` matches `contains`: the scan returns an index carrying the element exactly when `contains_in` is true, and `Err` exactly when it is false (loop invariant: no match before the scan position). `add`, `remove`, and `contains` all case-split on this to reach their spec branches.
- `add`'s three branches are `after_add`'s three branches. The duplicate and full branches both return before any mutation, so clauses 3 and 4 hold by construction once `find` has routed the call; the insert branch's append is `after_add`'s middle branch unfolded, and distinctness there rests on the `find` Err branch giving the element's absence. Capacity 1 needs no separate argument.
- Size bounds are the branch length facts plus `well_formed`; `clear`'s goals are the empty list and the untouched capacity.

## Layout

- `set.rattle` — `BoundedSet`, `new`, `add`, `remove`, `contains`, `snapshot`, `size`, `capacity`, `clear`, and the `without`/`find` helpers, with their requires/ensures contracts.
- `specs/Lib.antt` — contract vocabulary: `elements`, `contains`, `size`, `capacity`, `element_at`, `without_element` (the order-preserving filter), `after_add`, `inserted_on_add`, and the `well_formed` ghost invariant.
- `proofs/Lib.antt` — proof obligations per function and the shared element-list lemmas, including which ones need induction rather than arithmetic tactics alone.

## Status

Written and reviewed against the Rattle guide (https://github.com/anthropics/rattle/blob/main/rattle/docs/GUIDE.md). **Not yet machine-checked:** building Rattle from source needs 32 GiB of memory and 4–6 hours on 12 cores, beyond the machine this was written on. Machine-checking is pending hardware, and no proof in this project is claimed checked.

The same contracts run today as runtime checks: `../../demos/bounded_set.py` implements this set under contractkit, and `../../demos/bounded_set_broken.py` shows the checker catching an `add` that evicts the oldest resident when full — cache behaviour wearing a set's name, caught on the first full add, before any later `contains` would notice the loss. Runtime checking covers the executions tried; proof would cover all inputs. The demo is the bridge, not the destination.

## How the Python demo maps to the Rattle contracts

| Rattle clause (`set.rattle` ensures) | Python mirror (`demos/bounded_set.py`) |
| --- | --- |
| `requires { 0 < capacity }` on `new`; element range from `u32` | `BoundedSet.__init__` raises `ValueError` unless capacity is an integer `>= 1`; `@requires` on add/remove/contains enforces element in `[0, 2^32)` |
| 1. `specs.well_formed` + capacity fixed | `@ensures` calling `_invariant` (positive capacity, size within capacity, distinct elements, ranges) plus capacity-unchanged conjuncts on add/remove/clear |
| 2–4. elements `== specs.after_add`, result `== specs.inserted_on_add` | `@ensures` on `add`: `(elements, result)` equals `_after_add(old, capacity, element)` exactly, so the inserted flag, the no-op duplicate, and the no-eviction rejection are all pinned in one clause |
| 5. remove true/false clauses over `specs.without_element` | `@ensures` on `remove`: result is true iff the element was present, and the new elements equal `_without(old, element)` |
| 6. `contains == specs.contains`, `&self` | `@ensures` on `contains`: result is true iff the element was in the old elements and the full element state is unchanged |
| 7. `snapshot == specs.elements`, `size == specs.size` | `@ensures` on `snapshot`/`size`: result equals the element list (duplicate-free) / its length and distinct count, state unchanged |
| 8. clear: elements `== []`, capacity unchanged | `@ensures` on `clear`: elements empty, capacity equal to the old capacity, invariant holds |

The demo registers 10 contracts (7 ensures clauses plus 3 requires preconditions) and passes all 9 of its contract examples, including a duplicate add leaving size and snapshot order untouched, a full add rejected with both residents intact, capacity-1 edges, clear freeing the capacity, and 2,000 seeded random operations checked against a plain Python `set` oracle (plus an insertion-order list for the snapshot) after every operation. The pytest suite (`../../tests/test_bounded_set.py`) additionally runs 12,500 seeded random operations across capacities 1, 2, 3, 7, and 16 against the set oracle: 2,671 inserts, 1,350 duplicate adds, 2,172 full rejections, 692 removes of present elements, 2,454 removes of absent elements, and 646 clears, result, snapshot order, membership, and size checked after every operation with the contract clauses running on every call.

## Run the runtime check today

```bash
python -m contractkit check demos/bounded_set.py          # the bounded set contract, holding
python -m contractkit check demos/bounded_set_broken.py   # the same contract, catching a bug
```
