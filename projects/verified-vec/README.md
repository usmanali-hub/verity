# verified-vec

Bounds-safe vector access and sorted insert, with contracts proved instead of checked at run time.

## The contract, in plain English

- `at(v, index)` returns the element at `index`. Whoever calls it must prove the index is in range first. Because the proof exists, the read itself needs no bounds check and cannot read out of bounds.
- `get(v, index)` needs no proof from the caller. In range it returns the element; out of range it returns `None`. Both outcomes are stated in its contract.
- `insert_sorted(v, value)` takes a sorted vector and returns it still sorted, with `value` added exactly once and every other element preserved. Nothing is dropped, duplicated, or reordered.

## What the proof must show

- For `at`: given the in-range fact, the pointer read lands inside the buffer and returns the element the spec names (`specs.IsAt`). Memory reasoning comes from the borrow checker; the remaining goal matches the result to the spec.
- For `get`: the proof splits on the branch, like the Rattle guide's `max` proof. The in-bounds branch fact discharges `at`'s precondition.
- For `insert_sorted`: a loop invariant (the scanned prefix stays sorted, its elements are all ≤ `value`, and the element multiset does not change during the scan), a termination measure (`v.len() - i` decreases), and the splice argument (neighbors bound `value` on both sides, so the result is sorted; the count equation is arithmetic).

## Layout

- `src/lib.rt` — the code and its contracts. `at` is copied from the Rattle root README; the rest follows the guide's style.
- `specs/Lib.antt` — the contract vocabulary (`is_sorted_insert`).
- `proofs/Lib.antt` — the proof obligations in the guide's `needs`-record shape, with how each is discharged.

## Status

Written and reviewed against the Rattle guide (https://github.com/anthropics/rattle/blob/main/rattle/docs/GUIDE.md). Not yet machine-checked: building Rattle from source needs 32 GiB of memory and 4–6 hours on 12 cores, beyond the machine this was written on. Machine-checking is pending hardware. The same contracts run today as runtime checks in this repo's contractkit demos — runtime checking samples executions; it is not proof.
