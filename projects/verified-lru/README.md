# verified-lru

A bounded least-recently-used cache whose eviction order is stated as proof-carrying contracts — runtime-checked today, machine proof pending hardware (see Status).

## The cache

The cache holds at most `capacity` entries, ordered least-recently-used first, most-recently-used last. That order is part of the observable state, because it decides what the next eviction removes. `get` and `put` promote their key to most-recently-used; `put` of a new key into a full cache evicts exactly the least-recently-used entry and returns its key, so eviction is reported, never silent. `peek` observes without promoting. Capacity must be at least 1. Keys are `u32`, values `u64`.

The representation is a list of entries searched linearly, rebuilt without the promoted or evicted key on each mutation, like verified-kvstore's entry list. Every operation is O(size). That is a deliberate contract decision, not an oversight: the property worth stating is the eviction order, and a hash map plus linked list would add representation invariants (bucket chains, link consistency) that say nothing about LRU. The price is speed, stated under Failure modes; the contract is what a faster representation would have to preserve.

## The contract, in plain English

`new(capacity)` requires `capacity > 0`. Eight clauses state what the operations guarantee, all over the observable entry list (least-recently-used first):

1. **Bounds and invariant:** `capacity > 0` is fixed at construction and never changes; `0 <= size <= capacity` always; keys are unique, so every key has exactly one value and one position in the order (`specs.well_formed`, the type's ghost invariant). A new cache is empty.
2. **A get hit promotes:** `get(key)` on a present key returns its stored value and moves the key to most-recently-used. Every other entry keeps its value and its relative order; size and capacity do not change. A get is a write to the order, not a pure read.
3. **A get miss changes nothing:** `get(key)` on an absent key returns `None` and the whole state, order included, is exactly as it was. A miss creates no entry and neither protects nor endangers any resident key.
4. **Put on an existing key updates and promotes:** the value is replaced, the key becomes most-recently-used, size is unchanged, and nothing is evicted, even when the cache is full (`put` returns `None`). Other entries keep their values and relative order.
5. **Put of a new key into a non-full cache** inserts it as most-recently-used, size grows by one, nothing is evicted (`put` returns `None`), and resident entries keep their values and relative order.
6. **Put of a new key into a full cache evicts exactly the least-recently-used entry,** inserts the new key as most-recently-used, and size stays at capacity. `put` returns the evicted key. The survivors keep their values and relative order; the evicted key is gone. Capacity 1 is the sharp case: every new key evicts the sole resident.
7. **`peek` and `keys` observe without mutating:** `peek(key)` returns the stored value or `None` and does not promote, so peeking at the least-recently-used key does not save it from eviction. `keys()` returns the resident keys least-recently-used first and changes nothing.
8. **Delete removes only its key:** `delete(key)` on a present key returns true, removes that entry, and the survivors keep their values and relative order; on an absent key it returns false and changes nothing.

Clauses 4–6 are the three branches of one spec function (`specs.after_put`, with `specs.evicted_on_put` for the return value), stated once so the program and the contract cannot drift into different eviction policies. Every function is `#[total]`: the loops (`find`, `without`, `keys`) are bounded by the entry count.

## Failure modes, stated plainly

- **O(size) operations.** Every get, put, and delete scans and rebuilds the entry list. At capacity 16 that is nothing; at capacity 1,000,000 it is the wrong data structure, and no clause here claims otherwise. A production LRU is a hash map plus a doubly linked list with O(1) operations; this contract is the specification such an implementation would have to meet, not a competitor to it.
- **Get mutates.** Because a hit promotes (clause 2), concurrent readers cannot share the cache without synchronisation, and the contract provides none. Callers who need read-only access use `peek`, accepting that peeking does not affect eviction (clause 7) — which is exactly the trade the two operations exist to expose.
- **Exact LRU is scan-sensitive.** A one-time sweep over many keys evicts genuinely hot entries, because recency is the only signal. Scan-resistant policies (LRU-K, TinyLFU admission, segmented LRU) are different contracts; this one deliberately does not claim them.
- **No TTL, weighting, or persistence.** Entries leave only by eviction or delete; a large value counts the same as a small one; nothing survives the process. Each would be a clause change, not a silent extension.
- **Eviction is reported, not prevented.** `put` returns the evicted key (clause 6) so the caller can write it back or log it, but the cache does not wait for permission: by the time the caller sees the key, the entry is gone.

## What the proof must show

- `without_key`'s frame and length lemmas (induction over the entry list): filtering out one key leaves every other key's lookup unchanged, removes the key itself, drops the length by one exactly when the key was present, and preserves uniqueness. Clauses 2, 4, and 8 read off these; the length half needs the uniqueness invariant, since without it the filter could remove several entries.
- `find` matches `lookup`: the scan returns an index carrying the key exactly when `lookup_in` is `Some`, and `Err` exactly when it is `None` (loop invariant: no match before the scan position). Every operation case-splits on this to reach its spec branch.
- `put`'s three branches are `after_put`'s three branches. The full branch is the core obligation: the head exists (full means size = capacity > 0), filtering the head key removes exactly the head (uniqueness: it occurs nowhere else), so the rebuild is the tail, and `evicted_on_put` returning the head key is clause 6's "exactly the least-recently-used entry". Capacity 1 needs no separate argument.
- Size bounds are the branch length facts plus `well_formed`; the miss and absent-delete returns precede any mutation, so clauses 3 and 8's unchanged halves hold by construction.

## Layout

- `lru.rattle` — `LruCache`, `new`, `get`, `put`, `peek`, `delete`, `keys`, `size`, `capacity`, and the `without`/`find` helpers, with their requires/ensures contracts.
- `specs/Lib.antt` — contract vocabulary: `entries`, `lookup`, `contains`, `size`, `capacity`, `keys`, `without_key` (the order-preserving filter), `after_get`, `after_put`, `evicted_on_put`, and the `well_formed` ghost invariant.
- `proofs/Lib.antt` — proof obligations per function and the shared entry-list lemmas, including which ones need induction rather than arithmetic tactics alone.

## Status

Written and reviewed against the Rattle guide (https://github.com/anthropics/rattle/blob/main/rattle/docs/GUIDE.md). **Not yet machine-checked:** building Rattle from source needs 32 GiB of memory and 4–6 hours on 12 cores, beyond the machine this was written on. Machine-checking is pending hardware, and no proof in this project is claimed checked.

The same contracts run today as runtime checks: `../../demos/lru.py` implements this cache under contractkit, and `../../demos/lru_broken.py` shows the checker catching a `get` that returns the value without promoting — FIFO eviction wearing LRU's name, caught on the first re-read, before any eviction happens. Runtime checking covers the executions tried; proof would cover all inputs. The demo is the bridge, not the destination.

## How the Python demo maps to the Rattle contracts

| Rattle clause (`lru.rattle` ensures) | Python mirror (`demos/lru.py`) |
| --- | --- |
| `requires { 0 < capacity }` on `new`; key/value ranges from `u32`/`u64` | `LruCache.__init__` raises `ValueError` unless capacity is an integer `>= 1`; `@requires` on get/put/peek/delete enforces key in `[0, 2^32)` and value in `[0, 2^64)` |
| 1. `specs.well_formed` + capacity fixed | `@ensures` calling `_invariant` (positive capacity, size within capacity, unique keys, ranges) plus capacity-unchanged conjuncts on get/put/delete |
| 2–3. `result == specs.lookup`, entries `== specs.after_get` | `@ensures` on `get`: result equals `_lookup` of the old entries and the new entries equal `_after_get(old, key)` exactly, order included; size unchanged |
| 4–6. entries `== specs.after_put`, result `== specs.evicted_on_put` | `@ensures` on `put`: `(entries, result)` equals `_after_put(old, capacity, key, value)` exactly, so the evicted key, survivor order, and size are all pinned in one clause |
| 7. `peek == specs.lookup`, `keys == specs.keys`, `&self` | `@ensures` on `peek`/`keys`: result equals the lookup / key list and the full entry state is unchanged |
| 8. delete true/false clauses over `specs.without_key` | `@ensures` on `delete`: result is true iff the key was present, and the new entries equal `_without(old, key)` |
| `size`/`capacity` | `size()` with `@ensures` tying the result to the entry count and bounds; `capacity` property |

The demo registers 13 contracts (8 ensures clauses plus 5 requires preconditions) and passes all 9 of its contract examples, including a re-read protecting an entry from eviction, a miss and a peek both leaving the order untouched, capacity-1 eviction, and 2,000 seeded random operations checked against a `collections.OrderedDict` oracle after every operation. The pytest suite (`../../tests/test_lru.py`) additionally runs 12,500 seeded random operations across capacities 1, 2, 3, 7, and 16 against the OrderedDict oracle: 1,875 get hits, 3,730 get misses, 1,737 puts on existing keys, 3,095 evictions, 1,228 peeks, and 606 deletes, result and full LRU-to-MRU order checked after every operation with the contract clauses running on every call.

## Run the runtime check today

```bash
python -m contractkit check demos/lru.py          # the LRU contract, holding
python -m contractkit check demos/lru_broken.py   # the same contract, catching a bug
```
