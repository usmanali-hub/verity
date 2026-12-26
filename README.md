# verity

Verity: projects in Rattle, Anthropic's proof-carrying language.

Rattle is a Rust-like language where functions carry `requires`/`ensures` contracts that are proved in the AnTT proof assistant, with proofs carried down to the executable's bytes. Anthropic released it as a research preview on 2026-12-17, built for a world where LLMs write most code. verity is a flagship collection of projects written in that style: real programs whose important properties are stated as contracts — to be proved in the Rattle sense once machine-checking hardware allows (see Status), not merely sampled by tests.

## Projects

| Project | Contract in one line |
| --- | --- |
| [verified-ledger](projects/verified-ledger/) | Transfers conserve total money; no balance goes negative; failed transfers change nothing. |
| [verified-vec](projects/verified-vec/) | Index access is in range by proof; sorted insert keeps the vector sorted and preserves every element. |
| [verified-parser](projects/verified-parser/) | Parse after print returns the same expression; the parser always terminates; bad input errors, never misparses. |
| [verified-kvstore](projects/verified-kvstore/) | Get after put returns the stored value; put and delete touch only their own key; size never exceeds capacity; failed operations change nothing. |
| [verified-scheduler](projects/verified-scheduler/) | 7 ensures clauses (plus validity preconditions): no two scheduled tasks overlap; every scheduled task meets its deadline and the horizon; unschedulable tasks are reported, never dropped; lower-priority tasks never displace higher ones; the schedule is deterministic. Runtime-checked today; Rattle proof not yet machine-checked (32 GiB hardware pending). |
| [verified-tokenizer](projects/verified-tokenizer/) | 6 ensures clauses: decode(encode(s)) == s for all valid input; encode is deterministic (the canonical tokenization); every emitted token id is within vocabulary range; decode rejects out-of-range ids (and invalid UTF-8) with an error, never guesses; empty input encodes to empty; encode terminates on all inputs. Runtime-checked today; Rattle proof not yet machine-checked (32 GiB hardware pending). |
| [verified-ringbuf](projects/verified-ringbuf/) | 7 clauses: 0 <= size <= capacity with the ring invariant; FIFO contents (push appends, pop returns the oldest); push succeeds exactly when not full; push on full is rejected and changes nothing (no overwrite); pop on empty returns None and changes nothing; peek/snapshot observe without mutating; wraparound is transparent. Runtime-checked today; Rattle proof not yet machine-checked (32 GiB hardware pending). |
| [verified-rate-limiter](projects/verified-rate-limiter/) | 8 clauses: capacity > 0 and refill rate >= 0 fixed, 0 <= tokens <= capacity always, starts full; refill is exact and capped at capacity (excess discarded, not banked) and monotonic in time; time never goes backwards (precondition, not clamped); try_acquire(n) succeeds iff tokens >= n and then tokens drop by exactly n, a failed acquire changes nothing, n > capacity can never succeed, acquire(0) always succeeds; available(now) observes without mutating. All-integer arithmetic so every clause is exact. Runtime-checked today; Rattle proof not yet machine-checked (32 GiB hardware pending). |
| [verified-lru](projects/verified-lru/) | 8 clauses: capacity > 0 fixed, 0 <= size <= capacity, keys unique; a get hit returns the value and promotes the key to most-recently-used, a get miss returns None and changes nothing (order included); put on an existing key updates and promotes with no eviction even when full; put of a new key into a full cache evicts exactly the least-recently-used entry, returns its key, and survivors keep values and relative order; peek/keys observe without promoting; delete removes only its key. Runtime-checked today; Rattle proof not yet machine-checked (32 GiB hardware pending). |
| [verified-set](projects/verified-set/) | 8 clauses: capacity > 0 fixed, 0 <= size <= capacity, elements distinct so size is the distinct count; add returns whether it inserted, a duplicate add is a no-op (size and snapshot order unchanged, even when full), and add of an absent element to a full set is rejected without eviction or overwrite; remove returns whether the element was present and removes only it; contains is true iff present; snapshot is exactly the present elements in insertion order; clear empties and frees the capacity. Runtime-checked today; Rattle proof not yet machine-checked (32 GiB hardware pending). |
| [verified-stack](projects/verified-stack/) | 8 clauses: capacity > 0 fixed, 0 <= size <= capacity, duplicates are separate frames so size counts frames; push succeeds exactly when not full and then the value is the new top with every frame below unmoved, push on full is rejected and changes nothing (no overwrite, no bottom eviction); pop returns the most recent push (LIFO) and drops size by one, pop on empty returns None and changes nothing; peek returns the top or None without mutating; snapshot is bottom to top and is_empty/is_full are exact; clear empties and frees the capacity. Runtime-checked today; Rattle proof not yet machine-checked (32 GiB hardware pending). |

