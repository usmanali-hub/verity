# verified-kvstore

A bounded key-value store where the isolation rules are proved, not tested.

## The contract, in plain English

- **Get after put:** if the last write to a key stored `v`, and nothing deleted the key since, `get` returns `v`. Stated directly: `get` returns exactly what the spec's `lookup` says is stored, for every key.
- **Overwrite isolation:** `put` changes only its own key. Every other key keeps exactly the value (or absence) it had before the call — for all other keys, not the ones a test happened to check.
- **Delete is final and isolated:** after `delete(k)`, `get(k)` returns `None`, and every other key is unchanged. Deleting a key that is not there reports `false` and changes nothing.
- **Bounded size:** the store holds at most `capacity` entries, ever. A `put` of a new key into a full store fails with `Full` and changes nothing; overwriting an existing key always succeeds, full or not.
- **Failed operations change nothing:** every error return leaves the store exactly as it was.
- **Unique keys:** the store never holds two entries for one key (the `distinct_keys` ghost invariant), so `get` always has exactly one value to return.

## What the proof must show

- `find` returns an in-range index whose entry has the key, or proves no entry does (loop invariant: no match before the scan position; measure: entries remaining). This discharges every `at` call, the verified-vec pattern.
- `get` matches `lookup`: the Ok arm needs the scan invariant carried through — no earlier entry matches the key, so the entry found is `lookup`'s first match. That is a list induction, not pure arithmetic.
- `put`'s frame clause — every other key's lookup unchanged — is the project's core obligation: `lookup` must be shown insensitive to a point update (overwrite) or an append (insert) at a different key, using key uniqueness.
- `delete`'s `swap_remove` moves the last entry into the freed slot; the proof must show lookups for other keys are insensitive to entry order under uniqueness. This is the obligation most likely to need a handwritten lemma.
- Size bounds are arithmetic over the entry count plus the capacity branch fact; the `Full` return precedes any mutation, so failure atomicity holds by construction.

## Layout

- `src/lib.rt` — `Store`, `get`, `put`, `delete`, `size`, `find`, with contracts. Keys are `u32`, values `u64`; entries live in a `Vec` searched linearly, like verified-ledger's account list.
- `specs/Lib.antt` — `lookup`, `contains`, `size`, `capacity`, `distinct_keys` vocabulary.
- `proofs/Lib.antt` — proof obligations per function and how each is discharged, including which ones need induction or a lemma rather than arithmetic tactics alone.

## Status

Written and reviewed against the Rattle guide (https://github.com/anthropics/rattle/blob/main/rattle/docs/GUIDE.md). Not yet machine-checked: building Rattle from source needs 32 GiB of memory and 4–6 hours on 12 cores, beyond the machine this was written on. Machine-checking is pending hardware.

The same contracts run today as runtime checks: `../../demos/kvstore.py` implements this store under contractkit, and `../../demos/kvstore_broken.py` shows the checker catching a `put` that silently drops every other key. Runtime checking covers the executions tried; proof covers all inputs. The demo is the bridge, not the destination.

## Run the runtime check today

```bash
python -m contractkit check demos/kvstore.py          # the store contract, holding
python -m contractkit check demos/kvstore_broken.py   # the same contract, catching a bug
```
