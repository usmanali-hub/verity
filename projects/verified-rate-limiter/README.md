# verified-rate-limiter

A token-bucket rate limiter whose guarantees are stated as proof-carrying contracts — runtime-checked today, machine proof pending hardware (see Status).

## The limiter

The bucket holds up to `capacity` tokens and refills at `refill_rate` tokens per time tick. It starts full, so the caller may burst up to `capacity` immediately. The caller supplies monotonic integer time and calls `refill(now)` before `try_acquire(n)`; the limiter reads no clock itself, `try_acquire` never refills on its own, and it never blocks — it returns `True` and spends exactly `n` tokens, or `False` and changes nothing. `available(now)` reports what `refill(now)` would store, without storing it. Capacity must be at least 1; a refill rate of 0 is allowed and means a fixed allowance that never refills.

Everything is integer arithmetic: capacity, tokens, refill rate, and time (a tick count in whatever unit the caller chooses — seconds, milliseconds, requests) are all integers. That is a deliberate contract decision, not a simplification. With integers, every clause below is an exact equality over naturals that an arithmetic tactic can discharge. A float refill (rate × elapsed seconds) would make "tokens decrease by exactly n" and the refill formula approximate statements about rounding, and would add float no-NaN obligations on top. The price is granularity, stated under Failure modes.

## The contract, in plain English

`new(capacity, refill_rate, now)` requires `capacity > 0`. Eight clauses state what the operations guarantee:

1. **Bounds and invariant:** `capacity > 0` and `refill_rate >= 0` are fixed at construction and never change; `0 <= tokens <= capacity` always (`specs.well_formed`, the type's ghost invariant). A new limiter starts full (`tokens == capacity`) with `last_refill == now`.
2. **Refill is exact and capped:** `refill(now)` sets `tokens = min(capacity, old_tokens + refill_rate * (now - old_last_refill))` and `last_refill = now`. Tokens never exceed capacity, and refill beyond capacity is discarded, not banked for later — after a long wait and a full spend, one more tick adds exactly `refill_rate` tokens, not the earlier surplus.
3. **Refill is monotonic in time:** refill never decreases tokens, refilling at the same time changes no tokens, and from the same state a later time never yields fewer tokens than an earlier time.
4. **Time never goes backwards:** `refill(now)` and `available(now)` require `now >= last_refill`. That is a precondition, not a clamp: clamping would silently hide a broken clock, while the precondition makes the caller state its monotonic-time assumption where the checker can see it. (In the Python mirror, violating it raises a contract violation and changes nothing; equal time is always fine.)
5. **Acquire succeeds exactly when affordable:** `try_acquire(n)`, for `n >= 0`, returns true if and only if `tokens >= n`, and then tokens decrease by exactly `n`. Capacity, refill rate, and `last_refill` do not change.
6. **A failed acquire changes nothing:** if `tokens < n`, `try_acquire` returns false and the whole state is exactly as it was, `last_refill` included. In particular `n > capacity` can never succeed, however long the caller waits, because `tokens <= capacity < n` always. Explicit refill is what makes this clause exact — a failed acquire does not even advance the refill clock.
7. **Acquiring zero always succeeds:** `try_acquire(0)` returns true (`0 <= tokens` always, so clause 5's success branch is the only reachable one) and changes nothing, even on an empty bucket. A negative `n` is a precondition violation (in Rattle it does not exist: `n` is a `usize`).
8. **`available(now)` observes without mutating:** it returns exactly what `refill(now)` would set tokens to, and changes no state. `available(last_refill) == tokens`.

Every function is `#[total]`: there are no loops, only a fixed number of arithmetic operations, and the one division (in the overflow-safe refill branch) is guarded by `refill_rate > 0`.

## Failure modes, stated plainly

- **Integer time granularity.** Refill lands in whole tokens at tick boundaries, so a coarse tick makes the limiter bursty: at 10 tokens per second-tick, nothing arrives for 999 ms and then 10 tokens arrive at once. A rate below one token per tick (say 2.5 tokens per second) cannot be written directly; scale the units instead — capacity and rate ×10 with time in deciseconds gives 25 tokens per 10 ticks, exact in integers, at the cost of the caller thinking in scaled tokens. There is no fractional carry: sub-tick accrual is the caller's unit choice, not hidden state.
- **Single-threaded, no fairness.** The contract says what one caller's sequence of calls guarantees. It does not queue, wait, or share fairly: if several callers compete for the same bucket, who gets tokens is the caller's problem, and a caller that retries in a tight loop can starve a polite one. There is no concurrency or lock-free claim.
- **The clock is the caller's.** The limiter reads no clock, which keeps it deterministic and provable, but the caller must supply a monotonic tick count. A wall clock that jumps backwards violates clause 4's precondition rather than being absorbed — by design, so the bug surfaces at the call site instead of silently minting or burning tokens.
- **Starts full, excess discarded.** A new limiter permits an immediate burst of `capacity`; a caller who wants a cold start acquires the capacity away first. And because refill past capacity is discarded (clause 2), idle time beyond filling the bucket earns nothing — that is what makes it a rate limiter rather than a savings account, but it surprises callers expecting credit for a long idle period.
- **Explicit refill can be forgotten.** `try_acquire` does not refill, so a caller who never calls `refill(now)` starves at zero tokens forever. The separation is deliberate (it makes clause 6 exact), and `available(now)` exists so the caller can see the would-be token count before committing.

## What the proof must show

- The refill branch equivalence: the program computes `min(capacity, tokens + refill_rate * elapsed)` without forming a product that can overflow `usize` — when `elapsed > room / refill_rate` (room = capacity − tokens) the bucket fills, and otherwise the product is at most `room`. The step relating the branch to the spec formula is the division lemma (`elapsed > room / rate` exactly when `rate * elapsed > room`, for `rate > 0`), stated in `proofs/Lib.antt`; it needs the division facts, not arithmetic tactics alone.
- `refilled_bounds` and `refilled_monotonic`: the spec formula stays within `[tokens, capacity]` and is non-decreasing in elapsed time — clauses 1–3 read off these, with `smaller` unfolded by cases.
- `try_acquire`'s two branches: the failure branch returns before any mutation, so failure atomicity (clause 6) holds by construction; the success branch subtracts exactly `n` with no truncation because `n <= tokens`. Clauses 6 and 7's corollaries (`n > capacity` never succeeds, `n == 0` always does) follow from the invariant and natural-number bounds, with no separate code paths.
- `available` and `refill` apply the same `refilled` function to the same elapsed time, so clause 8's "exactly what refill would store" is one function application, not two implementations that must be kept in agreement. No loops anywhere, so no loop invariants or termination measures.

## Layout

- `rate_limiter.rattle` — `RateLimiter`, the overflow-safe `refilled` helper, `new`, `refill`, `try_acquire`, `available`, `tokens`, `capacity`, `refill_rate`, and `last_refill`, with their requires/ensures contracts.
- `specs/Lib.antt` — contract vocabulary: `smaller` (the cap), `capacity`, `refill_rate`, `tokens`, `last_refill`, `refilled` (the exact refill formula), `available_at`, and the `well_formed` ghost invariant.
- `proofs/Lib.antt` — proof obligations per function and the shared refill-formula lemmas, including which one needs the division facts rather than arithmetic tactics alone.

## Status

Written and reviewed against the Rattle guide (https://github.com/anthropics/rattle/blob/main/rattle/docs/GUIDE.md). **Not yet machine-checked:** building Rattle from source needs 32 GiB of memory and 4–6 hours on 12 cores, beyond the machine this was written on. Machine-checking is pending hardware, and no proof in this project is claimed checked.

The same contracts run today as runtime checks: `../../demos/rate_limiter.py` implements this limiter under contractkit, and `../../demos/rate_limiter_broken.py` shows the checker catching an uncapped refill (tokens grow by `refill_rate * elapsed` with no `min(capacity, ...)`, banking 204 tokens in a capacity-5 bucket after a long wait). Runtime checking covers the executions tried; proof would cover all inputs. The demo is the bridge, not the destination.

## How the Python demo maps to the Rattle contracts

| Rattle clause (`rate_limiter.rattle` ensures) | Python mirror (`demos/rate_limiter.py`) |
| --- | --- |
| `requires { 0 < capacity }` on `new`; rate/time `>= 0` by `usize` | `RateLimiter.__init__` raises `ValueError` unless capacity is an integer `>= 1`, refill_rate an integer `>= 0`, now an integer `>= 0` |
| 1. `specs.well_formed` + capacity/rate fixed + starts full | `@ensures` calling `_invariant` on refill/try_acquire/available/accessors, plus capacity-unchanged and refill-rate-unchanged conjuncts; construction sets tokens = capacity |
| 2. refill tokens = `specs.refilled` formula, `last_refill = now` | `@ensures` on `refill`: tokens equal `_refilled(old tokens, capacity, rate, now - old last)` exactly, `last_refill == now`, result is the new token count; the body uses the same overflow-safe branch as the Rattle program |
| 3. refill monotonic, same-time no-op | `@ensures` on `refill`: new tokens `>=` old tokens; the exact formula at elapsed 0 gives the same-time case, and `available` over increasing times is checked monotonic in the examples and tests |
| 4. `requires { last_refill <= now }` on refill/available | `@requires` on `refill`/`available`: integer `now >= last_refill`, else a contract violation with state unchanged |
| 5–7. try_acquire true/false clauses over `specs.tokens` | `@requires` integer `n >= 0`, plus `@ensures`: result is `True` iff old tokens `>= n` with tokens decreased by exactly `n`; result is `False` iff old tokens `< n` with the full representation state unchanged |
| 8. `available == specs.available_at`, `&self` | `@ensures` on `available`: result equals `_refilled(...)` for the elapsed time, within `[tokens, capacity]`, and the full state is unchanged |
| `tokens`/`capacity`/`refill_rate`/`last_refill` | `stored_tokens()`/`capacity`/`refill_rate`/`last_refill()` with `@ensures` tying the method results to the stored fields and bounds |

The demo registers 11 contracts (8 ensures clauses plus 3 requires preconditions) and passes all 9 of its contract examples, including refill capped at capacity with the excess provably not banked, backwards time rejected with state unchanged, and 2,000 seeded random operations checked against an independent oracle model after every operation. The pytest suite (`../../tests/test_rate_limiter.py`) additionally runs 12,500 seeded random operations across five (capacity, refill_rate) pairs — (1, 0), (1, 1), (5, 2), (10, 3), (100, 7) — against the oracle, with acquire sizes including 0 and sizes above capacity: 5,007 refills, 2,540 successful acquires, 3,705 failed acquires (2,286 of them above capacity), and 1,248 `available` observations, result and full state checked after every operation with the contract clauses running on every call.

## Run the runtime check today

```bash
python -m contractkit check demos/rate_limiter.py          # the rate limiter contract, holding
python -m contractkit check demos/rate_limiter_broken.py   # the same contract, catching a bug
```