Each project carries its Rattle program with `specs/` and `proofs/` beside it, and its README states the contract in plain English, what the proof must show, and its honest status.

## Status, stated plainly

The Rattle projects are written and reviewed against the Rattle guide (https://github.com/anthropics/rattle/blob/main/rattle/docs/GUIDE.md). They are **not yet machine-checked**: building Rattle from source needs 32 GiB of memory and 4–6 hours on 12 cores, beyond the machine this repo was written on. Machine-checking is pending hardware, and every project README says so. No proof in this repo is claimed checked when it was not.

## Companion tooling: contractkit

`contractkit/` runtime-checks the same contract style in Python today: `@requires` and `@ensures` decorators with `old()` value capture, plus a checker CLI that runs a module's `example_*` contract examples and reports them like a proof-obligation list. Runtime checking covers the executions tried; it is not proof. It exists so the contracts in this repo are enforced on real runs while the proof hardware is pending.

```bash
python -m contractkit check demos/ledger.py          # the ledger contract, holding
python -m contractkit check demos/ledger_broken.py   # the same contract, catching a bug
python -m contractkit check demos/kvstore.py         # the kvstore contract, holding
python -m contractkit check demos/kvstore_broken.py  # the same contract, catching a bug
python -m contractkit check demos/scheduler.py       # the scheduler contract, holding
python -m contractkit check demos/scheduler_broken.py  # the same contract, catching a bug
python -m contractkit check demos/tokenizer.py       # the tokenizer contract, holding
python -m contractkit check demos/tokenizer_broken.py  # the same contract, catching a bug
python -m contractkit check demos/ringbuf.py          # the ring buffer contract, holding
python -m contractkit check demos/ringbuf_broken.py   # the same contract, catching a bug
python -m contractkit check demos/rate_limiter.py          # the rate limiter contract, holding
python -m contractkit check demos/rate_limiter_broken.py   # the same contract, catching a bug
python -m contractkit check demos/lru.py          # the LRU contract, holding
python -m contractkit check demos/lru_broken.py   # the same contract, catching a bug
python -m contractkit check demos/bounded_set.py          # the bounded set contract, holding
python -m contractkit check demos/bounded_set_broken.py   # the same contract, catching a bug
python -m contractkit check demos/bounded_stack.py          # the bounded stack contract, holding
python -m contractkit check demos/bounded_stack_broken.py   # the same contract, catching a bug
```

Real output from the broken demo (a transfer that credits without debiting — money from nothing):

```
contractkit check: demos/ledger_broken.py

Contracts registered (2):
  BrokenLedger.transfer: ensures lambda self, source, dest, cents, old: _total(self.accounts)
  BrokenLedger.transfer: requires lambda self, source, dest, cents: cents > 0

Contract examples (1):
  FAIL  example_transfer_conserves_total
        contract violation in BrokenLedger.transfer: ensures clause failed
          clause: lambda self, source, dest, cents, old: _total(self.accounts)
          values: source=1, dest=2, cents=2525, result=None, old={source=1, dest=2, cents=2525}

Verdict: FAIL — 1 of 1 examples failed
Note: runtime checking covers the executions tried, not all inputs. This is not a proof.
```

The good ledger passes all 5 of its contract examples, including 50 transfers across 5 accounts staying balanced and failed transfers changing nothing. The kvstore passes all 7 of its examples, including 300 mixed put/get/delete operations checked against a plain dict and a full store rejecting new keys while still allowing overwrites; its broken variant (a `put` that replaces the whole mapping and drops every other key) fails on the isolation clause. The scheduler passes all 8 of its examples, including 200 seeded random task sets satisfying all 7 ensures clauses and lower-priority additions never moving a higher-priority task's start; its broken variant (a scheduler that starts every task at time 0) fails on the no-overlap clause, and the test suite checks 300 randomized small task sets against a brute-force subset-enumeration oracle. The tokenizer passes all 9 of its examples, including roundtrip on mixed ASCII/Unicode text, decode rejecting out-of-range and invalid-UTF-8 ids, and 200 seeded random byte strings roundtripping with every id in range; its broken variant (a decode that drops the last byte) fails on the roundtrip clause, the test suite checks 300 seeded random byte strings plus an independent single-occurrence-merge oracle, and the default tokenizer's 96 learned merges compress an out-of-corpus English sample to 122 tokens for 244 bytes (0.50). The ring buffer passes all 9 of its examples, including 2,000 seeded random operations at capacity 7 checked against a `collections.deque` oracle after every operation and push-on-full rejection leaving the contents untouched; its broken variant (an off-by-one wraparound modulus, `capacity - 1` instead of `capacity`) fails on the FIFO contents clause, and the test suite runs 10,000 seeded random operations across capacities 1, 2, 3, 7, and 16 against the deque oracle. The rate limiter passes all 9 of its examples, including refill capped at capacity with the excess provably not banked, backwards time rejected with state unchanged, and 2,000 seeded random operations checked against an independent oracle model; its broken variant (an uncapped refill banking 204 tokens in a capacity-5 bucket) fails on the refill clause, and the test suite runs 12,500 seeded random operations across five (capacity, refill_rate) pairs against the oracle, including acquire sizes above capacity. The LRU cache passes all 9 of its examples, including a re-read protecting an entry from eviction, a miss and a peek both leaving the order untouched, and 2,000 seeded random operations checked against a `collections.OrderedDict` oracle after every operation; its broken variant (a `get` that returns the value without promoting, FIFO in disguise) fails on the get-promotion clause, and the test suite runs 12,500 seeded random operations across capacities 1, 2, 3, 7, and 16 against the OrderedDict oracle, including 3,095 evictions. The bounded set passes all 9 of its examples, including a duplicate add leaving size and snapshot order untouched, a full add rejected with both residents intact, and 2,000 seeded random operations checked against a plain Python `set` oracle after every operation; its broken variant (an `add` that evicts the oldest resident when full, cache behaviour wearing a set's name) fails on the add clause, and the test suite runs 12,500 seeded random operations across capacities 1, 2, 3, 7, and 16 against the set oracle, including 2,172 full rejections and 646 clears. The bounded stack passes all 9 of its examples, including overflow rejected with top and bottom frames intact, repeated underflow returning None with size never below zero, and 2,000 seeded random operations checked against a plain Python list oracle after every operation; its broken variant (a pop that takes the bottom frame, a queue wearing a stack's name) fails on the pop clause, and the test suite runs 12,500 seeded random operations across capacities 1, 2, 3, 7, and 16 against the list oracle, including 1,556 overflow rejections and 1,061 underflow pops. Tests: `pytest` — 127 passed.

## Quickstart

```bash
python -m pytest                                     # contractkit tests
python -m contractkit check demos/ledger.py          # runtime-check the ledger contract
python -m contractkit check demos/scheduler.py       # runtime-check the scheduler contract
python -m contractkit check demos/tokenizer.py       # runtime-check the tokenizer contract
python -m contractkit check demos/ringbuf.py         # runtime-check the ring buffer contract
python -m contractkit check demos/rate_limiter.py          # runtime-check the rate limiter contract
python -m contractkit check demos/lru.py          # runtime-check the LRU contract
python -m contractkit check demos/bounded_set.py          # runtime-check the bounded set contract
python -m contractkit check demos/bounded_stack.py        # runtime-check the bounded stack contract
```

Python 3.11+, standard library only; pytest is the sole dev dependency. The Rattle projects need the Rattle toolchain (see STUDY.md for build requirements).

## Reading guide

- `STUDY.md` — the working knowledge for writing these projects: how to write a contract, how a proof obligation is discharged, what is proved vs trusted, build requirements. Grounded in the Rattle repo, cited throughout.
- `projects/` — the Rattle projects, each with its own README.
- `contractkit/` — runtime contract checking in Rattle's style.
- `demos/` — the ledger, kvstore, scheduler, tokenizer, ring buffer, rate limiter, LRU cache, bounded set, and bounded stack contracts running today, each with the broken variant the checker catches.

## Roadmap

1. Build Rattle when hardware allows (32 GiB RAM); machine-check all eleven projects and publish the verdicts, including the axioms each proof uses.
2. Port the ledger demo's remaining cases to real Rattle proofs; grow verified-vec with a verified binary search.
3. Further verified projects: extend verified-scheduler with release times under a revised contract; grow verified-tokenizer with special tokens under a revised contract; add an overwrite-oldest verified-ringbuf variant under its own revised contract; extend verified-rate-limiter with a wait-time query (ticks until n tokens are available) under a revised contract; grow verified-lru with a scan-resistant admission policy under its own revised contract; extend verified-set with set algebra (union/intersection under the same capacity policy) under a revised contract; grow verified-stack with a swap/dup frame operation under its own revised contract.
4. Contract generation for LLM-written code: draft `requires`/`ensures` clauses from a function's intent, check them at runtime with contractkit, and promote the survivors to Rattle proofs.

Companion Rattle projects live in [rattlelab](https://github.com/usmanali-hub/rattlelab), the wider Rattle projects collection; verity is the flagship verified-code repo.
