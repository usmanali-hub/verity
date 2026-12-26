# verified-stack

A bounded stack whose LIFO order and overflow policy are stated as proof-carrying contracts — runtime-checked today, machine proof pending hardware (see Status).

## The stack

The stack holds at most `capacity` values, bottom to top. Duplicates are separate frames, so size counts frames, not distinct values — the deliberate opposite of verified-set, where size is the distinct count. `push` returns whether the value landed. Pushing onto a full stack is rejected and changes nothing: no frame is overwritten, evicted from the bottom, or dropped to make room, because that is ring-buffer behaviour and this is a stack (verified-ringbuf is the project where the ring is the contract). `pop` and `peek` return `None` on an empty stack instead of inventing a value. Capacity must be at least 1. Values are `u32`.

The representation is a list of frames, bottom first, appended at the end on push and rebuilt without the last frame on pop, like verified-set's element list. Push, peek, and the flags are O(1); pop's rebuild, snapshot, and clear are O(size). That is a deliberate contract decision, not an oversight: the properties worth stating are LIFO order and the overflow policy, and resting pop on a primitive whose contract is not stated here would make the clauses depend on a trusted operation. The price is pop speed, stated under Failure modes; the contract is what a faster representation would have to preserve.

## The contract, in plain English

`new(capacity)` requires `capacity > 0`. Eight clauses state what the operations guarantee, all over the observable frame list (bottom to top):

