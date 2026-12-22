# verified-ringbuf

A fixed-capacity ring buffer whose guarantees are stated as proof-carrying contracts — runtime-checked today, machine proof pending hardware (see Status).

## The buffer

The buffer is a ring of `capacity` slots with a head (the oldest value), a tail (the next write position), and a count of values held. The observable contents are the `count` slots read from head, wrapping around the ring, in FIFO order. `push` writes at tail and advances it; `pop` reads and clears head and advances it; both wrap from the last slot back to slot 0. Capacity is fixed at construction and must be at least 1. Values are `u64`.

Semantics are **reject-on-full**: `push` into a full buffer returns an error (`Err(Full)` in Rattle, `False` in the Python mirror) and changes nothing. It never overwrites the oldest value and never silently drops anything. `pop` on an empty buffer returns `None` and changes nothing.

## The contract, in plain English

`new(capacity)` requires `capacity > 0`. Seven clauses state what the operations guarantee, all of them over the observable contents (`specs.contents`), never over raw slot positions:

1. **Bounds and invariant:** `0 <= size <= capacity` always, capacity never changes, head and tail stay in range with tail exactly `size` steps ahead of head around the ring, live slots hold values, and dead slots hold nothing (`specs.well_formed`, the type's ghost invariant).
2. **FIFO order:** the contents are a queue. `push` appends at the back (new contents are old contents with the value at the end); `pop` removes from the front (old contents are the returned value followed by the new contents). Oldest out first, always.
3. **Push succeeds exactly when not full:** a successful push grows the size by one, and push succeeds if and only if `size < capacity` before the call.
4. **Push on full is rejected and changes nothing:** the error return leaves the buffer exactly as it was — no overwrite of the oldest value, no other value moved, no state change at all.
5. **Pop on empty, pop on non-empty:** empty returns `None` and changes nothing; non-empty returns the oldest value, the contents lose exactly that value, and the size drops by one.
6. **Peek and snapshot observe without mutating:** `peek` is the oldest value (`None` when empty), `snapshot` is the contents in FIFO order, and neither changes any state.
7. **Wraparound transparency:** because clauses 2–5 are stated over the contents rather than slot indices, observable behaviour depends only on the operation sequence, never on where head sits in the ring or how many times it has wrapped. The representation-independence lemma this rests on is stated in `proofs/Lib.antt`.

Every function is `#[total]`: push, pop, and peek are a constant number of slot operations, and the two loops (`new`, `snapshot`) are bounded by capacity and size.

## Failure modes, stated plainly

- **Reject-on-full pushes backpressure onto the caller.** A caller that ignores the rejection loses the value it tried to push — by its own choice, in the open, not by the buffer silently overwriting something older. A caller who wants overwrite-oldest (a lossy history buffer, say) wants a different contract; this one deliberately does not claim it, because silent loss is exactly the bug class the frame clauses exist to catch.
- **Capacity is fixed.** There is no growth and no shrink; a caller that outgrows the capacity must build a bigger buffer and drain into it. Zero capacity is rejected at construction rather than being a buffer that rejects every push.
- **Scope limits:** values are `u64` only (no generic element type), the buffer is single-threaded (no concurrency or lock-free claim), and `snapshot` copies the contents, so it costs time and space linear in the size while push/pop/peek stay constant-time by construction.

## What the proof must show

- The ring geometry lemmas: `advance` (steps around the ring) stays in range, stepping from the end equals stepping from the start (`advance_next`), and distinct offsets below capacity land on distinct slots (`advance_distinct`, the cycle lemma — one full turn returns to the start, no shorter positive turn does). Distinctness is what makes live and dead slots disjoint, so writing the dead tail slot cannot touch a live value and clearing head cannot touch the remaining contents.
- `contents_append_at_tail`: writing `Some v` at the dead slot `count` steps from head makes the new contents the old contents with `v` appended — an induction on count generalizing head, following `contents_go`'s recursion. This is the core FIFO obligation for push.
- Push's full branch and pop's empty branch return before any mutation, so failure atomicity (clauses 4 and 5) holds by construction; the work is in the success branches restoring `well_formed` (tail re-expressed via `advance_next`, live/dead clauses shifted by one offset).
- `snapshot`'s loop invariant: after `offset` iterations the output holds the first `offset` contents values and the index is `advance head offset capacity`; the `None` match arm is unreachable because the invariant carries the live-slot fact to the match.
- Representation independence (clause 7): two well-formed buffers with equal capacity and contents behave identically, because no clause mentions a slot position.

## Layout

- `ringbuf.rattle` — `RingError`, `RingBuf`, `next_index`, `new`, `push`, `pop`, `peek`, `snapshot`, `size`, `capacity`, `is_empty`, and `is_full`, with their requires/ensures contracts.
- `specs/Lib.antt` — contract vocabulary: `next_index`, `advance`, `slot_at`, `value_at`, `contents`, `size`, `capacity`, `peek`, and the `well_formed` ghost invariant.
- `proofs/Lib.antt` — proof obligations per function and the shared geometry lemmas, including which ones need induction rather than arithmetic tactics alone.

## Status

Written and reviewed against the Rattle guide (https://github.com/anthropics/rattle/blob/main/rattle/docs/GUIDE.md). **Not yet machine-checked:** building Rattle from source needs 32 GiB of memory and 4–6 hours on 12 cores, beyond the machine this was written on. Machine-checking is pending hardware, and no proof in this project is claimed checked.

The same contracts run today as runtime checks: `../../demos/ringbuf.py` implements this buffer under contractkit, and `../../demos/ringbuf_broken.py` shows the checker catching an off-by-one wraparound modulus (`capacity - 1` instead of `capacity`) that writes a wrapped push into the wrong slot and leaves a hole at the true tail. Runtime checking covers the executions tried; proof would cover all inputs. The demo is the bridge, not the destination.

## How the Python demo maps to the Rattle contracts

| Rattle clause (`ringbuf.rattle` ensures) | Python mirror (`demos/ringbuf.py`) |
| --- | --- |
| `requires { 0 < capacity }` on `new` | `RingBuffer.__init__` raises `ValueError` unless capacity is an integer `>= 1` |
| values are `u64` by type | `@requires` on `push`: `_valid_value` (integer, not bool, `0 <= value <= 2**64 - 1`) |
| 1. `specs.well_formed` + size bound + capacity fixed | `@ensures` calling `_invariant` on push/pop/peek/snapshot, plus capacity-unchanged and `0 <= count <= capacity` conjuncts |
| 2–3. push Ok: contents append, size + 1, exactly when not full | `@ensures` on `push`: `result is True` iff old count `<` capacity, and `_contents` gains the value at the back |
| 4. push Err: full, `self.new == self.old` | `@ensures` on `push`: `result is False` iff old count `==` capacity, and the full representation state is unchanged |
| 5. pop None/Some clauses over `specs.contents` | `@ensures` on `pop`: `None` iff empty with state unchanged; otherwise the oldest value, contents lose exactly it, count − 1 |
| 6. `peek == specs.peek`, `snapshot == specs.contents` | `@ensures` on `peek`/`snapshot`: result equals the contents model and the full state is unchanged |
| 7. wraparound transparency | Every clause is stated against `_contents` (count slots from head, wrapping), so a wraparound bug is a contents mismatch; the broken demo's off-by-one modulus fails exactly there |
| `size`/`capacity`/`is_empty`/`is_full` | `__len__`/`capacity`/`is_empty`/`is_full` with `@ensures` tying each result to count and capacity |

The demo registers 13 contracts (12 ensures clauses plus the u64 value precondition) and passes all 9 of its contract examples, including 2,000 seeded random operations at capacity 7 checked against a `collections.deque` oracle after every operation, a 150-value wraparound stream at capacity 3, and push-on-full rejection leaving the contents untouched. The pytest suite (`../../tests/test_ringbuf.py`) additionally runs 10,000 seeded random operations across capacities 1, 2, 3, 7, and 16 against the deque oracle — result, snapshot, length bounds, empty/full flags, and peek checked after every operation, with the contract clauses running on every call — during which head wrapped around the ring 617 times.

## Run the runtime check today

```bash
python -m contractkit check demos/ringbuf.py          # the ring buffer contract, holding
python -m contractkit check demos/ringbuf_broken.py   # the same contract, catching a bug
```