1. **Bounds and invariant:** `capacity > 0` is fixed at construction and never changes; `0 <= size <= capacity` always (`specs.well_formed`, the type's ghost invariant). A new stack is empty.
2. **Push succeeds exactly when there is room:** `push(value)` on a non-full stack returns true, size grows by one, value becomes the new top, and every frame below keeps its place.
3. **Overflow is rejected:** `push(value)` on a full stack returns false and the whole state is exactly as it was. No frame is overwritten or evicted and the rejected value is not on the stack. Capacity 1 is the sharp case: the sole frame simply stays, and only a pop or clear frees the slot.
4. **Pop is LIFO:** `pop()` on a non-empty stack returns the top — the most recent successful push not yet popped — size drops by one, and the frames below keep their order. Pushing a value and immediately popping returns that value with the stack restored exactly.
5. **Underflow is reported, not invented:** `pop()` on an empty stack returns `None` and changes nothing. Repeated underflow never drives size below zero.
6. **Peek observes the top:** `peek()` returns the top value, or `None` when empty, and asking changes nothing — the value peek returns is the value the next pop would return.
7. **Snapshot, size, and flags report exactly:** `snapshot()` is the frames bottom to top, its length is size, `is_empty` is true exactly when size is 0, `is_full` exactly when size is capacity, and none of them mutates anything.
8. **Clear empties:** `clear()` leaves size 0 and an empty snapshot, capacity unchanged, and the freed room is usable by later pushes.

Clauses 2–3 are the two branches of one spec function (`specs.after_push`, with `specs.pushed_on_push` for the return value), and clauses 4–5 are the two branches of `specs.after_pop` with `specs.popped_on_pop`, stated once so the program and the contract cannot drift into different overflow or underflow policies. A false return from `push` therefore means one thing only — the stack was full — and clause 3 states the state is unchanged, which is what lets a caller pop one frame and retry safely. Every function is `#[total]`: the loops (`snapshot`, `without_top`) are bounded by the frame count.

## Failure modes, stated plainly

- **Reject-on-overflow pushes backpressure onto the caller.** A caller that ignores the false return loses the value it tried to push — by its own choice, in the open, not by the stack silently overwriting the top or evicting the bottom. A caller who wants overwrite-oldest wants a ring buffer, which is a different contract (verified-ringbuf); a caller who wants growth wants an unbounded stack. This one deliberately claims neither.
- **Pop rebuilds the frame list.** Pop, snapshot, and clear are O(size) in this representation. At capacity 16 that is nothing; at capacity 1,000,000 a production stack pops in O(1) by moving a top index, and no clause here claims otherwise. This contract is the specification such an implementation would have to meet, not a competitor to it.
- **Capacity is fixed.** There is no growth and no shrink; a caller that outgrows the capacity must build a bigger stack and drain into it. Zero capacity is rejected at construction rather than being a stack that rejects every push.
- **Bottom-to-top snapshot order is observable.** Snapshot order is specified exactly (clause 7), so callers can come to depend on it even where only the top mattered, and a faster representation would have to preserve it or renegotiate the contract. That is the honest cost of making the overflow-changes-nothing clause checkable frame by frame.
- **No random access, no persistence.** Frames below the top cannot be read or changed except through snapshot; nothing survives the process. Each would be a clause change, not a silent extension.

## What the proof must show

- `prefix`'s length and frame lemmas (induction over the count): a prefix is never longer than its list, its length is the count when the count fits, and frame `i` of a prefix is frame `i` of the whole list. Clause 4's "frames below keep their order" and pop's size drop read off these.
- `top_of` over an append: the top of `frames ++ [value]` is `value`, and `after_pop` of that list is `frames` again — the push-then-pop round trip. Because the list is bottom-first, both halves walk the whole list (the `top_go` scan, the `prefix` count); neither is definitional, and both are stated as shared lemmas rather than smuggled into push and pop.
- `top_of` is `None` exactly on the empty list. Clauses 5 and 6 read off this, and since `popped_on_pop` is defined as `top_of`, peek and pop agreeing is definitional once `None` is pinned to emptiness.
- Push's two branches are `after_push`'s two branches. The overflow branch returns before any mutation, so clause 3 holds by construction once the length test has routed the call; the append branch's size bound is the branch fact plus `well_formed`. Capacity 1 needs no separate argument.

## Layout

- `stack.rattle` — `BoundedStack`, `new`, `push`, `pop`, `peek`, `snapshot`, `size`, `capacity`, `is_empty`, `is_full`, `clear`, and the `without_top` helper, with their requires/ensures contracts.
- `specs/Lib.antt` — contract vocabulary: `items`, `size`, `capacity`, `item_at`, `prefix`, `top_of`/`top`, `after_push`, `pushed_on_push`, `after_pop`, `popped_on_pop`, and the `well_formed` ghost invariant.
- `proofs/Lib.antt` — proof obligations per function and the shared frame-list lemmas, including which ones need induction rather than arithmetic tactics alone.

## Status

Written and reviewed against the Rattle guide (https://github.com/anthropics/rattle/blob/main/rattle/docs/GUIDE.md). **Not yet machine-checked:** building Rattle from source needs 32 GiB of memory and 4–6 hours on 12 cores, beyond the machine this was written on. Machine-checking is pending hardware, and no proof in this project is claimed checked.

The same contracts run today as runtime checks: `../../demos/bounded_stack.py` implements this stack under contractkit, and `../../demos/bounded_stack_broken.py` shows the checker catching a `pop` that takes the bottom frame — a queue wearing a stack's name, caught on the first pop of a stack holding more than one frame, before any later peek would notice the wrong unwind order. Runtime checking covers the executions tried; proof would cover all inputs. The demo is the bridge, not the destination.

## How the Python demo maps to the Rattle contracts

| Rattle clause (`stack.rattle` ensures) | Python mirror (`demos/bounded_stack.py`) |
| --- | --- |
| `requires { 0 < capacity }` on `new`; value range from `u32` | `BoundedStack.__init__` raises `ValueError` unless capacity is an integer `>= 1`; `@requires` on push enforces value in `[0, 2^32)` |
| 1. `specs.well_formed` + capacity fixed | `@ensures` calling `_invariant` (positive capacity, size within capacity, value ranges) plus capacity-unchanged conjuncts on push/pop/clear |
| 2–3. items `== specs.after_push`, result `== specs.pushed_on_push` | `@ensures` on `push`: `(items, result)` equals `_after_push(old, capacity, value)` exactly, so the landed flag and the no-overwrite rejection are pinned in one clause |
| 4–5. items `== specs.after_pop`, result `== specs.popped_on_pop` | `@ensures` on `pop`: `(items, result)` equals `_after_pop(old)` exactly, so LIFO removal and underflow `None` are pinned in one clause |
| 6. `peek == specs.top`, `&self` | `@ensures` on `peek`: result is the old top (or `None`) and the full frame state is unchanged |
| 7. `snapshot == specs.items`, `size == specs.size`, flags | `@ensures` on `snapshot`/`size`/`is_empty`/`is_full`: results equal the frame list / its length / the exact emptiness and fullness tests, state unchanged |
| 8. clear: items `== []`, capacity unchanged | `@ensures` on `clear`: items empty, capacity equal to the old capacity, invariant holds |

The demo registers 11 contracts (10 ensures clauses plus 1 requires precondition) and passes all 9 of its contract examples, including overflow rejected with top and bottom frames intact, repeated underflow returning `None` with size never below zero, capacity-1 edges, duplicates counted as separate frames, and 2,000 seeded random operations checked against a plain Python list oracle after every operation. The pytest suite (`../../tests/test_bounded_stack.py`) additionally runs 12,500 seeded random operations across capacities 1, 2, 3, 7, and 16 against the list oracle: 4,005 landed pushes, 1,556 overflow rejections, 2,733 pops, 1,061 underflow pops, 1,280 peeks, and 635 clears, result, snapshot order, size, and flags checked after every operation with the contract clauses running on every call.

## Run the runtime check today

```bash
python -m contractkit check demos/bounded_stack.py          # the bounded stack contract, holding
python -m contractkit check demos/bounded_stack_broken.py   # the same contract, catching a bug
```
